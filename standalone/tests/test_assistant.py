"""The promises of the assistant: nothing is taken away without the author's own yes, every answer can be taken back
without touching the author's work, conversations and keys are safe on disk, and what travels with a message stays small."""
import contextlib
import copy
import errno
import io
import json
import os
import queue
import re
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image

from workspace import Workspace, api
import assistant
import assistant_changes as changes
import assistant_links as links
import assistant_rules
import assistant_story
import assistant_tools
import assistant_writer
import save_all
import studio_mcp
import studio_outline

EVENT, FIRST, OPTION, SMS, POST = 901001, 901001001, 90100101, 1573001, 1583209
KEY = 'sk-made-up-0123456789'
ITEMS = 'Cfgs/zh-cn/ItemCfg.json'
BERRY, CHERRY = {'id': 5001, 'name': '草莓', 'desc': '很甜。', 'price': 3}, {'id': 5002, 'name': '樱桃', 'desc': '有点酸。', 'price': 4}


def line(n, text, following=(), options=()):
    return {**api.inert_talk(FIRST + n, following), 'content': text, 'roleIds': [3], 'option': list(options)}


def option(n, text, target):
    return {'id': OPTION + n, 'content': text, 'talkId': [target], 'talkId2': [], 'effect': [], 'effect2': [], 'check': [], 'precondition': []}


def sms(n, text, following=()):
    return {'id': SMS + n, 'role': 3, 'content': text, 'next': list(following), 'option': None, 'cond': [], 'effect': []}


class Tool(links.Driver):
    """Stands where Codex or Claude Code would be: what it does during an answer is one function of the test."""
    def open(self): pass
    stop = close = open

    def prompt(self, parts):
        case = self.link['case']
        case.tool = self
        if '还差以下内容' in parts[0]['text']:  # what a chapter still lacks goes back once: here nobody does anything about it
            return
        case.told.append(parts[0]['text'])
        case.work()


class Model(BaseHTTPRequestHandler):
    """A model service on this computer that gives its prepared replies one after the other."""
    def do_POST(self):
        self.server.seen.append((self.headers['Authorization'], self.rfile.read(int(self.headers['Content-Length'])).decode()))
        status, body = self.server.replies.pop(0)
        self.send_response(status)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_): pass


def says(**delta):
    return 200, b'data: ' + json.dumps({'choices': [{'delta': delta}]}).encode() + b'\n\ndata: [DONE]\n\n'


class Assisted(Workspace):
    tables = {
        'TalkCfg': {FIRST: line(0, '要不要说？', options=[OPTION, OPTION + 1]), FIRST + 1: line(1, '你开口了。', [FIRST + 3]), FIRST + 2: line(2, '你沉默了。', [FIRST + 3]), FIRST + 3: line(3, '铃声响了。', options=[1])},
        'OptionCfg': {OPTION: option(0, '说', FIRST + 1), OPTION + 1: option(1, '不说', FIRST + 2)},
        'EvtCfg': {EVENT: {'id': EVENT, 'title': '放学后', 'type': 1, 'npc': 0, 'mapId': 0, 'rate': 1, 'maxcount': 1, 'talkId': [FIRST], 'condition': [[2, 100, 1]], 'effect': [], 'options': []}},
        'PersonCfg': {3: {'id': 3, 'name': '薛诗蕾', 'nicknames': ['', ''], 'init': [2], 'gender': 2, 'birthday': [1995, 9, 1], 'introduction': '', 'telephone': '', 'url': [], 'url2': []}},
        'PhoneMsgCfg': {SMS: sms(0, '在吗', [SMS + 1]), SMS + 1: sms(1, '明天一起走？')},
        'KZoneContentCfg': {POST: {'id': POST, 'role': 3, 'title': '', 'content': '下雨了', 'imgs': [], 'thumbs': [], 'comments': [[POST * 100 + 1, 0]], 'options': [], 'cond': [], 'thumbCnt': 0, 'visitCnt': 0}},
        'KZoneCommentCfg': {POST * 100 + 1: {'id': POST * 100 + 1, 'roles': [3, -1], 'parent': 0, 'content': '带伞了吗', 'comments': [], 'options': [], 'effect': [], 'condition': [], 'personality': []}},
        'ItemCfg': {5001: BERRY, 5002: CHERRY}}

    def setUp(self):
        super().setUp()
        def nothing_starts(*_): raise AssertionError('a test must never start a program')
        for target, name, value in ((links, 'installed', list), (links, 'search_path', lambda refresh=False: ''), (links, '_spawn', nothing_starts), (links, 'probe', lambda link, folder: {'status': 'ready', 'models': []}),
                                    (assistant.Assistant, '_sweep', lambda _: None), (urllib.request, 'getproxies', dict)):
            change = patch.object(target, name, value)
            change.start()
            self.addCleanup(change.stop)
        drivers = patch.dict(links.DRIVERS, {'acp': Tool})
        drivers.start()
        self.addCleanup(drivers.stop)
        self.errors, self.questions, self.waited, self.told, self.reply = [], [], [], [], 'deny'
        self.server = SimpleNamespace(store=self.store, location_lock=threading.RLock(), server_port=0, error_logs=SimpleNamespace(write=lambda error=None, **_: error and self.errors.append(error)))
        self.open()
        self.begin()

    def open(self):
        """The editor starts. What it knows of earlier conversations comes from disk."""
        self.helper, self.events = assistant.Assistant(self.server, api), []
        self.helper.found = [{'id': name, 'name': name, 'kind': 'acp', 'command': ['none'], 'status': 'ready', 'models': [], 'case': self} for name in ('tool', 'another')]
        publish = self.helper.publish

        def heard(event):
            publish(event)
            self.events.append(event)
            if (event.get('item') or {}).get('k') == 'ask' and 'answer' not in event['item']:
                self.decide(self.helper.sessions[event['s']], event['item'])
        self.helper.publish = heard

    def decide(self, session, question):
        """The author in front of the window: a word is an answer, None is silence."""
        self.questions.append({**question, 'mod': self.mod()})
        box = session.asks[question['id']][0]
        box.wait = lambda seconds: self.waited.append(seconds) or box.is_set()
        try:
            word = self.reply(question) if callable(self.reply) else self.reply
        except Exception as error:
            self.errors.append(error)
            raise
        if word is not None:
            self.helper.answer({'id': session.id, 'ask': question['id'], 'value': word})

    def begin(self, mode='auto', guides=False):
        self.session = self.helper.create({'project': self.project.id, 'link': 'tool', 'mode': mode})
        if not guides:  # they would hold back the first lines a test writes
            self.session.data['sent'] = dict.fromkeys((*assistant_rules.WRITING, '人物 薛诗蕾'), 0)

    def answer(self, work=lambda: None, text='好', **given):
        """One whole answer. Returns the record of what it changed, if it changed anything."""
        self.work = work
        self.helper.send({'id': self.session.id, 'text': text, **given})
        thread = self.session.thread
        if thread:
            thread.join(20)
        self.assertFalse(self.session.running)
        for error in self.errors:
            raise error
        items = self.session.data['items']
        return next((i for i in items[max(n for n, i in enumerate(items) if i['k'] == 'user'):] if i['k'] == 'changes'), None)

    def reopen(self):
        self.open()
        self.session = self.helper.session(self.session.id)

    def call(self, name, /, **given):
        text = self.helper.call(self.session, name, given)['content'][0]['text']
        return json.loads(text) if text.startswith('{') else {'error': text}

    def undo(self, record):
        return self.helper.undo({'id': self.session.id, 'turn': record['turn']})

    def author(self, **tables):
        """The author saves in the window while all this is going on."""
        result = save_all.run(self.store, {'projectId': self.project.id, 'tables': tables}, api)
        self.assertTrue(result['ok'], result)

    def read(self, name):
        return api.read_json(self.cfg / (name + '.json'), {})

    def mod(self):
        """Everything the mod says, whatever its files look like."""
        paths = [self.project.path / 'manifest.json', *self.cfg.glob('*.json'), *(self.project.path / 'StudentAgeStudio').glob('*.json')]
        return {name: rows for name, rows in ((p.name, api.read_json(p, {})) for p in paths) if rows}

    def connect(self, *replies):
        """Talk to a model service of the author's own instead of a tool."""
        host = ThreadingHTTPServer(('127.0.0.1', 0), Model)
        host.replies, host.seen = list(replies), []
        self.addCleanup(host.server_close)
        self.addCleanup(host.shutdown)
        threading.Thread(target=host.serve_forever, kwargs={'poll_interval': .01}, daemon=True).start()
        self.helper.configure({'connection': {'kind': 'api', 'name': '自建接口', 'url': f'http://127.0.0.1:{host.server_port}/v1', 'key': KEY, 'models': ['m']}})
        self.helper.probing.join(10)
        self.session = self.helper.create({'project': self.project.id, 'link': self.helper.found[0]['id'], 'model': 'm'})
        return host

    def leaks(self):
        """Files besides the key file itself in which the key can be read."""
        return [p.name for p in self.root.rglob('*') if p.is_file() and p.name != 'keys.json' and KEY.encode() in p.read_bytes()]


class Looking(Assisted):
    """The tools on this computer are looked for in the background, and the window waits until each has a state."""

    def looked(self, **patches):
        """(state and message of the one tool there is, what was thrown in a thread) after looking with these stand-ins."""
        tool, thrown = {'id': 'own', 'name': '工具', 'kind': 'acp', 'command': ['tool']}, []
        with patch.object(links, 'installed', lambda: [dict(tool)]), patch.object(threading, 'excepthook', lambda given: thrown.append(given.exc_type.__name__)), contextlib.ExitStack() as stack:
            for where, name, stand_in in patches.values():
                stack.enter_context(patch.object(where, name, stand_in))
            self.helper.found = None
            self.helper.connections()
            self.helper.probing.join(10)
            return (self.helper.found[0]['status'], self.helper.found[0].get('message')), thrown

    # The thread died of it, and the window said “正在查找 AI 工具” for ever.
    def test_a_full_disk_is_said_and_nobody_looks_for_ever(self):
        mkdir, write, ready = Path.mkdir, assistant._write, {'status': 'ready', 'models': [{'id': 'm', 'name': 'm'}]}

        def full(name, work):
            def stand_in(path, *given, **more):
                if path.name == name:
                    raise OSError(errno.ENOSPC, 'No space left on device')
                return work(path, *given, **more)
            return stand_in
        self.assertEqual(self.looked(folder=(Path, 'mkdir', full('probe', mkdir))), (('failed', '无法启动：磁盘空间不足。'), []))
        self.assertEqual(self.looked(tool=(links, 'probe', lambda link, folder: ready), save=(assistant, '_write', full('models.json', write))), (('ready', ''), []), 'what was found counts, although it could not be kept')
        self.assertEqual(self.looked(tool=(links, 'probe', lambda link, folder: ready)), (('ready', ''), []), 'and looking again helps once there is room')


class Permission(Assisted):
    GONE = [{'id': OPTION, 'remove': True}, {'id': OPTION + 1, 'remove': True}]
    DELETING = {'delete_event': {'event_id': EVENT}, 'delete_lines': {'talk_ids': [FIRST + 1, FIRST + 2]}, 'delete_records': {'remove': {'ItemCfg': [5001]}}, 'json_file': {'path': ITEMS, 'text': '{}', 'confirm_overwrite': True}}

    def test_every_tool_that_deletes_asks_first_and_a_no_changes_nothing(self):
        self.assertEqual(set(self.DELETING), {t['name'] for t in studio_mcp.TOOLS if t['annotations']['destructiveHint']}, 'a new tool that deletes belongs in this test')
        before = self.mod()
        record = self.answer(lambda: [self.assertEqual(self.call(name, **given).get('code'), 'not_allowed', name) for name, given in self.DELETING.items()])
        self.assertEqual((record, self.mod()), (None, before))
        self.assertEqual([q['mod'] == before for q in self.questions], [True] * 4)
        self.assertEqual({(q['danger'], *(o['id'] for o in q['options'])) for q in self.questions}, {(True, 'allow', 'deny')})

    def test_only_a_plain_yes_deletes(self):
        def work():
            for self.reply in ('', 'deny', 'always', 'yes', '允许', 'Allow'):
                self.assertEqual(self.call('delete_records', remove={'ItemCfg': [5001]})['code'], 'not_allowed', self.reply)
            self.reply = 'allow'
            self.assertTrue(self.call('delete_records', remove={'ItemCfg': [5001]})['saved'])
        self.assertEqual(self.answer(work)['counts'], {'ItemCfg': {'add': 0, 'edit': 0, 'cut': 1}})
        self.assertEqual(self.read('ItemCfg'), {'5002': CHERRY})

    def test_silence_a_stop_and_a_deleted_conversation_mean_no(self):
        before = self.mod()
        for leave in (lambda: None, lambda: self.helper.stop(self.session.id), lambda: self.helper.manage({'action': 'delete', 'id': self.session.id})):
            for name, given in (('delete_event', {'event_id': EVENT}), ('set_options', {'talk_id': FIRST, 'options': self.GONE})):
                self.begin()
                self.reply = lambda question: leave() and None
                self.answer(lambda: self.call(name, **given))
                self.assertEqual(self.mod(), before)
        self.assertEqual((len(self.questions), max(self.waited) <= 3600), (6, True), 'nobody is waited for without end')

    def test_what_other_tools_would_drop_is_put_back_unless_the_author_agrees(self):
        before = self.mod()
        for name, given, lost in (('set_options', {'talk_id': FIRST, 'options': [{'text': '转身离开', 'goto': FIRST + 3}, *self.GONE]}, '不说'), ('save_messages', {'sender': 3, 'messages': ['改成一条'], 'root': SMS}, '明天一起走？'), ('save_post', {'by': 3, 'text': '下雨了', 'post': POST, 'comments': []}, '带伞了吗')):
            with self.subTest(name):
                self.reply = 'deny'
                self.assertIsNone(self.answer(lambda: self.assertEqual(self.call(name, **given)['code'], 'not_allowed')))
                self.assertEqual(self.mod(), before)
                self.assertIn(lost, self.questions[-1]['detail'])
                self.reply = 'allow'
                record = self.answer(lambda: self.assertTrue(self.call(name, **given)['saved']))
                self.assertGreater(sum(n['cut'] for n in record['counts'].values()), 0)
                self.undo(record)
                self.assertEqual(self.mod(), before)

    # Ending passages follow each other by number: one put into the middle moves the rest, and that was taken for a loss.
    def test_what_only_gets_another_number_is_not_lost_and_what_made_room_is(self):
        self.write('EndingPartCfg', {1736001 + n: {'id': 1736001 + n, 'title': title, 'desc': title, 'step': 3 * (not n), 'type': 1, 'job': 0, 'cond': [], 'options': [], 'texture': ['a'] * n, 'effect': [], 'evt': [], 'date': [2015]} for n, title in enumerate(('灯', '个展', '巷口'))})
        before = self.mod()
        record = self.answer(lambda: self.assertTrue(self.call('save_records', set={'EndingPartCfg': {'new:s': {'title': '雪夜', 'desc': '停电了。', 'after': '灯'}}})['saved']))
        self.assertEqual((self.questions, [r['title'] for r in self.read('EndingPartCfg').values()]), ([], ['灯', '雪夜', '个展', '巷口']))
        self.answer(lambda: self.assertEqual(self.call('delete_records', remove={'EndingPartCfg': ['雪夜']})['code'], 'not_allowed'))
        self.assertEqual([q['detail'].split('：')[-1] for q in self.questions], ['雪夜'])
        self.undo(record)
        self.assertEqual(self.mod(), before)

    def test_a_change_is_shown_in_the_words_of_the_author(self):
        self.begin('ask')
        self.reply = 'deny'
        self.answer(lambda: [self.call('edit_line', talk_id=FIRST + 1, text='新的话。', effect=[[20, 1, 3, 5]]), self.call('save_records', set={'ItemCfg': {'5001': {'desc': '更甜'}}})])
        shown = '\n'.join(q['detail'] for q in self.questions)
        self.assertNotRegex(shown, r'talk_id|ItemCfg|"text"|\bmod\b|local:')
        for word in ('你开口了。', '新的话。', '好感', '草莓', '更甜'):
            self.assertIn(word, shown)

    # A card said “情绪：1290367005 惊讶、其他设置：是”: nobody could tell which line that was, nor what would happen to the music.
    def test_staging_and_music_are_shown_by_the_words_of_the_lines(self):
        self.write('AudioCfg', {77: {'id': 77, 'name': '微醺', 'url': 'bgm/x', 'type': 1}})
        for tool, given, shown in (
                ('suggest_staging', {'event': EVENT, 'feelings': {str(FIRST + 1): '惊讶', '3': {'薛诗蕾': '难过'}}, 'apply': True}, '事件：放学后\n情绪：\n　薛诗蕾“你开口了。”：惊讶\n　薛诗蕾“你沉默了。”：薛诗蕾 难过\n补上登场、站位、表情、动作与退场，已有的演出不变'),
                ('score_event', {'event': EVENT, 'beats': [{'from': FIRST, 'mood': '轻松日常', 'scene': ['日常闲聊', '谈心'], 'strength': 2}, {'from': '铃声响了。', 'mood': '低落难过', 'music': 77}], 'replace': True}, '事件：放学后\n从薛诗蕾“要不要说？”起：情绪 轻松日常，场面 日常闲聊、谈心，强度 2\n从“铃声响了。”起：情绪 低落难过，曲目 微醺\n替换已有的配乐')):
            with self.subTest(tool):
                self.assertEqual(assistant_tools.told(self.helper, self.session, tool, given), shown)
        self.assertEqual(assistant_tools.told(self.helper, self.session, 'set_music', {'line_ids': [FIRST], 'music': 77}), '原句：要不要说？\n背景音乐：微醺')

    def test_yes_to_all_changes_covers_neither_deleting_nor_the_next_answer(self):
        self.begin('ask')
        replies = iter(['always', 'deny', 'deny'])
        self.reply = lambda question: next(replies)
        def work():
            for price in (5, 6):
                self.assertTrue(self.call('save_records', set={'ItemCfg': {'5001': {'price': price}}})['saved'])
            self.assertEqual(self.call('delete_records', remove={'ItemCfg': [5002]})['code'], 'not_allowed')
        self.answer(work)
        self.answer(lambda: self.assertEqual(self.call('save_records', set={'ItemCfg': {'5001': {'price': 7}}})['code'], 'not_allowed'))
        self.assertEqual((len(self.questions), self.read('ItemCfg')), (3, {'5001': {**BERRY, 'price': 6}, '5002': CHERRY}))

    def test_discussing_only_means_no_tool_writes_and_nobody_is_asked(self):
        before, sample = self.mod(), lambda spec: {'string': '甲', 'integer': 1, 'object': {}, 'array': [{}] if (spec.get('items') or {}).get('type') == 'object' else [1]}[spec['type'] if isinstance(spec['type'], str) else spec['type'][0]]
        def work():
            self.helper.manage({'action': 'change', 'id': self.session.id, 'mode': 'read'})  # in the middle of an answer
            for tool in studio_mcp.tools_for(self.helper, self.session):
                if not tool['annotations']['readOnlyHint']:
                    given = {**{k: sample(tool['inputSchema']['properties'][k]) for k in tool['inputSchema'].get('required', [])}, **({'path': ITEMS, 'text': '{}'} if tool['name'] == 'json_file' else {'replace': {'甲': '乙'}, 'apply': True} if tool['name'] == 'batch_edit' else {'event': EVENT, 'apply': True} if tool['name'] == 'suggest_staging' else {})}
                    self.assertEqual(self.call(tool['name'], **given).get('code'), 'not_allowed', tool['name'])
            self.assertIn('草莓', self.call('json_file', path=ITEMS)['text'], 'reading goes on')
        self.answer(work)
        self.assertEqual((self.mod(), self.questions, len(self.store.projects())), (before, [], 1))

    def test_only_the_open_mod_can_be_changed(self):
        other = self.store.project(self.store.create('别的模组')['id'])
        target = other.path / ITEMS
        target.write_text(json.dumps({'5001': BERRY}), encoding='utf-8')
        self.reply = 'allow'
        def work():
            for mod in (other.id, '别的模组'):
                for name, given in (('delete_records', {'remove': {'ItemCfg': [5001]}}), ('save_records', {'set': {'ItemCfg': {'5001': {'price': 9}}}}), ('json_file', {'path': ITEMS, 'text': '{}', 'confirm_overwrite': True})):
                    self.assertEqual(self.call(name, mod=mod, **given)['code'], 'not_allowed')
                self.assertEqual(self.call('read_table', mod=mod, name='ItemCfg')['rows'], [BERRY])
        self.answer(work)
        self.assertEqual((json.loads(target.read_text(encoding='utf-8')), self.questions), ({'5001': BERRY}, []))

    def test_a_record_cannot_be_wiped_by_saving_nothing_over_it(self):
        before = self.mod()
        def work():
            for row in (None, [], '', {}):
                self.call('save_records', set={'ItemCfg': {'5001': row}})
            for table in ('TalkCfg', 'OptionCfg', 'EvtCfg'):
                self.assertIn('error', self.call('save_records', set={table: {str(FIRST): {'content': ''}}}))
        self.assertIsNone(self.answer(work))
        self.assertEqual((self.mod(), self.questions), (before, []), 'refused outright, not only after a question')

    def test_importing_never_replaces_a_file(self):
        pictures = lambda: {p: p.read_bytes() for p in (self.project.path / 'Textures').rglob('*') if p.is_file()}
        def work():
            for kind, more in (('picture', {}), ('background', {}), ('portrait', {'person': 3, 'expression': '高兴', 'stage': '中学'})):
                for colour in ('red', 'blue'):
                    Image.new('RGB', (40, 40), colour).save(self.root / '教室.png')
                    there = pictures()
                    self.assertNotIn('error', self.call('import_assets', items=[{'file': str(self.root / '教室.png'), 'as': kind, 'name': '教室', **more}])['items'][0])
                    self.assertEqual({p: raw for p, raw in pictures().items() if p in there}, there)
                    self.assertEqual(len(pictures()), len(there) + 1)
        self.answer(work)

    def test_a_question_about_hundreds_of_lines_stays_readable(self):
        self.write('TalkCfg', {**self.read('TalkCfg'), **{FIRST + n: line(n, f'第 {n} 句' + '很长' * 30) for n in range(10, 910)}})
        self.answer(lambda: self.call('delete_lines', talk_ids=[FIRST + n for n in range(10, 910)]))
        detail = self.questions[0]['detail']
        self.assertLessEqual(len(detail), 3000)
        self.assertIn('第 10 句', detail)
        self.assertIn('900', detail)

    def test_a_command_allowed_for_good_is_asked_again_in_the_next_conversation(self):
        ask = lambda command: self.tool.ask({'title': '运行命令', 'detail': command})
        def work():
            self.reply = 'always'
            ask('dir')
            self.reply = 'deny'
            self.assertEqual((ask('dir'), ask('del a.txt')), ('allow', 'deny'))
        self.answer(work)
        self.begin()
        self.answer(lambda: self.assertEqual(ask('dir'), 'deny'))
        self.assertEqual(len(self.questions), 3)

    def test_nothing_is_gone_while_the_question_is_still_open(self):
        before = self.mod()
        self.answer(lambda: self.call('set_options', talk_id=FIRST, options=self.GONE))
        self.assertEqual(self.questions[0]['mod'], before)

    def test_what_the_author_saved_while_deciding_survives_the_no(self):
        old = self.read('TalkCfg')[str(FIRST)]
        self.reply = lambda question: self.author(TalkCfg={'set': {str(FIRST): {**old, 'content': '作者刚改的。'}}, 'base': {str(FIRST): old}}) or 'deny'
        self.answer(lambda: self.call('set_options', talk_id=FIRST, options=self.GONE))
        self.assertEqual((self.read('TalkCfg')[str(FIRST)]['content'], len(self.read('OptionCfg'))), ('作者刚改的。', 2))

    def test_tables_with_comments_are_protected_as_well(self):
        path = self.cfg / 'OptionCfg.json'
        path.write_text('// 手写的备注\n' + path.read_text(encoding='utf-8'), encoding='utf-8')
        self.answer(lambda: self.call('set_options', talk_id=FIRST, options=self.GONE))
        self.assertEqual((len(self.questions), len(self.read('OptionCfg'))), (1, 2))

    def test_a_tool_that_comes_too_late_changes_nothing(self):
        before = self.mod()
        self.answer(lambda: self.helper.stop(self.session.id) and self.call('save_records', set={'ItemCfg': {'5001': {'price': 9}}}))
        self.helper.mcp(self.session.token, {'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call', 'params': {'name': 'set_options', 'arguments': {'talk_id': FIRST, 'options': self.GONE}}})
        self.assertEqual(self.mod(), before)

    def test_a_removal_cannot_hide_behind_an_approved_one(self):
        lock, waiting = self.server.location_lock, [lambda: self.call('delete_records', remove={'ItemCfg': [5002]})]
        class Turnstile:
            """Another call gets its turn as soon as the first one lets go of the editor."""
            depth = 0

            def __enter__(self):
                lock.acquire()
                self.depth += 1

            def __exit__(self, *_):
                self.depth -= 1
                lock.release()
                if waiting and not self.depth:
                    waiting.pop()()
        self.server.location_lock = Turnstile()
        self.reply = lambda question: 'allow' if '樱桃' in question['detail'] else 'deny'
        self.answer(lambda: self.call('set_options', talk_id=FIRST, options=self.GONE))
        self.assertEqual(sorted(self.read('OptionCfg')), [str(OPTION), str(OPTION + 1)])

    def test_emptying_a_line_counts_as_deleting_it(self):
        self.answer(lambda: self.call('edit_line', talk_id=FIRST + 1, text=''))
        self.assertEqual(self.read('TalkCfg')[str(FIRST + 1)]['content'], '你开口了。')

    def test_a_new_record_never_lands_on_an_existing_one(self):
        self.answer(lambda: self.call('save_records', set={'ItemCfg': {'new:umbrella': {'id': 5001, 'name': '透明雨伞'}}}))
        self.assertEqual(self.read('ItemCfg')['5001'], BERRY)

    def test_the_question_about_a_json_file_names_what_it_would_remove(self):
        self.answer(lambda: self.call('json_file', path=ITEMS, text=json.dumps({'5002': CHERRY}), confirm_overwrite=True))
        self.assertIn('草莓', self.questions[0]['detail'])

    def test_nobody_is_asked_for_a_write_the_tool_refuses_anyway(self):
        self.reply = 'allow'
        self.answer(lambda: self.assertEqual(self.call('json_file', path=ITEMS, text='{}')['code'], 'confirm_required'))
        self.assertEqual(self.questions, [])

    def test_always_for_one_command_does_not_cover_another(self):
        ask = lambda command: self.tool.ask({'title': '运行命令', 'detail': command})
        def work():
            for harmless, deleting in (('cd work && ls', 'cd .. && rm -rf Mods'), ("/bin/zsh -lc 'ls'", "/bin/zsh -lc 'rm -rf Mods'")):
                self.reply = 'always'
                ask(harmless)
                self.reply = 'deny'
                self.assertEqual(ask(deleting), 'deny')
        self.answer(work)

    def test_a_command_is_never_taken_for_a_tool_of_the_editor(self):
        asked, commands = [], ['rm -r ~/student-age-studio/backup', 'rmdir /s "D:\\obs studio recordings"']
        driver = links.AcpDriver({}, None, cwd=self.root, studio={}, rules='', asker=lambda given: asked.append(given['detail']) or 'deny')
        driver.calls, driver.wire = {}, Mock()
        for command in commands:
            driver._request(1, 'session/request_permission', {'options': [{'kind': 'allow_once', 'optionId': 'yes'}, {'kind': 'reject_once', 'optionId': 'no'}], 'toolCall': {'title': command, 'kind': 'execute', 'rawInput': {'command': command}}})
        self.assertEqual(asked, commands)


class ChangeRecords(Assisted):
    def ledger(self, allowed=(), confirm=False):
        ledger = changes.Ledger()
        return ledger, lambda: changes.Step(self.store, self.project.path, ledger, api, allowed, confirm)

    def commit(self, **tables):
        return self.store.commit(self.project, {f'Cfgs/zh-cn/{name}.json': rows if isinstance(rows, bytes) else api.json_bytes(rows) for name, rows in tables.items()}, self.store.revision(self.project), raw=True)

    def test_a_record_holds_the_first_and_the_last_state_of_every_row(self):
        (ledger, step), new, dear = self.ledger(), {'id': 5003, 'name': '热茶'}, {**BERRY, 'price': 300}
        with step() as one:
            self.commit(ItemCfg={'5001': dear, '5002': CHERRY, '5003': new})
        self.assertEqual(one.files, {ITEMS: {'5001': [BERRY, dear], '5003': [None, new, '5002']}})
        with step() as two:
            self.commit(ItemCfg={'5001': {**dear, 'price': 5}, '5002': CHERRY, '5003': {**new, 'name': '凉茶'}})
        self.assertEqual(ledger.files, {ITEMS: {'5001': [BERRY, {**BERRY, 'price': 5}], '5003': [None, {**new, 'name': '凉茶'}, '5002']}})
        for last in (two, one):
            with last:
                last.back(self.project)
        self.assertEqual((ledger.files, self.read('ItemCfg')), ({}, {'5001': BERRY, '5002': CHERRY}), 'what came and went again is no change')

    def test_what_a_record_has_brought_in_itself_is_still_being_made(self):
        tea, ledger = {'id': 5003, 'name': '热茶', 'desc': '很烫。'}, changes.Ledger()
        step = lambda own: changes.Step(self.store, self.project.path, ledger, api, own=own)
        with step(True):
            self.commit(ItemCfg={'5001': BERRY, '5002': CHERRY, '5003': tea})
        for own, rows in ((False, {'5001': BERRY, '5002': CHERRY, '5003': {**tea, 'desc': ''}}), (True, {'5001': {**BERRY, 'desc': ''}, '5002': CHERRY, '5003': tea})):
            with self.assertRaises(changes.Loss), step(own):
                self.commit(ItemCfg=rows)
        with step(True):
            self.commit(ItemCfg={'5001': BERRY, '5002': CHERRY, '5003': {**tea, 'desc': ''}})
        self.assertEqual(self.read('ItemCfg')['5003']['desc'], '')

    def test_only_the_thread_of_the_tool_is_recorded(self):
        (ledger, step), other = self.ledger(), threading.Thread(target=lambda: self.commit(ItemCfg={'5001': BERRY}))
        with step():
            other.start()
            other.join()
        self.assertEqual((ledger.files, self.read('ItemCfg')), ({}, {'5001': BERRY}))

    def test_a_loss_is_known_before_anything_is_written(self):
        line, option_row = self.read('TalkCfg')[str(FIRST + 1)], self.read('OptionCfg')[str(OPTION)]
        cases = (('a row', {'ItemCfg': {'5001': BERRY}}, 1), ('the words of a line', {'TalkCfg': {**self.read('TalkCfg'), str(FIRST + 1): {**line, 'content': ' '}}}, 1), ('a field set to nothing', {'ItemCfg': {'5001': {**BERRY, 'desc': None}, '5002': CHERRY}}, 1),
                 ('a file nobody can read', {'ItemCfg': b'{"5001": {"id"'}, 1), ('one of several texts', {'PersonCfg': {'3': {**self.read('PersonCfg')['3'], 'url': []}}}, 0),
                 ('another number for the same line', {'TalkCfg': {k if k != str(FIRST + 1) else str(FIRST + 9): v if k != str(FIRST + 1) else {**v, 'id': FIRST + 9} for k, v in self.read('TalkCfg').items()}}, 0),
                 ('another way on', {'TalkCfg': {**self.read('TalkCfg'), str(FIRST + 1): {**line, 'nextTalk': []}}}, 0), ('new words', {'OptionCfg': {**self.read('OptionCfg'), str(OPTION): {**option_row, 'content': '开口'}}}, 0))
        for name, tables, lost in cases:
            with self.subTest(name):
                before, (_, step) = self.mod(), self.ledger()
                if lost:
                    with self.assertRaises(changes.Loss) as loss, step():
                        self.commit(**tables)
                    self.assertEqual((len(loss.exception.lost), self.mod()), (lost, before))
                    with self.ledger(allowed={one['mark'] for one in loss.exception.lost})[1]() as agreed:
                        self.commit(**tables)
                        agreed.back(self.project)
                else:
                    with step() as free:
                        self.commit(**tables)
                        free.back(self.project)
                self.assertEqual(self.mod(), before)

    def test_what_shrinks_or_hangs_loose_is_a_loss_as_well(self):
        talks, options = self.read('TalkCfg'), self.read('OptionCfg')
        rules, first, second = [[20, 1, 3, 5], [20, 1, 3, 9]], str(FIRST), str(FIRST + 1)
        self.write('TalkCfg', {**talks, second: {**talks[second], 'effect': rules, 'bg': 101}})
        self.write('ItemCfg', {5001: BERRY, 5002: CHERRY, 5003: {**CHERRY, 'id': 5003}})
        talks = self.read('TalkCfg')
        for name, tables, lost in (
                ('one of two effects', {'TalkCfg': {**talks, second: {**talks[second], 'effect': rules[:1]}}}, ['effect']), ('another effect', {'TalkCfg': {**talks, second: {**talks[second], 'effect': [rules[0], [20, 1, 3, 1]]}}}, []),
                ('options nobody leads to any more', {'TalkCfg': {**talks, first: {**talks[first], 'option': [OPTION]}}}, ['option']), ('options that move to another line', {'TalkCfg': {**talks, first: {**talks[first], 'option': []}, second: {**talks[second], 'option': [OPTION, OPTION + 1]}}}, []),
                ('a number that is left out', {'ItemCfg': {**self.read('ItemCfg'), '5001': {k: v for k, v in BERRY.items() if k != 'price'}}}, ['price']), ('a background', {'TalkCfg': {**talks, second: {**talks[second], 'bg': 0}}}, ['bg']),
                ('a background on another line', {'TalkCfg': {**talks, second: {**talks[second], 'bg': 0}, first: {**talks[first], 'bg': 101}}}, []), ('one of two alike under a new number', {'ItemCfg': {'5001': BERRY, '5009': {**CHERRY, 'id': 5009}}}, [''])):
            with self.subTest(name):
                before, found = self.mod(), []
                try:
                    with self.ledger()[1]() as step:
                        self.commit(**tables)
                        step.back(self.project)
                except changes.Loss as loss:
                    found = [one['field'] for one in loss.lost]
                self.assertEqual((found, self.mod()), (lost, before))
        self.assertEqual(options, self.read('OptionCfg'))

    def test_backups_and_the_layout_of_a_space_are_protected(self):
        side = self.project.path / 'StudentAgeStudio'
        for name in ('Backups/1/EvtCfg.json', 'space-layouts.json'):
            (side / name).parent.mkdir(parents=True, exist_ok=True)
            (side / name).write_text('{"3": {"signature": {"x": 1}}}', encoding='utf-8')
            self.answer(lambda: self.assertEqual(self.call('json_file', path='StudentAgeStudio/' + name, text='{}', confirm_overwrite=True)['code'], 'not_allowed'))
            self.assertIn('signature', (side / name).read_text(encoding='utf-8'))

    def test_music_that_is_replaced_is_no_loss_and_music_that_ends_is(self):
        side = 'StudentAgeStudio/audio-cues.json'
        cues = lambda *groups, **sounds: api.json_bytes({'version': 1, 'sfx': sounds, 'bgm': [{'id': f'g{n}', 'audioId': n, 'talkIds': lines} for n, lines in groups]})
        self.store.commit(self.project, {side: cues((1, [FIRST, FIRST + 1]), **{str(FIRST): [{'audioId': 5}]})}, self.store.revision(self.project), raw=True)
        for name, now, lost in (('another piece', cues((2, [FIRST, FIRST + 1]), **{str(FIRST): [{'audioId': 6}]}), []), ('silence', cues((1, [FIRST]), **{str(FIRST): [{'audioId': 5}]}), ['bgm']), ('no sound', cues((1, [FIRST, FIRST + 1])), ['sfx'])):
            with self.subTest(name), contextlib.suppress(changes.Loss) as _:
                found = []
                try:
                    with self.ledger()[1]() as step:
                        self.store.commit(self.project, {side: now}, self.store.revision(self.project), raw=True)
                        step.back(self.project)
                except changes.Loss as loss:
                    found = [one['part'] for one in loss.lost]
                self.assertEqual(found, lost)

    def test_lines_come_back_to_their_place(self):
        order = list(self.read('TalkCfg'))
        self.reply = 'allow'
        record = self.answer(lambda: self.call('delete_lines', talk_ids=[FIRST + 1, FIRST + 2]))
        self.undo(record)
        self.assertEqual(list(self.read('TalkCfg')), order)

    def test_the_window_hears_what_each_tool_changed(self):
        def work():
            for n, (table, ident, change) in enumerate((('ItemCfg', '5001', {'price': 9}), ('PhoneMsgCfg', str(SMS), {'content': '睡了吗'}))):
                self.tool.emit({'t': 'tool', 'id': n, 'name': 'save_records', 'ours': True, 'status': 'run'})
                self.call('save_records', set={table: {ident: change}})
                self.tool.emit({'t': 'tool', 'id': n, 'name': 'save_records', 'ours': True, 'status': 'ok'})
        record = self.answer(work)
        self.assertEqual([e['tables'] for e in self.events if e.get('t') == 'data'], [['ItemCfg'], ['PhoneMsgCfg']])
        shown = [[(r['table'], r['id'], r['verb'], r['fields'], r['was']) for r in i['work']] for i in self.session.data['items'] if i['k'] == 'tool']
        self.assertEqual(shown, [[('ItemCfg', '5001', 'edit', ['price'], {'price': 3})], [('PhoneMsgCfg', str(SMS), 'edit', ['content'], {'content': '在吗'})]])
        self.assertEqual(record['counts'], {'ItemCfg': {'add': 0, 'edit': 1, 'cut': 0}, 'PhoneMsgCfg': {'add': 0, 'edit': 1, 'cut': 0}})

    def test_the_card_names_changes_outside_the_tables(self):
        record = self.answer(lambda: self.call('organize_events', storylines=[{'name': '夏末', 'events': [EVENT]}]))
        self.assertEqual((record['counts'], record['also']), ({}, ['剧情线']))

    def test_a_table_of_another_language_is_recorded_too(self):
        path = self.project.path / 'Cfgs/en-us/ItemCfg.json'
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({'5001': BERRY}), encoding='utf-8')
        self.reply = 'allow'
        record = self.answer(lambda: self.call('json_file', path='Cfgs/en-us/ItemCfg.json', text='{}', confirm_overwrite=True))
        self.undo(record)
        self.assertEqual(api.read_json(path), {'5001': BERRY})

    def test_a_json_file_of_plain_values_can_be_changed_and_taken_back(self):
        path = self.cfg / 'customKeyMap.json'
        path.write_text(json.dumps({'content': '内容'}), encoding='utf-8')
        self.reply = 'allow'
        with patch('sys.stderr', io.StringIO()):
            record = self.answer(lambda: self.assertTrue(self.call('json_file', path='Cfgs/zh-cn/customKeyMap.json', text='{"content": "正文"}', confirm_overwrite=True)['saved']))
        self.undo(record)
        self.assertEqual(self.read('customKeyMap'), {'content': '内容'})


class Undo(Assisted):
    def test_an_answer_is_taken_back_whole_and_can_be_put_in_again(self):
        notes = self.cfg / 'BookCfg.json'
        notes.write_text('// 手写，还没有内容\n{ }', encoding='utf-8')
        before, self.reply = self.mod(), 'allow'
        record = self.answer(lambda: [self.call('delete_event', event_id=EVENT), self.call('save_records', set={'ItemCfg': {'5001': {'price': 9}, 'new:tea': {'name': '热茶'}}}), self.call('delete_records', remove={'ItemCfg': [5002]})])
        after = self.mod()
        self.assertEqual((sorted(self.read('TalkCfg')), sorted(self.read('OptionCfg')), record['counts']['ItemCfg']), ([], [], {'add': 1, 'edit': 1, 'cut': 1}))
        self.assertEqual((self.undo(record)['kept'], self.mod()), (0, before))
        self.assertEqual(sorted(self.store.load(self.project.id)['talks']), [str(FIRST + n) for n in range(4)], 'the editor shows the lines again')
        self.assertEqual((self.undo(record)['kept'], self.mod()), (0, after))
        self.assertEqual(notes.read_text(encoding='utf-8'), '// 手写，还没有内容\n{ }', 'files the answer left alone are not even rewritten')

    def test_rows_edited_since_are_left_alone_and_counted(self):
        record = self.answer(lambda: self.call('save_records', set={'ItemCfg': {'5001': {'price': 9}, '5002': {'price': 9}, 'new:tea': {'name': '热茶'}}, 'PhoneMsgCfg': {str(SMS): {'content': '睡了吗'}}}))
        renamed = {**BERRY, 'price': 9, 'name': '奶油草莓'}
        self.author(ItemCfg={'set': {'5001': renamed}, 'remove': ['5002']})
        self.assertEqual(self.undo(record)['kept'], 2)
        self.assertEqual((self.read('ItemCfg'), self.read('PhoneMsgCfg')[str(SMS)]['content']), ({'5001': renamed}, '在吗'))
        self.assertEqual((record['undone'], record['kept']), (True, 2))

    def test_an_undo_waits_for_the_answer_that_is_running(self):
        record = self.answer(lambda: self.call('save_records', set={'ItemCfg': {'5001': {'price': 9}}}))
        def work():
            with self.assertRaises(api.ApiError):
                self.undo(record)
        self.answer(work)
        self.assertEqual(self.read('ItemCfg')['5001']['price'], 9)

    def test_the_authors_own_saves_during_an_answer_stay_the_authors(self):
        def work():
            self.call('save_records', set={'ItemCfg': {'5001': {'price': 9}}})
            self.author(ItemCfg={'set': {'5002': {**CHERRY, 'name': '作者改的名字'}}}, PhoneMsgCfg={'remove': [str(SMS + 1)]})
            self.assertTrue(self.call('save_records', set={'ItemCfg': {'5001': {'price': 10}}}).get('saved'))
        record = self.answer(work)
        self.undo(record)
        self.assertEqual((self.questions, self.read('ItemCfg'), len(self.read('PhoneMsgCfg'))), ([], {'5001': BERRY, '5002': {**CHERRY, 'name': '作者改的名字'}}, 1))

    def test_a_line_brought_back_is_not_still_marked_as_deleted(self):
        self.reply = 'allow'
        record = self.answer(lambda: self.call('delete_lines', talk_ids=[FIRST + 1]))
        self.author(TalkCfg={'remove': [str(FIRST + 2)]})
        self.undo(record)
        self.assertEqual(self.store.load(self.project.id)['talks'].get(str(FIRST + 1), {}).get('content'), '你开口了。')

    def test_an_undo_that_did_nothing_does_not_claim_success(self):
        record = self.answer(lambda: self.call('save_records', set={'ItemCfg': {'5001': {'price': 9}}}))
        path = self.cfg / 'ItemCfg.json'
        path.write_text('// 手写的备注\n' + path.read_text(encoding='utf-8'), encoding='utf-8')
        kept = self.undo(record)['kept']
        self.assertTrue(kept or self.read('ItemCfg')['5001'] == BERRY)

    def test_what_was_changed_before_a_crash_can_still_be_taken_back(self):
        def work():
            self.call('save_records', set={'ItemCfg': {'5001': {'price': 9}}})
            raise SystemExit  # the editor is gone at this moment
        self.answer(work)
        self.reopen()
        self.undo(next(i for i in self.session.data['items'] if i['k'] == 'changes'))
        self.assertEqual(self.read('ItemCfg')['5001'], BERRY)

    def test_the_way_back_is_on_disk_before_the_change(self):
        """The editor ends right between the two: what never came to pass is neither taken back nor put in."""
        record, kept = lambda: next((self.helper.root / 'undo' / self.session.id).glob('*.json.gz')), []

        def ended(*_):
            kept.append((record(), record().read_bytes()))
            raise SystemExit

        def work():
            self.call('save_records', set={'ItemCfg': {'5001': {'price': 9}}})
            with patch.object(api.StudioStore, '_write_files', ended):
                self.call('save_records', set={'ItemCfg': {'5001': {'price': 12}, '5002': {'price': 7}}})
        self.answer(work)
        self.session.data['items'] = [i for i in self.session.data['items'] if i['k'] != 'changes']
        self.session.save()
        kept[0][0].write_bytes(kept[0][1])  # nothing of what comes after a crash has happened
        self.reopen()
        card = next(i for i in self.session.data['items'] if i['k'] == 'changes')
        self.assertEqual((card['counts'], self.read('ItemCfg')), ({'ItemCfg': {'add': 0, 'edit': 1, 'cut': 0}}, {'5001': {**BERRY, 'price': 9}, '5002': CHERRY}))
        for there in (BERRY, {**BERRY, 'price': 9}):
            self.assertEqual((self.undo(card)['kept'], self.read('ItemCfg')), (0, {'5001': there, '5002': CHERRY}))

    def test_a_file_that_is_held_leaves_nothing_behind(self):
        path = self.helper.root / 'work' / 'held.json'
        assistant._write(path, b'1')
        with patch.object(assistant, 'replace_file', Mock(side_effect=PermissionError(13, 'held'))) as patient, self.assertRaises(PermissionError):
            assistant._write(path, b'2')
        self.assertEqual((patient.call_count, [p.name for p in path.parent.glob('held*')], path.read_bytes()), (1, ['held.json'], b'1'), 'whoever waits on Windows does it in here')


class Conversations(Assisted):
    def test_an_additional_request_that_fails_does_not_spoil_a_finished_answer(self):
        def work():
            if asked:
                raise links.LinkError('额度已用完')
            asked.append(1)
            self.tool.emit({'t': 'text', 'id': 'a', 'delta': '写好了。'})
        asked, logged = [], []
        with patch.object(self.helper, '_lacks', lambda s: '还差配乐。'), patch.object(self.server.error_logs, 'write', lambda error=None, **_: logged.append(str(error))):
            self.answer(work)
        self.assertEqual(([i['k'] for i in self.session.data['items']], logged), (['user', 'text'], ['额度已用完']), 'no 重试 under what is done')

    def test_a_conversation_survives_a_restart(self):
        def work():
            self.tool.emit({'t': 'native', 'id': 'n-1'})
            for piece in ('好', '的。'):
                self.tool.emit({'t': 'text', 'id': 'a', 'delta': piece})
            self.tool.emit({'t': 'tool', 'id': 't', 'name': 'save_records', 'ours': True, 'status': 'run'})
            self.call('save_records', set={'ItemCfg': {'5001': {'price': 9}}})
        record, items = self.answer(work, '给草莓涨价'), copy.deepcopy(self.session.data['items'])
        self.reopen()
        self.assertEqual([i['k'] for i in items], ['user', 'text', 'tool', 'changes'])
        self.assertEqual(self.session.data['items'], [{**i, 'status': 'bad'} if i['k'] == 'tool' else i for i in items], 'a tool that was still at work will not finish any more')
        self.assertEqual((items[1]['text'], self.session.data['native']), ('好的。', 'n-1'))
        self.assertEqual([(s['id'], s['title'], s['count']) for s in self.helper.overview()['sessions']], [(self.session.id, '给草莓涨价', 1)])
        self.undo(record)
        self.assertEqual(self.read('ItemCfg')['5001'], BERRY)

    def test_a_question_nobody_answered_before_the_editor_was_closed_is_a_no(self):
        def closed(question):
            self.session.save()
            raise SystemExit
        before, self.reply = self.mod(), closed
        self.answer(lambda: self.call('delete_event', event_id=EVENT))
        self.reopen()
        self.assertEqual(([i['answer'] for i in self.session.data['items'] if i['k'] == 'ask'], self.mod()), ([''], before))

    def test_a_plan_the_author_was_reading_survives_a_crash(self):
        def crash(question):  # what is on disk while the question is open is all that is left
            seen.append(json.loads(self.session.path.read_text(encoding='utf-8'))['items'][-1])
        seen, self.reply = [], crash
        self.answer(lambda: self.call('propose', kind='方案', title='补写结尾', text='结尾补三句。'))
        self.assertEqual([(i['k'], i['text'], 'answer' in i) for i in seen], [('ask', '结尾补三句。', False)])

    def test_a_tool_that_quit_while_idle_is_started_again(self):
        attempts = []
        def work():
            attempts.append(self.tool)
            if len(attempts) == 1:
                raise links.LinkError('连接已断开：工具已退出')
        self.answer(work)
        self.assertEqual((len(attempts), attempts[0] is attempts[-1], [i['k'] for i in self.session.data['items']]), (2, False, ['user']))

    def test_a_second_message_during_an_answer_is_refused_and_leaves_no_trace(self):
        def work():
            with self.assertRaises(api.ApiError) as refused:
                self.helper.send({'id': self.session.id, 'text': '再来一条'})
            self.assertEqual(refused.exception.status, 409)
        self.answer(work, '第一条')
        self.assertEqual([i['text'] for i in self.session.data['items']], ['第一条'])

    def test_the_window_can_put_the_conversation_together_from_the_stream(self):
        self.answer(lambda: [self.tool.emit({'t': kind, 'id': kind, 'delta': piece}) for kind in ('think', 'text') for piece in '一二😀四'])
        shown = {}
        def write(event):
            event = json.loads(json.dumps(event))  # as it travels to the window
            if 'item' in event:
                shown[event['i']] = event['item']
            elif 'add' in event:
                text = shown[event['i']]['text']  # the window counts in units of UTF-16
                self.assertEqual(event['at'], len(text.encode('utf-16-le')) // 2)
                shown[event['i']]['text'] += event['add']
            if event.get('running') is False:
                raise StopIteration
        with self.assertRaises(StopIteration):
            self.helper.stream(0, write)
        self.assertEqual(list(shown.values()), self.session.data['items'])

    def test_the_last_piece_is_followed_by_a_beat_and_a_restart_is_noticed(self):
        got = []
        def write(event):
            got.append(event['t'] if 't' in event else 'item')
            if len(got) > 1:
                raise StopIteration
        self.helper.publish({'t': 'links'})
        with self.assertRaises(StopIteration):  # the Mac's web view shows a piece only when another one comes
            self.helper.stream(self.helper.number - 1, write)
        self.assertEqual(got, ['links', 'beat'])
        got = ['']
        with self.assertRaises(StopIteration):
            self.helper.stream(self.helper.number + 500, write)
        self.assertEqual(got[1], 'lost')

    def test_a_conversation_is_named_after_what_the_author_added(self):
        for given, title in (({'text': '根据下面的想法规划并制作一段完整剧情：两人在雨天共撑一把伞。'}, '两人在雨天共撑一把伞。'), ({'text': '根据下面的想法规划并制作一段完整剧情：'}, '根据下面的想法规划并制作一段完整剧情：'), ({'text': '生成一张背景：海边'}, '生成一张背景：海边')):
            self.begin()
            self.answer(**given)
            self.assertEqual(self.session.data['title'], title)

    def test_a_conversation_that_began_with_a_recording_is_named_after_the_answer(self):
        self.begin()
        self.helper.upload('语音.wav', io.BytesIO(b'RIFF'), 4)
        def work():
            self.helper._emit(self.session, {'t': 'text', 'id': 'a', 'full': '《借伞》一共 **六句**对话。需要时可以再加。'})
        self.work = work
        name = next((self.helper.root / 'inbox').iterdir()).name
        self.helper.send({'id': self.session.id, 'text': '', 'spoken': True, 'files': [{'id': name, 'name': '语音.wav'}]})
        thread = self.session.thread
        if thread:
            thread.join(20)
        self.assertEqual(self.session.data['title'], '《借伞》一共 六句对话。')

    def test_a_message_sent_again_brings_its_files(self):
        self.answer(files=[self.helper.upload('设定.txt', io.BytesIO('团子'.encode()), 6)])
        self.answer(again=True)
        first, second = (i['files'] for i in self.session.data['items'] if i['k'] == 'user')
        self.assertEqual((first, len(first)), (second, 1))

    def test_complaints_of_a_service_are_put_into_words(self):
        for said, shown in (('接口密钥无效或已过期：bad key', '接口密钥无效或已过期。'), ("You've hit your usage limit.", '额度已用完'), ('This model\'s maximum context length is 8192 tokens', '长度超过'), ('Not logged in', '重新登录'), ('fetch failed: ECONNREFUSED', '网络连接失败'), ('weird', '错误日志'), ('额度已用完', '额度已用完'), ('无法连接到 http://a.b/v1：[Errno 61] refused', '无法连接到 http://a.b/v1。'),
                            ("接口返回错误 400：This model's maximum context length is 65536 tokens", '长度超过'), ('接口返回错误 500：upstream', '稍后重试'), ('接口返回错误 422：Unprocessable', '错误 422')):
            self.assertIn(shown, assistant._plainly(said))
            self.assertNotRegex(assistant._plainly(said).replace('API', '').replace('http://a.b/v1', ''), '[A-Za-z]{3}')

    def test_nothing_in_a_conversation_complains_in_english(self):
        """What a tool has to say about its troubles is told in Chinese, the original goes into the error log; what a command has printed stays."""
        kept = []
        for change in (patch.object(assistant.wording, 'keeper', lambda error=None, **more: kept.append(more['detail'])), patch.dict(assistant.wording._kept, clear=True)):
            change.start()
            self.addCleanup(change.stop)
        self.answer(lambda: [self.tool.emit(e) for e in (
            {'t': 'note', 'text': '未能切换到所选的模型：Model not found'}, {'t': 'note', 'text': 'Something odd has happened'}, {'t': 'note', 'text': '已压缩较早的对话。'},
            {'t': 'tool', 'id': 'a', 'name': 'image', 'status': 'bad', 'result': 'Your request was flagged by the safety system.'}, {'t': 'tool', 'id': 'b', 'name': 'look', 'title': '使用工具 look', 'status': 'bad', 'result': 'boom happened'},
            {'t': 'tool', 'id': 'c', 'name': 'command', 'status': 'bad', 'result': 'ls: no such file'}, {'t': 'tool', 'id': 'd', 'name': 'batch_edit', 'ours': True, 'status': 'ok', 'result': '{}'})])
        items = [i for i in self.session.data['items'] if i['k'] in ('note', 'tool')]
        self.assertEqual([i.get('text', i.get('result')) for i in items], ['未能切换到所选的模型。所选模型不可用，请更换模型。', '工具返回错误，未能完成回复。详细内容已写入错误日志。', '已压缩较早的对话。', '内容未通过服务的审核，请调整后重试。',
                                                                            '该操作未能完成。详细原因已写入错误日志。', 'ls: no such file', '{}'])
        self.assertEqual([i['title'] for i in items if i['k'] == 'tool'], ['', '使用工具 look', '', '批量修改'])
        self.assertEqual(kept, ['未能切换到所选的模型：Model not found', 'Something odd has happened', 'Your request was flagged by the safety system.', 'boom happened'])

    def test_deleting_a_conversation_leaves_the_mod_as_it_is(self):
        record, given = self.answer(lambda: self.call('save_records', set={'ItemCfg': {'5001': {'price': 9}}})), self.session.id
        self.assertEqual(self.helper.manage({'action': 'delete', 'id': given})['sessions'], [])
        self.assertEqual(([p for p in self.helper.root.rglob('*') if given in str(p)], self.read('ItemCfg')['5001']['price']), ([], 9))
        with self.assertRaises(api.ApiError):
            self.undo(record)

    def test_conversations_of_every_mod_are_listed_and_stay_with_theirs(self):
        self.answer()
        mine, other = self.session, self.store.mods / 'other'
        (other / 'Cfgs/zh-cn').mkdir(parents=True)
        (other / 'manifest.json').write_text(json.dumps({'title': '另一个模组'}), encoding='utf-8')
        away = next(p for p in self.store.projects() if p.path == other)
        there = self.helper.create({'project': away.id, 'link': 'tool'})
        there.data['updated'] = mine.data['updated'] + 5
        there.save()
        listed = lambda project: [s['id'] for s in self.helper.overview(project)['sessions']]
        self.assertEqual((listed(self.project.id), listed(away.id)), ([mine.id, there.id], [there.id, mine.id]), 'the mod that is open comes first')
        self.assertEqual([s['id'] for s in self.helper.configure({'work': 'edit', 'project': self.project.id})['sessions']], [mine.id, there.id])
        # its folder is renamed: another number, the same name
        moved = self.store.mods / 'renamed'
        other.rename(moved)
        now = next(p for p in self.store.projects() if p.path == moved)
        with self.assertRaises(api.ApiError):
            self.helper.send({'id': there.id, 'text': '继续'})
        self.assertEqual(self.helper.manage({'action': 'open', 'id': there.id, 'project': self.project.id})['project'], away.id, 'a mod of another name is not the one')
        self.assertEqual(self.helper.manage({'action': 'open', 'id': there.id, 'project': now.id})['project'], now.id)
        self.assertEqual(self.helper.manage({'action': 'open', 'id': mine.id, 'project': now.id})['project'], self.project.id, 'its own mod is still there')

    def test_a_damaged_conversation_hides_only_itself(self):
        self.answer()
        (self.helper.root / 'sessions' / ('0' * 32 + '.json')).write_text('{"id": "', encoding='utf-8')
        (self.helper.root / 'settings.json').write_text('{"mode"', encoding='utf-8')
        self.open()
        self.assertEqual([s['id'] for s in self.helper.overview()['sessions']], [self.session.id])
        for ident in ('0' * 32, '../settings', None):
            with self.assertRaises(api.ApiError):
                self.helper.session(ident)

    def test_only_pictures_of_the_conversation_itself_can_be_fetched(self):
        def picture(folder):
            folder.mkdir(parents=True, exist_ok=True)
            Image.new('RGB', (4, 4)).save(folder / '图.png')
            return str(folder / '图.png')
        own, private, foreign = picture(self.session.work), picture(self.root / 'Desktop'), picture(self.helper.create({}).work)
        self.helper.configure({'keys': {'media:ark': KEY}})
        token = self.session.work / '.studio-mcp.json'  # where Claude Code finds the way back to the editor
        token.write_text('{}', encoding='utf-8')
        self.assertEqual(str(self.helper.file(self.session.id, own)), own)
        for path in (private, foreign, str(token), str(self.helper.root / 'keys.json'), str(self.session.work / '../../keys.json'), ''):
            with self.assertRaises(api.ApiError, msg=path):
                self.helper.file(self.session.id, path)

    def test_a_model_hears_the_no_and_never_sees_the_key(self):
        wanted = {'index': 0, 'id': 'c1', 'function': {'name': 'delete_records', 'arguments': json.dumps({'remove': {'ItemCfg': [5001]}})}}
        host = self.connect(says(tool_calls=[wanted]), says(content='好的，草莓保留。'))
        self.assertIsNone(self.answer(text='清理一下物品'))
        result = json.loads(host.seen[1][1])['messages'][-1]
        self.assertEqual((result['role'], json.loads(result['content'])['code']), ('tool', 'not_allowed'))
        self.assertEqual((self.session.data['items'][-1]['text'], len(self.questions), self.read('ItemCfg')['5001']), ('好的，草莓保留。', 1, BERRY))
        self.assertEqual({key for key, _ in host.seen}, {'Bearer ' + KEY})
        self.assertNotIn(KEY, json.dumps([[body for _, body in host.seen], self.helper.overview(), self.events, self.session.data], ensure_ascii=False))
        self.assertEqual((self.leaks(), list(self.helper.secrets.all().values())), ([], [KEY]))
        if os.name != 'nt':  # encrypted there instead
            self.assertEqual((self.helper.root / 'keys.json').stat().st_mode & 0o077, 0)
        self.helper.configure({'forget': self.session.data['link']})
        self.assertEqual(self.helper.secrets.all(), {})

    def test_a_service_that_repeats_the_key_does_not_get_it_saved(self):
        self.connect((200, b'data: ' + json.dumps({'error': {'message': 'Incorrect API key provided: ' + KEY}}).encode() + b'\n\n'))
        self.answer()
        self.assertEqual(self.session.data['items'][-1]['k'], 'error')
        self.assertEqual(self.leaks(), [])

    def test_a_conversation_deleted_while_answering_stays_deleted(self):
        self.answer(lambda: self.helper.manage({'action': 'delete', 'id': self.session.id}))
        self.assertEqual(self.helper.overview()['sessions'], [])

    def test_closing_the_editor_closes_the_tools_it_started(self):
        host = api.StudioServer.__new__(api.StudioServer)
        host._assistant, host.store = Mock(), Mock()
        with patch.object(api.ThreadingHTTPServer, 'server_close'):
            host.server_close()
        host._assistant.shutdown.assert_called_once_with()

    def test_files_of_a_message_that_was_refused_can_be_sent_again(self):
        good = self.helper.upload('设定.txt', io.BytesIO('团子'.encode()), 6)
        with self.assertRaises(api.ApiError):
            self.answer(files=[good, {'id': 'f' * 32, 'name': '早已失效.txt'}])
        self.answer(files=[good])

    def test_the_tool_hears_of_an_undo_even_after_a_restart(self):
        self.undo(self.answer(lambda: self.call('save_records', set={'ItemCfg': {'5001': {'price': 9}}})))
        self.reopen()
        self.answer(text='继续')
        self.assertIn('撤回', self.told[-1])

    def test_a_tool_that_cannot_resume_is_told_what_was_said(self):
        prompts = []
        class Wire:
            """A tool of the Agent Client Protocol that remembers nothing between two starts."""
            def __init__(self, *_, **__): self.errors = []
            def call(self, *_): return {'sessionId': 'new'}

            def start(self, _, params):
                prompts.append(json.dumps(params, ensure_ascii=False))
                box = queue.Queue()
                box.put({'result': {}})
                return box
            close = notify = lambda *_: None
        with patch.object(links, 'Wire', Wire), patch.dict(links.DRIVERS, {'acp': links.AcpDriver}):
            self.answer(text='主角的猫叫团子。')
            self.reopen()
            self.answer(text='猫叫什么？')
        self.assertIn('猫叫什么', prompts[-1])
        self.assertIn('团子', prompts[-1])


class Guides(Assisted):
    STORY = '给薛诗蕾写一段放学后的剧情'

    def setUp(self):
        super().setUp()
        self.begin(guides=True)

    def topics(self, text):
        return re.findall(r'^〈(.+)〉$', text, re.M)

    # The limits leave some room above what was measured when they were set: 1,127, 8,223 and 15,973 characters.
    def test_what_travels_with_every_conversation_stays_short(self):
        for media in ({}, {'image': {'provider': 'ark'}, 'audio': {'provider': 'ark'}}):
            self.helper.configure({'media': media})
            for tool in ('codex', 'claude', 'antigravity', 'dsh', 'own-1'):
                self.assertLess(len(assistant_rules.build(self.helper, self.session, {'id': tool})), 1400, tool)

    def test_the_guides_of_one_message_stay_within_bounds(self):
        everyone = '、'.join(assistant_rules._book()['people'])
        for text, limit in (('你好', 0), ('谢谢，这样就好', 0), (self.STORY, 10_000), (f'写一段{everyone}的剧情，再画一张背景图', 18_000)):
            self.begin(guides=True)
            self.assertLessEqual(len(assistant_rules.for_message(self.session, text, {})[1]), limit, text[:20])

    def test_a_guide_comes_with_the_first_message_that_needs_it_and_never_again(self):
        self.answer(text='你好')
        self.assertEqual((self.topics(self.told[-1]), '剧情模式' in self.told[-1]), ([], True))
        self.answer(text='谢谢')
        self.assertEqual(self.told[-1].strip(), '谢谢', 'how to work is said once')
        self.answer(text=self.STORY)
        self.assertEqual(self.topics(self.told[-1]), ['剧情流程', '大纲写法', '人物 薛诗蕾'])
        self.answer(text='再' + self.STORY)
        self.assertEqual(self.topics(self.told[-1]), [])
        self.reopen()
        self.answer(text='接着写薛诗蕾和肖清雅的剧情')
        self.assertEqual(self.topics(self.told[-1]), ['人物 肖清雅'])

    def test_a_guide_comes_back_once_a_long_conversation_may_have_lost_it(self):
        ask = lambda: assistant_rules.for_message(self.session, self.STORY, {})[0]
        self.assertEqual((len(ask()), ask()), (3, []))
        self.session.data['items'] += [{'k': 'user'}] * assistant_rules.AGAIN
        self.assertEqual(ask(), [])
        self.session.data['items'] += [{'k': 'user'}]
        self.assertEqual((len(ask()), ask()), (3, []))

    def bring(self, *wanted):
        for text, topics in wanted:
            self.begin(guides=True)
            self.assertEqual(self.topics(assistant_rules.for_message(self.session, text, {})[1]), topics, text)

    def test_every_subject_has_its_guide(self):
        self.bring(('续写这个事件', ['剧情流程', '大纲写法']), ('先出一份大纲', ['剧情流程', '大纲写法']), ('做一张教室的背景图', ['画风 背景']), ('制作一张雨中的 CG', ['画风 CG']), ('设计一个雨伞图标', ['画风 图标']), ('做一个头像', ['画风 头像与配图']))

    def test_drawing_is_asked_for_with_the_word_draw_as_well(self):
        self.bring(('画一张教室的背景图', ['画风 背景']), ('给雨伞画一个图标', ['画风 图标']))

    def test_a_single_line_brings_the_card_of_whoever_says_it(self):
        self.bring(('薛诗蕾的第一句太平淡，换一句', ['写作规范 要点', '人物 薛诗蕾']), ('这一句改短一点', ['写作规范 要点']), ('把背景换成操场', []))

    def test_a_question_about_the_editor_brings_no_rules_for_writing(self):
        self.bring(('编辑器打不开事件页面怎么办', ['报错']), ('怎么给人物换衣服', ['界面']))

    def test_polishing_brings_its_own_rules_and_nothing_about_writing(self):
        self.bring(('把这一幕润色一下', ['润色规范']), ('检查有没有错别字，顺序不要动', ['润色规范']), ('改掉薛诗蕾台词里的错字', ['润色规范']), ('薛诗蕾的台词改通顺一点', ['润色规范', '人物 薛诗蕾']), ('我写的这几句有点拗口', ['润色规范']),
                   ('润色这一幕，再续写两句', ['润色规范', '剧情流程']), ('按原版的文风写一段剧情', ['剧情流程', '大纲写法']), ('润色立绘的线条', []), ('目标点击后不触发', ['检查与修复', '其他内容']))
        self.begin(guides=True)
        self.session.data['work'] = 'edit'
        self.assertEqual(self.topics(assistant_rules.for_message(self.session, '把薛诗蕾的好感对话润色一下', {'line': '901001001 肖清雅：今天的风好大呀。'})[1]), ['润色规范', '人物 薛诗蕾', '人物 肖清雅'])

    def test_a_request_to_polish_says_that_no_line_is_added_or_removed(self):
        self.answer(text='把这一幕润色一下')
        self.assertIn('句子不增加、不删除、不合并', self.told[-1])
        self.assertIn('edit_line', self.told[-1])
        self.session.data['mode'] = 'read'
        self.answer(text='再润色一遍')
        self.assertIn('不写入模组', self.told[-1])
        self.answer(text='谢谢')
        self.assertNotIn('润色', self.told[-1])

    def test_the_rules_for_polishing_stay_short_and_carry_the_measure_of_every_degree(self):
        text = assistant_rules.topic('润色')['text']
        self.assertEqual(assistant_rules.topic('帮忙改错字 校对')['topic'], '润色规范')
        self.assertLess(len(text), 9000)
        for word in ('校正', '通顺', '贴近原版', '不拆', '{0}', '<color', '"n"', '"why"', '程良', '短信', '选项'):
            self.assertIn(word, text)
        self.assertNotIn('润色', assistant_rules._book()['topics']['写作规范']['words'])

    def test_somebody_outside_who_goes_over_lines_is_not_taught_to_write(self):
        messages = {'sender': '薛诗蕾', 'messages': ['今天的风好大呀。', '你带伞了吗？']}
        self.assertEqual(assistant_rules.first_time({'润色规范'}, 'save_messages', messages), '')
        self.assertTrue(assistant_rules.first_time({'润色规范'}, 'add_lines', {'lines': [{'speaker': '薛诗蕾', 'text': '今天的风好大呀。'}, {'text': '树叶沙沙作响。'}]}))

    def test_first_lines_wait_for_the_guide_once(self):
        lines, before = [{'speaker': '薛诗蕾', 'text': '今天的风好大呀。'}, {'text': '树叶沙沙作响。'}], self.mod()
        def agreed():
            self.session.data['agreed'] = {'at': 1, 'new': True}
            work()
        def work():
            first = self.call('add_lines', event=EVENT, lines=lines)
            self.assertEqual((first['code'], self.topics(first['error']), self.mod()), ('read_first', [*assistant_rules.SMALL, '人物 薛诗蕾'], before))
            self.assertTrue(self.call('add_lines', event=EVENT, lines=lines)['saved'])
        self.assertEqual(self.answer(agreed)['counts']['TalkCfg']['add'], 2)

    def test_a_guide_that_was_not_delivered_comes_with_the_next_attempt(self):
        for reason in ('连接已断开：工具已退出', '额度已用完'):  # tried again by itself, and by the author
            with self.subTest(reason):
                self.begin(guides=True)
                failures = [links.LinkError(reason)]
                def work():
                    if failures:
                        raise failures.pop()
                self.answer(work, self.STORY)
                if '额度' in reason:
                    self.answer(work, self.STORY)
                self.assertIn('人物 薛诗蕾', self.topics(self.told[-1]))

    def test_another_tool_gets_the_guides_as_well(self):
        self.answer(text=self.STORY)
        self.helper.manage({'action': 'change', 'id': self.session.id, 'link': 'another'})
        self.answer(text='再' + self.STORY)
        self.assertIn('剧情流程', self.topics(self.told[-1]))
        self.assertIn('剧情模式', self.told[-1])

    def test_a_guide_that_was_looked_up_does_not_come_again(self):
        def work():
            self.assertEqual(self.call('read_guide', topic='写作规范')['topic'], '写作规范')
            self.assertEqual(self.topics(assistant_rules.before_writing(self.session, 'add_lines', {'lines': [{'speaker': '薛诗蕾', 'text': '今天的风好大呀。'}, {'text': '树叶沙沙作响。'}]})), ['演出 要点', '人物 薛诗蕾'])
        self.answer(work)

    def test_messages_and_posts_wait_for_the_persons_card_too(self):
        for tool, given in (('save_messages', {'sender': '薛诗蕾', 'messages': ['今天的风好大呀。', '你带伞了吗？']}), ('save_post', {'by': '薛诗蕾', 'text': '今天的风好大呀。'}), ('create_external_dialogue', {'name': '送礼', 'lines': [{'speaker': '薛诗蕾', 'text': '谢谢你的礼物。'}]})):
            self.begin(guides=True)
            self.assertIn('人物 薛诗蕾', self.topics(assistant_rules.before_writing(self.session, tool, given)), tool)


CHAPTERS = [{'key': 'rain', 'title': '一起躲雨', 'when': '社交时', 'who': '薛诗蕾', 'time': {'grade': '初一'}, 'plot': '放学遇雨，两人在屋檐下等雨停。', 'choices': [{'key': 'share', 'text': '一起撑伞', 'leads': '同行回家', 'to': 'after'}, {'text': '再等一会', 'leads': '雨停后分开'}], 'gains': '好感 +5'},
            {'key': 'after', 'title': '还伞', 'when': '社交时', 'who': '薛诗蕾', 'time': {'grade': '初一'}, 'after_option': 'rain.share', 'plot': '第二天还伞，聊到昨天的雨。'}]


class Story(Assisted):
    """In story mode nothing longer is written before the author agreed to it, and what they agreed to is what gets written."""
    LINES = [{'speaker': '薛诗蕾', 'text': '今天的风好大呀。'}, {'text': '树叶沙沙作响。'}]

    def setUp(self):
        super().setUp()
        self.ordered = []
        for target, name, value in ((assistant_writer, 'run', lambda helper, s: self.ordered.append(s.data.pop('write'))), (studio_outline, 'advice', lambda *_: {})):  # what the editor writes itself, and what the original does otherwise: tests of their own
            change = patch.object(target, name, value)
            change.start()
            self.addCleanup(change.stop)

    def propose(self, **given):
        text = self.helper.call(self.session, 'propose', given)
        self.answers = [c['text'] for c in text['content']]
        return {'refused': self.answers[0]} if text['isError'] else json.loads(self.answers[0])

    def write_chapters(self, *keys):
        rows = []
        for e in CHAPTERS:
            if e['key'] in keys:
                lines = [{'speaker': '薛诗蕾', 'text': '雨下得好大。', 'expression': '惊讶', **({'options': [{'key': 'share', 'text': '一起撑伞'}, {'text': '再等一会'}]} if e['key'] == 'rain' else {})}, {'text': '屋檐滴着水。'}, *({'text': f'又过了一会儿，雨小了 {n} 分。', **({'speaker': '薛诗蕾'} if n % 3 else {})} for n in range(45))]  # as long as a chapter is, with a feeling, and mostly speech: anything else is asked about first
                rows.append({**{k: v for k, v in e.items() if k in ('key', 'title', 'when', 'who', 'time') or k == 'after_option' and 'rain' in keys}, 'lines': lines})
        return self.call('create_events', events=rows)

    def outline(self, ident='1'):
        return api.read_json(self.project.path / 'StudentAgeStudio/outlines.json', {}).get(ident)

    def edit_outline(self, change):
        """The author edits it in the window."""
        before = {**self.outline(), 'id': 1}
        now = copy.deepcopy(before)
        change(now)
        self.author(StoryOutlineCfg={'set': {'1': now}, 'remove': [], 'base': {'1': before}})

    def test_a_passage_waits_for_the_plan_and_the_plan_opens_the_way(self):
        self.reply, before = 'yes', self.mod()
        def work():
            self.assertEqual((self.call('add_lines', event=EVENT, lines=self.LINES)['code'], self.mod()), ('not_agreed', before))
            self.assertEqual(self.propose(kind='方案', title='补一段', text='在“放学后”结尾加两句，薛诗蕾提到风大。')['answer'], '作者已确认方案。')
            self.assertTrue(self.call('add_lines', event=EVENT, lines=self.LINES)['saved'])
        self.answer(work, '给放学后补一段')
        self.assertEqual([(q['form'], q['kind'], q['free']) for q in self.questions], [('plan', '方案', True)])

    def test_a_no_and_silence_write_nothing(self):
        before = self.mod()
        for self.reply, said in (('no', '作者没有采用。'), (None, '作者暂时没有回复。'), ('第二句太长了', '作者的意见：第二句太长了')):
            def work():
                self.assertEqual(self.propose(kind='方案', text='加两句。')['answer'], said)
                self.assertEqual(self.call('add_lines', event=EVENT, lines=self.LINES)['code'], 'not_agreed')
            self.answer(work, '补一段')
        self.assertEqual(self.mod(), before)

    def test_an_outline_is_understood_wherever_the_assistant_puts_it(self):
        whole = {'title': '雨天', 'events': CHAPTERS}
        for given, title in ((dict(text=json.dumps(whole, ensure_ascii=False)), '雨天'), (dict(outline=json.dumps(whole, ensure_ascii=False)), '雨天'), (dict(outline=json.dumps({'outline': whole}, ensure_ascii=False)), '雨天'),
                             (dict(outline='《雨天》', events=CHAPTERS), '雨天'), (dict(events=CHAPTERS), '未命名大纲'), (dict(title='雨天', text=json.dumps(CHAPTERS, ensure_ascii=False)), '雨天')):
            (self.project.path / 'StudentAgeStudio/outlines.json').unlink(missing_ok=True)
            self.reply = 'yes'
            def work():
                got = self.propose(kind='大纲', **given)
                self.assertNotIn('refused', got, given)
            self.answer(work, '出一份大纲')
            kept = self.outline(); self.assertEqual((kept['title'], [e['key'] for e in kept['events']]), (title, [e['key'] for e in CHAPTERS]), given)

    def test_an_outline_written_as_prose_is_sent_back_with_what_is_missing(self):
        def work():
            got = self.propose(kind='大纲', title='雨天', text='第一章，下雨了。第二章，雨停了。')['refused']
            self.assertIn('没有收到章节', got); self.assertIn('"code": "bad_argument"', got)
        self.answer(work, '出一份大纲'); self.assertIsNone(self.outline())

    def test_an_agreement_covers_the_message_it_was_given_for(self):
        self.reply = 'yes'
        self.answer(lambda: self.propose(kind='方案', text='加两句。'), '补一段')
        self.answer(lambda: self.assertEqual(self.call('add_lines', event=EVENT, lines=self.LINES)['code'], 'not_agreed'), '再给另一处补一段')
        self.answer(lambda: self.assertEqual(self.propose(kind='作者已说清', basis='要求直接写', said='继续')['answer'], '可以开始写。') or self.assertTrue(self.call('add_lines', event=EVENT, lines=self.LINES)['saved']), '继续')

    def test_the_authors_own_words_open_the_way_and_nobody_is_asked(self):
        script = '薛诗蕾：“今天的风好大呀。”旁白：树叶沙沙作响。主角：“走吧，再晚就赶不上车了。”薛诗蕾：“等等我，鞋带松了。”就把这一段接在放学后的结尾。'
        def work():
            self.assertIn('逐字', self.propose(kind='作者已说清', basis='给了成文', said='随便写点什么吧')['refused'])
            self.assertIn('不足以', self.propose(kind='作者已说清', basis='给了大纲', said='今天的风好大呀')['refused'])
            self.assertIn('没有要求直接写', self.propose(kind='作者已说清', basis='要求直接写', said='树叶沙沙作响')['refused'])
            self.assertEqual(self.propose(kind='作者已说清', basis='给了成文', said=script)['answer'], '可以开始写。')
            self.assertTrue(self.call('add_lines', event=EVENT, lines=self.LINES)['saved'])
        self.answer(work, script)
        self.assertEqual(self.questions, [])

    def test_words_that_only_settle_a_passage_do_not_open_new_events(self):
        def work():
            self.propose(kind='作者已说清', basis='只改说清楚的地方', said='把结尾改成两人一起走')
            self.assertEqual(self.write_chapters('rain')['code'], 'not_agreed')
            self.assertTrue(self.call('add_lines', event=EVENT, lines=self.LINES)['saved'])
        self.answer(work, '把结尾改成两人一起走')

    def test_polished_words_need_no_plan_and_new_lines_still_do(self):
        def work():
            self.assertNotEqual(self.call('save_messages', sender='薛诗蕾', messages=['今天的风好大呀。', '你带伞了吗？']).get('code'), 'not_agreed')
            self.assertEqual(self.call('add_lines', event=EVENT, lines=self.LINES)['code'], 'not_agreed')
        self.answer(work, '把这几条短信润色一下')

    def test_a_single_line_and_everything_but_text_never_waits(self):
        def work():
            self.assertTrue(self.call('edit_line', talk_id=FIRST + 3, text='上课铃声响了。')['saved'])
            self.assertTrue(self.call('update_event', event=EVENT, chance=0.5)['saved'])
        self.answer(work, '铃声改成上课铃')

    def test_edit_mode_asks_for_no_plan_and_brings_what_the_original_does(self):
        self.helper.manage({'action': 'change', 'id': self.session.id, 'work': 'edit'})
        self.session.data['sent'] = {}
        def work():
            first = self.call('add_lines', event=EVENT, lines=self.LINES)
            self.assertEqual((first['code'], re.findall(r'^〈(.+)〉$', first['error'], re.M)), ('read_first', ['编辑惯例', *assistant_rules.SMALL, '人物 薛诗蕾']))
            self.assertTrue(self.call('add_lines', event=EVENT, lines=self.LINES)['saved'])
        self.answer(work, '就照刚才说的办')
        self.assertIn('编辑模式', self.told[-1])
        self.assertNotIn('写作规范', self.told[-1])
        self.answer(text='这个事件的好感条件调高一点')
        self.assertNotIn('〈编辑惯例〉', self.told[-1], 'it has been sent already')

    def test_the_way_of_working_is_told_when_it_changes_and_remembered(self):
        self.answer(text='你好')
        change = lambda way: self.helper.manage({'action': 'change', 'id': self.session.id, 'work': way})
        change('edit')
        self.answer(text='改一下条件')
        self.assertIn('编辑模式', self.told[-1])
        self.answer(text='谢谢')
        self.assertNotIn('模式', self.told[-1])
        change('story')
        self.answer(text='换回来')
        self.assertIn('剧情模式', self.told[-1])
        self.reopen()
        self.assertEqual((self.session.brief()['work'], assistant._brief(self.session.data)['work']), ('story', 'story'))
        change('nonsense')
        self.assertEqual(self.session.data['work'], 'story')
        self.helper.send({'id': self.session.id, 'text': '好', 'work': 'edit'})
        thread = self.session.thread
        if thread:  # it may be over already
            thread.join(20)
        self.assertEqual(self.session.data['work'], 'edit', 'a message may bring it along')

    def test_an_outline_is_agreed_on_and_then_followed_in_a_new_conversation(self):
        self.reply = 'only'
        def work():
            made = self.propose(kind='大纲', title='雨天', premise='一把伞', events=CHAPTERS)
            self.assertEqual((made['answer'], made['outline']), ('作者已确认大纲，暂不编写。', 1))
        self.answer(work, '写一条雨天的剧情线，先出大纲')
        self.assertEqual((self.outline()['state'], len(self.outline()['events'])), ('已确认', 2))
        self.begin()
        def later():
            self.assertIn('屋檐下等雨停', self.write_chapters('rain')['error'], 'whoever writes it here has to know the outline')
            made = self.write_chapters('rain')
            self.assertEqual(self.outline()['events'][0]['link'], made['events'][0]['id'])
        self.answer(later, '写第一章')
        self.assertIn('《雨天》（编号 1，已确认，共 2 章，已写 0 章）', self.told[-1])
        self.assertIn('第 1 章“一起躲雨”（rain）、第 2 章“还伞”（after）。整章用 write_chapters', self.told[-1], 'which there are, and who writes them')
        self.begin()
        def unannounced():
            first = self.write_chapters('after')
            self.assertEqual((first['code'], '屋檐下等雨停' in first['error']), ('not_agreed', True), 'the outline comes first, once')
            self.assertTrue(self.write_chapters('after')['saved'])
        self.answer(unannounced, '把伞还了吧')

    def test_everything_writing_takes_arrives_at_once(self):
        """A chapter costs the author allowance every time it is sent: it is refused once at most, or not at all."""
        topics = lambda text: re.findall(r'^〈(.+)〉$', text, re.M)
        self.reply = 'only'
        self.answer(lambda: self.propose(kind='大纲', title='雨天', events=CHAPTERS), '出一份大纲')
        self.begin(guides=True)
        def work():
            first = self.write_chapters('rain')
            self.assertEqual((first['code'], topics(first['error'])), ('not_agreed', [*assistant_rules.WRITING, '人物 主角', '人物 薛诗蕾']))
            self.assertTrue(self.write_chapters('rain').get('saved'))
        self.answer(work, '按大纲写第一章')
        self.assertEqual(topics(self.told[-1]), [], 'the editor writes them: nobody has to learn how')

    def test_only_a_request_for_chapters_brings_the_outline(self):
        self.reply = 'only'
        self.answer(lambda: self.propose(kind='大纲', title='雨天', events=CHAPTERS), '出一份大纲')
        for text, brought in (('确认大纲《雨天》，开始编写。', True), ('接着写下一章', True), ('大纲第二章改成在书店', False), ('重新出一份大纲', False), ('写一条新的剧情线', False), ('雨天是第几章', False), ('继续', False)):
            self.begin()
            self.assertEqual(assistant_story.at_hand(self.helper, self.session, text)[1] is not None, brought, text)
        self.session.data['items'].append({'k': 'write', 'id': 'x', 'rows': []})
        self.assertIsNotNone(assistant_story.at_hand(self.helper, self.session, '继续')[1], 'after a run it means the next one')

    def test_a_written_chapter_is_no_change_of_the_author(self):
        self.reply = 'only'
        self.answer(lambda: self.propose(kind='大纲', title='雨天', events=CHAPTERS), '写一条雨天的剧情线，先出大纲')
        def work():
            self.assertTrue(self.write_chapters('rain')['saved'])
            self.assertTrue(self.write_chapters('after')['saved'], 'the outline the first chapter was written from is still the same')
        self.answer(work, '你自己把两章写了')
        self.answer(text='谢谢')
        self.assertNotIn('作者修改了大纲', self.told[-1])

    def test_a_comment_that_agrees_leads_on_to_the_outline(self):
        for self.reply, leads_on in (('可以，第二章加一处波折', True), ('换成冬天的故事', False)):
            made = {}
            self.answer(lambda: made.update(self.propose(kind='思路', text='两人共撑一把伞，后来还伞。')), '两人撑伞的那个想法，展开说说')
            self.assertEqual('写成大纲' in made['next'], leads_on)

    def test_what_the_author_changes_on_the_card_is_what_counts(self):
        def reads_it(question):
            self.edit_outline(lambda row: row['events'][0].update(plot='改成在车站等车。'))
            return 'yes'
        self.reply = reads_it
        def work():
            made = self.propose(kind='大纲', title='雨天', events=CHAPTERS)
            self.assertEqual((made['author_changed'], made['latest']['events'][0]['plot'], len(made['latest']['events'])), ([{'key': 'rain', 'title': '一起躲雨', 'what': '修改', 'fields': ['plot']}], '改成在车站等车。', 1))
        self.answer(work, '出一份大纲')
        self.assertEqual((self.outline()['state'], self.outline()['events'][0]['plot']), ('已确认', '改成在车站等车。'))

    def test_an_outline_edited_later_reaches_the_assistant_before_it_writes(self):
        self.reply = 'only'
        self.answer(lambda: self.propose(kind='大纲', title='雨天', events=CHAPTERS), '出一份大纲')
        self.edit_outline(lambda row: row['events'][1].update(plot='改成把伞寄存在传达室。'))
        self.answer(text='接着写')
        self.assertIn('传达室', self.told[-1])
        self.assertNotIn('屋檐下等雨停', self.told[-1], 'only what changed')
        def work():
            self.edit_outline(lambda row: row['events'][0].update(plot='又改成在书店。'))
            first = self.write_chapters('rain')
            self.assertEqual((first['code'], '又改成在书店' in first['error']), ('not_agreed', True))
            self.assertTrue(self.write_chapters('rain')['saved'])
        self.answer(work, '写第一章')

    def test_an_outline_that_cannot_be_played_goes_back_before_the_author_sees_it(self):
        broken = [{**CHAPTERS[0], 'who': None}, CHAPTERS[1]]
        self.reply = 'yes'
        def work():
            for _ in range(2):
                self.assertEqual(self.propose(kind='大纲', title='雨天', events=broken)['problems'][0]['key'], 'rain')
            self.assertEqual((self.questions, self.outline()), ([], None))
            self.propose(kind='大纲', title='雨天', events=broken)
        self.answer(work, '出一份大纲')
        self.assertEqual([p['key'] for p in self.questions[0]['problems']], ['rain'], 'after that the author gets to see what is wrong')

    def test_an_agreed_outline_only_changes_with_a_yes(self):
        self.reply = 'yes'
        self.answer(lambda: self.propose(kind='大纲', title='雨天', events=CHAPTERS), '出一份大纲')
        other = [{'key': 'rain', 'plot': '改成在体育馆。'}]
        self.reply = 'no'
        self.answer(lambda: self.propose(kind='大纲', outline=1, events=other), '换个地方')
        self.assertEqual((self.outline()['events'][0]['plot'], 'next' in self.outline(), self.outline()['state']), (CHAPTERS[0]['plot'], False, '已确认'))
        self.assertEqual(self.questions[-1]['was'], [{'key': 'rain', 'title': '一起躲雨', 'what': '修改', 'fields': ['plot']}])
        self.reply = 'yes'
        self.answer(lambda: self.propose(kind='大纲', outline=1, events=other), '还是换吧')
        self.assertEqual((self.outline()['events'][0]['plot'], 'next' in self.outline(), self.outline()['state']), ('改成在体育馆。', False, '已确认'))

    def test_which_event_a_chapter_has_become_needs_no_yes(self):
        import studio_author
        event = studio_author.Author.around(self.store).create_events(self.project.id, [{'title': '还伞', 'when': '社交时', 'who': '薛诗蕾', 'time': '初一', 'lines': self.LINES}])['events'][0]['id']
        self.reply = 'yes'
        self.answer(lambda: self.propose(kind='大纲', title='雨天', events=CHAPTERS), '出一份大纲')
        self.assertEqual([e.get('link') for e in self.outline()['events']], [None, event])
        self.assertIn('还伞', json.loads(self.answers[0])['linked'][0])
        asked = len(self.questions)
        self.answer(lambda: self.propose(kind='大纲', outline=1, events=[{'key': 'after', 'link': '无'}]), '解除关联')
        self.assertEqual((self.outline()['events'][1].get('link'), self.outline()['state'], len(self.questions)), (None, '已确认', asked))

    def test_taking_an_answer_back_keeps_the_outline_the_author_agreed_to(self):
        self.reply = 'only'
        self.answer(lambda: self.propose(kind='大纲', title='雨天', events=CHAPTERS), '写一条雨天的剧情线，先出大纲')
        self.undo(self.answer(lambda: self.assertTrue(self.write_chapters('rain')['saved']), '你来写第一章'))
        self.assertEqual((self.outline()['state'], [e['plot'] for e in self.outline()['events']]), ('已确认', [e['plot'] for e in CHAPTERS]))
        self.assertEqual(len(self.read('EvtCfg')), 1)

    def test_discussing_only_saves_no_outline(self):
        self.begin('read')
        self.answer(lambda: self.assertIn('仅讨论', self.propose(kind='大纲', title='雨天', events=CHAPTERS)['refused']), '出一份大纲')
        self.assertEqual((self.outline(), self.questions), (None, []))


if __name__ == '__main__':
    unittest.main()
