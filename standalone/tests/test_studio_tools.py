"""What AI programs do to a mod through the tools: names instead of numbers, things left out, two callers at once.

A call does what its answer says, or it writes nothing and says what to do instead. Every write goes through the
editor's own save. Tests marked as expected failures describe known defects and pass once those are gone.
"""
import base64
import contextlib
import http.server
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import unittest
from unittest import mock
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from workspace import Workspace, api
import original_dialogue
import save_all
import studio_author
import studio_cli
import studio_craft
import studio_mcp
import studio_script
from storage_paths import game_cache

HERE = Path(studio_mcp.__file__).resolve().parent
NODE = shutil.which('node')
TOOLS = {t['name']: t for t in studio_mcp.TOOLS}
READING = {n for n, t in TOOLS.items() if t['annotations']['readOnlyHint']}


# ── a made-up original game ── two people share a name; two backgrounds and two pieces of music fit the same word
def said(ident, content, role=-1, following=(), option=(), **more):
    return {'id': ident, 'content': content, 'roleIds': [role], 'roles': [], 'nextTalk': list(following), 'nextTalk2': [], 'option': list(option), 'check': [], 'effect': [], **more}


def rows(*found):
    return {str(r['id']): r for r in found}


def happening(ident, title, talk, **more):
    return {'id': ident, 'title': title, 'type': 2, 'npc': 101, 'mapId': 0, 'talkId': [talk], 'rate': 1, 'maxcount': 1, 'effect': [], 'condition': [], 'options': [], **more}


GAME = {
    'PersonCfg': rows(*({'id': i, 'name': n, 'nicknames': [nick, ''], 'init': [2]} for i, n, nick in ((0, '白雨', ''), (3, '梁超', ''), (101, '罗晓', '晓晓'), (102, '林老师', ''), (103, '林老师', '')))),
    'BgCfg': rows(*({'id': i, 'url': 'bg/' + f, 'cloth': [0]} for i, f in ((202011, 'img_jiaoshi'), (202172, 'img_tiantai'), (202051, 'img_zoulang_ri'), (202052, 'img_zoulang_wan')))),
    'AudioCfg': rows(*({'id': i, 'name': n, 'url': f, 'type': t} for i, n, f, t in ((9, '微醺', 'bgm/weixun', 1), (10, '心动', 'bgm/xindong', 1), (11, '心动', 'bgm/xindong2', 1), (50, '铃声', 'sfx/ring', 2), (51, '雨声', 'sfx/rain', 3)))),
    'ItemCfg': rows(*({'id': i, 'name': n, 'desc': '', 'price': 3, 'icon': 'item/x', 'type': 1, 'effect': [], 'usingEffect': []} for i, n in ((5133, '草莓'), (5134, '雨伞')))),
    'ShopCfg': rows({'id': 5133, 'price': 3, 'cond': []}),
    'IntentCfg': rows({'id': 70, 'name': '目标', 'desc': '', 'npc': 0, 'before': 0, 'demand': [], 'reward': [], 'condition': []}),
    'MapCfg': rows({'id': 2, 'name': '教室'}, {'id': 7, 'name': '天台'}),
    'PersonAttrCfg': rows({'id': 1, 'name': '智力'}),
    'CGCfg': rows({'id': 300, 'name': '千手观音', 'url': 'cg/x'}),
    'ActionCfg': rows({'id': 401, 'name': '图书馆自习', 'evtId': 0}),
    'ActionEvtCfg': rows({'id': 401, 'evts': [1002], 'rate': 0.3}),
    'EvtCfg': rows(happening(1001, '开学', 1001001, condition=[[1, 12, 0, 7]]), happening(1002, '运动会', 1002001, type=1, npc=0, condition=[[3, 1, 1001]])),
}
TALKS = rows(said(1001001, '新学期开始了。', following=[1001002]), said(1001002, '你好呀。', 101, option=[100101]), said(1001003, '以后多关照。', 101, option=[1]), said(1002001, '加油！', 3, option=[1]))
OPTIONS = rows({'id': 100101, 'content': '你好', 'talkId': [1001003], 'talkId2': [], 'effect': [], 'precondition': []})
CATALOG = json.dumps({'schemas': json.loads((HERE / 'catalog-schema.json').read_text(encoding='utf-8'))['schemas'], 'tables': GAME, 'baseTalkIds': [int(k) for k in TALKS]}, ensure_ascii=False)

ENTRY = 1002  # somebody comes on stage
CHECK = [[4, 1, 1, 30]]  # 智力 at least 30


class Tools(Workspace):
    def setUp(self):
        super().setUp()
        cache = game_cache(self.root / 'Game')
        cache.mkdir(parents=True, exist_ok=True)
        (cache / 'game-catalog.json').write_text(CATALOG, encoding='utf-8')
        original_dialogue.write(self.root / 'Game', TALKS, OPTIONS)
        self.handler = self.another()

    def another(self):
        """One more AI program on the same mods."""
        handler = studio_mcp.Handler(None)
        handler.studio = studio_author.Author.around(self.store)
        return handler

    def call(self, tool, given, handler=None):
        """(refused?, answer), sent as JSON there and back like a real client."""
        given = {'mod': self.project.id, **given} if 'mod' in TOOLS[tool]['inputSchema']['properties'] else given
        message = json.loads(json.dumps({'method': 'tools/call', 'params': {'name': tool, 'arguments': given}}))
        with contextlib.redirect_stderr(io.StringIO()):
            answer = json.loads(json.dumps((handler or self.handler).handle(message)))
        return answer['isError'], answer.get('structuredContent', answer['content'][0]['text'])

    def ask(self, tool, **given):
        wrong, answer = self.call(tool, given)
        self.assertFalse(wrong, f'{tool}: {answer}')
        return answer

    def refused(self, tool, **given):
        """The explanation of a call that must not be carried out, after making sure that nothing was written."""
        before = self.files()
        wrong, answer = self.call(tool, given)
        self.assertTrue(wrong, f'{tool} accepted {given}: {answer}')
        self.assertEqual(self.files(), before, f'{tool} refused {given} and wrote something all the same')
        return answer['error'] if isinstance(answer, dict) else answer

    def files(self):
        root = self.project.path
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file() and p.name != '.save.lock'}

    def event(self, *lines, **more):
        """A new event: (its number, the numbers of its lines)."""
        made = self.ask('create_events', events=[{'title': '天台', 'when': '社交时', 'who': '罗晓', 'lines': list(lines), **more}])['events'][0]
        return made['id'], made['lineIds']

    def talk(self, ident):
        return self.read('TalkCfg')[str(ident)]

    def option(self, text):
        return next(r for r in self.read('OptionCfg').values() if r['content'] == text)

    def codes(self, ident):
        """[(person, action), …] of a line."""
        return [(a[0], a[1]) for a in self.talk(ident)['roles']]

    def played(self, event, *choices, **more):
        """The words a player reads on one way through the event."""
        return [line['text'] for line in self.ask('play_event', event=event, choices=list(choices), **more)['lines']]

    def side(self, name):
        path = self.project.path / 'StudentAgeStudio' / name
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}

    def folded(self):
        """{option: (the lines the editor folds under it, the line it names as the next one)}"""
        found, words = self.side('editor-state.json').get('branchFolders', {}).values(), self.read('OptionCfg')
        return {words[str(f['optionId'])]['content']: (f['talkIds'], f['continuation']['talkId'] if f['continuation']['kind'] == 'talk' else None) for f in found}

    def editor(self, script):
        """JavaScript on the story as the editor window holds it: doc, folders, B(ranches) and T(imeline)."""
        doc = self.store.load(self.project.id)
        code = "const [,root]=process.argv,B=require(root+'/branches.js'),T=require(root+'/timeline.js'),{doc,folders}=JSON.parse(require('node:fs').readFileSync(0,'utf8'));console.log(JSON.stringify((()=>{" + script + '})()));'
        run = subprocess.run([NODE, '-e', code, str(HERE)], input=json.dumps({'doc': {k: doc[k] for k in ('events', 'talks', 'options')}, 'folders': doc['branchFolders']}), capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)


class ToolList(unittest.TestCase):
    def test_the_list_leaves_room_for_the_conversation(self):
        size = {n: len(json.dumps({k: t[k] for k in ('name', 'description', 'inputSchema')}, ensure_ascii=False)) for n, t in TOOLS.items()}
        self.assertLess(sum(size.values()), 24000, 'every conversation carries this list')
        self.assertLess(max(size.values()), 3000, max(size, key=size.get))
        self.assertLess(len(studio_mcp.INSTRUCTIONS), 900)

    def test_the_list_agrees_with_what_the_tools_accept(self):
        self.assertEqual(len(TOOLS), len(studio_mcp.TOOLS), 'two tools share a name')
        for name, t in TOOLS.items():
            self.assertLessEqual(set(t['inputSchema'].get('required', [])), set(t['inputSchema']['properties']), name)
        events = TOOLS['create_events']['inputSchema']['properties']['events']['items']['properties']
        self.assertEqual((set(events['when']['enum']), set(events['state']['enum'])), (set(studio_author.WHEN), set(studio_author.STATES)))
        self.assertEqual({n for n, t in TOOLS.items() if t['annotations']['destructiveHint']}, {'delete_lines', 'delete_event', 'delete_records', 'json_file'})

    # AI使用说明.md and the install prompt describe the tools of version 1.4: create_event, update_rows, dry_run, confirm …
    def test_the_written_guides_name_only_tools_that_exist(self):
        import ai_guide
        self.assertEqual(set(re.findall(r'`(\w+)`', ai_guide.guide().split('## 工具一览')[1].split('## 命令行')[0])) - set(TOOLS), set())
        arguments, guides = {p for t in TOOLS.values() for p in t['inputSchema']['properties']}, ai_guide.guide() + ai_guide.launch_commands(HERE)['prompt']
        self.assertEqual([word for word in ('dry_run', 'confirm') if re.search(rf'\b{word}\b', guides) and word not in arguments], [])


class Calls(Tools):
    def test_odd_messages_do_not_end_the_session(self):
        sent = ['{broken', '', '5', json.dumps({'id': 1, 'method': 'nope'}), json.dumps({'id': 2, 'method': 'tools/call', 'params': {'name': 'list_persons', 'arguments': 'text'}}),
                json.dumps([{'id': 3, 'method': 'ping'}, {'method': 'notifications/x'}]), json.dumps({'id': '四', 'method': 'tools/call', 'params': {'name': 'list_mods'}})]
        out = io.StringIO()
        with patch.object(studio_mcp, 'Handler', lambda options: self.handler), patch('sys.stdout', io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            studio_mcp.serve(None, stdin=io.StringIO('\n'.join(sent) + '\n'), stdout=out)
        answers = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([a['error']['code'] for a in answers[:4]], [-32700, -32600, -32601, -32602])
        self.assertEqual(answers[4], [{'jsonrpc': '2.0', 'id': 3, 'result': {}}])
        self.assertEqual((answers[5]['id'], answers[5]['result']['structuredContent']['items'][0]['name']), ('四', '测试模组'))

    def test_the_bridge_passes_everything_on_and_outlives_the_editor(self):
        heard = []

        class Editor(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                message = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                heard.append((self.headers['Authorization'], message['method']))
                answer = json.dumps({'id': message['id'], 'result': '一行\n两行'}, ensure_ascii=False, indent=1).encode() if 'id' in message else b''
                self.send_response(200)
                self.send_header('Content-Length', str(len(answer)))
                self.end_headers()
                self.wfile.write(answer)

            def log_message(self, *_):
                pass

        def bridge(port, *sent):
            run = subprocess.run([sys.executable, '-B', str(HERE / 'studio_mcp.py'), '--bridge', f'http://127.0.0.1:{port}/mcp'], input='\n'.join(sent) + '\n', capture_output=True, text=True, encoding='utf-8', env={**os.environ, 'STUDIO_BRIDGE_TOKEN': 'key'}, timeout=60)
            return [json.loads(line) for line in run.stdout.splitlines()]
        first, server = json.dumps({'id': '甲', 'method': 'ping'}, ensure_ascii=False), http.server.HTTPServer(('127.0.0.1', 0), Editor)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.assertEqual(bridge(server.server_port, first, '', json.dumps({'method': 'notifications/x'}), json.dumps({'id': 2, 'method': 'tools/list'})), [{'id': '甲', 'result': '一行\n两行'}, {'id': 2, 'result': '一行\n两行'}])
        self.assertEqual(heard, [('Bearer key', 'ping'), ('Bearer key', 'notifications/x'), ('Bearer key', 'tools/list')])
        server.shutdown()
        server.server_close()
        self.assertEqual([(a['id'], '编辑器没有响应' in a['error']['message']) for a in bridge(server.server_port, first)], [('甲', True)])

    def test_missing_and_unknown_arguments_are_named_before_anything_happens(self):
        self.assertIn('缺少参数：event', self.refused('get_event', start=1))
        text = self.refused('edit_line', talk_id=1, volume=1)
        self.assertIn('没有参数 volume', text)
        self.assertIn('background', text, 'the arguments there are')
        self.assertIn('没有参数 dry_run', self.refused('create_events', events=[], dry_run=True), 'a preview is never mistaken for the real thing')
        self.assertFalse(self.call('read_guide', {'mod': 'x', 'topic': '选项'})[0], 'a tool that needs no mod does not mind one')

    def test_reading_changes_nothing(self):
        event, (line,) = self.event({'speaker': '罗晓', 'text': '起风了。'})
        given = {'mod_overview': {}, 'find': {'text': '起风'}, 'get_event': {'event': event}, 'list_persons': {}, 'list_assets': {'kind': 'backgrounds'}, 'list_commands': {'kind': 'effect', 'query': '好感'}, 'explain_commands': {'kind': 'effect', 'rows': [[20, 1, 101, 5]]},
                 'describe_table': {'name': 'ItemCfg'}, 'read_table': {'name': 'EvtCfg'}, 'usages': {'table': 'EvtCfg', 'id': event}, 'list_switches': {}, 'list_external_dialogues': {}, 'get_outline': {}, 'play_event': {'event': event}, 'review_event': {'event': event}, 'check_mod': {}, 'read_guide': {}, 'list_mods': {}}
        self.assertEqual(set(given), READING)
        before = self.files()
        for tool, arguments in given.items():
            self.ask(tool, **arguments)
        self.ask('json_file', path='Cfgs/zh-cn/EvtCfg.json')
        self.ask('suggest_staging', event=event)
        self.assertEqual(self.files(), before)

    def test_numbers_may_come_as_text_and_names_with_blanks(self):
        event, (first, last) = self.event({'speaker': ' 罗晓 ', 'text': '一'}, {'speaker': '１０１', 'text': '二'})
        self.assertEqual([self.talk(i)['roleIds'] for i in (first, last)], [[101], [101]])
        new = self.ask('add_lines', event=str(event), after=str(first), lines=[{'speaker': '101', 'text': '插入'}])['lineIds'][0]
        self.ask('edit_line', talk_id=str(new), text='改过', background='202011')
        self.ask('set_music', line_ids=[str(first)], music='9')
        self.ask('delete_lines', talk_ids=[str(last)])
        self.assertEqual(self.played(str(event)), ['一', '改过'])
        self.assertEqual(self.ask('update_event', event=str(event), place='7', chance=0.5, times=2)['event'], event)
        row = self.read('EvtCfg')[str(event)]
        self.assertEqual((row['mapId'], row['condition'], row['maxcount']), (7, [[0, 1, 0.5]], 2))

    # str(101.0) is looked up as a name: “找不到名为「101.0」的人物”. JSON calls 101.0 an integer, and some clients send it.
    def test_numbers_may_come_with_a_decimal_point(self):
        event, (line,) = self.event({'speaker': 101.0, 'text': '一', 'background': 202011.0, 'expression': 4.0, 'music': 9.0}, who=101.0, place=2.0)
        self.ask('add_lines', event=float(event), lines=[{'text': '二'}])
        self.assertEqual((self.talk(line)['roleIds'], self.talk(line)['bg'], self.read('EvtCfg')[str(event)]['npc']), ([101], 202011, 101))

    # Programs that must send every argument put null where they have nothing to say. The conditions vanish, the title becomes “None”.
    def test_null_means_not_given(self):
        event, _ = self.event({'text': '一'}, time={'grade': '初一'})
        self.ask('update_event', event=event, title='黄昏', when=None, who=None, place=None, time=None, after=None, condition=None, chance=None, times=None)
        row = self.read('EvtCfg')[str(event)]
        self.assertEqual((row['title'], row['condition'], row['rate'], row['maxcount']), ('黄昏', [[1, 12, 0, 7]], 1, 1))
        person = self.ask('save_person', name='小满', gender='男', introduction='转学生')['person']
        self.ask('save_person', person=person, name=None, gender=None, introduction=None, nickname='满满')
        row = self.read('PersonCfg')[str(person)]
        self.assertEqual((row['name'], row['gender'], row['introduction']), ('小满', 1, '转学生'))

    # Only AgentError is put into words. Anything else reaches the AI as “操作未完成：TypeError: …” without saying which argument is meant.
    def test_wrong_types_are_explained_in_words(self):
        event = lambda **more: {'events': [{'title': 'x', 'when': '社交时', 'who': 101, 'lines': [{'text': 'x', **more.pop('line', {})}], **more}]}
        for tool, given in (('create_events', event(time={'round': '三十'})), ('create_events', event(chance='一半')), ('create_events', event(line={'cast': ['罗晓']})), ('create_events', event(line={'outfit': '校服'})), ('save_records', {'set': '{"ItemCfg": {}}'}),
                            ('delete_lines', {'talk_ids': 5}), ('list_persons', {'limit': '20'}), ('save_messages', {'sender': 101, 'messages': []}), ('organize_events', {'storylines': ['主线']}), ('explain_commands', {'kind': 'effects', 'rows': [[1, 1, 1, 1]]})):
            wrong, answer = self.call(tool, given)
            self.assertNotRegex(json.dumps(answer, ensure_ascii=False), r'(Type|Value|Key|Index|Attribute)Error', f'{tool} {given}')

    def test_a_name_two_people_share_is_reported_with_both_numbers(self):
        line = {'speaker': '罗晓', 'text': '一'}
        new = lambda **more: {'events': [{'title': 'x', 'when': '社交时', 'who': '罗晓', 'lines': [line], **more}]}
        for tool, given in (('create_events', new(who='林老师')), ('create_events', new(lines=[{**line, 'speaker': '林老师'}])), ('create_events', new(lines=[{**line, 'cast': {'林老师': '左'}}])), ('create_events', new(lines=[{**line, 'exit': ['林老师']}])),
                            ('create_events', new(lines=[{**line, 'actions': [['林老师', 3001, 1, 0, 0]]}])), ('find', {'person': '林老师'}), ('list_assets', {'kind': 'expressions', 'person': '林老师'}), ('save_person', {'person': '林老师', 'introduction': 'x'}),
                            ('save_messages', {'sender': '林老师', 'messages': ['在吗']}), ('save_post', {'by': '罗晓', 'text': 'x', 'likes': ['林老师']}), ('save_post', {'by': '罗晓', 'text': 'x', 'comments': [{'by': '林老师', 'text': 'x'}]})):
            with self.subTest(tool, given=given):
                self.assertRegex(self.refused(tool, **given), '102、103')

    def test_a_name_that_fits_several_pictures_or_sounds_is_reported(self):
        event, (line,) = self.event({'text': '一'})
        self.assertRegex(self.refused('edit_line', talk_id=line, background='zoulang'), '202051.*ri.*202052.*wan')
        self.assertIn('10、11', self.refused('set_music', line_ids=[line], music='心动'))
        self.assertIn('10、11', self.refused('add_lines', event=event, lines=[{'text': '二', 'music': '心动'}]))
        self.ask('edit_line', talk_id=line, background='tiantai')
        self.assertEqual(self.talk(line)['bg'], 202172, 'a word that fits one is enough')

    def test_a_refusal_says_what_would_be_right(self):
        new = lambda **more: {'events': [{'title': 'x', 'when': '社交时', 'who': '罗晓', 'lines': [{'text': '一'}], **more}]}
        for hint, tool, given in (('是否应为：社交时', 'create_events', new(when='社交')), ('天台', 'create_events', new(place='天台上')), ('displayName', 'create_events', new(lines=[{'text': '一', 'dispalyName': '？'}])), ('初一', 'create_events', new(time={'grade': '初1'})), ('春、夏', 'create_events', new(time={'season': '梅雨'})),
                                  ('[60, 1, 1]', 'create_events', new(condition=[[60, 1, 5133, 1]])), ('list_commands', 'create_events', new(condition=[[77, 1, 3]])), ('99999', 'create_events', new(condition=[[3, 1, 99999]])), ('expressions', 'create_events', new(lines=[{'speaker': '罗晓', 'text': '一', 'expression': '得意洋洋'}])),
                                  ('ItemCfg', 'save_records', {'set': {'ItemCfgs': {'new:a': {'name': 'x'}}}}), ('name', 'save_records', {'set': {'ItemCfg': {'new:a': {'nmae': 'x'}}}}), ('create_events', 'save_records', {'set': {'TalkCfg': {'5': {'content': 'x'}}}}), ('adopt_original', 'update_event', {'event': 1001, 'title': 'x'})):
            with self.subTest(hint, tool=tool):
                self.assertIn(hint, self.refused(tool, **given))

    # `persons`, `events`, `mods` and `update_rows` are names of the command line or of older versions, and the kind is `sounds`.
    def test_advice_names_tools_that_exist(self):
        advice = [self.refused('save_post', by='没有这个人', text='x'), self.refused('add_lines', event=1001, lines=[{'text': 'x'}]), self.refused('mod_overview', mod='没有'), self.refused('create_events', events=[{'title': 'x', 'when': '社交时', 'who': 101, 'lines': [{'text': 'x', 'sound': '没有'}]}])]
        named = {word for text in advice for word in re.findall(r'用 ([a-z_]+)', text)} | set(re.findall(r'[a-z]+_[a-z]+', self.ask('describe_table')['note']))
        self.assertEqual(named - set(TOOLS), set())
        self.assertLessEqual(set(re.findall(r'kind="(\w+)"', ' '.join(advice))), set(TOOLS['list_assets']['inputSchema']['properties']['kind']['enum']))

    # “事件‘天台’不存在。相近的有：天台、天台。”; an original event can only be reached by number although the tool offers its name.
    def test_events_are_told_apart_and_found_by_name(self):
        twins = [self.event({'text': '一'})[0], self.event({'text': '二'})[0]]
        text = self.refused('get_event', event='天台')
        self.assertTrue(all(str(i) in text for i in twins), text)
        self.assertEqual(self.ask('get_event', event='开学')['id'], 1001)

    def test_five_at_once_lose_nothing_that_was_answered_as_saved(self):
        event, _ = self.event({'text': '一'})

        def one(n):
            return self.call('add_lines', {'event': event, 'lines': [{'text': f'第{n}位'}]}, self.another())[0]
        with ThreadPoolExecutor(5) as pool:
            refused = list(pool.map(one, range(5)))
        self.assertIn(False, refused)
        self.assertEqual({t for t in self.played(event) if t != '一'}, {f'第{n}位' for n, wrong in enumerate(refused) if not wrong})

    def saved_meanwhile(self, tool, given, other):
        """Someone saves `other` right after the tool has read the mod."""
        real, done = studio_author.Author._load, []

        def load(author, mod, *more):
            found = real(author, mod, *more)
            if not done:
                done.append(self.write('EvtCfg', {**self.read('EvtCfg'), str(other['id']): other}))
            return found
        with patch.object(studio_author.Author, '_load', load):
            return self.call(tool, given)

    def test_a_story_saved_meanwhile_is_read_again_first(self):
        event, neighbour = self.event({'text': '一'})[0], self.event({'text': '二'})[0]
        other = {**self.read('EvtCfg')[str(neighbour)], 'title': '作者刚改的标题'}
        for tool, given in (('create_events', {'events': [{'title': 'x', 'when': '社交时', 'who': 101, 'lines': [{'text': 'x'}]}]}), ('add_lines', {'event': event, 'lines': [{'text': 'x'}]}), ('update_event', {'event': event, 'title': 'x'})):
            other['maxcount'] += 1  # every time a new change
            wrong, answer = self.saved_meanwhile(tool, given, other)
            self.assertEqual((wrong, answer.get('code')), (True, 'conflict'), tool)
            self.assertEqual(self.read('EvtCfg')[str(other['id'])], other)

    # Author._save confirms the warning about the newer file by itself and writes the whole table as it had read it.
    def test_nothing_saved_meanwhile_is_put_back_to_the_old_state(self):
        event, neighbour = self.event({'text': '一'})[0], self.event({'text': '二'})[0]
        self.saved_meanwhile('delete_event', {'event_id': event}, {**self.read('EvtCfg')[str(neighbour)], 'title': '作者刚改的标题'})
        self.assertEqual(self.read('EvtCfg')[str(neighbour)]['title'], '作者刚改的标题')

    def test_numbers_of_lines_that_are_typed_but_not_saved_stay_free(self):
        event, (line,) = self.event({'text': '一'})
        unsaved = {'talks': {str(event * 1000 + 2): {'id': event * 1000 + 2, 'content': '还没保存'}}, 'options': {str(event * 100 + 1): {'id': event * 100 + 1, 'content': '还没保存'}}}
        save_all.keep_draft(self.store, {'projectId': self.project.id, 'window': 'window-1', 'data': {'story': {'rows': {k: {'set': v} for k, v in unsaved.items()}}}}, api)
        made = self.ask('add_lines', event=event, lines=[{'text': '二', 'options': [{'text': '好'}]}])
        self.assertEqual((made['lineIds'], self.talk(made['lineIds'][0])['option']), ([event * 1000 + 3], [event * 100 + 2]))


class Saving(Tools):
    ODD = {'future': {'keep': [1, 2]}, 'studioNote': None}
    tables = {'TalkCfg': {901001001: {'id': 901001001, 'content': '第一句。', 'nextTalk': [901001002], 'roleIds': [101], **ODD}, 901001002: {'id': 901001002, 'content': '第二句。', 'nextTalk': [], 'option': [90100101], 'time': '10', **ODD}, 901001003: {'id': 901001003, 'content': '第三句。', **ODD}, 902001001: {'id': 902001001, 'content': '别处', **ODD}},
              'EvtCfg': {901001: {'id': 901001, 'title': '午后', 'type': 1, 'talkId': [901001001], 'condition': [], **ODD}, 902001: {'id': 902001, 'title': '别的', 'talkId': [902001001], **ODD}},
              'OptionCfg': {90100101: {'id': 90100101, 'content': '好', 'talkId': [901001003], **ODD}}, 'ItemCfg': {5201: {'id': 5201, 'name': '糖', **ODD}, 5202: {'id': 5202, 'name': '盐', **ODD}}}

    def state(self):
        return {(t, k): row for t in (*self.tables, 'PersonCfg', 'PhoneMsgCfg', 'KZoneContentCfg', 'ToggleCfg') for k, row in self.read(t).items()}

    def backups(self):
        folder = self.project.path / 'StudentAgeStudio/Backups'
        return sorted(folder.iterdir()) if folder.is_dir() else []

    def test_a_write_changes_what_was_asked_and_nothing_else(self):
        line = [{'text': '新的一句'}]
        for tool, given, touched in (
                ('edit_line', {'talk_id': 901001001, 'text': '改过'}, ['TalkCfg 901001001 content']),
                ('set_options', {'talk_id': 901001002, 'options': [{'id': 90100101, 'text': '好的', 'effect': [], 'condition': []}]}, ['OptionCfg 90100101 content effect precondition']),
                ('add_lines', {'event': 902001, 'lines': line}, ['TalkCfg 902001001 nextTalk option', 'TalkCfg new']), ('update_event', {'event': 901001, 'title': '傍晚'}, ['EvtCfg 901001 title']),
                ('set_music', {'line_ids': [901001001], 'music': '微醺'}, [f'TalkCfg {n} audio' for n in (901001001, 901001002, 901001003)]), ('organize_events', {'events': {'901001': {'state': '已完成'}}}, []), ('save_records', {'set': {'ItemCfg': {'5201': {'name': '软糖'}}}}, ['ItemCfg 5201 name']),
                ('create_events', {'events': [{'title': '新', 'when': '社交时', 'who': '罗晓', 'lines': line}]}, ['EvtCfg new', 'TalkCfg new']), ('save_person', {'name': '小满'}, ['PersonCfg new']), ('save_messages', {'sender': '罗晓', 'messages': ['在吗']}, ['PhoneMsgCfg new']),
                ('save_post', {'by': '罗晓', 'text': '晚霞'}, ['KZoneContentCfg new']), ('create_external_dialogue', {'name': '外', 'lines': line}, ['TalkCfg new']), ('create_switch', {'name': '见过'}, ['ToggleCfg new']), ('adopt_original', {'event_id': 1002}, ['EvtCfg new']),
                ('delete_lines', {'talk_ids': [901001003]}, ['OptionCfg 90100101 talkId', 'TalkCfg 901001003 gone']), ('delete_records', {'remove': {'ItemCfg': [5202]}}, ['ItemCfg 5202 gone']), ('delete_event', {'event_id': 902001}, ['EvtCfg 902001 gone', 'TalkCfg 902001001 gone', 'TalkCfg new gone'])):
            with self.subTest(tool):
                before, saved = self.state(), len(self.backups())
                self.ask(tool, **given)
                after, changed = self.state(), set()
                for key in {*before, *after}:
                    old, new, ident = before.get(key), after.get(key), key[1] if key[1] in map(str, self.tables.get(key[0], {})) else 'new'
                    if old != new:
                        changed.add(' '.join([key[0], ident, *(['gone'] if new is None else [] if old is None else sorted(f for f in {*old, *new} if old.get(f, '—') != new.get(f, '—')))]))
                self.assertEqual(sorted(changed), touched)
                self.assertEqual(len(self.backups()), saved + 1, 'one step back for every call')

    def test_the_backup_holds_the_files_as_they_were(self):
        before = (self.cfg / 'TalkCfg.json').read_bytes()
        self.ask('edit_line', talk_id=901001001, text='改过')
        self.assertEqual((self.backups()[-1] / 'Cfgs/zh-cn/TalkCfg.json').read_bytes(), before)

    def test_a_write_that_breaks_off_leaves_everything_as_it_was(self):
        replace, written = api.replace_file, []

        def locked(source, target, *more):
            if self.project.path in Path(target).parents and 'Backups' not in Path(target).parts:
                written.append(target)
                if len(written) == 3:  # two files are already in place
                    raise PermissionError(13, 'Permission denied', str(source), None, str(target))
            return replace(source, target, *more)
        with patch.object(api, 'replace_file', locked):
            text = self.refused('create_events', events=[{'title': '新', 'when': '社交时', 'who': '罗晓', 'lines': [{'text': '新的一句'}]}])
        self.assertIn('占用', text)

    def test_one_wrong_event_holds_back_the_whole_call(self):
        good = {'title': '好', 'when': '社交时', 'who': '罗晓', 'lines': [{'text': '一'}]}
        self.refused('create_events', events=[good, {**good, 'lines': [{'speaker': '没有这个人', 'text': '二'}]}])
        self.refused('save_records', set={'ItemCfg': {'new:a': {'name': '伞'}, '5201': {'price': '三块'}}})
        self.refused('add_lines', event=901001, after=902001001, lines=[{'text': '不在这个事件里'}])

    def test_a_damaged_file_stays_as_it_is_and_is_named(self):
        broken = '{"901001001": {"id": 901001001, "content": "写到一半'
        (self.cfg / 'TalkCfg.json').write_text(broken, encoding='utf-8')
        self.assertIn('TalkCfg.json', self.refused('create_events', events=[{'title': '新', 'when': '社交时', 'who': '罗晓', 'lines': [{'text': '一'}]}]))
        self.assertIn('TalkCfg.json', json.dumps(self.ask('check_mod'), ensure_ascii=False))
        self.ask('update_event', event=901001, title='照样改名')
        self.assertEqual(((self.cfg / 'TalkCfg.json').read_text(encoding='utf-8'), self.read('EvtCfg')['901001']['title']), (broken, '照样改名'))

    def test_a_subscribed_mod_is_never_changed(self):
        mod = self.root / 'Workshop/3001/Cfgs/zh-cn'
        mod.mkdir(parents=True)
        for name in ('EvtCfg', 'TalkCfg'):
            shutil.copy(self.cfg / (name + '.json'), mod)
        (mod.parents[1] / 'manifest.json').write_text(json.dumps({'title': '订阅的'}), encoding='utf-8')
        line, files = [{'text': 'x'}], lambda: {p: p.read_bytes() for p in mod.parents[1].rglob('*') if p.is_file()}
        given = {'create_events': {'events': [{'title': 'x', 'when': '社交时', 'who': '罗晓', 'lines': line}]}, 'add_lines': {'event': 901001, 'lines': line}, 'edit_line': {'talk_id': 901001001, 'text': 'x'}, 'set_options': {'talk_id': 901001001, 'options': [{'text': 'x'}]}, 'set_music': {'line_ids': [901001001], 'music': 9}, 'score_event': {'event': 901001, 'beats': [{'mood': '平淡', 'scene': '谈心'}], 'always': True}, 'suggest_staging': {'event': 901001, 'apply': True},
                 'update_event': {'event': 901001, 'title': 'x'}, 'order_events': {'events': [901001, 901002]}, 'adopt_original': {'event_id': 1001}, 'organize_events': {'events': {'901001': {'state': '已完成'}}}, 'save_records': {'set': {'ItemCfg': {'new:a': {'name': 'x'}}}}, 'save_person': {'name': 'x'}, 'save_messages': {'sender': '罗晓', 'messages': ['x']}, 'save_post': {'by': '罗晓', 'text': 'x'},
                 'create_external_dialogue': {'name': 'x', 'lines': line}, 'save_outline': {'title': 'x', 'events': [{'title': 'x', 'plot': 'x'}]}, 'create_switch': {'name': 'x'}, 'import_assets': {'items': [{'file': 'x'}]}, 'backup_mod': {}, 'delete_lines': {'talk_ids': [901001001]}, 'delete_event': {'event_id': 901001}, 'delete_records': {'remove': {'ItemCfg': [5]}}, 'batch_edit': {'replace': {'一': '二'}}, 'json_file': {'path': 'Cfgs/zh-cn/EvtCfg.json', 'text': '{}', 'confirm_overwrite': True}}
        self.assertEqual(set(given), set(TOOLS) - READING - {'create_mod'})
        before = files()
        for tool, arguments in given.items():
            self.refused(tool, mod='订阅的', **arguments)
        self.assertEqual(files(), before)
        copy = self.ask('create_mod', name='我的副本', copy_from='订阅的')['mod']['id']
        self.ask('edit_line', mod=copy, talk_id=901001001, text='副本可以改')

    def test_raw_json_is_replaced_only_on_purpose_and_only_by_json(self):
        path, text = 'Cfgs/zh-cn/ItemCfg.json', '{"5201": {"id": 5201, "name": "软糖"}}'
        self.assertIn('confirm_overwrite', self.refused('json_file', path=path, text=text))
        self.refused('json_file', path=path, text='{"5201": {"id": ', confirm_overwrite=True)
        self.refused('json_file', path=path, text={'5201': {'id': 5201}}, confirm_overwrite=True)
        self.refused('json_file', path='../../assets.json', text='{}', confirm_overwrite=True)
        self.ask('json_file', path=path, text=text, confirm_overwrite=True)
        self.assertEqual(self.read('ItemCfg'), json.loads(text))

    # bool('false') is true: the file is replaced by what the caller had just declined to confirm.
    def test_the_word_false_confirms_nothing(self):
        self.call('json_file', {'path': 'Cfgs/zh-cn/EvtCfg.json', 'text': '{}', 'confirm_overwrite': 'false'})
        self.assertIn('901001', self.read('EvtCfg'))


class Events(Tools):
    def test_events_of_one_call_may_name_each_other_before_they_have_numbers(self):
        line = {'text': '一'}
        made = self.ask('create_events', storyline='主线', events=[
            {'key': 'a', 'title': '相遇', 'when': '社交时', 'who': '罗晓', 'state': '编写中', 'note': '还差结尾', 'lines': [{'text': '要走吗：', 'options': [{'text': '留下', 'key': 'stay'}, {'text': '离开', 'next_event': 'c'}]}]},
            {'key': 'b', 'title': '留下之后', 'when': '社交时', 'who': 101, 'after': 'a', 'after_option': 'a.stay', 'not_after': ['c', 1002], 'lines': [line]},
            {'key': 'c', 'title': '离开之后', 'when': '由其他剧情引出', 'lines': [line]}, {'title': '第二年', 'when': '社交时', 'who': 101, 'after': ['相遇', 1001], 'lines': [line]}])
        (a, b, c, d), events = [e['id'] for e in made['events']], self.read('EvtCfg')
        self.assertEqual(events[str(b)]['condition'], [[3, 1, a], [3, -1, c], [3, -1, 1002], [3, 2, made['optionIds']['a.stay']]])
        leave = next(int(k) for k, o in self.read('OptionCfg').items() if o['content'] == '离开')
        self.assertEqual((self.option('离开')['effect'], events[str(c)]['condition'], events[str(d)]['condition']), ([[50, 100, c]], [[3, 2, leave]], [[3, 1, a], [3, 1, 1001]]), 'after 留下 the other way must not play by itself in the next round')
        self.assertEqual([s['events'] for s in self.side('event-folders.json').values()], [[a, b, c, d]])
        self.assertEqual(self.side('event-notes.json'), {str(a): {'state': 'doing', 'note': '还差结尾'}})

    def test_every_number_in_an_answer_works_in_the_next_call(self):
        event, (first, last) = self.event({'speaker': '罗晓', 'text': '一'}, {'text': '二'})
        new = self.ask('add_lines', event=event, after=first, lines=[{'text': '要走吗：'}])['lineIds'][0]
        stay = self.ask('set_options', talk_id=new, options=[{'text': '留下', 'lines': [{'text': '留下了'}]}, {'text': '离开', 'goto': last}])
        self.ask('edit_line', talk_id=stay['newLineIds'][0], text='她笑了')
        self.ask('set_options', talk_id=new, options=[{'id': stay['optionIds'][0], 'text': '不走'}, {'id': stay['optionIds'][1], 'text': '离开'}])
        self.assertEqual((self.played(event, 0), self.played(event, '离开')), (['一', '要走吗：', '她笑了', '二'], ['一', '要走吗：', '二']))
        switch = self.ask('create_switch', name='见过她')['id']
        self.ask('edit_line', talk_id=last, effect=[[100, 10, switch]])
        self.assertEqual(self.ask('list_switches', query='见过她')['switches'][0]['uses'], 1)
        self.assertEqual(self.ask('explain_commands', kind='effect', rows=[[100, 10, switch], [50, 100, event]])['items'][1]['problems'], [])

    def test_time_is_written_in_an_authors_words(self):
        for time, condition, span in (('高三', [[1, 12, 0, 12]], '2012年秋（高三） 至 2013年夏（高三）'), ('2010年秋', [[2, 3, 2010, 3]], '2010年秋（高一）'), ({'from': '2010年秋', 'to': '高一春'}, [[2, 100, 45], [2, -100, 49]], '2010年秋（高一） 至 2011年春（高一）'), ({'year': 2008, 'month': 12}, [[2, 11, 2008, 12]], '2008年冬（初二）'),
                                      ({'grade': '初二', 'holiday': False}, [[1, 12, 0, 8], [2, 8, -1]], '2008年秋（初二） 至 2009年夏（初二），寒暑假除外'), ({'grade': '初一'}, [[1, 12, 0, 7]], '2007年秋（初一） 至 2008年暑假（初一）'), ({'grade': ['初三', '初一']}, [[1, 12, 101, 7, 9]], '2007年秋（初一） 至 2010年暑假（初三）'), ({'grade': '７'}, [[1, 12, 0, 7]], '2007年秋（初一） 至 2008年暑假（初一）'),
                                      ({'from': 27, 'to': 28}, [[2, 100, 27], [2, -100, 29]], '2007年秋（初一） 至 2007年冬（初一）'), ({'year': 2008, 'season': '秋'}, [[2, 3, 2008, 3]], '2008年秋（初二）')):
            with self.subTest(time):
                made = self.ask('create_events', events=[{'title': str(time), 'when': '社交时', 'who': 101, 'time': time, 'lines': [{'text': 'x'}]}])['events'][0]
                self.assertEqual((self.read('EvtCfg')[str(made['id'])]['condition'], made['time']), (condition, span))

    def test_an_event_that_could_never_happen_is_refused(self):
        new = lambda **more: {'events': [{'title': 'x', 'lines': [{'text': 'x'}], **more}]}
        self.assertIn('矛盾', self.refused('create_events', **new(when='社交时', who=101, time={'from': 40, 'to': 30})))
        self.assertIn('time', self.refused('create_events', **new(when='必选事件按钮')))
        for when, missing in (('社交时', 'who'), ('进入地点时', 'place'), ('执行指定行动时', 'action'), ('点击场景物件时', 'target')):
            self.assertIn(missing, self.refused('create_events', **new(when=when)))
        event, _ = self.event({'text': 'x'})
        self.assertIn('矛盾', self.refused('update_event', event=event, condition=[[2, 100, 40], [2, -100, 30]]))

    def test_an_action_keeps_the_events_it_already_has(self):
        event, _ = self.event({'text': '一'}, when='执行指定行动时', action={'action': '图书馆自习', 'rate': 0.5})
        self.assertEqual(self.read('ActionEvtCfg')['401'], {'id': 401, 'evts': [1002, event], 'rate': 0.5})

    # Events are numbered by key, and a missing key counts as the position: here the last one takes the place of “2”.
    def test_events_never_replace_each_other(self):
        new = lambda title, **more: {'title': title, 'when': '社交时', 'who': 101, 'lines': [{'text': title + '的话'}], **more}
        self.call('create_events', {'events': [new('甲', key='1'), new('乙', key='2'), new('丙')]})
        self.assertIn({r['title'] for r in self.read('EvtCfg').values()}, (set(), {'甲', '乙', '丙'}), 'all of them or none')
        self.assertTrue(all(r.get('talkId') for r in self.read('EvtCfg').values()))

    # `then` is written on the last line made, which is only the end of the last branch.
    def test_every_ending_hands_over_to_the_event_that_follows(self):
        made = self.ask('create_events', events=[{'key': 'a', 'title': '甲', 'when': '社交时', 'who': 101, 'then': 'b', 'lines': [{'text': '选', 'options': [{'text': '左', 'lines': [{'text': '左句'}]}, {'text': '右', 'lines': [{'text': '右句'}]}]}]}, {'key': 'b', 'title': '乙', 'when': '由其他剧情引出', 'lines': [{'text': '乙'}]}])['events']
        ends = {t['content']: t['effect'] for t in self.read('TalkCfg').values() if t['content'] in ('左句', '右句')}
        self.assertEqual(ends, dict.fromkeys(ends, [[50, 100, made[1]['id']]]))

    # [4007, background, caller]: the caller stands where the game and the editor read the background, so nobody is on the line.
    def test_a_phone_call_has_a_background_and_a_caller(self):
        _, (first, *_) = self.event({'speaker': '罗晓', 'text': '喂？'}, when='接听来电时', time={'grade': '初一'})
        code, background, *callers = self.talk(first)['screenEffect']
        self.assertEqual((code, callers), (4007, [101]))
        self.assertNotEqual(background, 101)

    # condition and time are announced to replace the conditions, after is not.
    def test_a_preceding_event_is_added_to_the_conditions(self):
        event, _ = self.event({'text': '一'}, time={'grade': '初一'}, condition=[[7, 1, 101, 30]])
        self.ask('update_event', event=event, after=1001)
        self.assertCountEqual(self.read('EvtCfg')[str(event)]['condition'], [[1, 12, 0, 7], [7, 1, 101, 30], [3, 1, 1001]])

    # An unknown trigger is skipped with “saved”; a scene object takes the number of the person the event had.
    def test_a_trigger_that_cannot_be_set_is_refused(self):
        event, _ = self.event({'text': '一'})
        for when in ('聊天', '执行指定行动时', '点击场景物件时'):
            self.refused('update_event', event=event, when=when)

    # create_events turns the chance into a number, update_event writes the words into the file the game reads.
    def test_a_chance_is_always_a_number(self):
        event, _ = self.event({'text': '一'})
        self.call('update_event', {'event': event, 'chance': '50%'})
        self.assertIsInstance(self.read('EvtCfg')[str(event)]['rate'], (int, float))

    # The mod's lines of an original event stay behind and go on replacing the original ones; the window's 恢复原版 takes them back.
    # Two events that lead to the same one: both conditions had to be true at once, so it was played after neither.
    def test_an_event_may_be_reached_from_two_places_and_only_through_the_right_choice(self):
        line = {'text': '一'}
        made = self.ask('create_events', events=[
            {'key': 'a', 'title': '甲', 'when': '社交时', 'who': 101, 'lines': [{'text': '去吗：', 'options': [{'key': 'go', 'text': '去', 'next_event': 'x'}, {'text': '不去'}]}]},
            {'key': 'b', 'title': '乙', 'when': '社交时', 'who': 101, 'lines': [line], 'then': 'y'}, {'key': 'c', 'title': '丙', 'when': '社交时', 'who': 101, 'lines': [line], 'then': 'y'},
            {'key': 'x', 'title': '丁', 'when': '由其他剧情引出', 'lines': [line]}, {'key': 'y', 'title': '戊', 'when': '由其他剧情引出', 'lines': [line]}])
        (a, b, c, x, y), wait = [e['id'] for e in made['events']], lambda i: self.read('EvtCfg')[str(i)]['condition']
        self.assertEqual((wait(x), wait(y)), ([[3, 2, made['optionIds']['a.go']]], [[3, 1, b, c]]))
        self.assertIn('开关', self.refused('create_events', events=[{'title': '己', 'when': '社交时', 'who': 101, 'lines': [line], 'then': y}]))
        talk = made['events'][1]['lineIds'][0]
        new = self.ask('set_options', talk_id=talk, options=[{'text': '跟上', 'next_event': x}])['optionIds'][0]
        self.assertEqual(wait(x), [[3, 2, made['optionIds']['a.go'], new]])

    # The game's queue skips these events when their condition is empty, and a state event does not look at `npc`.
    def test_events_the_player_starts_can_really_be_started(self):
        made = self.ask('create_events', events=[{'title': '进门', 'when': '进入地点时', 'place': 2, 'lines': [{'text': '一'}]}, {'title': '拨号', 'when': '拨打电话时', 'who': 101, 'lines': [{'text': '一'}]}])['events']
        now = lambda i: self.read('EvtCfg')[str(i)]['condition']
        self.assertEqual([now(e['id']) for e in made], [[[999, 1000]]] * 2)
        self.ask('update_event', event=made[0]['id'], time={'grade': '初一'})
        self.assertEqual(now(made[0]['id']), [[1, 12, 0, 7]])
        self.ask('update_event', event=made[0]['id'], condition=[])
        self.assertEqual(now(made[0]['id']), [[999, 1000]])
        self.assertEqual(studio_author.Author._own_terms(60, 501, [[1, 12, 0, 7]]), [[8, 1, 501], [1, 12, 0, 7]])

    # NewTalkView looks up the protagonist when the call begins and stops if they are not on stage.
    def test_the_protagonist_is_there_when_the_phone_rings(self):
        made = self.ask('create_events', events=[{'title': '来电', 'when': '接听来电时', 'who': 101, 'time': {'grade': '高一'}, 'lines': [{'speaker': 101, 'text': '喂？'}]}])['events'][0]
        first = self.talk(made['lineIds'][0])
        self.assertEqual((self.codes(first['id'])[0], first['screenEffect'][::2]), ((0, ENTRY), [4007, 101]))
        self.assertGreater(first['bg'], 0)
        self.ask('update_event', event=made['id'], when='社交时')
        self.assertEqual((self.talk(first['id'])['screenEffect'], self.codes(first['id'])[0]), ([], (101, ENTRY)), 'whoever called now stands there')

    def test_a_new_time_leaves_the_holidays_out_as_before(self):
        event, _ = self.event({'text': '一'}, time={'grade': '初二'}, condition=[[2, 8, -1]])
        self.ask('update_event', event=event, time={'grade': '初三'})
        self.assertEqual(self.read('EvtCfg')[str(event)]['condition'], [[1, 12, 0, 9], [2, 8, -1]])
        self.ask('update_event', event=event, time={'season': '暑假'})
        self.assertEqual(self.read('EvtCfg')[str(event)]['condition'], [[2, 4, 6]])

    # Half of the original's stories exist twice. One number alone keeps the other protagonist out for good.
    def test_a_sequel_to_one_protagonists_event_is_pointed_out(self):
        sided = {**GAME, 'EvtCfg': {**GAME['EvtCfg'], **rows(happening(320110, '早起', 1001001, condition=[[1, 99, 1]]), happening(720110, '早起', 1001001, condition=[[1, 99, 2]]))}}
        (game_cache(self.root / 'Game') / 'game-catalog.json').write_text(json.dumps({**json.loads(CATALOG), 'tables': sided}, ensure_ascii=False), encoding='utf-8')
        new = lambda **more: self.ask('create_events', events=[{'title': f'续{more}', 'when': '社交时', 'who': 101, 'lines': [{'text': '一'}], **more}]).get('problems')
        self.assertIn('[3, 1, 720110, 320110]', new(after=720110)[0])
        self.assertEqual((new(condition=[[3, 1, 720110, 320110]]), new(after=720110, condition=[[1, 99, 2]]), new(after=1001)), (None, None, None))

    def test_a_condition_may_name_events_of_the_same_call(self):
        line = {'text': '一', 'options': [{'key': 'yes', 'text': '好'}, {'text': '不'}]}
        made = self.ask('create_events', events=[{'key': 'a', 'title': '甲', 'when': '社交时', 'who': 101, 'lines': [line]}, {'key': 'b', 'title': '乙', 'when': '社交时', 'who': 101, 'lines': [line]},
                                                 {'key': 'c', 'title': '丙', 'when': '社交时', 'who': 101, 'condition': [[3, 1, 'a', 'b'], [3, 2, 'a.yes', 'b.yes'], ['4', '1', 1, 30]], 'lines': [line]}])
        (a, b, c), picks = [e['id'] for e in made['events']], made['optionIds']
        self.assertEqual(self.read('EvtCfg')[str(c)]['condition'], [[3, 1, a, b], [3, 2, picks['a.yes'], picks['b.yes']], [4, 1, 1, 30]])

    # Only `after` and `after_option` took a key; a line that remembers an answer, or an effect that lights up a call, needed a second round of calls.
    def test_everything_in_a_call_may_name_everything_else_in_it(self):
        line, ask = lambda text, **more: {'speaker': '罗晓', 'text': text, **more}, {'speaker': '罗晓', 'text': '去吗：', 'options': [{'key': 'go', 'text': '去看看。', 'lines': [{'text': '走了'}]}, {'text': '不去了', 'effect': [[50, 100, 'call']]}]}
        made = self.ask('create_events', events=[{'key': 'later', 'title': '第二天', 'when': '社交时', 'who': 101, 'after': 'first', 'lines': [line('早'), line('昨天真好', condition=[[3, 2, 'first.去看看']]), line('昨天没去', condition=[[3, 2, {'event': '前一天', 'text': '不去了'}]]), line('走吧', options=[{'text': '还去', 'condition': [[3, 3, 'first.go']]}, {'text': '嗯'}])]},
                                                 {'key': 'first', 'title': '前一天', 'when': '社交时', 'who': 101, 'lines': [ask, line('完')]}, {'key': 'call', 'title': '来电', 'when': '接听来电时', 'who': 101, 'lines': [{'text': '铃响了。'}, line('喂？')]}])
        (later, first, call), go, no, said = [e['id'] for e in made['events']], self.option('去看看。')['id'], self.option('不去了')['id'], {t['content']: t for t in self.read('TalkCfg').values()}
        self.assertEqual((said['早']['check'], [t['check'] for t in said.values() if t['check'] == [[3, 2, no]]], self.option('还去')['precondition']), ([[3, 2, go]], [[[3, 2, no]]], [[3, 3, said['走了']['id']]]))
        self.assertEqual((self.option('不去了')['effect'], self.read('EvtCfg')[str(call)]['condition']), ([[50, 100, call]], [])); self.assertNotIn('没有触发条件', str(made.get('problems')), 'a call that is lit up needs no condition of its own')
        self.assertIn('已选择选项「前一天.去看看。」', json.dumps(self.ask('get_event', event=later), ensure_ascii=False), 'and one reads whose answer it was')
        twice = [{'key': 'a', 'title': '甲', 'when': '社交时', 'who': 101, 'lines': [line('一：', options=[{'text': '绿茶'}, {'text': '红茶'}]), line('烫', condition=[[3, 2, 'a.茶']])]}]
        self.assertIn('“绿茶”', self.refused('create_events', events=twice)); self.assertIn('最多写两项', self.refused('create_events', events=[{**twice[0], 'lines': [line('一')], 'condition': [[3, 1, '前一天', '第二天', '来电']]}]))
        self.assertIn('没有选项“去吧”', self.refused('update_event', event=later, after_option='前一天.去吧')); self.assertIn('用 after', self.refused('update_event', event=later, after_line='前一天'))

    def test_an_answer_is_named_the_same_way_everywhere(self):
        event, lines = self.event({'text': '去吗：', 'options': [{'text': '去'}, {'text': '不去'}]}, {'text': '回来了'}); go, back = [[3, 2, self.option('去')['id']]], next(int(k) for k, t in self.read('TalkCfg').items() if t['content'] == '回来了')
        post = self.ask('save_post', by='罗晓', text='说说', condition=[[3, 2, '天台.去']], comments=[{'by': 102, 'text': '好', 'condition': [[3, 2, '天台.去']]}])['post']; root = self.ask('save_messages', sender='罗晓', messages=['到了吗'], condition=[[3, 30, '天台.回来了']])['root']
        goal = self.ask('save_records', set={'IntentCfg': {'new:g': {'name': '再去', 'condition': [[3, 2, '天台.去']], 'finishTalk': '天台.回来了'}}})['ids']['new:g']
        self.assertEqual((self.read('KZoneContentCfg')[str(post)]['cond'], next(iter(self.read('KZoneCommentCfg').values()))['condition'], self.read('PhoneMsgCfg')[str(root)]['cond'], self.read('IntentCfg')[str(goal)]['condition']), (go, go, [[3, 30, back]], go))
        new = self.ask('add_lines', event=event, lines=[{'text': '那天的风', 'condition': [[3, 2, '天台.去']]}, {'text': '完'}])['lineIds'][0]; self.assertEqual(self.talk(back)['check'], go)
        self.ask('edit_line', talk_id=new, condition=[[3, -2, '天台.不去']]); self.assertEqual(self.talk(back)['check'], [[3, -2, self.option('不去')['id']]])
        self.assertEqual([(i['row'], bool(i['problems'])) for i in self.ask('explain_commands', kind='condition', rows=[[3, 2, '天台.去'], [3, 1, '没有的']])['items']], [(go[0], False), ([3, 1, '没有的'], True)])
        self.assertEqual(self.ask('update_event', event=event, add_condition=[7, 1, '罗晓', 20])['condition'], ['「罗晓」的好感达到 20'], 'one condition without the outer brackets')
        draft = self.ask('suggest_staging', draft={'title': '下一章', 'when': '社交时', 'who': '罗晓', 'lines': [{'speaker': '罗晓', 'text': '嗯', 'condition': [[3, 2, 'a.go']], 'options': [{'text': '好', 'next_event': 'c'}, {'text': '不'}]}]})['lines'][0]
        self.assertEqual((draft['condition'], draft['options'][0]['next_event']), ([[3, 2, 'a.go']], 'c'), 'what has no number yet comes back as it was written')

    # An option that led to a call made an event of it that plays at once, and nobody was told.
    def test_what_an_option_brings_up_keeps_the_trigger_that_was_asked_for(self):
        line, ask = {'text': '一'}, lambda to: [{'text': '去吗：', 'options': [{'text': '去', 'next_event': to}, {'text': '不去'}]}]
        made = self.ask('create_events', events=[{'key': 'a', 'title': '甲', 'when': '社交时', 'who': 101, 'lines': ask('c')}, {'key': 'c', 'title': '来电', 'when': '接听来电时', 'who': 101, 'lines': [line]}])
        row = self.read('EvtCfg')[str(made['events'][1]['id'])]; self.assertEqual((row['type'], row['condition']), (71, [[3, 2, self.option('去')['id']]])); self.assertIn('保留触发时机“接听来电时”', ' '.join(made['notes']))
        made_ = self.ask('create_events', events=[{'key': 'x', 'title': '丙', 'when': '社交时', 'who': 101, 'lines': [{'text': '灯灭了', 'effect': [[50, 100, 'y'], [50, 100, 'z']]}, {'text': '完'}]}, {'key': 'y', 'title': '丁', 'when': '由其他剧情引出', 'lines': [line]}, {'key': 'z', 'title': '戊', 'when': '必选事件按钮', 'time': '高三', 'lines': [line]}])
        dark = next(int(k) for k, t in self.read('TalkCfg').items() if t['content'] == '灯灭了'); self.assertEqual(self.read('EvtCfg')[str(made_['events'][1]['id'])]['condition'], [[3, 3, dark]], 'the queue looks at the condition once more: without one nothing would be played'); self.assertIn('“戊”由其他剧情的效果引出', ' '.join(made_['notes']))
        other, _ = self.event(line, title='乙'); got = self.ask('set_options', talk_id=made['events'][0]['lineIds'][0], options=[{'text': '改天', 'next_event': '乙'}])
        self.assertEqual(self.read('EvtCfg')[str(other)]['type'], 0); self.assertIn('原为“社交时”', ' '.join(got['notes']))

    def test_one_event_of_a_call_may_be_a_copy_of_another_one(self):
        made = self.ask('create_events', events=[{'key': 'f', 'title': '合唱（女）', 'copy_of': 'm', 'gender': '女', 'replace': {'他': '她'}}, {'key': 'm', 'title': '合唱', 'when': '社交时', 'who': 101, 'gender': '男', 'time': '初二', 'then': 'x', 'lines': [{'text': '他来了。'}, {'text': '他笑了。', 'condition': [[3, 1, 1001]]}, {'text': '完'}]}, {'key': 'x', 'title': '后来', 'when': '由其他剧情引出', 'lines': [{'text': '后来'}]}])['events']
        hers, his, then = [e['id'] for e in made]; self.assertEqual((self.played(hers), [self.read('EvtCfg')[str(e)]['condition'] for e in (hers, his, then)]), ([w.replace('他', '她') for w in self.played(his)], [[[1, 12, 0, 8], [1, 99, 2]], [[1, 12, 0, 8], [1, 99, 1]], [[3, 1, hers, his]]]))
        self.assertEqual([t['content'] for t in self.read('TalkCfg').values() if t['check'] == [[3, 1, 1001]]], ['他来了。', '她来了。'], 'the condition of a line goes with it')
        self.assertIn('互相复制', self.refused('create_events', events=[{'key': 'a', 'title': '甲', 'copy_of': 'b'}, {'key': 'b', 'title': '乙', 'copy_of': 'a'}]))

    def test_an_original_event_comes_back_completely(self):
        self.ask('adopt_original', event_id=1001)
        self.ask('edit_line', talk_id=1001002, text='改过的问候')
        self.ask('delete_event', event_id=1001)
        self.assertEqual([line['text'] for line in self.ask('get_event', event=1001)['lines']], ['新学期开始了。', '你好呀。', '以后多关照。'])


class Stage(Tools):
    def test_people_come_back_after_the_background_changes(self):
        event, lines = self.event({'speaker': '罗晓', 'text': '一', 'background': 202011}, {'speaker': '主角', 'text': '二'}, {'text': '后来。', 'background': 202172}, {'speaker': '罗晓', 'text': '三'}, {'speaker': '主角', 'text': '四', 'background': '黑屏'})
        seen = [line['onStage'] for line in self.ask('play_event', event=event)['lines']]
        both = {'罗晓': '右', '白雨': '左'}
        self.assertEqual(seen, [both, both, {}, both, {'白雨': '左'}])
        self.assertEqual([self.talk(i)['roles'] for i in lines[1:3]], [[], []], 'nobody moves without a reason')

    def test_a_line_that_changes_the_scene_takes_people_in_again(self):
        event, lines = self.event({'speaker': '罗晓', 'text': '一', 'background': 202011}, {'speaker': '主角', 'text': '二'}, {'text': '后来。', 'background': 202172})
        self.ask('edit_line', talk_id=lines[2], cast={'罗晓': '右'})
        self.assertEqual(self.ask('play_event', event=event)['lines'][2]['onStage'], {'罗晓': '右'})
        self.assertIn('不必再登场', str(self.ask('edit_line', talk_id=lines[1], cast={'罗晓': '右'})))

    def test_somebody_who_stands_there_does_not_enter_again(self):
        event, lines = self.event({'speaker': '罗晓', 'text': '一', 'enter': '右'}, {'speaker': '罗晓', 'text': '二', 'enter': '右', 'expression': '害羞'}, {'speaker': '罗晓', 'text': '三', 'enter': '左'}, {'speaker': '罗晓', 'text': '再见', 'exit': ['罗晓']}, {'speaker': '罗晓', 'text': '忘了东西'})
        entries = [[a[3] for a in self.talk(i)['roles'] if a[1] == ENTRY] for i in lines]
        self.assertEqual(entries, [[2], [], [1], [], [2]])
        new = self.ask('add_lines', event=event, after=lines[1], lines=[{'speaker': '罗晓', 'text': '插入', 'enter': '右'}])['lineIds'][0]
        self.assertEqual(self.talk(new)['roles'], [])

    def test_the_narrator_lights_whoever_is_described(self):
        _, lines = self.event({'speaker': '罗晓', 'text': '一'}, {'text': '晓晓看向窗外。'}, {'text': '天黑了。'})
        self.assertEqual([self.talk(i)['highlights'] for i in lines], [[], [101], []])

    # _stand takes every background for a new one. In the game nothing changes, so both fade in again and the left one turns round each time.
    def test_the_same_background_again_moves_nobody(self):
        _, lines = self.event(*({'speaker': who, 'text': 'x', 'background': 202011} for who in ('罗晓', '主角', '罗晓')))
        self.assertEqual([self.codes(i) for i in lines[1:]], [[], []])

    # The new speaker of a line with movements stays invisible; the rehearsal says so, the tool does not.
    def test_a_new_speaker_is_on_stage(self):
        event, (line,) = self.event({'speaker': '罗晓', 'text': '一'})
        self.ask('edit_line', talk_id=line, speaker='梁超')
        self.assertIn('梁超', self.ask('play_event', event=event)['lines'][0]['onStage'])

    # The entrance is added after the exit was dropped because nobody was there yet.
    def test_somebody_who_says_one_thing_and_leaves_is_gone(self):
        event, _ = self.event({'speaker': '梁超', 'text': '借过！', 'exit': ['梁超']}, {'text': '走廊又安静了。'})
        self.assertEqual(self.ask('play_event', event=event)['lines'][1]['onStage'], {})

    # [4015, [4015, 300]]: a list inside a list of numbers. edit_line writes it correctly.
    def test_a_cg_is_written_the_way_the_game_reads_it(self):
        _, (first, last) = self.event({'text': '一', 'cg': '千手观音'}, {'text': '二', 'cg': 'end'})
        self.assertEqual((self.talk(first)['screenEffect'], self.talk(last)['screenEffect']), ([4015, 300], [4017]))

    # The editor offers a person's own pictures only (expressions.js); the tools list and accept all twenty-one.
    def test_an_expression_the_person_does_not_have_is_not_accepted(self):
        self.write('PersonCfg', rows({'id': 1300001, 'name': '小满', 'init': [2], 'url': ['Mods\\x\\a.png'], 'url2': ['Mods\\x\\a.png'], 'l2d': [], 'l2d2': []}))
        self.write('ModFaceCfg', rows(*({'id': 1300001000 + n, 'name': name, 'icon': 'Mods\\x\\a.png', 'icon_xx': 'Mods\\x\\a.png'} for n, name in ((0, '默认'), (1, '高兴')))))
        self.event({'speaker': '小满', 'text': '一', 'expression': '高兴'})
        self.assertEqual([f['name'] for f in self.ask('list_assets', kind='expressions', person='小满')['items']], ['默认', '高兴'])
        # One line is turned away with what there is. A chapter is not, over a face: it is written with the one that comes closest, and says so.
        made = self.ask('create_events', events=[{'title': 'x', 'when': '社交时', 'who': '小满', 'lines': [{'speaker': '小满', 'text': t, 'expression': f} for t, f in (('一', '开心'), ('二', '咆哮'), ('三', '开心'))]}])
        said = ' '.join(made['notes']); self.assertEqual([[a[2] for a in self.talk(t)['roles'] if a[1] == 3000] for t in made['events'][0]['lineIds']], [[1], [0], [1]])
        self.assertIn('“开心”用“高兴”（2 句）', said); self.assertIn('“咆哮”用“默认”', said); self.assertIn('高兴', self.refused('edit_line', talk_id=made['events'][0]['lineIds'][1], expression='咆哮'))

    def test_music_runs_until_the_next_piece_and_can_be_taken_away(self):
        _, lines = self.event({'text': '一', 'music': '微醺'}, {'text': '二'}, {'text': '三', 'music': 10}, {'text': '四', 'sound': '铃声'})
        ranges = lambda: [(g['audioId'], g['talkIds']) for g in self.side('audio-cues.json')['bgm']]
        self.assertEqual(ranges(), [(9, lines[:2]), (10, lines[2:])])
        self.ask('set_music', line_ids=lines[1:3], music='微醺', replace=True)
        self.assertEqual([self.talk(i).get('audio') for i in lines], [9, 0, 0, 10], 'one piece goes on over two stretches')
        self.assertIn('没有开始新的音乐', self.refused('set_music', line_ids=lines[1:2], replace=True))
        self.ask('set_music', line_ids=lines[:1], replace=True)
        self.assertEqual((ranges(), [self.talk(i).get('audio') for i in lines]), ([(10, lines[3:])], [0, 0, 0, 10]))

    # list_assets(kind="sounds") offers 雨声, the save route does not take it for a sound, and from then on no sound or music of the mod is written any more.
    def test_one_unusable_sound_does_not_silence_the_mod(self):
        for given in ({'sound': '雨声'}, {'sound': 9}, {'music': 50}):
            self.call('create_events', {'events': [{'title': 'x', 'when': '社交时', 'who': 101, 'lines': [{'text': 'x', **given}]}]})
        _, (line,) = self.event({'text': '一', 'music': '微醺'})
        self.assertEqual(self.talk(line)['audio'], 9)

    # [1163, 3, 50, 1] is how the editor writes a sound; it is not in the list of effects, so the AI is told to repair it.
    def test_a_sound_is_no_mistake(self):
        self.event({'text': '一', 'music': '微醺', 'sound': '铃声'})
        self.assertEqual(self.ask('check_mod')['problems'], [])


class Choices(Tools):
    STORY = ({'text': '起风了。'}, {'speaker': '主角', 'text': '要陪她吗：', 'options': [{'text': '陪她', 'lines': [{'speaker': '罗晓', 'text': '真好。'}, {'speaker': '罗晓', 'text': '走吧。'}]}, {'text': '回家', 'lines': [{'speaker': '罗晓', 'text': '好吧。'}]}, {'text': '不说话'}]}, {'text': '天黑了。'})

    @unittest.skipUnless(NODE, 'needs node')
    def test_branches_open_in_the_editor_the_way_they_were_written(self):
        event, (_, choice, one, two, home, end) = self.event(*self.STORY)
        found = self.editor('''return {options:B.choices(doc.talks[%d]).map(o=>{const d=B.describe(doc,folders,%d,o);return [d.option.content,d.managed,d.talkIds,d.folder?.continuation?.talkId,d.shared]}),
            dropped:Object.keys(folders).length-Object.keys(B.cleanup(doc,folders)).length,ending:B.ending(doc.talks[%d])}''' % (choice, choice, end))
        self.assertEqual(found, {'options': [['陪她', True, [one, two], end, False], ['回家', True, [home], end, False], ['不说话', False, [], None, False]], 'dropped': 0, 'ending': 1})
        self.ask('add_lines', event=event, after=one, lines=[{'speaker': '罗晓', 'text': '等等。'}])
        self.ask('delete_lines', talk_ids=[home])
        script = 'const f=Object.values(folders).find(f=>doc.options[f.optionId].content==="%s");T.insert(doc,folders,f,{id:1,content:"作者写的"});return [doc.options[f.optionId].talkId,f.talkIds,doc.talks[1].nextTalk]'
        self.assertEqual([self.editor(script % name) for name in ('陪她', '回家')], [[[one], [one, event * 1000 + 7, two, 1], [end]], [[1], [1], [end]]], 'the author goes on where the tool stopped')

    @unittest.skipUnless(NODE, 'needs node')
    def test_a_check_opens_in_the_editor_as_a_branch(self):
        _, (one, two, three) = self.event({'text': '一'}, {'text': '二'}, {'text': '三'})
        self.assertIn('next_if_failed', self.refused('edit_line', talk_id=one, check=CHECK))
        self.ask('edit_line', talk_id=one, check=CHECK, next_if_failed=three)
        found = self.editor('let n=1;T.addCondition(doc,folders,%d,()=>n++);const f=Object.values(folders)[0];return [doc.talks[f.routerId].check,f.continuation.targets,f.baseNext,B.conditionKeys(doc,folders).size]' % one)
        self.assertEqual(found, [CHECK, [two], [three], 2])

    # Lines of the second option get the numbers of the first one's: “真好。” is gone, both options lead to “好吧。”.
    def test_two_options_may_both_bring_new_lines(self):
        event, (line, _) = self.event({'text': '要陪她吗：'}, {'text': '天黑了。'})
        self.ask('set_options', talk_id=line, options=[{'text': '陪她', 'lines': [{'text': '真好。'}, {'text': '走吧。'}]}, {'text': '回家', 'lines': [{'text': '好吧。'}]}])
        self.assertEqual((self.played(event, 0)[1:], self.played(event, 1)[1:]), (['真好。', '走吧。', '天黑了。'], ['好吧。', '天黑了。']))

    def test_a_choice_can_be_timed_and_show_only_some_options(self):
        event, (line,) = self.event({'text': '快选', 'time_limit': 10, 'max_options': 2, 'options': [{'text': t} for t in '左中右']})
        row = lambda: {k: self.read('TalkCfg')[str(line)].get(k) for k in ('time', 'maxoptions')}
        self.assertEqual(row(), {'time': 10, 'maxoptions': 2})
        self.assertEqual({k: self.ask('get_event', event=event)['lines'][0].get(k) for k in ('time_limit', 'max_options')}, {'time_limit': 10, 'max_options': 2})
        self.ask('edit_line', talk_id=line, time_limit=0)
        self.assertEqual(row(), {'time': 0, 'maxoptions': 2})

    # The number kept for the new option is given to the choice inside it as well: “外” leads back to itself.
    def test_a_new_option_may_bring_a_choice_of_its_own(self):
        event, (line,) = self.event({'text': '选'})
        self.ask('set_options', talk_id=line, options=[{'text': '外', 'lines': [{'text': '再选', 'options': [{'text': '内', 'lines': [{'text': '到了'}]}]}]}])
        self.assertEqual(self.played(event), ['选', '再选', '到了'])

    # Effects, conditions and keys are dealt out in the order of the finished rows, where inner options come first.
    def test_effects_stay_with_their_option_when_a_choice_leads_to_another(self):
        give = lambda n: [[1, 1, 1, n]]
        made = self.ask('create_events', events=[{'key': 'a', 'title': 'x', 'when': '社交时', 'who': 101, 'lines': [{'text': '外', 'options': [{'text': '外一', 'key': 'o', 'effect': give(1), 'lines': [{'text': '内', 'options': [{'text': '内一', 'effect': give(11)}, {'text': '内二', 'effect': give(12)}]}]}, {'text': '外二', 'effect': give(2)}]}]}])
        self.assertEqual({t: self.option(t)['effect'] for t in ('外一', '外二', '内一', '内二')}, {'外一': give(1), '外二': give(2), '内一': give(11), '内二': give(12)})
        self.assertEqual(self.option('外一')['id'], made['optionIds']['a.o'])

    # An outer branch claims the lines of the inner ones, the save complains about that from then on, and the branch “leads on” into itself.
    def test_a_line_belongs_to_one_branch(self):
        made = self.ask('create_events', events=[{'title': 'x', 'when': '社交时', 'who': 101, 'lines': [{'text': '外', 'options': [{'text': '外一', 'lines': [{'text': '内', 'options': [{'text': '内一', 'lines': [{'text': '甲'}]}, {'text': '内二'}]}, {'text': '乙'}]}, {'text': '外二'}]}, {'text': '尾'}]}])
        _, inner, first, last, end = made['events'][0]['lineIds']
        self.assertEqual((self.folded(), made.get('problems')), ({'外一': ([inner, last], end), '内一': ([first], last)}, None))

    # With no second option to compare with, all the rest of the event counts as the branch.
    def test_a_single_option_does_not_swallow_the_main_line(self):
        _, (_, left, end) = self.event({'text': '选', 'options': [{'text': '左', 'lines': [{'text': '左句'}]}]}, {'text': '尾'})
        self.assertEqual(self.folded(), {'左': ([left], end)})

    # Only create_events and add_lines keep the record the editor needs to fold a branch under its option.
    def test_branches_added_later_are_folded_as_well(self):
        _, (line,) = self.event({'text': '选'})
        made = self.ask('set_options', talk_id=line, options=[{'text': '左', 'lines': [{'text': '左句'}]}])
        self.assertEqual(self.folded(), {'左': (made['newLineIds'], None)})

    # The rows are right, the record the editor shows (“随后”) keeps the old destination.
    def test_the_editor_shows_where_a_branch_really_leads(self):
        event, (_, _, one, two, home, end) = self.event(*self.STORY)
        self.ask('edit_line', talk_id=two, next=0)
        new = self.ask('add_lines', event=event, after=home, lines=[{'text': '到家了。'}])['lineIds'][0]
        self.ask('edit_line', talk_id=new, next=one)
        self.assertEqual([leads for _, leads in self.folded().values()], [None, one])

    # fail_lines are checked and then never looked at again. An option without a failed side goes on as if it had succeeded.
    def test_the_words_for_a_failed_check_are_written(self):
        self.event({'text': '试试吗：', 'options': [{'text': '试试', 'check': CHECK, 'lines': [{'text': '成功了。'}], 'fail_lines': [{'text': '失败了。'}]}]}, {'text': '尾'})
        texts = {t['id']: t['content'] for t in self.read('TalkCfg').values()}
        self.assertEqual([texts.get(i) for i in self.option('试试')['talkId2']], ['失败了。'])

    # Unknown words in the lines of set_options and create_external_dialogue are skipped: an empty line, no effect, and “saved”.
    def test_nothing_written_into_an_option_or_a_dialogue_is_dropped(self):
        _, (line,) = self.event({'text': '选'})
        self.refused('set_options', talk_id=line, options=[{'text': '左', 'lines': [{'speaker': '罗晓', 'content': '写错了字段'}]}])
        self.refused('create_external_dialogue', name='外', lines=[{'speaker': '罗晓', 'content': '写错了字段'}])
        self.ask('set_options', talk_id=line, options=[{'text': '左', 'check': CHECK, 'fail_effect': [[1, 1, 1, -1]], 'lines': [{'text': '左句', 'effect': [[20, 1, 101, 5]]}]}])
        self.ask('create_external_dialogue', name='外', lines=[{'text': '外句', 'effect': [[20, 1, 101, 5]], 'screen': '闪白'}])
        found = {t['content']: (t['effect'], t['screenEffect']) for t in self.read('TalkCfg').values()}
        self.assertEqual((found['左句'], found['外句'], self.option('左')['check']), (([[20, 1, 101, 5]], []), ([[20, 1, 101, 5]], [4012, 1]), CHECK))

    # The first instruction to every AI: “写错会被拒绝并给出最接近的写法”. These two save anything.
    def test_conditions_and_effects_are_checked_wherever_they_are_written(self):
        _, (one, two) = self.event({'text': '一'}, {'text': '二'})
        self.refused('edit_line', talk_id=one, effect=[[77, 1, 3]])
        self.refused('edit_line', talk_id=one, check=[[3, 1, 99999]], next_if_failed=two)
        self.refused('set_options', talk_id=one, options=[{'text': '左', 'effect': [[20, 1, 999, 5]]}])

    # “不说话” ended the event before; it still does, while the other two options go on to the new line.
    def test_every_option_goes_on_to_lines_added_at_the_end(self):
        event, _ = self.event(*self.STORY[:2])
        self.ask('add_lines', event=event, lines=[{'text': '天黑了。'}])
        self.assertEqual([self.played(event, n)[-1] for n in range(3)], ['天黑了。'] * 3)

    def test_one_branch_may_end_the_event_while_the_other_goes_on(self):
        event, (ask, stay, go, on) = self.event({'text': '走吗：', 'options': [{'text': '留下', 'lines': [{'text': '留'}]}, {'text': '离开', 'lines': [{'text': '走'}], 'rejoin': False}]}, {'text': '后来'})
        self.assertEqual((self.talk(stay)['nextTalk'], self.talk(go)['nextTalk'], self.talk(go)['option']), ([on], [], [1]))
        self.assertEqual((self.played(event, '留下'), self.played(event, '离开')), (['走吗：', '留', '后来'], ['走吗：', '走']))

    def test_an_option_that_stays_needs_only_its_number(self):
        _, (ask, *_) = self.event({'text': '走吗：', 'options': [{'text': '留下'}, {'text': '离开'}]}, {'text': '后来'})
        keep = [self.option(t)['id'] for t in ('留下', '离开')]
        self.assertEqual(self.ask('set_options', talk_id=ask, options=[{'id': i} for i in keep])['optionIds'], keep)
        self.assertEqual([self.option(t)['id'] for t in ('留下', '离开')], keep)

    def test_a_deleted_line_is_bridged(self):
        event, (first, choice, one, two, home, end) = self.event(*self.STORY)
        self.assertEqual(self.ask('delete_lines', talk_ids=[one, first])['deleted'], [one, first])
        self.assertEqual([self.played(event, n) for n in range(3)], [['要陪她吗：', '走吧。', '天黑了。'], ['要陪她吗：', '好吧。', '天黑了。'], ['要陪她吗：', '天黑了。']])

    # Everything behind the choice is cut off and “saved”; the event ends on its first line.
    def test_deleting_a_choice_does_not_cut_off_the_rest(self):
        event, (first, choice, *_) = self.event(*self.STORY)
        self.call('delete_lines', {'talk_ids': [choice]})
        self.assertEqual(self.played(event)[-1], '天黑了。')

    # Without the shared 确定 on the last line an event queued for the same round never follows; the window takes care of it, delete_lines does not.
    def test_the_new_last_line_closes_the_event(self):
        _, (first, last) = self.event({'text': '一'}, {'text': '二'})
        self.assertEqual(self.talk(last)['option'], [1])
        self.ask('delete_lines', talk_ids=[last])
        self.assertEqual(self.talk(first)['option'], [1])

    def test_a_rehearsal_names_what_a_player_would_stumble_over(self):
        event, (one, two) = self.event({'speaker': '罗晓', 'text': '长' * 20000}, {'text': '二'})
        self.assertEqual(len(self.talk(one)['content']), 20000, 'kept whole')
        self.assertIn('20000 字', ' '.join(self.ask('play_event', event=event)['problems']))
        self.ask('edit_line', talk_id=two, next=one)
        self.assertIn('没有出口', ' '.join(self.ask('play_event', event=event)['problems']))
        self.write('TalkCfg', {**self.read('TalkCfg'), two: {**self.talk(two), 'nextTalk': [5], 'option': []}})
        self.assertIn('5 不存在', ' '.join(self.ask('play_event', event=event)['problems']))

    # The first line has one entry for boys and one for girls; the rehearsal always takes the boys'.
    def test_waiting_for_a_message_asks_for_the_phone_first(self):
        first, _ = self.event({'speaker': '罗晓', 'text': '路上小心。'})
        root = self.ask('save_messages', sender='罗晓', messages=[{'text': '到家了吗'}], condition=[[3, 1, first]])['root']
        made = self.ask('create_events', events=[{'title': '回信以后', 'when': '社交时', 'who': '罗晓', 'condition': [[3, 5, root]], 'lines': [{'speaker': '罗晓', 'text': '你看到了？'}]}])['events'][0]['id']
        rows = self.read('EvtCfg')[str(made)]['condition']
        self.assertEqual((rows[-2:], [101, 1, 46] in self.read('PhoneMsgCfg')[str(root)]['cond']), ([[101, 1, 46], [3, 5, root]], False), 'without a phone the game stops at this question')

    def test_a_rehearsal_reaches_the_failed_side_of_a_check(self):
        event, lines = self.event({'text': '试试：', 'options': [{'text': '解题', 'check': CHECK, 'lines': [{'text': '对了'}], 'fail_lines': [{'text': '错了'}]}]}, {'text': '后来'}, {'text': '再见'})
        self.assertEqual((self.played(event, '解题'), self.played(event, '解题', '失败')), (['试试：', '对了', '后来', '再见'], ['试试：', '错了', '后来', '再见']))
        self.ask('edit_line', talk_id=lines[-2], check=CHECK, next_if_failed=lines[1])
        self.assertEqual(self.played(event, '解题'), ['试试：', '对了', '后来', '再见']); self.assertIn('走不到结尾', ' '.join(self.ask('play_event', event=event, choices=['解题', '失败'])['problems']), 'who has too little for the first check has too little for the second')
        self.ask('edit_line', talk_id=lines[-2], check=[[7, 1, 101, 50]], next_if_failed=lines[1]); self.assertEqual(self.played(event, '解题', '失败', '失败')[:5], ['试试：', '错了', '后来', '对了', '后来'])
        self.assertIn('不会进行判定', self.refused('edit_line', talk_id=lines[-1], check=CHECK, next_if_failed=lines[1]))

    def test_a_rehearsal_plays_one_version_and_says_how_to_see_the_other(self):
        _, first = self.event({'text': '去哪儿？', 'options': [{'text': '海边', 'lines': [{'text': '海边见。'}]}, {'text': '天台', 'lines': [{'text': '天台见。'}]}]}, title='约定'); sea, roof = self.option('海边')['id'], self.option('天台')['id']
        event, _ = self.event({'text': '始'}, *({'text': words, 'condition': rows} for words, rows in (('看海。', [[3, 2, sea]]), ('看星星。', [[3, 2, roof]]), ('听过海边。', [[3, 3, first[1]]]), ('没去天台。', [[3, -2, roof]]), ('初一。', [[1, 12, 0, 7]]), ('初二。', [[1, 12, 0, 8]]), ('五十。', [[7, 1, 101, 50]]), ('不到三十。', [[7, -1, 101, 30]]), ('开。', [[100, 10, 5]]), ('关。', [[100, -10, 5]]))), {'text': '末'}, title='后来')
        self.assertEqual(self.played(event), ['始', '看海。', '听过海边。', '没去天台。', '初一。', '五十。', '开。', '末'])
        got = self.ask('play_event', event=event); off = re.search('“(开关[^”]*未开启)”', got['assumedNote'])[1]; self.assertEqual(self.played(event, '天台', off), ['始', '看星星。', '初一。', '五十。', '关。', '末']); self.assertIn('“天台”', got['assumedNote']); self.assertIn('海边', got['assumed'][0]); self.assertEqual(self.played(event, '约定.天台')[1], '看星星。')
        one, _ = self.event({'text': '甲'}, title='海边那天', after_option=[sea]); two, _ = self.event({'text': '乙'}, title='天台那天', after_option=[roof]); three, _ = self.event({'text': '丙'}, title='雨天'); four, _ = self.event({'text': '丁'}, title='晴天', exclude=[three])
        both, _ = self.event({'text': '始'}, *({'text': t, 'condition': [[3, 1, e]]} for t, e in (('去过海边。', one), ('去过天台。', two), ('下过雨。', three), ('晴过。', four))), title='回想'); self.assertEqual((self.played(both), self.played(both, '失败', '成立', '失败')), (['始', '去过海边。', '下过雨。'], ['始', '去过天台。', '晴过。']), 'what follows on two options, and what shuts each other out')
        later, _ = self.event({'text': '始'}, {'text': '看海。', 'condition': [[3, 2, sea]]}, {'text': '看星星。', 'condition': [[3, 2, roof]]}, title='再后来', after_option=[roof])
        got = self.ask('play_event', event=later); self.assertEqual([l['text'] for l in got['lines']], ['始', '看星星。']); self.assertIn('触发条件矛盾', got['problems'][0]); self.assertIn('不能同时成立', self.refused('play_event', event=later, choices=['海边']))

    def test_a_rehearsal_comes_back_to_a_question_until_somebody_leaves(self):
        event, lines = self.event({'text': '看哪张？', 'background': 'tiantai', 'options': [{'text': '照片一', 'lines': [{'text': '一'}]}, {'text': '照片二', 'lines': [{'text': '二'}]}, {'text': '合上', 'lines': [{'text': '好。'}]}]}, {'text': '末'})
        got = self.ask('set_options', talk_id=lines[0], rejoin_to=lines[0], options=[{'text': t, 'condition': [[3, -2, self.option(t)['id']]]} for t in ('照片一', '照片二')]); self.assertIn('再回到提问的这句', got['also'][0])
        self.assertEqual((self.played(event), self.played(event, '照片二', '合上')), (['看哪张？', '一', '看哪张？', '二', '看哪张？', '好。', '末'], ['看哪张？', '二', '看哪张？', '好。', '末']))
        got = self.ask('play_event', event=event); self.assertEqual((got['problems'], got['lines'][2]['locked']), ([], ['照片一'])); self.assertTrue(self.ask('check_mod')['ok'])
        self.ask('set_options', talk_id=lines[0], options=[{'text': '照片三', 'lines': [{'text': '三'}]}]); self.assertEqual(self.played(event, '照片三', '合上'), ['看哪张？', '三', '看哪张？', '好。', '末'], 'a new one comes back like the others')
        self.ask('set_options', talk_id=lines[0], options=[{'text': '合上', 'condition': [[3, 2, self.option('照片三')['id']]]}, {'text': '照片三', 'condition': [[3, 2, self.option('合上')['id']]]}]); self.assertIn('都不能选', self.ask('play_event', event=event)['problems'][0])

    def test_a_branch_comes_back_from_its_own_last_line(self):
        event, lines = self.event({'text': '问', 'options': [{'text': t, 'lines': [{'text': t + '一'}, {'text': t + '二'}]} for t in '甲乙']}, {'text': '主一'}, {'text': '主二'})
        got = self.ask('set_options', talk_id=lines[0], rejoin_to=lines[0], options=[{'text': '甲', 'rejoin': True}]); self.assertIn('“甲二”', got['also'][0]); self.assertEqual((self.talk(lines[2])['nextTalk'], self.talk(lines[-1])['nextTalk']), ([lines[0]], []))
        self.ask('set_options', talk_id=lines[0], rejoin_to=lines[-1], options=[{'text': '乙'}]); self.assertEqual(self.played(event, '乙'), ['问', '乙一', '乙二', '主二'])
        event, lines = self.event({'text': '问', 'options': [{'text': '丙', 'lines': [{'text': '丙一'}]}, {'text': '丁', 'lines': [{'text': '丁一'}]}]}); self.assertIn('rejoin_to', self.refused('set_options', talk_id=lines[0], options=[{'text': '丙', 'rejoin': True}]))

    def test_an_option_begins_a_game_that_is_won_or_lost(self):
        gift, less = [[20, 1, 101, 5]], [[20, 1, 101, -3]]
        event, lines = self.event({'text': '他们拦住了去路。', 'options': [{'text': '保护自己', 'minigame': '打架', 'effect': gift, 'fail_effect': less, 'lines': [{'text': '赢了。'}], 'fail_lines': [{'text': '输了。'}]}, {'text': '跑', 'lines': [{'text': '跑掉了。'}]}]}, {'text': '末'})
        row = self.option('保护自己'); self.assertEqual((row['miniGame'], row['effect'], row['effect2'], row['talkId'], row['talkId2']), ([21, 1, 6], [], [], [lines[1]], [lines[2]])); self.assertEqual([self.talk(t)['effect'] for t in lines[1:3]], [gift, less], 'the game would give both before anybody has played')
        self.assertEqual((self.played(event, '保护'), self.played(event, '保护', '失败')), (['他们拦住了去路。', '赢了。', '末'], ['他们拦住了去路。', '输了。', '末'])); self.assertIn('胜利接 goto', json.dumps(self.ask('get_event', event=event), ensure_ascii=False))
        got = self.ask('set_options', talk_id=lines[0], options=[{'text': '跑', 'minigame': {'game': '跑步'}}]); self.assertIn('失败后直接接到', ' '.join(got['notes'])); self.assertEqual((self.option('跑')['miniGame'], self.option('跑')['talkId2']), ([27], [lines[-1]]))
        self.ask('set_options', talk_id=lines[0], options=[{'text': '跑', 'fail_lines': [{'text': '摔倒了。'}]}]); self.assertEqual(self.played(event, '跑', '失败'), ['他们拦住了去路。', '摔倒了。', '末'])
        self.assertIn('可写', self.refused('set_options', talk_id=lines[0], options=[{'text': '跑', 'minigame': '下棋'}])); self.assertIn('fail_lines', self.refused('create_events', events=[{'title': 'x', 'when': '社交时', 'who': 101, 'lines': [{'text': '来', 'options': [{'text': '打', 'minigame': '打架', 'lines': [{'text': '赢'}]}]}]}]))

    def test_a_rehearsal_for_a_girl_starts_with_her_line(self):
        event, (his, both) = self.event({'text': '他来了。'}, {'text': '门开了。'})
        hers = event * 1000 + 3
        self.write('TalkCfg', {**self.read('TalkCfg'), hers: {**self.talk(his), 'id': hers, 'content': '她来了。'}})
        self.write('EvtCfg', {event: {**self.read('EvtCfg')[str(event)], 'talkId': [his, hers]}})
        self.assertEqual(self.played(event, gender='女'), ['她来了。', '门开了。'])


class Lines(Tools):
    """A change to one line: everything around it looks and works as before, and the answer says what else was changed."""
    HIS, HERS = [[1, 99, 1]], [[1, 99, 2]]

    def stage(self, event, *choices, **more):
        """[(words, who is to be seen and how)] on one way through the event."""
        return [(l['text'], l['onStage']) for l in self.ask('play_event', event=event, choices=list(choices), **more)['lines']]

    def story(self, *more):
        """Two on the stage before a picture, a third comes in with a present, somebody else waits for that."""
        event, lines = self.event({'text': '一', 'background': 'tiantai', 'cast': {'主角': '左', '罗晓': '右'}}, {'text': '门开了。', 'cast': {'梁超': '中'}, 'effect': [[60, 1, 5133, 1]]}, {'speaker': '梁超', 'text': '送你。', 'expression': '高兴'}, {'speaker': '罗晓', 'text': '谢谢。', 'expression': '害羞'}, *more)
        return event, lines

    def test_a_deleted_line_hands_on_whoever_came_in_what_was_given_and_who_waits(self):
        event, lines = self.story(); later, _ = self.event({'text': '后来。'}, title='后来', condition=[[3, 3, lines[1]]])
        got = self.ask('delete_lines', talk_ids=[lines[1]])
        self.assertEqual(self.stage(event)[1], ('送你。', {'白雨': '左', '罗晓': '右', '梁超': '中（高兴）'})); self.assertEqual(self.talk(lines[2])['effect'], [[60, 1, 5133, 1]])
        self.assertEqual(self.read('EvtCfg')[str(later)]['condition'], [[3, 3, lines[2]]]); self.assertIn('“后来”', ''.join(got['also'])); self.assertNotIn('problems', got)
        self.ask('delete_lines', talk_ids=[lines[0]])
        self.assertEqual((self.talk(lines[2])['bg'], self.stage(event)[0][1]), (202172, {'白雨': '左', '罗晓': '右', '梁超': '中（高兴）'}), 'the picture and the people of the first line as well')
        self.assertIn([0, 3007, 0], self.talk(lines[2])['roles'], 'whoever stands on the left looks to the right')

    def test_two_lines_made_one_keep_the_face_the_effect_and_whoever_waits(self):
        event, (one, two, _) = self.event({'speaker': '梁超', 'text': '没事。'}, {'speaker': '梁超', 'text': '真的没事。', 'expression': '高兴', 'effect': [[20, 1, 3, 3]]}, {'text': '末'}); later, _ = self.event({'text': '后来。'}, title='后来', condition=[[3, 3, two]])
        self.ask('edit_line', talk_id=one, text='没事，真的没事。'); self.ask('delete_lines', talk_ids=[two])
        row = self.talk(one); self.assertIn([3, 3000, 1], row['roles']); self.assertEqual((row['effect'], self.read('EvtCfg')[str(later)]['condition']), ([[20, 1, 3, 3]], [[3, 3, one]]))

    def test_an_effect_that_was_carried_over_by_hand_is_not_given_twice(self):
        _, lines = self.story(); self.ask('edit_line', talk_id=lines[2], effect=[[60, 1, 5133, 1]])
        self.assertIn('没有再移过去', self.ask('delete_lines', talk_ids=[lines[1]])['notes'][0]); self.assertEqual(self.talk(lines[2])['effect'], [[60, 1, 5133, 1]])

    def test_a_line_in_front_of_the_first_one_has_its_picture_its_people_and_its_music(self):
        event, (one, two) = self.event({'speaker': '罗晓', 'text': '一', 'background': 'tiantai', 'music': '微醺'}, {'text': '二'})
        new, = self.ask('add_lines', event=event, after=0, lines=[{'text': '第二天。'}])['lineIds']
        self.assertEqual((self.played(event), self.talk(new)['bg'], [self.talk(i).get('audio') for i in (new, one, two)]), (['第二天。', '一', '二'], 202172, [9, 0, 0]))
        self.assertEqual([s for _, s in self.stage(event)], [{'罗晓': '右'}] * 3)

    def test_lines_move_with_everything_on_them_and_a_question_with_its_branches(self):
        event, lines = self.story({'text': '收下吗：', 'options': [{'text': '好', 'lines': [{'text': '甲'}]}, {'text': '不', 'lines': [{'text': '乙'}]}]}, {'text': '末'})
        self.ask('add_lines', event=event, before=lines[2], move=[lines[3]]); self.assertEqual(self.played(event, '好'), ['一', '门开了。', '谢谢。', '送你。', '收下吗：', '甲', '末'])
        self.assertIn([101, 3000, 4], self.talk(lines[3])['roles'])
        self.ask('add_lines', event=event, after=lines[0], move=[lines[4]]); self.assertEqual((self.played(event, '好'), self.played(event, '不')), (['一', '收下吗：', '甲', '门开了。', '谢谢。', '送你。', '末'], ['一', '收下吗：', '乙', '门开了。', '谢谢。', '送你。', '末']))
        self.assertEqual({k: v[1] for k, v in self.folded().items()}, {'好': lines[1], '不': lines[1]})
        self.ask('add_lines', event=event, after=lines[1], move=[lines[0]]); self.assertEqual((self.played(event)[0], self.talk(lines[4])['bg'], self.stage(event)[0][1]), ('收下吗：', 202172, {'白雨': '左', '罗晓': '右'}), 'the scene stays when its first line moves')
        self.assertTrue(self.ask('check_mod')['ok']); self.assertIn('选项', self.refused('add_lines', event=event, after=lines[4], lines=[{'text': '不行'}]))

    def test_lines_behind_a_fork_are_for_both_protagonists(self):
        event, (ask, his, hers, _) = self.event({'text': '问'}, {'text': '他答'}, {'text': '她答'}, {'text': '末'})
        self.ask('edit_line', talk_id=ask, check=self.HIS, next_if_failed=hers); self.ask('edit_line', talk_id=his, next=hers + 1)
        self.ask('add_lines', event=event, after=ask, lines=[{'text': '停了停。'}])
        self.assertEqual((self.played(event), self.played(event, gender='女')), (['问', '停了停。', '他答', '末'], ['问', '停了停。', '她答', '末']))
        self.assertIn('只有男主角', self.ask('add_lines', event=event, after=his, lines=[{'text': '他笑了。'}])['problems'][0])

    def test_a_line_may_be_for_one_protagonist_or_come_under_a_condition(self):
        event, (one, two, three) = self.event({'text': '一'}, {'speaker': '罗晓', 'text': '兄弟。', 'expression': '高兴'}, {'text': '三'})
        self.ask('edit_line', talk_id=two, gender='女', text='{3}。')
        self.assertEqual((self.played(event), self.played(event, gender='女')), (['一', '兄弟。', '三'], ['一', '{3}。', '三'])); self.assertEqual(self.stage(event, gender='女')[1][1], {'罗晓': '右（高兴）'})
        new, = self.ask('add_lines', event=event, after=one, lines=[{'text': '有好感才有。', 'condition': [[7, 1, '罗晓', 50]]}])['lineIds']
        self.assertEqual([(l['id'], l.get('onlyIf')) for l in self.ask('get_event', event=event)['lines']][:3], [(one, None), (new, '「罗晓」的好感达到 50'), (two, '男主角')])
        self.assertEqual((self.played(event), self.played(event, '失败')), (['一', '有好感才有。', '兄弟。', '三'], ['一', '兄弟。', '三']))
        self.ask('edit_line', talk_id=new, condition='无'); self.assertEqual(self.played(event, '失败')[:2], ['一', '有好感才有。'])
        event, _ = self.event({'text': '他', 'gender': '男'}, {'text': '她', 'gender': '女'}, {'text': '末', 'options': [{'text': '好'}]}, {'text': '只有他', 'gender': '男'}, {'text': '完'})
        self.assertEqual((self.played(event), self.played(event, gender='女')), (['他', '末', '只有他', '完'], ['她', '末', '完'])); self.assertTrue(self.ask('check_mod')['ok'])

    def test_whoever_says_a_line_now_makes_its_face_and_the_former_speaker_comes_in_when_needed(self):
        event, lines = self.event({'text': '一', 'background': 'tiantai', 'cast': {'罗晓': '右'}}, {'speaker': '梁超', 'text': '借过！', 'enter': '左', 'expression': '高兴', 'displayName': '？？？', 'actions': [['梁超', '跳跃']]}, {'text': '静。'}, {'speaker': '梁超', 'text': '我来了。', 'expression': '认真'})
        got = self.ask('edit_line', talk_id=lines[1], speaker='罗晓'); self.assertIn('？？？', got['replaced'][0])
        self.assertEqual((self.codes(lines[1]), self.talk(lines[1])['roleName']), ([(101, 3000), (101, 3001)], None))
        self.assertEqual([s for _, s in self.stage(event)], [{'罗晓': '右'}, {'罗晓': '右（高兴）'}, {'罗晓': '右（高兴）'}, {'罗晓': '右（高兴）', '梁超': '左（认真）'}])
        self.ask('edit_line', talk_id=lines[2], speaker=['罗晓', '梁超']); self.assertEqual((self.talk(lines[2])['roleIds'], self.ask('get_event', event=event)['lines'][2]['speaker']), ([101, 3], '罗晓、梁超'))

    def test_an_entrance_that_is_taken_back_stays_away_and_the_answer_says_what_that_means(self):
        event, lines = self.event({'text': '一', 'background': 'tiantai'}, {'speaker': '梁超', 'text': '借过！', 'enter': '左'}, {'speaker': '罗晓', 'text': '怎么了？', 'enter': '右'}, {'speaker': '梁超', 'text': '没事。', 'expression': '高兴'}, {'text': '梁超走远了。'})
        self.ask('edit_line', talk_id=lines[1], speaker='罗晓'); self.assertIn((3, 1002), self.codes(lines[3]), 'he comes in where he is needed')
        got = self.ask('edit_line', talk_id=lines[3], cast={'梁超': '无'}); self.assertEqual((self.codes(lines[3]), self.codes(lines[4])), ([(3, 3000)], [])); self.assertIn('直接出现在台上', ' '.join(got['notes']))
        self.ask('edit_line', talk_id=lines[2], cast={'梁超': '中'}); self.assertTrue(self.ask('check_mod')['ok'])

    def test_every_movement_takes_a_side_the_same_way(self):
        event, (one, two) = self.event({'speaker': '罗晓', 'text': '一', 'enter': '左'}, {'speaker': '罗晓', 'text': '二'})
        for said, written in ((['滑入', '左'], [101, 1001, 1, 1, 0]), (['滑出', '左'], [101, 2001, 1, 0]), (['滑出', '右', .5], [101, 2001, 2, .5]), (['退场', '右'], [101, 2001, 2, 0]), (['移动', '左'], [101, 3004, -200, 0]), (['移动', '右', 80], [101, 3004, 80, 0]), (['垂直移动', '下'], [101, 3008, -100, 0]), (['转身', '左'], [101, 3005, 0]), (['跳跃', '两次'], [101, 3001, 2, 0, 0]), (['滑入', '中', '右'], [101, 1001, 1, 3, 0, 2])):
            with self.subTest(said):
                self.ask('edit_line', talk_id=two, actions='无', exit='无', enter='无'); self.ask('edit_line', talk_id=two, actions=[['罗晓', *said]]); self.assertIn(written, self.talk(two)['roles'])
        self.assertIn('滑动退场（向左）', json.dumps(self.ask('edit_line', talk_id=two, actions=[['罗晓', '滑出', '左']])['now'], ensure_ascii=False)); self.assertEqual(self.codes(two).count((101, 2001)), 1); self.ask('edit_line', talk_id=two, exit='罗晓'); self.assertEqual([c for c in self.codes(two) if c[1] in (2001, 2002)], [(101, 2001)])
        self.ask('edit_line', talk_id=two, exit={'罗晓': '右'}); self.assertEqual([a for a in self.talk(two)['roles'] if a[1] in (2001, 2002)], [[101, 2001, 2, 0]]); self.assertIn('“左”或“右”', self.refused('edit_line', talk_id=two, exit={'罗晓': '上'}))
        self.assertIn('已经面向右侧', self.ask('edit_line', talk_id=two, actions=[['罗晓', '转身', '右']])['notes'][0]); self.assertIn('可写时长秒数', self.refused('edit_line', talk_id=two, actions=[['罗晓', '摇晃', '左']]))

    # The game has one movement for a jump, a nod and a bow: somebody sinks and comes up again.
    def test_a_bow_and_a_nod_are_called_what_they_are(self):
        move = lambda *what: {'actions': [['罗晓', *what]]}
        event, lines = self.event({'speaker': '罗晓', 'text': '大家好。', 'background': 202172}, {'text': '罗晓深深地鞠了一躬。', **move('跳跃')}, {'speaker': '罗晓', 'text': '（点头）就这样。', **move('跳跃')}, {'speaker': '罗晓', 'text': '谢谢大家！', **move('鞠躬')},
                                  {'speaker': '罗晓', 'text': '是的。', **move('点头')}, {'speaker': '罗晓', 'text': '还记得那次鞠躬吗？', **move('跳跃', 2)})
        names = ['罗晓 鞠躬', '罗晓 点头', '罗晓 鞠躬', '罗晓 点头', '罗晓 跳跃']
        self.assertEqual([[m for m in line['moves'] if '罗晓' in m] for line in self.ask('play_event', event=event)['lines'][1:]], [[n] for n in names], 'what somebody only speaks of is not done')
        self.assertEqual([next(m for m in line['stage'] if '罗晓' in m) for line in self.ask('get_event', event=event)['lines'][1:]], names)
        self.assertEqual([next(a for a in self.talk(i)['roles'] if a[1] == 3001) for i in lines[3:]], [[101, 3001, 1, 0, 15], [101, 3001, 1, 0, 1], [101, 3001, 2]])
        import stage_picture, studio_stage
        author = self.handler.studio
        frames = stage_picture.frames(author, self.project.id, author._load(self.project.id)[1], event)
        self.assertEqual([c['how'] for f in frames for c in f['changes'] if c['what'] == '跳跃'], ['鞠躬', '点头', '鞠躬', '点头', '跳跃 2 次'])
        self.assertEqual(studio_stage.bob(author, author._load(self.project.id)[1], [101, 3001, 1, 0, 15], TALKS['1001002']), '跳跃', 'in the original so deep a one is a start')

    def test_an_entrance_that_was_written_is_kept_where_ways_meet(self):
        event, lines = self.event({'speaker': '罗晓', 'text': '一', 'enter': '右'}, {'text': '问', 'options': [{'text': '甲', 'lines': [{'speaker': '罗晓', 'text': '走了。', 'exit': True}]}, {'text': '乙'}]}, {'speaker': '罗晓', 'text': '我回来了。', 'enter': '右', 'expression': '高兴'})
        self.assertIn((101, 1002), self.codes(lines[-1])); self.assertEqual([s for _, s in self.stage(event, '甲')][-1], {'罗晓': '右（高兴）'})

    def test_a_stretch_of_lines_goes_to_another_event_with_all_that_hangs_on_it(self):
        a, one = self.event({'text': '放学。', 'background': 'jiaoshi', 'cast': {'主角': '右'}}, {'speaker': '罗晓', 'text': '等等我。', 'enter': '左'}, {'speaker': '罗晓', 'text': '送你。', 'effect': [[60, 1, 5133, 1]], 'sound': '铃声'}, {'speaker': '罗晓', 'text': '收下吗？', 'options': [{'text': '收下', 'effect': [[20, 1, 101, 5]], 'lines': [{'speaker': '主角', 'text': '谢谢。', 'expression': '高兴'}]}, {'text': '不用'}]}, {'text': '天黑了。'}, title='放学')
        b, two = self.event({'text': '风很大。', 'background': 'tiantai', 'cast': {'主角': '左'}}, {'text': '门开了。'}, {'text': '起风了。'}, title='天台上', after=[a])
        yes = self.option('收下')['id']; later, _ = self.event({'text': '后来。'}, {'text': '还留着。', 'condition': [[3, 3, one[2]]]}, title='很久以后', condition=[[3, 2, yes]]); post = self.ask('save_post', by='罗晓', text='送出去了。', condition=[[3, 2, yes]])['post']; text = self.ask('save_messages', sender='罗晓', messages=['好用吗？'], condition=[[3, 3, one[2]]])['root']
        got = self.ask('add_lines', after=two[1], move={'from': one[2], 'to': one[3]}); new, yes = got['lineIds'], self.option('收下')['id']
        self.assertEqual((self.played(b, '收下'), self.played(b, '不用'), self.played(a)), (['风很大。', '门开了。', '送你。', '收下吗？', '谢谢。', '起风了。'], ['风很大。', '门开了。', '送你。', '收下吗？', '起风了。'], ['放学。', '等等我。', '天黑了。']))
        self.assertEqual((new[0] // 1000, yes // 100, self.talk(new[0])['effect'], [e['audioId'] for e in self.side('audio-cues.json')['sfx'][str(new[0])]]), (b, b, [[60, 1, 5133, 1]], [50])); self.assertNotIn(str(one[2]), self.read('TalkCfg'))
        self.assertEqual((self.read('EvtCfg')[str(later)]['condition'], self.read('KZoneContentCfg')[str(post)]['cond'], self.read('PhoneMsgCfg')[str(text)]['cond']), ([[3, 2, yes]], [[3, 2, yes]], [[3, 3, new[0]]])); self.assertIn([[3, 3, new[0]]], [r.get('check') for r in self.read('TalkCfg').values()])
        self.assertEqual([s for _, s in self.stage(b, '收下')][2:], [{'白雨': '左', '罗晓': '右'}, {'白雨': '左', '罗晓': '右'}, {'白雨': '左（高兴）', '罗晓': '右'}, {'白雨': '左', '罗晓': '右（退场）'}], 'the sides are the other way round here'); self.assertTrue(self.ask('check_mod')['ok'])
        self.assertIn('merge', self.refused('add_lines', after=two[0], move=one[:2] + one[-1:])); self.assertIn('分属', self.refused('add_lines', after=two[0], move=[one[0], new[0]]))

    def test_what_is_judged_on_the_way_has_somewhere_to_go_when_a_line_is_gone(self):
        event, lines = self.event({'text': '一'}, {'text': '二', 'condition': [[7, 1, 101, 50]]}, {'text': '三'}); self.ask('delete_lines', talk_ids=[lines[2]])
        off, = self.talk(lines[0])['nextTalk2']; self.assertEqual((self.talk(off)['content'], self.talk(off)['option']), ('', [])); self.assertEqual((self.played(event), self.played(event, '失败')), (['一', '二'], ['一'])); self.assertTrue(self.ask('check_mod')['ok'])
        event, lines = self.event({'text': '一'}, {'text': '选：', 'options': [{'text': '好', 'lines': [{'text': '好一'}]}, {'text': '不'}]}, {'text': '汇合'}, {'text': '四'}, {'text': '五'})
        self.ask('add_lines', after=lines[-1], move=[lines[1], lines[3]]); self.assertEqual((self.played(event, '好'), self.played(event, '不')), (['一', '四', '五', '选：', '好一', '汇合'], ['一', '四', '五', '选：', '汇合']), 'an option without words of its own goes along')
        other, there = self.event({'text': '甲'}, {'text': '乙'}, title='别处'); new, = self.ask('add_lines', event=event, after=0, move=[there[1]])['lineIds']; self.assertEqual((self.played(event, '好')[0], self.played(other)), ('乙', ['甲']))

    def test_lines_that_move_keep_the_condition_they_come_under(self):
        rows = [[7, 1, 101, 50]]; event, lines = self.event({'text': '一'}, {'text': '二', 'condition': rows}, {'text': '三', 'condition': rows}, {'text': '四'}, {'text': '五'})
        self.ask('add_lines', after=lines[4], move=lines[1:3]); self.assertEqual((self.played(event), self.played(event, '失败')), (['一', '四', '五', '二', '三'], ['一', '四', '五']))
        other, there = self.event({'text': '甲'}, {'text': '他', 'gender': '男'}, {'text': '她', 'gender': '女'}, {'text': '乙'}, title='另一个'); self.ask('add_lines', event=event, move={'from': there[1], 'to': there[2]})
        self.assertEqual((self.played(event, '失败'), self.played(event, '失败', gender='女'), self.played(other)), (['一', '四', '五', '他'], ['一', '四', '五', '她'], ['甲', '乙'])); self.assertTrue(self.ask('check_mod')['ok'])
        asks, _ = self.event({'text': '问', 'options': [{'text': '要'}, {'text': '不要'}]}, {'text': '末'}, title='问'); waits, (line, _) = self.event({'text': '答'}, {'text': '完'}, title='答', after_option=['问.要'])
        self.assertIn('要求已去掉', ' '.join(self.ask('add_lines', after=line, move=[asks * 1000 + 1])['notes'])); self.assertEqual((self.read('EvtCfg')[str(waits)]['condition'], self.played(waits, '要')), ([[3, 1, asks]], ['答', '问', '完']))

    def test_a_name_over_a_line_is_taken_for_the_person_who_carries_it(self):
        event, (one,) = self.event({'speaker': '梁超', 'text': '十二块。', 'displayName': '摊主'})
        a, b, c = self.ask('add_lines', event=event, lines=[{'speaker': '摊主', 'text': '不讲价。'}, {'speaker': '旁白', 'displayName': '摊主', 'text': '走吧。'}, {'speaker': '梁超', 'text': '慢走。'}])['lineIds']
        self.assertEqual([(self.talk(i)['roleIds'], self.talk(i)['roleName']) for i in (a, b, c)], [([3], '摊主')] * 3); self.assertIn('displayName', self.refused('add_lines', event=event, lines=[{'speaker': '路人甲', 'text': 'x'}]))
        self.ask('edit_line', talk_id=one, displayName='无'); self.assertIsNone(self.talk(one)['roleName'])

    def test_an_option_ends_or_comes_back_and_a_new_one_finds_the_main_line(self):
        event, (ask, stay, go, on) = self.event({'text': '走吗：', 'options': [{'text': '留下', 'lines': [{'text': '留'}]}, {'text': '离开', 'lines': [{'text': '走'}]}]}, {'text': '后来'})
        self.ask('set_options', talk_id=ask, options=[{'text': '离开', 'rejoin': False}]); self.assertEqual(self.played(event, '离开'), ['走吗：', '走'])
        got = self.ask('set_options', talk_id=ask, options=[{'text': '等等', 'check': CHECK, 'lines': [{'text': '等'}]}]); self.assertIn('失败时直接接到', got['notes'][0])
        self.assertEqual((self.played(event, '等等'), self.played(event, '等等', '失败')), (['走吗：', '等', '后来'], ['走吗：', '后来']))
        self.assertIn('“走”', self.ask('add_lines', event=event, lines=[{'text': '尾'}])['notes'][0]); self.assertEqual((self.played(event, '离开')[-1], self.played(event, '留下')[-1]), ('走', '尾'))
        self.ask('set_options', talk_id=ask, options=[{'text': '离开', 'rejoin': True}]); self.assertEqual(self.played(event, '离开'), ['走吗：', '走', '后来', '尾'])
        self.ask('set_options', talk_id=ask, options=[{'text': '留下', 'lines': [{'text': '先别走。'}], 'goto': [stay]}]); self.assertEqual(self.played(event, '留下')[:3], ['走吗：', '先别走。', '留'], 'new words in front of the old ones')
        self.ask('edit_line', talk_id=self.option('等等')['id'], text='再等等'); self.assertEqual(self.option('再等等')['check'], CHECK, 'an option is a line to whoever changes its words')

    def test_the_answer_says_what_is_taken_when_the_time_is_up(self):
        event, (line,) = self.event({'text': '快选', 'options': [{'text': '拉住她'}, {'text': '找手电'}]})
        self.assertIn('“拉住她”', self.ask('edit_line', talk_id=line, time_limit=8)['notes'][0])
        self.assertIn('找手电', self.ask('edit_line', talk_id=line, time_limit={'seconds': 8, 'choose': '找手电'})['now'][0]['timeout']); self.assertEqual([self.talk(line)['time'], self.talk(line)['option'][0]], [8, self.option('找手电')['id']])

    def test_music_plays_from_a_line_on_in_every_branch(self):
        event, lines = self.event({'text': '一', 'music': '微醺'}, {'text': '问：', 'options': [{'text': '甲', 'lines': [{'text': '甲一'}, {'text': '甲二'}]}, {'text': '乙', 'lines': [{'text': '乙一'}]}]}, {'text': '末'})
        self.ask('set_music', line_ids=[lines[3], lines[4]], music=10, replace=True)
        self.assertEqual([self.talk(i).get('audio') for i in lines], [9, 0, 0, 10, 10, 0]); self.assertEqual({g['audioId']: g['talkIds'] for g in self.side('audio-cues.json')['bgm']}, {9: lines[:3], 10: lines[3:]})
        new, = self.ask('add_lines', event=event, after=lines[0], lines=[{'text': '插入'}])['lineIds']; self.assertIn(new, self.side('audio-cues.json')['bgm'][0]['talkIds'])
        self.assertEqual([l['id'] for l in self.ask('get_event', event=event)['lines'] if 'music' in l], [lines[0], lines[3], lines[4]], 'a line in between starts nothing')

    def test_scoring_begins_a_named_piece_where_it_was_asked_for_and_says_what_it_has_replaced(self):
        event, lines = self.event({'text': '一', 'music': '微醺'}, {'text': '二'}, {'text': '三'})
        got = self.ask('score_event', event=event, beats=[{'from': lines[1], 'music': 10}], replace=True)
        self.assertEqual([self.talk(i).get('audio') for i in lines], [0, 10, 0]); self.assertIn('微醺', got['replaced']); self.assertIn('开头', got['replaced'])
        self.assertIn('strength', self.refused('score_event', event=event, beats=[{'mood': '怀旧', 'scene': '日常闲聊', 'strength': '一般般'}]))

    def test_a_call_in_the_middle_of_a_story_is_seen_and_ends(self):
        event, lines = self.event({'text': '夜里，电话响了。', 'background': 'jiaoshi', 'cast': {'主角': '左'}}, {'speaker': '主角', 'text': '喂？'}, {'speaker': '罗晓', 'text': '是我。', 'enter': '右', 'expression': '认真'}, {'text': '你放下听筒。', 'exit': ['罗晓']})
        self.assertIn('没有挂断', self.ask('edit_line', talk_id=lines[1], screen={'effect': '打电话', 'who': '罗晓', 'background': 'tiantai'})['problems'][0]); self.ask('edit_line', talk_id=lines[3], screen='挂电话')
        self.assertEqual((self.talk(lines[1])['screenEffect'], self.talk(lines[1])['highlights'], self.codes(lines[2]), self.talk(lines[3])['roles']), ([4007, 202172, 101], [0], [(101, 3000)], []))
        self.assertEqual([s for _, s in self.stage(event)][1:], [{'白雨': '左', '罗晓': '右（通话中）'}, {'白雨': '左', '罗晓': '右（认真、通话中）'}, {'白雨': '左'}]); self.assertTrue(self.ask('check_mod')['ok'])

    def test_a_line_has_one_screen_effect_and_none_gets_lost(self):
        event, (one, two, three, four) = self.event({'text': '一', 'cg': 300}, {'text': '二'}, {'text': '三'}, {'text': '四'})
        got = self.ask('edit_line', talk_id=two, cg='end', screen='彩纸'); self.assertEqual([self.talk(i)['screenEffect'] for i in (two, three)], [[4017], [4013]]); self.assertIn('下一句', got['notes'][0])
        self.assertIn('一句只能有一个', self.refused('edit_line', talk_id=two, screen='闪白'))
        got = self.ask('edit_line', talk_id=three, cg=300); self.assertIn('彩纸', got['replaced'][0]); self.assertIn('没有收掉', got['problems'][0])
        self.refused('add_lines', event=event, lines=[{'text': 'x', 'cg': 300, 'screen': '彩纸'}]); self.refused('add_lines', event=event, lines=[{'text': '', 'screen': '彩纸'}])

    def test_a_memory_ends_in_the_scene_it_began_in(self):
        event, lines = self.story(); memory = [{'text': '那年。', 'background': 'jiaoshi', 'screen': '旧照片'}, {'speaker': '罗晓', 'text': '别笑。'}]
        self.assertIn('恢复', ' '.join(self.ask('add_lines', event=event, after=lines[2], lines=memory)['notes']))
        last = self.ask('add_lines', event=event, after=lines[2], lines=[*memory, {'text': '风停了。', 'background': '恢复'}])['lineIds'][-1]
        there = {'白雨': '左', '罗晓': '右', '梁超': '中（高兴）'}; self.assertEqual((self.talk(last)['bg'], dict(self.stage(event))['风停了。']), (202172, there))
        made = self.ask('create_events', events=[{'title': '回忆', 'when': '社交时', 'who': '罗晓', 'lines': [{'text': '一', 'background': 'tiantai', 'cast': {'罗晓': '右'}}, {'text': '那年。', 'background': 'jiaoshi'}, {'text': '回来。', 'background': '恢复'}]}])['events'][0]
        self.assertEqual([s for _, s in self.stage(made['id'])], [{'罗晓': '右'}, {}, {'罗晓': '右'}])

    def test_a_note_opens_before_the_options_come(self):
        event, (one, ask) = self.event({'text': '一'}, {'text': '她递来一页纸。你打算：', 'options': [{'text': '念'}, {'text': '收'}]})
        self.assertIn('before=', self.refused('edit_line', talk_id=ask, paper={'text': '跑调了。', 'name': '路人'}))
        new, = self.ask('add_lines', event=event, before=ask, lines=[{'text': '她递来一页纸。', 'paper': {'text': '跑调了。', 'name': '路人'}}])['lineIds']
        paper, = self.read('PaperCfg').values(); self.assertEqual((paper['content'], paper['name'], self.talk(new)['roles']), ('跑调了。', '路人', [[0, 5001, paper['id']]])); self.assertEqual(self.played(event, '念'), ['一', '她递来一页纸。', '她递来一页纸。你打算：'])

    def test_movements_are_called_by_name_and_leave_the_rest_alone(self):
        _, lines = self.story(); self.ask('edit_line', talk_id=lines[0], actions=[['罗晓', '黑影'], ['主角', '气泡', 42]])
        self.assertEqual(self.talk(lines[0])['roles'], [[0, 1002, 1, 1, 0], [0, 3007, 0], [101, 1002, 1, 2, 0], [101, 3012], [0, 3009, 42, 0]]); self.assertIn('罗晓 黑影', self.ask('get_event', event=lines[0] // 1000)['lines'][0]['stage'])
        self.ask('edit_line', talk_id=lines[2], actions='无', exit='无'); self.assertEqual(self.codes(lines[2]), [(3, 3000)], 'a face has a word of its own')
        self.ask('edit_line', talk_id=lines[2], actions=[['梁超', '坐下']], exit=True); self.assertEqual(self.talk(lines[2])['roles'], [[3, 3000, 1], [3, 3008, -100, 0], [3, 2002, 0]])

    def test_a_face_on_an_added_line_is_one_of_that_age(self):
        """Written with the event the word was replaced by the face the girl has at that age. On a line that is added it stayed, and the game shows her usual one."""
        angry = {'speaker': '罗晓', 'text': '哼。', 'expression': '生气'}
        event, ids = self.event(angry, time='初一'); made = self.ask('add_lines', event=event, lines=[angry]); asked = self.ask('set_options', talk_id=made['lineIds'][0], options=[{'text': '走', 'lines': [angry]}])
        self.assertEqual([[a[2] for a in self.talk(t)['roles'] if a[1] == 3000] for t in (ids[0], made['lineIds'][0], asked['newLineIds'][0])], [[6]] * 3); self.assertIn('“生气”用“认真”', str(made['notes']))

    def test_what_is_no_movement_is_taken_off_with_its_own_word(self):
        """“actions=[]” for a line with nothing but an entrance, a face and an exit was answered with “the same as before”, four times in a row."""
        _, lines = self.event({'text': '一', 'cast': {'罗晓': '右', '梁超': '左'}, 'expressions': {'罗晓': '高兴'}}, {'speaker': '罗晓', 'text': '走了。', 'expression': '难过', 'exit': True}, {'speaker': '梁超', 'text': '好。'})
        for given, line, words in (({'actions': []}, lines[1], ('expression="无"', 'exit="无"')), ({'actions': '无'}, lines[0], ('cast={"罗晓": "无"}', 'cast={"梁超": "无"}', 'expressions={"罗晓": "无"}'))):
            before, told = self.files(), ' '.join(self.ask('edit_line', talk_id=line, **given)['notes'])
            self.assertEqual(([w for w in words if w not in told], self.files()), ([], before))
        self.ask('edit_line', talk_id=lines[1], exit='无', expression='无'); self.assertEqual(self.codes(lines[1]), [])
        self.assertNotIn('notes', self.ask('edit_line', talk_id=lines[2], actions=[['梁超', '跳跃']])); self.assertNotIn('只包括', json.dumps(self.ask('edit_line', talk_id=lines[2], actions='无'), ensure_ascii=False))

    def test_what_cannot_work_is_refused_with_the_right_way(self):
        event, lines = self.event({'speaker': '罗晓', 'text': '一'}, {'text': '选：', 'options': [{'text': '好'}]}, {'text': '末'}); one, ask, _ = lines
        for wrong, given in (('screen', dict(talk_id=one, actions=[['罗晓', 4007, 1, 2]])), ('没有动作', dict(talk_id=one, actions=[['罗晓', '翻跟头']])), ('游戏跳过', dict(talk_id=one, text='')), ('set_options', dict(talk_id=ask, check=self.HIS, next_if_failed=one)), ('没有服装', dict(talk_id=one, outfit={'罗晓': '泳装'})),
                             ('相近', dict(talk_id=one, screen='闪')), ('cast', dict(talk_id=ask, enter='左')), ('自己', dict(talk_id=one, next=one)), ('选项“好”', dict(talk_id=self.option('好')['id'], background='tiantai')), ('adopt_original', dict(talk_id=1001002, text='x'))):
            with self.subTest(given):
                self.assertIn(wrong if wrong != '选项“好”' else '选项', self.refused('edit_line', **given))
        self.assertIn('没有选项', self.ask('edit_line', talk_id=one, time_limit=5)['problems'][0])

    def test_a_rehearsal_judges_what_it_can_know(self):
        event, (ask, yes, both, end) = self.event({'text': '去吗：', 'options': [{'text': '去', 'lines': [{'text': '好。'}]}, {'text': '不去'}]}, {'text': '后来。'}, {'text': '末'})
        self.ask('add_lines', event=event, after=both, lines=[{'text': '说好的。', 'condition': [[3, 2, self.option('去')['id']]]}])
        self.assertEqual((self.played(event, '去'), self.played(event, '不去')), (['去吗：', '好。', '后来。', '说好的。', '末'], ['去吗：', '后来。', '末'])); self.assertIn('选项“去”', self.ask('play_event', event=event, choices=['不去'])['notPlayed'])

    def test_a_dialogue_outside_events_can_be_written_on(self):
        self.ask('save_person', person='罗晓', social='可社交'); one, two = self.ask('create_external_dialogue', name='送礼', lines=[{'speaker': '罗晓', 'text': '给我的？'}, {'speaker': '罗晓', 'text': '谢谢。'}], uses=[{'kind': 'gift', 'npc': '罗晓', 'item': 5133}])['lineIds']
        new, = self.ask('add_lines', before=one, lines=[{'text': '她愣住了。'}])['lineIds']; self.ask('add_lines', after=one, lines=[{'speaker': '主角', 'text': '嗯。'}])
        self.assertEqual((next(iter(self.read('GiftEvtCfg').values()))['talkId'], self.ask('list_external_dialogues')['folders'][0]['lines']), ([[new]], 4))

    @unittest.skipUnless(NODE, 'needs node')
    def test_branches_the_author_has_made_in_the_window_stay_whole(self):
        event, (one, two, three) = self.event({'text': '一'}, {'text': '二'}, {'text': '三'})
        made = self.editor('let n=50;const f=T.addCondition(doc,folders,%d,()=>%d+n++).folder;doc.talks[f.routerId].check=[[7,1,101,50]];T.insert(doc,folders,f,{...doc.talks[%d],id:%d,content:"有条件",roles:[],option:[],nextTalk:[]});return {talks:doc.talks,folders}' % (one, event * 1000, two, event * 1000 + 60))
        self.write('TalkCfg', made['talks']); path = self.project.path / 'StudentAgeStudio/editor-state.json'; path.write_text(json.dumps({**self.side('editor-state.json'), 'branchFolders': made['folders']}), encoding='utf-8')
        self.assertTrue(self.ask('check_mod', event=event)['ok']); self.assertNotIn('unreached', self.ask('get_event', event=event))
        new, = self.ask('add_lines', event=event, after=one, lines=[{'text': '插入'}])['lineIds']; self.ask('delete_lines', talk_ids=[two])
        self.assertEqual((self.played(event), self.played(event, '失败')), (['一', '插入', '有条件', '三'], ['一', '插入', '三'])); self.assertEqual(self.editor('return [...B.conditionKeys(doc,folders)]'), [f'{new}:branch:1'])


class Records(Tools):
    def test_new_records_refer_to_each_other_by_the_names_the_caller_gave(self):
        made = self.ask('save_records', set={'IntentCfg': {'new:one': {'name': '认识她'}, 'new:two': {'name': '成为朋友', 'before': 'new:one'}}, 'ItemCfg': {'new:umbrella': {'name': '透明雨伞'}}, 'ShopCfg': {'new:umbrella': {'price': 12}}})['ids']
        self.assertEqual(self.read('IntentCfg')[str(made['new:two'])]['before'], made['new:one'])
        self.assertEqual((self.read('ItemCfg')[str(made['new:umbrella'])]['name'], self.read('ShopCfg')[str(made['new:umbrella'])]['price']), ('透明雨伞', 12), 'shop and item share a number')
        self.assertIn('new:nobody', self.refused('save_records', set={'IntentCfg': {'new:x': {'before': 'new:nobody'}}}))

    # “其他记录里可用同一代号引用”, but inside a condition or effect the item is looked up on disk, where it is not yet.
    def test_a_new_item_can_be_the_reward_of_a_goal_in_the_same_call(self):
        made = self.ask('save_records', set={'ItemCfg': {'new:a': {'name': '奖杯'}}, 'IntentCfg': {'new:b': {'name': '夺冠', 'reward': [[60, 1, 'new:a', 1]]}}})['ids']
        self.assertEqual(self.read('IntentCfg')[str(made['new:b'])]['reward'], [[60, 1, made['new:a'], 1]])

    # [1, 1, 1, 5] instead of [[1, 1, 1, 5]] is only checked when the first entry is a list; the game cannot read the table with it.
    def test_an_effect_becomes_a_list_of_lists_or_is_refused(self):
        item = self.ask('save_records', set={'ItemCfg': {'new:a': {'name': '糖', 'effect': [1, 1, 1, 5]}}})['ids']['new:a']
        self.assertEqual(self.read('ItemCfg')[str(item)]['effect'], [[1, 1, 1, 5]])
        for wrong in ('甜', [[1, 99]], [[1, 1, '没有这个', 5]]):
            self.refused('save_records', set={'ItemCfg': {'new:a': {'name': '糖', 'effect': wrong}}})

    def test_changing_an_original_record_keeps_its_fields_and_can_be_taken_back(self):
        self.ask('save_records', set={'ItemCfg': {'5133': {'name': '大草莓'}}})
        self.assertEqual(self.read('ItemCfg'), {'5133': {**GAME['ItemCfg']['5133'], 'name': '大草莓'}})
        self.ask('delete_records', remove={'ItemCfg': [5133]})
        self.assertEqual((self.read('ItemCfg'), self.ask('find', text='草莓', kind='ItemCfg')['results'][0]['name']), ({}, '草莓'))

    # '103' is taken letter by letter: the records 1, 0 and 3 are removed and 103 stays.
    def test_a_number_given_as_text_removes_that_record_and_no_other(self):
        self.ask('save_records', set={'PersonCfg': {'3': {'introduction': '班长'}, '103': {'introduction': '新老师'}}})
        self.call('delete_records', {'remove': {'PersonCfg': '103'}})
        self.assertIn('3', self.read('PersonCfg'))

    def test_deleting_something_in_use_says_where(self):
        event, _ = self.event({'text': '一'})
        self.event({'text': '二'}, title='之后', after=event)
        self.assertEqual([u['label'] for u in self.ask('usages', table='EvtCfg', id=event)['usages']], ['之后'])
        person = self.ask('save_person', name='小满')['person']
        self.event({'speaker': person, 'text': '三'}, who=person, title='小满的事')
        self.assertIn('小满的事', ' '.join(self.ask('delete_records', remove={'PersonCfg': [person]})['problems']))

    # Conditions and effects are searched for events, goals and messages only, not for items, people, switches, options or lines.
    def test_an_item_given_in_a_story_counts_as_used(self):
        item = self.ask('save_records', set={'ItemCfg': {'new:a': {'name': '奖杯'}}})['ids']['new:a']
        self.event({'text': '一', 'effect': [[60, 1, item, 1]]}, condition=[[60, -1, item]])
        self.assertTrue(self.ask('usages', table='ItemCfg', id=item)['usages'])
        self.assertIn('problems', self.ask('delete_records', remove={'ItemCfg': [item]}))

    def test_one_bad_file_does_not_stop_the_others(self):
        from PIL import Image
        folder = self.root / 'files'
        folder.mkdir()
        Image.new('RGB', (640, 360), (90, 120, 200)).save(folder / '海边.png')
        (folder / '坏.png').write_bytes(b'not a picture')
        with wave.open(str(folder / '叮.wav'), 'wb') as sound:
            sound.setparams((1, 2, 8000, 0, 'NONE', ''))
            sound.writeframes(b'\0\1' * 800)
        item = self.ask('save_records', set={'ItemCfg': {'new:a': {'name': '明信片'}}})['ids']['new:a']
        found = self.ask('import_assets', items=[{'file': str(folder / n), 'as': kind, **more} for n, kind, more in (('坏.png', 'background', {}), ('海边.png', 'background', {}), ('没有.png', 'cg', {}), ('叮.wav', 'sound', {}), ('海边.png', 'picture', {'into': {'table': 'ItemCfg', 'id': item, 'field': 'icon'}}))])['items']
        self.assertEqual(['error' in f for f in found], [True, False, True, False, False])
        _, (line,) = self.event({'text': '一', 'background': '海边', 'sound': '叮'})
        self.assertEqual((self.talk(line)['bg'], self.side('audio-cues.json')['sfx'][str(line)][0]['audioId'], self.read('ItemCfg')[str(item)]['icon']), (found[1]['id'], found[3]['id'], found[4]['url']))

    # The state is written over the note when the event is given by name: the old record is looked up under the name.
    def chain(self, *titles, **first):
        """Events that follow one another: {title: number}."""
        made = self.ask('create_events', events=[{'key': t, 'title': t, 'when': '社交时', 'who': '罗晓', 'lines': [{'text': t}], **({'after': titles[n - 1]} if n else first)} for n, t in enumerate(titles)])['events']
        return dict(zip(titles, [e['id'] for e in made]))

    def waits(self, *idents):
        return [[c for c in self.read('EvtCfg')[str(i)]['condition'] if c[0] == 3] for i in idents]

    def test_a_new_prerequisite_takes_the_place_of_the_old_one(self):
        e = self.chain('甲', '乙', '丙'); a, b, c = e.values()
        self.assertNotIn('problems', self.ask('update_event', event=c, after=a)); self.assertNotIn('problems', self.ask('update_event', event=b, after=c))
        self.assertEqual(self.waits(a, b, c), [[], [[3, 1, c]], [[3, 1, a]]], 'nothing of the former order is left to hold them back')
        self.assertEqual(self.ask('check_mod')['problems'], [])
        self.ask('update_event', event=b, not_after=a); self.assertEqual(self.waits(b), [[[3, 1, c], [3, -1, a]]], 'only what was given is replaced')
        self.ask('update_event', event=b, after='无', not_after='无'); self.assertEqual(self.waits(b), [[]])

    def test_a_whole_order_is_set_in_one_step(self):
        e = self.chain('甲', '乙', '丙', '丁', time={'from': 25}); a, b, c, d = e.values(); other, _ = self.event({'text': '另一条线'})
        self.ask('update_event', event=c, after=[b, other])
        got = self.ask('order_events', events=['丁', c, b, a]); self.assertEqual([o['title'] for o in got['order']], ['丁', '丙', '乙', '甲']); self.assertNotIn('problems', got)
        self.assertEqual(self.waits(d, c, b, a), [[], [[3, 1, other], [3, 1, d]], [[3, 1, c]], [[3, 1, b]]], 'what they wait for outside the list stays')
        self.assertIn([2, 100, 25], self.read('EvtCfg')[str(a)]['condition'])
        for wrong in ([a], [a, a], [a, 1001]): self.assertTrue(self.refused('order_events', events=wrong))

    def test_events_that_can_never_come_are_named(self):
        e = self.chain('甲', '乙', '丙', '丁'); a, b, c, d = e.values()
        self.assertRegex(self.ask('update_event', event=a, after=c)['problems'][0], '甲.*与“丙”.*互相等待')
        said = {p['where']: p['problem'] for p in self.ask('check_mod')['problems']}
        self.assertEqual(set(said), {'事件 甲', '事件 乙', '事件 丙', '事件 丁'}); self.assertRegex(said['事件 丁'], '要等“丙”先发生，而该事件不会触发')
        self.ask('order_events', events=[a, b, c, d]); self.assertEqual(self.ask('check_mod')['problems'], [])
        self.ask('update_event', event=a, time={'from': 40}); self.assertRegex(self.ask('update_event', event=b, time={'to': 10})['problems'][0], '晚于本事件的触发时间')

    # The change was written, and what it broke was said behind “saved”.
    def test_a_change_that_leaves_events_that_never_come_is_turned_back_once(self):
        e = self.chain('甲', '乙', '丙'); a, b, c = e.values()
        self.ask('update_event', event=a, time={'from': 40})
        said = self.another(); said.told = set()
        for given, why in (({'event': a, 'after': c}, '甲.*互相等待'), ({'event': b, 'time': {'to': 10}, 'condition': '无', 'after': 1002}, None), ({'event': b, 'time': {'to': 10}}, '乙.*晚于本事件的触发时间'), ({'event': a, 'times': 0}, '乙.*要等“甲”先发生，而该事件已停用')):
            with self.subTest(given), mock.patch('assistant_rules.first_time', return_value=''):
                before = self.files()
                wrong, answer = self.call('update_event', given, said)
                if why:
                    self.assertEqual((wrong, answer['code'], self.files()), (True, 'read_first', before))
                    self.assertRegex(answer['error'], '(?s)尚未写入。这样修改后，以下事件不会触发：.*' + why); self.assertIn('原样再次提交', answer['error']); self.assertNotIn('事件 甲：', answer['error'] if given.get('times') == 0 else '')
                    wrong, answer = self.call('update_event', given, said)
                self.assertFalse(wrong, answer); self.assertNotEqual(self.files(), before)
                for path, data in before.items():  # as it was, for the next one
                    (self.project.path / path).write_bytes(data)
                for path in set(self.files()) - set(before):
                    (self.project.path / path).unlink()
        with mock.patch('assistant_rules.first_time', return_value=''):
            self.ask('update_event', event=a, after=c)  # without a conversation there is nobody to ask
            self.assertFalse(self.call('update_event', {'event': b, 'favor': 30}, said)[0], 'they never came before this change either')

    def test_marking_an_event_by_name_keeps_its_note(self):
        event, _ = self.event({'text': '一'}, note='还差结尾')
        self.ask('organize_events', events={'天台': {'state': '已完成'}})
        self.assertEqual(self.side('event-notes.json')[str(event)], {'state': 'done', 'note': '还差结尾'})


class Repairs(Tools):
    """Finding what is wrong with a mod that is there already, and putting it right."""

    def fix(self, *kinds):
        """Carry out the calls the check has written out, exactly as they stand: [the faults they belong to]."""
        out = []
        for p in self.ask('check_mod')['problems']:
            found = re.match(r'(\w+) (\{.*?\})(?=（|；|$)', p.get('fix') or '')
            if found and any(k in p['problem'] for k in kinds):
                self.ask(found[1], **json.loads(found[2]))
                out.append(p['problem'])
        return out

    def broken(self):
        """A choice of which one way has lost its lines."""
        event, lines = self.event({'text': '门口有人。', 'cast': {'主角': '左'}, 'background': 'jiaoshi', 'options': [{'text': '上前', 'lines': [{'speaker': '罗晓', 'text': '是我。'}, {'speaker': '主角', 'text': '吓我一跳。'}]}, {'text': '走开', 'lines': [{'speaker': '主角', 'text': '算了。'}]}]}, {'text': '天黑了。'})
        self.ask('json_file', path='OptionCfg', set={str(self.option('上前')['id']): {'talkId': []}})
        return event, lines

    def test_lines_nobody_reaches_are_shown_where_they_belong_and_come_back_with_the_written_call(self):
        event, lines = self.broken()
        self.assertEqual([l['text'] for l in self.ask('get_event', event=event)['unreached']], ['是我。', '吓我一跳。'])
        self.assertEqual([r['lines'][0]['id'] for r in self.ask('find', text='是我', where='mod')['results']], [lines[1]], 'a search finds them as well')
        problem, = self.ask('check_mod')['problems']
        self.assertIn('天台', problem['where']); self.assertEqual(problem['lost'], lines[1:3])
        self.assertEqual(len(self.fix('接在这里')), 1)
        self.assertEqual((self.played(event, '上前'), self.played(event, '走开')), (['门口有人。', '是我。', '吓我一跳。', '天黑了。'], ['门口有人。', '算了。', '天黑了。']))
        self.assertTrue(self.ask('check_mod')['ok']); self.assertNotIn('unreached', self.ask('get_event', event=event))

    def test_a_save_says_what_it_has_broken(self):
        event, (one, two, three) = self.event({'text': '一'}, {'speaker': '罗晓', 'text': '二'}, {'text': '三'})
        told = self.ask('edit_line', talk_id=one, next=three)['problems']
        self.assertRegex(told[0], '天台.*1 句对话没有接入剧情.*“二”')
        self.assertNotIn('problems', self.ask('edit_line', talk_id=one, next=two))
        self.assertIn('无效', self.refused('edit_line', talk_id=two, actions=[['罗晓', 1002, 1, 800, 0]]))
        self.assertIn('无效', self.ask('json_file', path='TalkCfg', set={str(two): {'roles': [[101, 1002, 1, 800, 0]]}})['problems'][0])
        self.assertIn('不在模组中', self.ask('save_records', set={'BgCfg': {'new:a': {'name': '天台', 'url': 'Mods\\' + self.project.package + '\\Textures\\Bg\\a.png'}}})['problems'][0])

    def test_a_whole_number_written_with_a_fraction_is_really_corrected(self):
        self.write('ItemCfg', rows({'id': 1200001, 'name': '伞', 'type': 1, 'maxcount': 1.0, 'icon': 'item/x'}))
        self.assertEqual(len(self.fix('应为整数')), 1)
        self.assertNotIn('1.0', (self.cfg / 'ItemCfg.json').read_text(encoding='utf-8')); self.assertTrue(self.ask('check_mod')['ok'])

    def test_deleting_the_line_that_holds_a_choice_keeps_the_choice(self):
        event, lines = self.event({'text': '一'}, {'text': '选吧', 'options': [{'text': '好', 'lines': [{'text': '甲'}]}, {'text': '不', 'lines': [{'text': '乙'}]}]}, {'text': '末'})
        self.assertEqual(self.ask('delete_lines', talk_ids=[lines[1]])['movedOptions'][0]['options'], ['好', '不'])
        self.assertEqual((self.played(event, '好'), self.played(event, '不')), (['一', '甲', '末'], ['一', '乙', '末']))
        self.assertEqual({k: v[0] for k, v in self.folded().items()}, {'好': [lines[2]], '不': [lines[3]]})
        self.assertIn('选项', self.refused('delete_lines', talk_ids=[lines[0]]))

    def test_everything_one_person_says_can_be_listed(self):
        event, lines = self.event({'text': '下雨了。'}, {'speaker': '罗晓', 'text': '走吧。'}, {'speaker': '梁超', 'text': '等等。'}, {'speaker': '罗晓', 'text': '好。'})
        self.assertEqual([r['id'] for r in self.ask('find', kind='TalkCfg', person='罗晓', where='mod')['results']], [lines[1], lines[3]])
        self.assertEqual([r['id'] for r in self.ask('find', kind='TalkCfg', person='梁超', text='等')['results']], [lines[2]])

    def test_new_things_and_goods_can_really_be_had(self):
        got = self.ask('save_records', set={'ItemCfg': {'new:a': {'name': '伞', 'type': 1}}, 'ShopCfg': {'new:a': {'price': 3}}})
        ident = str(got['ids']['new:a']); self.assertNotIn('problems', got)
        self.assertGreaterEqual(min(self.read('ItemCfg')[ident]['maxcount'], self.read('ShopCfg')[ident]['maxcount'], self.read('ShopCfg')[ident]['probability']), 1)
        self.assertTrue(self.ask('check_mod')['ok'])

    def test_an_option_that_was_left_out_is_named(self):
        event, lines = self.event({'text': '选吧', 'options': [{'text': '好'}, {'text': '不'}]}, {'text': '末'})
        good, no = (self.option(t)['id'] for t in ('好', '不'))
        self.assertEqual(self.ask('set_options', talk_id=lines[0], options=[{'id': good, 'text': '好的'}])['optionIds'], [good, no], 'what is not mentioned stays')
        self.assertEqual(self.ask('set_options', talk_id=lines[0], options=[{'text': '再想想'}])['optionIds'][:2], [good, no]); self.assertIn('不', self.ask('set_options', talk_id=lines[0], options=[{'text': '算了'}])['kept'])
        self.assertEqual(self.ask('set_options', talk_id=lines[0], options=[{'id': no, 'remove': True}])['removedOptions'], ['不'])

    def test_single_fields_are_changed_in_place_and_wrong_ones_are_refused(self):
        event, (line,) = self.event({'text': '一'}); before = self.read('EvtCfg')[str(event)]
        self.ask('json_file', path='EvtCfg', set={str(event): {'weight': -1}})
        self.assertEqual(self.read('EvtCfg')[str(event)], {**before, 'weight': -1})
        for wrong in ({str(event): {'wieght': 1}}, {'1001': {'weight': 1}}, {str(event): {}}, {str(event): {'id': 5}}, {str(event): {'talkId': 'x'}}):
            self.refused('json_file', path='EvtCfg', set=wrong)

    def test_a_damaged_story_is_not_taken_for_an_empty_one_and_is_mended(self):
        event, (line, _) = self.event({'text': '一'}, {'text': '二'})
        path = self.cfg / 'TalkCfg.json'; whole = path.read_text(encoding='utf-8')
        for damaged, mended in ((whole.replace('"nextTalk"', '"nextTalk"', 1).replace(',"nextTalk"', ' "nextTalk"', 1), True), (whole.rstrip()[:-1], True), (whole.rstrip() + '}', True), (whole.replace('"一"', '"“一"二”"'), False)):
            self.assertNotEqual(damaged, whole); path.write_text(damaged, encoding='utf-8')
            for tool, given in (('get_event', {'event': event}), ('find', {'text': '一'}), ('edit_line', {'talk_id': line, 'text': '改'}), ('add_lines', {'event': event, 'lines': [{'text': '三'}]})):
                self.assertIn('repair', self.refused(tool, **given), tool)
            self.assertIn('TalkCfg.json', json.dumps(self.ask('check_mod'), ensure_ascii=False)); self.assertIn('damaged', self.ask('mod_overview'))
            got = self.ask('json_file', repair=True)
            if not mended:
                self.assertIn('【此处】', got['left'][0]['near'])
                self.assertTrue(self.ask('json_file', path='Cfgs/zh-cn/TalkCfg.json', replace={'"“一"二”"': '"一"'})['valid'])
            self.assertEqual(json.loads(path.read_text(encoding='utf-8')), json.loads(whole))

    def test_a_name_is_changed_everywhere_and_nowhere_else(self):
        person = self.ask('save_person', name='沈知夏', nickname='小夏', social='可社交', introduction='知夏爱唱歌。', space={'signature': '知夏的窝'})['person']
        event, (one, two, three) = self.event({'text': '沈知夏来了，正在通知夏天的事。'}, {'speaker': '小夏', 'text': '叫我小夏。', 'displayName': '知夏（小声）'}, {'text': '走吧？', 'options': [{'text': '跟知夏走'}, {'text': '不走'}]}, title='知夏的歌', note='知夏登场')
        self.ask('save_messages', sender='沈知夏', messages=['我是知夏'], condition=[[3, 1, event]])
        words, before = {'沈知夏': '沈念初', '知夏': '念初', '小夏': '小初'}, self.files()
        shown = self.ask('batch_edit', replace=words, keep=['通知夏天'])
        self.assertTrue(shown['preview']); self.assertEqual(self.files(), before, 'shown first, written on request')
        self.ask('batch_edit', replace=words, keep=['通知夏天'], apply=True)
        self.assertEqual((self.talk(one)['content'], self.talk(two)['content'], self.talk(two)['roleName'], self.option('跟念初走')['content']), ('沈念初来了，正在通知夏天的事。', '叫我小初。', '念初（小声）', '跟念初走'))
        self.assertEqual((self.read('PersonCfg')[str(person)]['name'], self.read('PersonCfg')[str(person)]['nicknames'][0], self.read('PersonCfg')[str(person)]['introduction'], self.read('KZoneProfileCfg')[str(person)]['desc']), ('沈念初', '小初', '念初爱唱歌。', '念初的窝'))
        self.assertEqual((self.read('EvtCfg')[str(event)]['title'], self.side('event-notes.json')[str(event)]['note'], next(iter(self.read('PhoneMsgCfg').values()))['content']), ('念初的歌', '念初登场', '我是念初'))
        self.assertEqual(self.ask('batch_edit', replace=words)['places'], 1, 'only what was to be kept')

    # “天台上”, “在天台见面” were left out because the original says 台上 and 见面 as well; nothing said that a 天台 is no 间.
    def test_only_a_word_that_is_really_another_one_is_left_alone(self):
        prose = ['天台上风很大。', '他在天台。', '今天很热。', '今天下雨，今天不去。', '那个天台锁着。', '一间教室，教室里很吵。', '舞台、讲台、台灯、台阶、阳台。'] * 5 + ['台上没有人。', '参加了夏令营。']
        original_dialogue.write(self.root / 'Game', {**TALKS, **rows(*(said(2000001 + n, t) for n, t in enumerate(prose)))}, OPTIONS)
        self.event(*({'text': t} for t in ('天台上只亮着一盏灯。', '他们约在天台见面。', '今天台上没有人。')), title='甲')
        got = self.ask('batch_edit', replace={'天台': '楼顶'}, events=['甲']); self.assertEqual(([c['text'] for c in got['changes']], [c['word'] for c in got['left']]), (['楼顶上只亮着一盏灯。', '他们约在楼顶见面。'], ['今天']))
        self.assertEqual(self.ask('batch_edit', replace={'天台': '楼顶', '今天台上': '今楼顶上'}, events=['甲'])['places'], 3, 'whoever writes it down means it')
        self.event(*({'text': t} for t in ('这间教室没有人。', '教室里很吵。', '小夏令营开始了，小夏。')), title='乙')
        got = self.ask('batch_edit', replace={'教室': '天台', '小夏': '小初'}, events=['乙']); odd = next(iter(got['check'].values()))
        self.assertEqual(([w for w in ('“这个天台”', '“天台上”') if any(w in o for o in odd)], len(odd), got['left'][0]['word'], got['changes'][-1]['text'][-4:]), (['“这个天台”', '“天台上”'], 2, '夏令营', '，小初。'))

    def test_a_whole_sentence_is_replaced_only_where_it_is_one(self):
        """The flat sentences of a chapter are rewritten in one call that has them as keys: with “好。” the end of “我写不好。” became another one as well."""
        event, ids = self.event(*({'text': t} for t in ('好。', '我写不好。', '嗯，好。')))
        got = self.ask('batch_edit', replace={'好。': '好吧。'}, events=[event], apply=True)
        self.assertEqual(([self.talk(t)['content'] for t in ids], [x['word'] for x in got['left']]), (['好吧。', '我写不好。', '嗯，好吧。'], ['我写不好。']))
        self.assertEqual(self.ask('batch_edit', replace={'写不好。': '写不来。'}, events=[event])['places'], 1, 'no line of its own, but a piece of text like any other')

    def test_a_storyline_moves_by_a_year_with_its_messages_and_the_years_it_speaks_of(self):
        new = lambda key, text, time, **more: {'key': key, 'title': key, 'when': '可选事件按钮', 'time': time, 'lines': [{'text': text}], **more}
        made = self.ask('create_events', storyline='书店', events=[new('甲', '2008年的春天，他说一九八七年来过。', {'year': 2008, 'season': '春'}), new('乙', '等你上初二。', {'grade': '初二'}, after='甲'), new('丙', '二〇〇九年了。', {'from': 34, 'to': 35}, after='甲')])['events']
        a, b, c = (e['id'] for e in made); other, _ = self.event({'text': '2008年的事。'}, time={'year': 2008})
        self.ask('save_messages', sender='罗晓', messages=['来坐坐'], condition=[[3, 1, b], [2, 11, 2008, 12]])
        self.assertEqual(len(self.ask('batch_edit', storyline='书店', shift_years=1)['times']), 4)
        self.ask('batch_edit', storyline='书店', shift_years=1, apply=True)
        have = lambda i: self.read('EvtCfg')[str(i)]['condition']
        self.assertEqual((have(a), have(b), have(c)), ([[2, 3, 2009, 1]], [[1, 12, 0, 9], [3, 1, a]], [[2, 100, 40], [2, -100, 42], [3, 1, a]]))
        self.assertEqual([self.played(i)[0] for i in (a, b, c, other)], ['2009年的春天，他说一九八七年来过。', '等你上初三。', '二〇一〇年了。', '2008年的事。'])
        self.assertEqual(next(iter(self.read('PhoneMsgCfg').values()))['cond'], [[3, 1, b], [2, 11, 2009, 12]])
        self.assertIn('超出', self.refused('batch_edit', storyline='书店', shift_years=8)); self.refused('batch_edit', shift_years=1); self.refused('batch_edit', storyline='没有', shift_years=1)
        self.ask('create_events', storyline='校门', events=[new('丁', '上了初中，也得有人罩着你。', {'grade': '初一'})])
        self.assertIn('上了初中', str(self.ask('batch_edit', storyline='校门', shift_years=3)['check']), 'words for a stage of school are left to the author, and named')

    def test_the_end_of_a_name_is_no_word_with_what_follows(self):
        original_dialogue.write(self.root / 'Game', {**TALKS, **rows(*(said(2000001 + n, t) for n, t in enumerate(['记得带伞。', '你还记得吗。', '记得早点回来。', '他的书。'] * 12)))}, OPTIONS)
        self.event({'text': '小林记得带伞。'}, {'text': '林记的灯亮了。'}, title='丙'); got = self.ask('batch_edit', replace={'林记': '晚灯'}, events=['丙'])
        self.assertEqual((got['left'][0]['word'], [c['text'] for c in got['changes']]), ('记得', ['晚灯的灯亮了。']))

    # moving a storyline took a hundred calls: no tool found the lines with a background, and none named what lies outside a storyline
    def test_a_storyline_moves_to_another_place_and_what_was_left_behind_is_named(self):
        self.write('BgCfg', rows(*({'id': 1500000 + n, 'url': f'bg/x{n}', 'name': t, 'cloth': []} for n, t in enumerate(('货栈', '货栈（夜）', '钟楼', '钟楼（夜）')))))
        event, (one, two) = self.event({'text': '货栈很安静。', 'background': '货栈'}, {'text': '天黑了。', 'background': '货栈（夜）'}, title='守夜', place='教室', storyline='钟楼线')
        self.event({'text': '货栈有船。', 'background': '货栈'}, title='船', place='教室')
        action = str(self.ask('save_records', set={'ActionCfg': {'new:a': {'name': '货栈看船', 'map': '教室', 'beginTime': [2008, 9]}}})['ids']['new:a'])
        given = {'replace': {'货栈': '钟楼'}, 'swap': {'background': {'货栈': '钟楼'}, 'place': {'教室': '天台'}}, 'storyline': '钟楼线'}
        got = self.ask('batch_edit', **given); self.assertEqual((len(got['outside']['events']), got['outside']['records']['ActionCfg']), (1, {action: '货栈看船'}))
        self.ask('batch_edit', **given, records={'ActionCfg': ['货栈看船']}, apply=True); done = self.read('ActionCfg')[action]
        self.assertEqual((self.talk(one)['content'], self.talk(one)['bg'], self.talk(two)['bg'], self.read('EvtCfg')[str(event)]['mapId'], done['name'], done['map']), ('钟楼很安静。', 1500002, 1500003, 7, '钟楼看船', 7))
        self.assertEqual({r['bg'] for r in self.ask('read_table', name='TalkCfg', query='钟楼（夜）')['rows']}, {1500003}); self.assertIn('没有类别', self.refused('batch_edit', swap={'颜色': {'红': '蓝'}}))

    def test_two_records_of_one_person_become_one(self):
        keep, spare = (self.ask('save_person', name=n, social='可社交')['person'] for n in ('方师傅', '方远'))
        _, (one, two) = self.event({'speaker': '方远', 'text': '坐吧。', 'enter': '左'}, {'speaker': '罗晓', 'text': '好。', 'effect': [[20, 1, '方远', 2]]})
        self.ask('save_post', by='方远', text='下课了。', likes=['罗晓']); post = self.ask('save_post', by='罗晓', text='晚安。', likes=['方远', '方师傅'])['post']
        self.ask('create_external_dialogue', name='谢礼', lines=[{'speaker': '方远', 'text': '破费了。'}], uses=[{'kind': 'gift', 'npc': '方远', 'item': '草莓'}])
        self.ask('batch_edit', swap={'person': {'方远': '方师傅'}}, apply=True)
        self.assertEqual((self.talk(one)['roleIds'], self.codes(one)[0][0], self.talk(two)['effect'][0][2], len(self.read('KZoneContentCfg')[str(post)]['thumbs']), next(iter(self.read('GiftEvtCfg').values()))['npc']), ([keep], keep, keep, 1, [keep]))
        self.assertEqual(self.ask('usages', table='PersonCfg', id=spare)['total'], 0); self.assertNotIn('problems', self.ask('delete_records', remove={'PersonCfg': ['方远']}))
        self.assertIn('方师傅', self.ask('list_external_dialogues')['folders'][0]['uses'][0]['where'])

    def test_a_name_changes_from_a_turn_of_the_story_on(self):
        new = lambda key, time, **more: {'key': key, 'title': key, 'when': '可选事件按钮', 'time': time, 'lines': [{'text': '老张来了。'}], **more}
        self.ask('create_events', events=[new('从前', '2008年春'), new('改口', '2009年春'), new('后来', '2010年春'), new('随后', '不限', after='改口'), new('随时', '不限', when='社交时', who='罗晓')])
        self.ask('save_messages', sender='罗晓', messages=['老张找你。', {'replies': [{'text': '哪个老张？', 'option': '哪个'}]}], condition=[[3, 1, '后来']]); self.ask('save_messages', sender='罗晓', messages=['老张在吗？'], condition=[[3, 1, '从前']])
        got = self.ask('batch_edit', replace={'老张': '张老师'}, since='改口', apply=True)
        self.assertEqual((sorted(r['content'] for r in self.read('TalkCfg').values()), sorted(r['content'] for r in self.read('PhoneMsgCfg').values())), (['张老师来了。'] * 2 + ['老张来了。'] * 3, ['哪个张老师？', '张老师找你。', '老张在吗？']))
        self.assertEqual((len(got['outside']['events']), '1 处' in got['beforeNote'] and '2 处' in got['beforeNote']), (1, True), 'what may come on either side is named, what comes before is only counted')

    def test_people_tables_and_commands_are_found_by_the_words_people_use(self):
        self.ask('save_person', name='许静文', nickname='许老师')
        event, (line,) = self.event({'speaker': '许老师', 'text': '一'})
        self.assertEqual(self.ask('get_event', event=event)['lines'][0]['speaker'], '许静文')
        self.assertEqual(self.ask('list_persons', query='许老师')['persons'][0]['name'], '许静文')
        self.assertEqual(self.ask('get_event', event=self.event({'speaker': '静文', 'text': '二'}, title='二')[0])['lines'][0]['speaker'], '许静文', 'without the family name')
        item = self.ask('save_records', set={'物品': {'new:a': {'name': '书签'}}})['ids']['new:a']
        self.ask('edit_line', talk_id=line, effect=[[60, 1, item, 1]])
        self.assertEqual([u['id'] for u in self.ask('usages', table='物品', id='书签')['usages']], [str(line)])
        self.refused('usages', table='ItemCfg', id='没有这个'); self.assertIn('note', self.ask('usages', table='PersonCfg', id='梁超'))
        for kind, words, wanted in (('effect', '发短信', [23, 200]), ('effect', '给物品', [60, 1]), ('effect', '扣钱', [1, 1]), ('condition', '事件发生过', [3, 1]), ('condition', '选了某个选项', [3, 2]), ('condition', '初二之后', [1, 12]), ('effect', 'qwerty', [1, 1])):
            self.assertEqual(self.ask('list_commands', kind=kind, query=words)['items'][0]['template'][:2], wanted, words)
        self.assertEqual(self.ask('explain_commands', kind='condition', rows=[[10, 6, 1101], [5, 8, 1, 111]])['items'][0]['problems'], [], 'what cannot be looked up here is not called missing')
        self.assertIn('缺少好感值', self.ask('explain_commands', kind='condition', rows=[[7, 1, 101]])['items'][0]['problems'][0])

    def test_one_event_is_checked_alone_and_unlikely_numbers_are_hinted_at(self):
        first, (line,) = self.event({'text': '一', 'effect': [[20, 1, 101, 50]]}); second, _ = self.event({'text': '二'}, title='教室')
        self.ask('json_file', path='EvtCfg', set={str(e): {'maxcount': 0} for e in (first, second)})
        got = self.ask('check_mod', event=first)
        self.assertEqual((got['total'], [h['id'] for h in got['hints']]), (1, [line])); self.assertIn('+50', got['hints'][0]['hint'])
        self.assertEqual(len(self.fix('触发次数为 0')), 2); self.assertTrue(self.ask('check_mod')['ok'])

    def test_files_of_the_mod_are_listed_with_what_uses_them(self):
        (self.project.path / 'Textures/Bg').mkdir(parents=True, exist_ok=True)
        for name in ('天台_黄昏.png', '教室.png'):
            (self.project.path / 'Textures/Bg' / name).write_bytes(b'picture')
        url = lambda name: '\\'.join(['Mods', self.project.package, 'Textures', 'Bg', name])
        ids = self.ask('save_records', set={'BgCfg': {'new:a': {'name': '黄昏', 'url': url('天台黄昏.png')}, 'new:b': {'name': '教室', 'url': url('教室.png')}}})['ids']
        self.assertEqual([(f['file'], f.get('unused', False)) for f in self.ask('list_assets', kind='files')['items']], [('Textures/Bg/天台_黄昏.png', True), ('Textures/Bg/教室.png', False)])
        self.assertEqual(len(self.fix('名称相近')), 1); self.assertEqual(self.read('BgCfg')[str(ids['new:a'])]['url'], url('天台_黄昏.png')); self.assertTrue(self.ask('check_mod')['ok'])


class Structure(Tools):
    """What events are to each other: order, waiting, shutting out, and one that is divided, joined, copied or taken away."""
    def chain(self, *titles, **first):
        made = self.ask('create_events', storyline='主线', events=[{'key': t, 'title': t, 'when': '社交时', 'who': '罗晓', 'lines': [{'text': t}], **({'after': titles[n - 1]} if n else first)} for n, t in enumerate(titles)])['events']
        return [e['id'] for e in made]

    def terms(self, ident):
        return self.read('EvtCfg')[str(ident)]['condition']

    def scene(self, **more):
        """An event with a choice in its first half and music from its fourth line on."""
        return self.event({'speaker': '罗晓', 'text': '开头', 'background': 202011, 'enter': '右', 'expression': '高兴'}, {'speaker': '主角', 'text': '选吧：', 'enter': '左', 'options': [{'text': '左', 'key': 'l', 'lines': [{'text': '左句'}]}, {'text': '右', 'lines': [{'text': '右句'}]}]},
                          {'text': '汇合', 'music': '微醺'}, {'text': '又选：', 'options': [{'text': '递水', 'lines': [{'speaker': '罗晓', 'text': '谢了', 'effect': [[20, 1, 101, 5]]}]}, {'text': '走开'}]}, {'text': '结尾'}, **{'title': '合唱', 'favor': 40, 'time': {'grade': '初二'}, **more})

    def test_the_second_half_of_an_event_becomes_one_of_its_own(self):
        event, lines = self.scene(storyline='合唱线')
        after, _ = self.event({'text': '后来'}, title='后来', after=event); water, _ = self.event({'text': '水'}, title='水', after_option='递水')
        got = self.ask('create_events', events=[{'title': '比赛', 'split_at': '又选', 'time': {'grade': '初三'}}]); new = got['events'][0]
        self.assertEqual((self.played(event, '左'), self.played(new['id'], '递水'), self.played(new['id'], '走开')), (['开头', '选吧：', '左句', '汇合'], ['又选：', '谢了', '结尾'], ['又选：', '结尾']))
        self.assertEqual({i // 1000 for i in new['lineIds']}, {new['id']}, 'the lines are filed under their own event')
        self.assertEqual(self.terms(new['id']), [[1, 12, 0, 9], [7, 1, 101, 40], [3, 1, event]])
        self.assertEqual((self.terms(after), self.terms(water)), ([[3, 1, new['id']]], [[3, 2, self.option('递水')['id']]])); self.assertIn('后来', got['notes'][0])
        first = self.talk(new['lineIds'][0]); self.assertEqual((first['bg'], {(a[0], a[1], a[3] if a[1] == ENTRY else a[2]) for a in first['roles'] if a[1] in (ENTRY, 3000)}), (202011, {(101, ENTRY, 2), (101, 3000, 1), (0, ENTRY, 1)}), 'whoever stood there stands there still')
        self.assertEqual([len(g['talkIds']) for g in self.side('audio-cues.json')['bgm']], [1, 3], 'and hears the same music')
        self.assertEqual([f['events'] for f in self.side('event-folders.json').values()], [[event, new['id']]])
        self.assertEqual(set(self.folded()), {'左', '右', '递水'}); self.assertTrue(self.ask('check_mod')['ok'])
        self.assertIn('汇合', self.refused('create_events', events=[{'title': 'x', 'split_at': '左句'}])); self.assertIn('第一句', self.refused('create_events', events=[{'title': 'x', 'split_at': '开头'}]))

    # The file of the sounds kept the old numbers when nothing but the numbers of the lines had changed: the next save threw the music away.
    def test_music_stays_with_its_lines_when_they_get_other_numbers(self):
        self.scene(); new = self.ask('create_events', events=[{'title': '后半', 'split_at': '汇合'}])['events'][0]; self.ask('update_event', event='合唱', title='前半')
        self.assertEqual([g['talkIds'] for g in self.side('audio-cues.json')['bgm']], [new['lineIds']]); self.assertEqual(self.ask('get_event', event='后半')['lines'][0]['music'], '微醺')

    def test_an_order_undoes_what_was_played_at_once_the_other_way_round(self):
        made = self.ask('create_events', events=[{'key': 'a', 'title': '甲', 'when': '社交时', 'who': 101, 'then': 'b', 'lines': [{'text': '一'}]}, {'key': 'b', 'title': '乙', 'when': '由其他剧情引出', 'lines': [{'text': '二'}]}])['events']; a, b = [e['id'] for e in made]
        self.assertIn('写 when', self.ask('order_events', events=['乙', '甲'])['problems'][0]); self.assertEqual((self.terms(a), 'then' in self.ask('get_event', event=a)), ([[3, 1, b]], False))
        self.assertIn('when', self.refused('create_events', events=[{'title': 'x', 'lines': [{'text': '一'}]}])); self.ask('order_events', events=[a, b]); self.ask('update_event', event=a, then=b); self.assertIn('已去掉', self.ask('update_event', event=b, when='社交时', who=101)['notes'][0])

    def test_two_events_become_one(self):
        first, _ = self.event({'text': '一'}, title='甲', storyline='线', note='甲的备注'); second, _ = self.scene(title='乙', after='甲', storyline='线', note='乙的备注')
        by_event, _ = self.event({'text': '三'}, title='丙', after='乙'); by_choice, _ = self.event({'text': '四'}, title='丁', after_option='递水')
        post = self.ask('save_post', by='罗晓', text='说说', condition=[[3, 1, second]])['post']
        self.ask('update_event', event='甲', merge='乙')
        self.assertEqual(self.played(first, '左', '递水'), ['一', '开头', '选吧：', '左句', '汇合', '又选：', '谢了', '结尾']); self.assertNotIn(str(second), self.read('EvtCfg'))
        self.assertEqual((self.terms(by_event), self.terms(by_choice), self.read('KZoneContentCfg')[str(post)]['cond']), ([[3, 1, first]], [[3, 2, self.option('递水')['id']]], [[3, 1, first]]))
        self.assertEqual({int(k) // 1000 for k in self.read('TalkCfg')} & {second}, set())
        self.assertEqual(([f['events'] for f in self.side('event-folders.json').values()], self.side('event-notes.json')), ([[first]], {str(first): {'note': '甲的备注\n乙的备注'}})); self.assertTrue(self.ask('check_mod')['ok'])

    def test_a_copy_keeps_everything_but_the_words_that_change(self):
        event, lines = self.scene(); after, _ = self.event({'text': '后来'}, title='后来', after=event)
        new = self.ask('create_events', events=[{'title': '合唱（女）', 'copy_of': '合唱', 'replace': {'开头': '起头'}, 'gender': '女'}])['events'][0]
        self.ask('update_event', event=event, gender='男'); self.ask('update_event', event=after, after=[['合唱', '合唱（女）']])
        self.assertEqual((self.terms(new['id']), self.terms(event), self.terms(after)), ([[1, 12, 0, 8], [7, 1, 101, 40], [1, 99, 2]], [[1, 12, 0, 8], [7, 1, 101, 40], [1, 99, 1]], [[3, 1, event, new['id']]]))
        self.assertEqual((self.played(new['id'], '右', '递水'), self.played(event, '右', '递水')), ([w.replace('开头', '起头') for w in self.played(event, '右', '递水')], ['开头', '选吧：', '右句', '汇合', '又选：', '谢了', '结尾']))
        stage = lambda tids: [(t['roles'], t['bg'], t['effect'], t['roleIds']) for t in map(self.talk, tids)]; self.assertEqual(stage(new['lineIds']), stage(self.ask('get_event', event=event) and [l['id'] for l in self.ask('get_event', event=event)['lines']]))
        self.assertEqual(sorted(len(g['talkIds']) for g in self.side('audio-cues.json')['bgm']), [4, 4]); self.assertTrue(self.ask('check_mod')['ok'])
        self.assertIn('没有“不存在”', self.refused('create_events', events=[{'title': 'x', 'copy_of': event, 'replace': {'不存在': '？'}}]))
        original = self.ask('create_events', events=[{'title': '再开学', 'copy_of': 1001}])['events'][0]['id']; self.assertEqual(self.played(original, 0), ['新学期开始了。', '你好呀。', '以后多关照。'])

    def test_an_event_that_is_taken_away_leaves_no_gap(self):
        a, b, c = self.chain('甲', '乙', '丙'); switch = self.ask('create_switch', name='看过乙')['id']
        self.ask('edit_line', talk_id=b * 1000 + 1, effect=[[100, 10, switch]]); d, _ = self.event({'text': '丁'}, title='丁', condition=[[100, 10, switch], [3, -1, b]])
        post = self.ask('save_post', by='罗晓', text='乙的说说', condition=[[3, 1, b]])['post']
        got = self.ask('delete_event', event_id='乙'); said = ' '.join(got['problems'])
        self.assertEqual((self.terms(c), self.terms(d), got['relinked']), ([[3, 1, a]], [[100, 10, switch]], ['“丙”改为等“甲”', '“丁”不再等待其他剧情']))
        self.assertIn(str(post), said); self.assertIn('看过乙', said); self.assertEqual([f['events'] for f in self.side('event-folders.json').values()], [[a, c]])

    def test_an_event_that_followed_at_once_still_does_when_the_one_between_goes(self):
        made = self.ask('create_events', events=[{'key': 'a', 'title': '甲', 'when': '社交时', 'who': 101, 'then': 'b', 'lines': [{'text': '一'}]}, {'key': 'b', 'title': '乙', 'when': '由其他剧情引出', 'then': 'c', 'lines': [{'text': '二'}]}, {'key': 'c', 'title': '丙', 'when': '由其他剧情引出', 'lines': [{'text': '三'}]}])['events']
        a, b, c = [e['id'] for e in made]; self.ask('delete_event', event_id=b)
        self.assertEqual((self.ask('get_event', event=a)['then'], self.terms(c)), (['丙'], [[3, 1, a]])); self.assertTrue(self.ask('check_mod')['ok'])

    def test_what_the_mod_added_to_an_original_event_goes_with_it(self):
        self.ask('adopt_original', event_id=1001); self.ask('add_lines', event=1001, after=1001001, lines=[{'text': '多出来的'}])
        self.ask('delete_event', event=1001); self.assertEqual((self.read('EvtCfg'), self.read('TalkCfg')), ({k: v for k, v in self.read('EvtCfg').items() if k != '1001'}, {k: v for k, v in self.read('TalkCfg').items() if int(k) // 1000 != 1001}))

    def test_an_event_is_put_between_two_others(self):
        a, b, c = self.chain('甲', '乙', '丙'); line = [{'text': '新'}]
        new = self.ask('create_events', events=[{'title': '新', 'when': '社交时', 'who': 101, 'after': '甲', 'before': '乙', 'lines': line}])['events'][0]['id']
        self.assertEqual((self.terms(new), self.terms(b)), ([[3, 1, a]], [[3, 1, new]])); self.assertEqual([f['events'] for f in self.side('event-folders.json').values()], [[a, new, b, c]])
        front = self.ask('create_events', events=[{'title': '最前', 'when': '社交时', 'who': 101, 'before': '丙', 'lines': line}])['events'][0]['id']; self.assertEqual((self.terms(front), self.terms(c)), ([[3, 1, b]], [[3, 1, front]]), 'without `after` it waits for what the other one waited for')

    def test_what_follows_at_once_can_be_set_and_taken_away(self):
        event, _ = self.scene(); after, _ = self.event({'text': '后来'}, title='后来', when='必选事件按钮', after=event)
        got = self.ask('update_event', event=event, then='后来'); self.assertEqual((got['then'], self.read('EvtCfg')[str(after)]['type'], self.terms(after)), (['后来'], 0, [[3, 1, event]])); self.assertIn('必选事件按钮', got['notes'][0])
        self.assertEqual(self.ask('get_event', event=after)['when'], '由其他剧情引出')
        got = self.ask('update_event', event=event, then='无'); self.assertNotIn('then', got); self.assertIn('不再由', got['problems'][0]); self.assertEqual([t['effect'] for t in self.read('TalkCfg').values() if t['content'] == '结尾'], [[]])

    def test_an_event_leaves_the_action_it_was_tied_to(self):
        event, _ = self.event({'text': '一'}, when='执行指定行动时', action='图书馆自习'); self.assertEqual(self.ask('get_event', event=event)['action'], ['图书馆自习'])
        self.ask('update_event', event=event, when='社交时', who='罗晓', place='教室'); self.assertNotIn('401', self.read('ActionEvtCfg'), 'the original list is in force again')
        # The game rolls for the action and then for the event: three in ten of both is one in eleven.
        got = self.ask('update_event', event=event, when='执行指定行动时', action={'action': '图书馆自习', 'rate': .3}, chance=.3); self.assertIn('机会为 9%', ' '.join(got['notes']))
        self.assertNotIn('notes', self.ask('update_event', event=event, chance=1)); self.assertNotIn('notes', self.ask('update_event', event=event, action={'action': '图书馆自习', 'rate': 1}, chance=.3))

    def test_a_chance_is_written_where_the_game_looks_for_it(self):
        event, _ = self.event({'text': '一'}, chance='50%'); row = lambda: self.read('EvtCfg')[str(event)]
        self.assertEqual((row()['rate'], row()['condition']), (1, [[0, 1, 0.5]]))
        self.assertEqual(self.ask('update_event', event=event, when='可选事件按钮', time='初一')['chance'], .5); self.assertEqual((row()['rate'], row()['condition']), (.5, [[1, 12, 0, 7]]))
        self.ask('update_event', event=event, when='社交时', who=101, chance=1); self.assertEqual((row()['rate'], row()['condition']), (1, [[1, 12, 0, 7]]))
        self.ask('update_event', event=event, not_after=event); self.assertIn('只会出现一次', self.ask('json_file', path='EvtCfg', set={str(event): {'maxcount': 9}})['problems'][0])
        got = self.ask('update_event', event=event, times='不限'); self.assertEqual((got['times'], row()['condition']), ('不限', [[1, 12, 0, 7]])); self.assertIn('不限', self.refused('update_event', event=event, times=-1))

    def test_only_one_of_two_ever_happens(self):
        a, b, c = self.chain('甲', '乙', '丙'); self.ask('update_event', event=b, after=a, exclude='丙'); self.ask('update_event', event=c, after=a)
        self.assertEqual((self.terms(b), self.terms(c)), ([[3, 1, a], [3, -1, c]], [[3, -1, b], [3, 1, a]]))
        d, _ = self.event({'text': '丁'}, title='丁', after=['乙', '丙']); found = self.ask('check_mod')['problems'][0]; self.assertIn('互斥', found['problem']); self.assertIn(f'"after": [[{b}, {c}]]', found['fix'])
        self.ask('update_event', event=d, after={'any': ['乙', '丙']}); self.assertEqual(self.terms(d), [[3, 1, b, c]]); self.assertTrue(self.ask('check_mod')['ok']); self.assertIn('开关', self.refused('update_event', event=d, after=[['甲', '乙', '丙']]))
        self.ask('update_event', event=b, exclude='无'); self.assertEqual((self.terms(b), self.terms(c)), ([[3, 1, a]], [[3, 1, a]]))

    def test_single_conditions_come_and_go(self):
        event, _ = self.scene(); after, _ = self.event({'text': '后来'}, title='后来', after_line='谢了', favor=50)
        thanks = next(int(k) for k, t in self.read('TalkCfg').items() if t['content'] == '谢了'); self.assertEqual(self.terms(after), [[3, 3, thanks], [7, 1, 101, 50]])
        got = self.ask('update_event', event=after, favor=60, add_condition=[[3, 1, '合唱']]); self.assertEqual((self.terms(after), got['replaced']), ([[3, 3, thanks], [7, 1, 101, 60], [3, 1, event]], ['「罗晓」的好感达到 50']))
        self.ask('update_event', event=after, remove_condition=[[3, 3, thanks]], state='完成', note='好'); self.assertEqual((self.terms(after), self.side('event-notes.json')[str(after)]), ([[7, 1, 101, 60], [3, 1, event]], {'state': 'done', 'note': '好'})); self.assertIn('不在现有条件中', self.refused('update_event', event=after, remove_condition=[[3, 3, thanks]]))
        self.ask('adopt_original', event_id=1002); got = self.ask('update_event', event=1002, after='后来'); self.assertIn('[1001, "后来"]', got['notes'][0], 'what the original asked for is not lost without a word'); self.assertNotIn('problems', got, 'nor is it called wrong: it was asked for')
        for given, why in (({'time': '六年级'}, '最早在2007年秋'), ({'not_after': '开学'}, '未触发过')):  # the old one would keep the event from ever coming
            self.ask('delete_event', event_id=1002); self.ask('adopt_original', event_id=1002); got = self.ask('update_event', event=1002, after='后来', **given)
            self.assertTrue(why in got['notes'][0] and '不能一并保留' in got['notes'][0], got); self.assertNotIn('[1001', str(got.get('problems')))

    def test_an_original_event_that_is_given_back_leaves_its_storyline(self):
        event, _ = self.event({'text': '走吧。'}, storyline='主线'); self.ask('adopt_original', event_id=1002)
        self.ask('update_event', event=1002, storyline='主线', note='改过'); self.ask('delete_event', event_id=1002)
        self.assertEqual((next(iter(self.side('event-folders.json').values()))['events'], self.side('event-notes.json')), ([event], {}))
        self.assertEqual(self.ask('batch_edit', replace={'走吧': '来吧'}, storyline='主线')['places'], 1)

    def test_an_order_takes_school_years_and_friendship_along(self):
        a, b, c, d = self.chain('甲', '乙', '丙', '丁')
        for event, time, favor in ((a, '初一', 40), (b, '高一', 30), (c, {'year': 2008, 'season': '冬'}, 90), (d, '初一', 60)): self.ask('update_event', event=event, time=time, favor=favor)
        got = self.ask('order_events', events=['乙', '甲', '丙', '丁']); self.assertTrue(got['unfit'] and got['problems']); self.assertEqual(self.side('event-folders.json')['1']['events'], [b, a, c, d])
        got = self.ask('order_events', events=['乙', '甲', '丙', '丁'], fit=True); self.assertNotIn('problems', got); self.assertTrue(self.ask('check_mod')['ok'])
        self.assertEqual([next(x[3] for x in self.terms(e) if x[0] == 7) for e in (b, a, c, d)], [30, 40, 60, 90]); self.assertIn([2, 3, 2008, 4], self.terms(c), 'a date the author has set stays')
        self.ask('order_events', events=[{'event': d, 'time': '初三', 'favor': 95}, a]); self.assertEqual((self.terms(d), self.terms(a)[-1]), ([[1, 12, 0, 9], [3, 1, c], [7, 1, 101, 95]], [3, 1, d]))

    def test_storylines_are_renamed_joined_and_removed(self):
        a, b, c = self.chain('甲', '乙', '丙'); lines = lambda: {f['name']: f['events'] for f in self.side('event-folders.json').values()}
        got = self.ask('organize_events', storylines=[{'name': '支线', 'events': ['丙']}, {'name': '主线', 'rename': '新主线'}], events={'甲': {'state': '已完成', 'note': '一'}}); self.assertEqual((lines(), got['storylines'][0]['events']), ({'新主线': [a, b], '支线': [c]}, ['甲', '乙']))
        self.ask('organize_events', events={'甲': {'add_note': '二'}}); self.assertEqual(self.side('event-notes.json')[str(a)], {'state': 'done', 'note': '一。二'})
        self.assertIn('支线', self.refused('organize_events', storylines=[{'name': '支线 1', 'rename': 'x'}])); self.assertIn('remove', self.refused('organize_events', storylines=[{'name': '支线', 'delete': True}]))
        self.assertIn('丙', self.ask('organize_events', storylines=[{'name': '支线', 'remove': True}])['notes'][0]); self.assertEqual(lines(), {'新主线': [a, b]}); self.assertIn(str(c), self.read('EvtCfg'))

    def test_what_can_never_come_is_named_with_the_reason(self):
        a, b, c = self.chain('甲', '乙', '丙'); said = lambda: {p['where']: p['problem'] for p in self.ask('check_mod')['problems']}
        self.ask('update_event', event=a, time='2008年秋'); self.ask('update_event', event=b, time='2008年秋'); self.assertIn('当回合开始时', said()['事件 乙'], 'who is met is chosen when a round begins')
        self.ask('update_event', event=b, when='必选事件按钮'); self.assertEqual(set(said()), set(), 'a button lights up in the same round')
        self.ask('update_event', event=b, when='社交时', who=101, time='2008年冬'); post = self.ask('save_post', by='罗晓', text='说说', condition=[[3, 1, c], [2, 10, 2007]]); self.assertIn('还没有发生', ' '.join(post['problems']))
        self.ask('delete_records', remove={'KZoneContentCfg': [post['post']]}); switch = self.ask('create_switch', name='没人开')['id']
        self.assertIn('没有任何剧情开启', self.ask('update_event', event=c, add_condition=[[100, 10, switch]])['problems'][0]); self.ask('edit_line', talk_id=a * 1000 + 1, effect=[[100, 10, switch]]); self.assertTrue(self.ask('check_mod')['ok'])
        d, _ = self.scene(title='丁'); left, right = self.option('左')['id'], self.option('右')['id']; e, _ = self.event({'text': '戊'}, title='戊', after_option=['左', '右']); f, _ = self.event({'text': '己'}, title='己', after=e)
        self.assertEqual([(k, '同一处的选项' in v) for k, v in said().items()], [('事件 戊', True)], 'the cause is named, not everything behind it'); self.ask('update_event', event=e, after_option=[['左', '右']]); self.assertEqual(self.terms(e), [[3, 2, left, right]])
        bound, _ = self.event({'text': '庚'}, title='庚', when='执行指定行动时', action='图书馆自习'); self.assertIn('图书馆自习', self.ask('json_file', path='EvtCfg', set={str(bound): {'type': 2, 'npc': 101, 'rate': .5}})['problems'].__str__()); self.assertIn('不起作用', ' '.join(p['problem'] for p in self.ask('check_mod')['problems']))

    def test_another_caller_is_where_the_author_has_put_the_call(self):
        call = lambda title, screen: self.event({'speaker': '主角', 'text': '喂？', 'background': 'jiaoshi', **screen}, {'speaker': '罗晓', 'text': '是我。'}, {'text': '电话挂断了。'}, title=title, when='接听来电时', time={'grade': '初一'})
        event, lines = call('屋顶来电', {'screen': {'effect': '打电话', 'who': '罗晓', 'background': 'tiantai'}}); got = self.ask('update_event', event=event, who='梁超')
        self.assertEqual(self.talk(lines[0])['screenEffect'], [4007, 202172, 3]); self.assertIn('仍为', got['notes'][0]); self.assertIn('仍有 1 句由“罗晓”说', ' '.join(got['problems']))
        event, lines = call('来电', {}); self.ask('update_event', event=event, who='梁超'); self.assertEqual(self.talk(lines[0])['screenEffect'], [4007, 100, 3], 'a picture nobody has chosen goes with the person')
        self.ask('update_event', event=event, who='梁超', chance=.5); self.assertEqual(self.talk(lines[0])['screenEffect'][2:], [3])

    def test_a_call_begins_and_ends_on_the_phone(self):
        event, (first, last) = self.event({'text': '电话响了。', 'background': 202011}, {'text': '挂断以后，屋里很静。'}, time='初一'); self.ask('update_event', event=event, when='接听来电时')
        self.assertEqual((self.talk(first)['highlights'], self.talk(first)['screenEffect'][0], self.talk(last)['screenEffect'], self.read('EvtCfg')[str(event)]['mapId'], self.ask('check_mod')['problems']), ([0], 4007, [4008], 0, []))
        self.ask('update_event', event=event, when='社交时'); self.assertEqual([self.talk(i)['screenEffect'] for i in (first, last)], [[], []])

    def test_a_script_is_read_branch_by_branch(self):
        event, _ = self.scene(); self.assertEqual([l['text'] for l in self.ask('get_event', event=event)['lines']], ['开头', '选吧：', '左句', '右句', '汇合', '又选：', '谢了', '结尾'])


class Wishes(Tools):
    """What an author wishes for in one sentence is one call, and what one answer shows can be sent back."""
    chain, terms = Structure.chain, Structure.terms

    def test_what_the_tools_say_can_be_written_back(self):
        event, (line, _) = self.event({'text': '一', 'effect': '「智力」 +2'}, {'text': '二', 'condition': ['「智力」达到 30', '已触发剧情「开学」']})
        self.assertEqual(self.talk(line)['effect'], [[1, 1, 1, 2]]); self.assertEqual(self.talk(line)['check'], [[4, 1, 1, 30], [3, 1, 1001]])
        shown = self.ask('get_event', event=event)['lines'][0]
        self.ask('edit_line', talk_id=line, effect=['获得「草莓」 ×2', *shown['effect']]); self.assertEqual(self.talk(line)['effect'], [[60, 1, 5133, 2], [1, 1, 1, 2]])
        self.ask('update_event', event=event, add_condition='「罗晓」的好感达到 30'); says = self.ask('get_event', event=event)['condition']; self.ask('update_event', event=event, remove_condition=says); self.assertEqual(self.terms(event), [])
        self.assertEqual(self.ask('explain_commands', kind='effect', rows=['「智力」 +2', [20, 1, '罗晓', 3]])['items'][0]['row'], [1, 1, 1, 2])
        self.ask('json_file', path='TalkCfg', set={str(line): {'effect': [[20, 1, '罗晓', 3], '「智力」 +2']}}); self.assertEqual(self.talk(line)['effect'], [[20, 1, 101, 3], [1, 1, 1, 2]], 'no name is written into a file')
        self.ask('save_outline', title='线', events=[{'key': 'a', 'title': '甲', 'when': '社交时', 'who': '罗晓', 'plot': '……', 'condition': ['「智力」达到 30', '已触发剧情「开学」']}]); self.assertEqual(self.side('outlines.json')['1']['events'][0]['condition'], [[4, 1, 1, 30], [3, 1, '开学']])
        self.assertIn('是效果', self.refused('update_event', event=event, add_condition=['「智力」 +2'])); self.assertIn('草莓', self.refused('edit_line', talk_id=line, effect='获得「草梅」 ×1')); self.assertIn('无法识别', self.refused('edit_line', talk_id=line, effect='开心一点'))

    # {"梁超": "无"} was written into the event as it stands: a condition the game cannot read.
    def test_the_favor_of_one_of_two_people_can_be_taken_back(self):
        event, _ = self.event({'text': '一'}, favor={'梁超': 20})
        self.assertEqual(self.ask('update_event', event=event, favor={'梁超': '无', '罗晓': 30})['condition'], ['「罗晓」的好感达到 30'])
        self.assertEqual(self.terms(event), [[7, 1, 101, 30]])
        self.ask('update_event', event=event, favor={'罗晓': '无'}); self.assertEqual(self.terms(event), [])

    # “智力 +5” among the conditions: “没有名为‘智力 +’的属性”.
    def test_an_effect_among_the_conditions_is_told_apart_and_so_is_a_condition_among_the_effects(self):
        event, (line,) = self.event({'text': '一'})
        for text, instead in (('智力 +5', '「智力」达到 60'), ('智力+5', '「智力」达到 60'), ('智力 -2 份', '「智力」达到 60'), ('罗晓好感 +5', '「罗晓」的好感达到 30'), ('罗晓的好感 +1 份', '「罗晓」的好感达到 30')):
            with self.subTest(text):
                self.assertIn(f'“{text}”是效果，不能写在这里。条件写需要达到的数值，如“{instead}”。', self.refused('update_event', event=event, add_condition=[text]))
        for text, instead in (('智力达到 60', '「智力」 +5'), ('智力低于 30', '「智力」 +5'), ('罗晓好感达到 30', '「罗晓」的好感 +5')):
            with self.subTest(text):
                self.assertIn(f'“{text}”是条件，不能写在这里。效果写增减的数值，如“{instead}”。', self.refused('edit_line', talk_id=line, effect=text))
        self.assertIn('“获得雨伞”是效果，不能写在这里。', self.refused('update_event', event=event, add_condition=['获得雨伞']))
        said = self.refused('update_event', event=event, add_condition=['智力大于 60']); self.assertIn('无法识别', said); self.assertNotIn('智力大于”', said)
        self.ask('update_event', event=event, add_condition=['智力低于 30', '智力 60']); self.assertEqual(self.terms(event), [[4, 2, 1, 30], [4, 1, 1, 60]])

    def test_a_difficulty_is_found_by_its_name(self):
        for word in ('判定', '普通难度', '智力 检定'):
            found = self.ask('list_commands', kind='condition', query=word)['items'][0]; self.assertEqual(found['template'][:2], [4, 44], word); self.assertIn('1 普通', str(found['params']))

    def test_an_option_that_failed_leads_to_another_try(self):
        event, (_, ask, won, lost, _) = self.event({'text': '一'}, {'text': '选', 'options': [{'text': '跳', 'check': CHECK, 'lines': [{'text': '过了'}], 'fail_lines': [{'text': '没过'}]}]}, {'text': '完'})
        jump, more = self.option('跳')['id'], [{'text': '再跳', 'check': CHECK, 'goto': won, 'goto_if_failed': '没过'}, {'text': '放弃', 'goto': lost}]
        self.ask('set_options', talk_id=ask, options=[{'id': jump, 'condition': [[3, -1, 1001]], 'fail_lines': [{'text': '擦边', 'options': more}]}, {'text': '跳', 'condition': [[3, 1, 1001]], 'goto': won}])
        texts = [o['text'] for o in self.ask('get_event', event=event)['lines'][1]['options']]; self.assertEqual(texts, ['跳', '跳'])
        self.assertEqual(self.played(event, 0, '失败', '再跳', '失败'), ['一', '选', '擦边', '没过', '完']); self.assertEqual(self.played(event, 0, '失败', '放弃'), ['一', '选', '擦边', '没过', '完'])
        numbers = [k for t in self.read('TalkCfg').values() for k in t['option'] if k != 1]; self.assertEqual((len(numbers), len(set(numbers))), (4, 4), 'no two options share a number')
        made = self.ask('create_events', events=[{'title': '新', 'when': '社交时', 'who': '罗晓', 'lines': [{'text': '甲'}, {'text': '乙', 'options': [{'text': '回', 'goto': '甲', 'condition': [[3, -1, 1001]]}, {'text': '走'}]}, {'text': '丙'}]}])
        self.assertEqual(self.option('回')['talkId'], [made['events'][0]['lineIds'][0]])

    def test_an_option_that_takes_the_place_of_another_says_so(self):
        _, (ask,) = self.event({'text': '选', 'options': [{'text': '跳', 'condition': [[3, 1, 1001]]}, {'text': '走'}]})
        got = self.ask('set_options', talk_id=ask, options=[{'text': '跳', 'condition': [[3, -1, 1001]]}]); self.assertIn('已有的选项', got['notes'][0]); self.assertEqual(len(self.talk(ask)['option']), 2)
        self.ask('set_options', talk_id=ask, options=[{'text': '跳', 'condition': '无'}]); self.assertEqual(self.option('跳')['precondition'], [])

    def test_what_is_given_at_a_question_one_comes_back_to_is_pointed_out(self):
        event, (_, ask, *_) = self.event({'text': '一'}, {'text': '听哪首', 'effect': [[1, 1, 1, 4]], 'options': [{'text': '左', 'lines': [{'text': '鼓声'}]}, {'text': '走吧'}]}, {'text': '完'}); left = self.option('左')['id']
        got = self.ask('set_options', talk_id=ask, options=[{'id': left, 'condition': [[3, -2, left]]}], rejoin_to=ask); self.assertIn('再结算一次', got['problems'][0]); self.assertEqual(self.played(event, '左', '走吧'), ['一', '听哪首', '鼓声', '听哪首', '完'])

    def test_an_original_event_steps_back_for_one_of_the_mods_own(self):
        mine, _ = self.event({'text': '重写'}, title='我的开学', after=1001); self.assertIn('off=true', self.refused('delete_event', event_id=1001))
        got = self.ask('adopt_original', event_id='开学', off=True); self.assertEqual(self.terms(1001)[0], [999, 999]); self.assertIn('运动会', got['problems'][0]); self.assertNotIn('1002', self.read('EvtCfg'))
        got = self.ask('adopt_original', event_id=1001, instead='我的开学'); self.assertIn('运动会', str(got['notes'])); self.assertEqual(self.terms(mine), [], 'it cannot wait for the one it replaces'); self.assertNotIn('problems', got); self.assertEqual((self.terms(1002), self.terms(1001)), ([[3, 1, mine]], [[999, 999], [1, 12, 0, 7]]))
        self.assertEqual(self.read('TalkCfg').keys() & {'1001001', '1002001'}, set(), 'their lines stay the game’s own'); self.assertEqual(self.ask('get_event', event=1002)['lines'][0]['text'], '加油！')
        self.ask('delete_event', event_id=1001); self.assertNotIn('1001', self.read('EvtCfg'))

    def test_an_event_is_switched_off_and_on_again(self):
        a, b = self.chain('甲', '乙'); was = self.terms(b); got = self.ask('update_event', event=b, times=0); self.assertIn('停用', got['notes'][0]); self.assertEqual(self.terms(b), [[999, 999], *was])
        self.assertIn('已停用', str(self.ask('mod_overview')['storylines'])); self.ask('update_event', event=b, times=1); self.assertEqual(self.terms(b), was)

    def test_the_other_one_of_two_stays_when_one_is_deleted(self):
        him, _ = self.event({'text': '他', 'options': [{'text': '给他'}]}, title='甲版', gender='男'); her, _ = self.event({'text': '她', 'options': [{'text': '给她'}]}, title='乙版', gender='女')
        one, two = self.option('给他')['id'], self.option('给她')['id']; _, (line, _, _) = self.event({'text': '后来'}, {'text': '记得', 'condition': [[3, 2, one, two]]}, {'text': '完'}, title='后来', after=[['甲版', '乙版']])
        post = self.ask('save_post', by='罗晓', text='到了', condition=[[3, 1, him, her]])['post']; got = self.ask('delete_event', event_id=her)
        self.assertNotIn('problems', got); self.assertEqual((self.talk(line)['check'], self.read('KZoneContentCfg')[str(post)]['cond']), ([[3, 2, one]], [[3, 1, him]]))
        _, (ask, *_) = self.event({'text': '选', 'options': [{'text': '甲'}, {'text': '乙'}, {'text': '丙'}]}, title='选'); a, b = (self.option(t)['id'] for t in '甲乙'); late, _ = self.event({'text': '晚'}, title='晚', condition=[[3, 2, a, b], [3, -2, b]])
        got = self.ask('set_options', talk_id=ask, options=[{'id': b, 'remove': True}]); self.assertNotIn('problems', got); self.assertEqual(self.terms(late), [[3, 2, a]])
        self.assertIn('不会再成立', self.ask('set_options', talk_id=ask, options=[{'id': a, 'remove': True}])['problems'][0], 'nothing is left to wait for: that is for the author')

    def test_a_line_for_her_does_not_end_up_on_his_side(self):
        event, (_, his, end) = self.event({'text': '一'}, {'text': '老弟'}, {'text': '完'}); self.ask('edit_line', talk_id=his, gender='女', text='小心')
        got = self.ask('add_lines', event=event, after=his, lines=[{'text': '记得带', 'gender': '女'}]); self.assertIn('只有男主角会看到', got['notes'][0]); self.assertNotIn('problems', got)
        self.assertEqual((self.played(event, gender='女'), self.played(event, gender='男')), (['一', '小心', '记得带', '完'], ['一', '老弟', '完']))

    def test_a_circle_is_cut_where_it_can_be_cut(self):
        event, (first, ask, last) = self.event({'text': '一'}, {'text': '选', 'options': [{'text': '好'}, {'text': '不'}]}, {'text': '三'}); self.ask('add_lines', event=event, after=last, lines=[{'text': '又选', 'options': [{'text': '再来', 'goto': first}, {'text': '还来', 'goto': ask}]}])
        found = self.ask('check_mod', event=event)['problems'][0]; self.assertEqual(found['id'], last); tool, given = found['fix'].split(' ', 1); self.ask(tool, **json.JSONDecoder().raw_decode(given)[0]); self.assertNotIn('反复循环', str(self.ask('check_mod', event=event)))

    def test_a_storyline_takes_its_guestbook_along(self):
        event, _ = self.event({'text': '一'}, title='开学', time={'round': 33}); self.ask('organize_events', storylines=[{'name': '书店', 'events': [event]}])
        got = self.ask('save_records', set={'KZoneMessageBoardCfg': {'new:a': {'roles': ['罗晓', '主角'], 'content': '踩踩', 'round': 34, 'cond': [[3, 1, event]]}}}); first = next(k for k in self.read('KZoneMessageBoardCfg'))
        self.ask('save_records', set={'KZoneMessageBoardCfg': {str(int(first) + 1): {'id': int(first) + 1, 'roles': ['主角', '主角'], 'content': '谢谢', 'round': 35, 'reply': int(first), 'cond': [[999, 1000]]}}})
        self.assertEqual(len(self.ask('batch_edit', storyline='书店', shift_years=1)['times']), 3, got); self.ask('batch_edit', storyline='书店', shift_years=1, apply=True)
        self.assertEqual([r['round'] for r in self.read('KZoneMessageBoardCfg').values()], [40, 41])

    def test_another_background_leaves_the_movements_alone(self):
        event, (one, *_) = self.event({'text': '一', 'speaker': '罗晓'}); row = self.talk(one); there_and_back = [[101, 1001, 1], [101, 3004, 300], [101, 3004, -300]]
        self.ask('json_file', path='TalkCfg', set={str(one): {'bg': 1, 'roles': there_and_back}})
        import mod_texts
        self.assertEqual(mod_texts._once_each('TalkCfg', {'roles': [list(a) for a in there_and_back]}, {'roles': there_and_back})['roles'], there_and_back)
        self.assertEqual(mod_texts._once_each('TalkCfg', {'roles': [[101, 1001, 1], [101, 1001, 2]]}, {'roles': [[101, 1001, 1], [102, 1001, 2]]})['roles'], [[101, 1001, 1]])

    def test_things_and_books_are_told_apart_by_their_number(self):
        from studio_logic import logic
        exists = lambda table, ident: (table, ident) in {('ItemCfg', 5), ('BookCfg', 7), ('PersonCfg', 101)}; wrong = lambda kind, row: bool(logic().problems(kind, [row], exists, lambda *_: '名'))
        self.assertEqual([wrong('effect', r) for r in ([60, 1, 7, 1], [60, -1, 7, 1], [60, 2, 5, 1], [60, 100, 1, 7, 101], [60, 1, 9, 1])], [False, False, False, False, True])
        self.assertEqual([wrong('condition', r) for r in ([60, 1, 5], [60, 1, 7])], [False, True])

    def test_the_second_message_waits_for_an_answer(self):
        self.assertIn('须由主角回复', self.refused('save_messages', sender='罗晓', messages=['在吗', '有事找你']))
        self.ask('save_messages', sender='罗晓', messages=['在吗', {'replies': ['在']}, '有事找你', '很急'])

    def test_half_a_year_of_school_is_the_same_everywhere(self):
        from studio_records import round_of
        from studio_logic import rounds_of
        for said in ('初二下学期', '初二秋', '高三', '2008年9月', '初三下学期'):
            self.assertEqual(round_of(said), rounds_of(said)[0], said)
        self.assertEqual(self.refused('save_records', set={'NewsCfg': {'new:a': {'round': '初二下半场', 'big': '甲'}}})[:3] != '', True)

    def test_no_chance_at_all_is_written_where_the_game_looks(self):
        from studio_plot import odds, set_odds
        row = {'type': 1, 'rate': 0, 'probability': [1], 'condition': []}
        set_odds(row, 0)
        self.assertEqual((row['probability'], odds(row)), ([], 0))

    def test_a_switch_is_taken_out_of_a_story(self):
        for state, left, lines in (('开启', '开的', ['一', '有他', '完']), ('关闭', '关的', ['一', '没他', '完'])):
            with self.subTest(state=state):
                switch = self.ask('create_switch', name='帮他' + state)['id']; is_, not_ = [[100, 10, switch]], [[100, -10, switch]]
                begin, _ = self.event({'text': '起', 'effect': [*is_, [1, 1, 1, 2]]}, title='起' + state); event, (one, on, *_) = self.event({'text': '一'}, {'text': '有他'}, {'text': '完', 'options': [{'text': '找他' + state, 'condition': is_, 'lines': [{'text': '来了'}]}, {'text': '走'}]}, title='画展' + state)
                off = self.ask('add_lines', event=event, after=on, lines=[{'text': '没他'}])['lineIds'][0]; end = self.talk(off)['nextTalk']; self.ask('edit_line', talk_id=on, next=end[0]); self.ask('edit_line', talk_id=one, check=is_, next=on, next_if_failed=off)
                a, _ = self.event({'text': 'a'}, title='开的' + state, condition=is_); b, _ = self.event({'text': 'b'}, title='关的' + state, condition=not_); after, _ = self.event({'text': 'c'}, title='之后' + state, after=[[a, b]]); post = self.ask('save_post', by='罗晓', text='动态' + state, condition=is_)['post']
                got = self.ask('delete_records', remove={'ToggleCfg': [switch]}, switch_as=state); self.assertNotIn('problems', got); events = self.read('EvtCfg'); titles = {r['title'] for r in events.values()}
                self.assertEqual((self.played(event, '走'), {t for t in titles if t.startswith(('开的', '关的')) and t.endswith(state)}, self.terms(after)), (lines, {left + state}, [[3, 1, a if state == '开启' else b]]))
                self.assertEqual((str(post) in self.read('KZoneContentCfg'), '找他' + state in {r['content'] for r in self.read('OptionCfg').values()}), (state == '开启',) * 2); self.assertNotIn(str(switch), json.dumps([self.read(t) for t in ('EvtCfg', 'TalkCfg', 'OptionCfg', 'KZoneContentCfg')]))
                self.assertEqual(self.terms(a) if state == '开启' else None, [[3, 1, begin]] if state == '开启' else None, 'it still comes after the story that turned the switch')

    def test_rewards_and_music_change_for_a_whole_storyline(self):
        event, (one, two) = self.event({'text': '一', 'music': '微醺', 'effect': [[20, 1, 101, 8], [1, 1, 1, 5], [60, 1, 5133, 1]]}, {'text': '二', 'effect': [[20, 1, 101, -8], [1, 1, 1, 1]], 'options': [{'text': '好', 'effect': [[1, 1, 1, 4]]}, {'text': '不'}]}, storyline='主线'); other, (far,) = self.event({'text': '别处', 'music': '微醺', 'effect': [[1, 1, 1, 6]]}, title='别处')
        wish = {'amounts': {'好感': {'max': 5}, '智力': '-50%'}, 'storyline': '主线'}; self.assertEqual((self.ask('batch_edit', **wish)['preview'], self.talk(one)['effect'][0]), (True, [20, 1, 101, 8])); self.ask('batch_edit', **wish, apply=True)
        self.assertEqual((self.talk(one)['effect'], self.talk(two)['effect'], self.option('好')['effect'], self.talk(far)['effect']), ([[20, 1, 101, 5], [1, 1, 1, 3], [60, 1, 5133, 1]], [[20, 1, 101, -8], [1, 1, 1, 1]], [[1, 1, 1, 2]], [[1, 1, 1, 6]]))
        got = self.ask('batch_edit', swap={'music': {'微醺': 10}}, storyline='主线', apply=True); self.assertEqual((got['places'], self.ask('get_event', event=event)['lines'][0]['music'], self.ask('get_event', event=other)['lines'][0]['music']), (1, '心动', '微醺'))


class People(Tools):
    def test_a_new_person_can_be_used_at_once(self):
        person = self.ask('save_person', name='小满', gender='男', social='可社交', nickname='满满', personality={'外向': -3, '开放': 5}, gifts={}, outfits={'1': '冬装'}, space={'signature': '你好'})['person']
        event, (line,) = self.event({'speaker': '小满', 'text': '一', 'outfit': {'小满': '冬装'}}, who='小满')
        self.assertEqual((self.talk(line)['roleIds'], self.read('EvtCfg')[str(event)]['npc']), ([person], person))
        self.assertIn([person, 3006, 1], self.talk(line)['roles'])
        self.assertEqual(self.read('PersonGrowCfg')[str(person)]['personalitys'][:4], [0, 3, 5, 0])
        root = self.ask('save_messages', sender='小满', messages=['在吗'])['root']
        self.assertEqual((self.read('PhoneMsgCfg')[str(root)]['role'], self.read('KZoneProfileCfg')[str(person)]['desc']), (person, '你好'))

    # `start` is also the word for the first line of a page, and was cut to size as if it were a number.
    def test_a_person_starts_with_the_given_values_and_a_whole_birthday(self):
        person = self.ask('save_person', name='小满', social='可社交', start=[20, 25, 15], birthday=[1995, 6, 21])['person']
        self.assertEqual((self.read('PersonGrowCfg')[str(person)]['attr'], self.read('PersonCfg')[str(person)]['birthday']), ([20, 25, 15], [1995, 6, 21]))
        self.assertIn('[年, 月, 日]', self.refused('save_person', person=person, birthday=[6, 21]))

    def test_changing_a_person_keeps_the_rest(self):
        self.write('PersonCfg', rows({'id': 1300001, 'name': '小满', 'init': [2, 7], 'gender': 1, 'birthday': [1996, 1, 2], 'url': ['Mods\\x\\a.png'], 'future': {'keep': 1}}))
        before = self.read('PersonCfg')['1300001']
        self.ask('save_person', person='小满', introduction='转学生')
        self.assertEqual(self.read('PersonCfg')['1300001'], {**before, 'introduction': '转学生', 'nicknames': ['', '']})

    # Every trait that is not mentioned goes back to 10.
    def test_changing_one_trait_keeps_the_others(self):
        person = self.ask('save_person', name='小满', personality={'外向': -3, '开放': -5, '感性': 8, '随性': -10})['person']
        self.ask('save_person', person=person, personality={'外向': 5})
        self.assertEqual(self.read('PersonGrowCfg')[str(person)]['personalitys'], [5, 0, 0, 5, 8, 0, 0, 10])

    # Whatever is not 男 becomes 女, also “male” and “男生”.
    def test_what_contradicts_itself_is_pointed_out(self):
        self.write('PersonAttrCfg', rows({'id': 30, 'name': '零花钱'})); records = lambda **t: self.ask('save_records', set=t)
        for name in ('陈和', '沈和'):
            self.ask('save_person', name=name, nickname='阿和', telephone='13800000001', social='可社交')
        self.event({'text': '｛0｝，早。'}, {'text': '你付了五块钱，买了两串。', 'effect': [[1, 1, 30, 5]]}, title='端午龙舟', time='2009年秋'); self.event({'text': '他把草帽扣在你头上。', 'effect': [[60, 1, '草莓', 1]]}, title='乙')
        records(ItemCfg={'new:h': {'name': '草帽'}}, PersonStateCfg={'new:s': {'name': '着凉', 'desc': '三回合后好转。', 'duration': 0}}, IntentCfg={'new:g': {'name': '用功', 'desc': '智力达到 30。', 'demand': [[4, 2, 1, 30]], 'condition': [[3, 1, 1001]]}})
        self.ask('save_messages', sender='陈和', messages=['我叫沈和，刚加上。'], condition=[[3, 1, 1001]]); self.ask('create_external_dialogue', name='谢礼', lines=[{'speaker': '沈和', 'text': '谢了。'}], uses=[{'kind': 'gift', 'npc': '陈和', 'item': '草莓'}])
        hints = ' '.join(h['hint'] for h in self.ask('check_mod')['hints'])
        for word in ('电话 13800000001', '目标一出现就可能已经完成', '对话却由“沈和”说', '说明写“三回合”', '全角括号', '零花钱却 +5', '提到“草帽”，得到的却是“草莓”', '写的是端午', '自称“沈和”，发件人却是“陈和”'):
            self.assertIn(word, hints)

    def test_a_storyline_adds_up_and_its_remark_goes_on(self):
        options = [{'text': '好', 'lines': [{'speaker': '罗晓', 'text': '嗯！', 'effect': [[20, 1, '罗晓', 5]]}]}, {'text': '不好', 'lines': [{'speaker': '罗晓', 'text': '哦。', 'effect': [[20, 1, '罗晓', 2]]}]}]
        self.event({'text': '去吗？', 'options': options}, {'text': '灯亮了。', 'effect': [[20, 1, '罗晓', 3]]}, title='甲', storyline='晓线'); self.event({'text': '又见面了。', 'effect': [[20, 1, '罗晓', 5]]}, title='乙', storyline='晓线', favor=40)
        got = self.ask('review_event', storyline='晓线')['favor']['罗晓']; self.assertEqual((got['most'], got['least'], got['perEvent'], got['required']), (13, 10, {'甲': '5 至 8', '乙': 5}, {'乙': 40}))
        self.ask('organize_events', storylines=[{'name': '晓线', 'note': '慢热。'}]); self.ask('organize_events', storylines=[{'name': '晓线', 'add_note': '合计 13。'}])
        self.assertEqual(next(iter(self.side('event-folders.json').values()))['note'], '慢热。合计 13。'); self.assertIn('慢热', str(self.ask('organize_events', storylines=[{'name': '晓线', 'note': '重写'}])['notes']))

    def test_a_gender_in_other_words_is_not_turned_round(self):
        wrong, answer = self.call('save_person', {'name': '小满', 'gender': 'male'})
        self.assertTrue(wrong or self.read('PersonCfg')[str(answer['person'])]['gender'] == 1)

    # A record -1 makes the whole table unreadable: no person of the mod can be found any more.
    def test_the_narrator_is_not_saved_as_a_person(self):
        self.ask('save_person', name='小满')
        self.call('save_person', {'person': '旁白', 'introduction': '画外音'})
        self.assertEqual(self.ask('list_persons', query='小满')['total'], 1)

    def test_a_text_conversation_is_linked_the_way_it_was_written(self):
        root = self.ask('save_messages', sender='罗晓', condition=[[3, 1, 1001]], messages=['在吗？', {'replies': [{'text': '在', 'then': ['太好了']}, {'text': '不在', 'effect': [[20, 1, 101, -1]]}]}, '那就这样'])['root']
        found = self.read('PhoneMsgCfg')
        told = lambda ident: [found[str(ident)]['content'], *(told(n) for n in found[str(ident)]['next'])]
        self.assertEqual(told(root), ['在吗？', ['在', ['太好了', ['那就这样']]], ['不在', ['那就这样']]])
        self.assertEqual((root % 100, found[str(root)]['cond'], sorted({m['role'] for m in found.values()})), (1, [[3, 1, 1001]], [0, 101]))
        self.ask('save_messages', sender='罗晓', root=root, messages=['重写'])
        self.assertEqual({k: m['content'] for k, m in self.read('PhoneMsgCfg').items()}, {str(root): '重写'})

    # A fourth reply is left out, a misspelt field sends the word “None”, a plain text becomes one message per letter. All of them “saved”.
    def test_every_message_is_written_or_refused(self):
        for messages, texts in ((['选', {'replies': [{'text': t} for t in '一二三四']}], {'选', '一', '二', '三', '四'}), ([{'content': '在吗'}], {'在吗'}), ('在吗', {'在吗'})):
            self.write('PhoneMsgCfg', {})
            wrong, _ = self.call('save_messages', {'sender': '罗晓', 'messages': messages})
            self.assertTrue(wrong or {m['content'] for m in self.read('PhoneMsgCfg').values()} == texts, (messages, self.read('PhoneMsgCfg')))

    # `root` must be the first message. With any other number the thread is replaced by a message that the game never sends.
    def test_rewriting_from_a_later_message_does_not_remove_the_thread(self):
        root = self.ask('save_messages', sender='罗晓', messages=['在吗', '想问你件事'])['root']
        self.call('save_messages', {'sender': '罗晓', 'root': root + 1, 'messages': ['改过']})
        self.assertIn(str(root), self.read('PhoneMsgCfg'))

    # Everything that is not repeated is emptied: comments, likes, pictures, conditions and views.
    def test_correcting_a_post_keeps_comments_and_likes(self):
        post = self.ask('save_post', by='罗晓', text='今天的晚霞', likes=['梁超'], comments=[{'by': '梁超', 'text': '好看'}], condition=[[3, 1, 1001]])['post']
        before = self.read('KZoneContentCfg')[str(post)]
        self.ask('save_post', post=post, by='罗晓', text='今天的晚霞真美')
        self.assertEqual((self.read('KZoneContentCfg')[str(post)], len(self.read('KZoneCommentCfg'))), ({**before, 'content': '今天的晚霞真美'}, 1))

    def test_a_picture_of_a_post_has_to_be_in_the_mod(self):
        self.assertIn('import_assets', self.refused('save_post', by='罗晓', text='晴', pictures=['/tmp/a.png'])); self.assertIn('没有名为“合影”', self.refused('save_post', by='罗晓', text='晴', pictures=['合影']))

    def test_a_dialogue_outside_events_is_played_where_it_was_bound(self):
        made = self.ask('create_external_dialogue', name='送草莓', lines=[{'speaker': '罗晓', 'text': '给我的？', 'enter': '中'}, {'text': '她收下了。'}], uses=[{'kind': 'gift', 'npc': '罗晓', 'item': 5133}])
        gift = self.read('GiftEvtCfg')[str(made['uses'][0]['recordId'])]
        self.assertEqual((gift['npc'], gift['item'], gift['talkId']), ([101], 5133, [[made['lineIds'][0]]]))
        self.assertEqual([(f['name'], f['firstText'], f['uses'][0]['where']) for f in self.ask('list_external_dialogues')['folders']], [('送草莓', '给我的？', '送礼：送罗晓草莓')])

    # One use without an item, and no later dialogue is bound any more: every answer repeats “礼物无效。” without saying whose.
    def test_an_unfinished_use_does_not_block_the_next_one(self):
        self.call('create_external_dialogue', {'name': '没写完', 'lines': [{'text': '一'}], 'uses': [{'kind': 'gift', 'npc': '罗晓'}]})
        self.ask('create_external_dialogue', name='送草莓', lines=[{'text': '二'}], uses=[{'kind': 'gift', 'npc': '罗晓', 'item': 5133}])
        self.assertEqual([g['item'] for g in self.read('GiftEvtCfg').values()], [5133])

    # A use given as a word is stored, and list_external_dialogues ends in an AttributeError for good.
    def test_a_use_that_is_no_object_does_not_close_the_list(self):
        self.call('create_external_dialogue', {'name': '外', 'lines': [{'text': '一'}], 'uses': ['gift']})
        self.ask('list_external_dialogues')

    def test_a_card_quotes_the_authors_own_game(self):
        """The repository holds the numbers of these lines and not a word of them."""
        import assistant_rules
        people = json.loads((HERE / 'ai-knowledge.json').read_text(encoding='utf-8'))['people']
        self.assertEqual([k for k, v in people.items() if re.search(r'^原话：(?!\[[\d ]+\]$)', v['text'], re.M)], [])
        made_up = {'topics': {}, 'people': {'罗晓': {'text': '说话：短。\n原话：[1001002 99 1001003]\n情绪：平静。', 'names': []}}}
        self.ask('list_persons')  # whoever has opened the game last
        with mock.patch.object(assistant_rules, '_book', lambda: made_up):
            self.assertEqual(assistant_rules.card('罗晓'), '说话：短。\n原话：你好呀。／以后多关照。\n情绪：平静。')
            with mock.patch.object(assistant_rules, 'native', None):
                self.assertEqual(assistant_rules.card('罗晓'), '说话：短。\n情绪：平静。')


def tagged(ident, name):
    return {'id': ident, 'name': name}


# ── more of the original for people and the things around them ── tags stand there again for the words each person has for them
WORLD = {
    'ItemTagCfg': rows(*(tagged(n, t) for n, t in enumerate('默认 学习用品 玩具 零食 运动 装饰品 手工 工具 知识书籍 故事书籍 纪念品 艺术/乐器'.split())), tagged(301, '学习用品'), tagged(20303, '零食')),
    'PersonAttrCfg': rows(*({'id': i, 'name': [n]} for i, n in ((0, '心情'), (1, '智力'), (2, '情商'), (7, '精力'), (10, '阅历'), (30, '零花钱')))),
    'PersonGrowCfg': rows({'id': 101, 'attr': [30, 15, 15], 'grow': [[4, 2, 2]] * 12, 'personalitys': [10, 0, 10, 0, 10, 0, 10, 0], 'speciality': 301, 'trait': 302, 'minigame': 41, 'items': [5133], 'ItemPref': [[1, 0], [3, 1]], 'focusAttrId': 1, 'state': [], 'order': 1, 'className': [1, 1, 1, 1], 'studyRank': [3, 15, 25], 'examRank': []}),
    'TraitsCfg': rows({'id': 301, 'name': '书迷', 'effect': []}, {'id': 302, 'name': '洞察', 'effect': []}),
    'MinigameCfg': rows({'id': 41, 'name': '音游'}, {'id': 12, 'name': 'QTE'}), 'MinigameActionCfg': rows(*({'id': 4100 + n, 'cost': 5 * n, 'needRelation': 2, 'mode': n, 'effect': [[1, 1, 0, 5]], 'startTalk': 0, 'winTalk': 0, 'loseTalk': 0} for n in (1, 2))),
    'NewsCfg': rows({'id': 3301, 'round': 33, 'big': '头条', 'type': 0, 'content': '', 'comments': [], 'cond': [], 'effects': [], 'img': None}), 'NewsTypeCfg': rows({'id': 0, 'title': '热门'}),
    'BookCfg': rows({'id': 3005, 'name': '《小夫子》', 'type': 3001, 'value': 1, 'capacity': 40}), 'RelationCfg': rows(tagged(4, '密友')), 'ItemTypeCfg': rows(tagged(1, '消耗品'), tagged(2, '珍视物品'), tagged(3, '书籍')),
}


class World(Tools):
    """People, their telephones and the things around them, asked for the way an author speaks."""

    def setUp(self):
        super().setUp()
        catalog = json.loads(CATALOG)
        catalog['tables'].update(WORLD)
        (game_cache(self.root / 'Game') / 'game-catalog.json').write_text(json.dumps(catalog, ensure_ascii=False), encoding='utf-8')

    def records(self, **tables):
        return self.ask('save_records', set=tables)

    def friend(self, name='小满', **more):
        return self.ask('save_person', name=name, social='可社交', **more)['person']

    # A thing nobody can own (maxcount 0), goods that are never on the shelf (probability 0), a job that ends the game with an error (no weight).
    def test_a_new_record_works_without_the_fields_nobody_thinks_of(self):
        got = self.records(ItemCfg={'new:k': {'name': '书签', 'type': '珍视物品', 'itemTag': '手工', 'value': 3}}, ShopCfg={'new:k': {'price': 6}}, DIYCfg={'书签': {'lv': 1, 'cost': 40}}, BookCfg={'new:b': {'name': '拓印手册', 'type': '知识'}})
        item, book = str(got['ids']['new:k']), str(got['ids']['new:b'])
        self.assertEqual({f: self.read('ItemCfg')[item][f] for f in ('type', 'itemTag', 'maxcount')}, {'type': 2, 'itemTag': [6], 'maxcount': 1})
        self.assertEqual({f: self.read('ShopCfg')[item][f] for f in ('type', 'maxcount', 'probability')}, {'type': 2, 'maxcount': 1, 'probability': 1})
        self.assertEqual((self.read('BookCfg')[book]['name'], self.read('BookCfg')[book]['type'], book[0], set(self.read('DIYCfg'))), ('《拓印手册》', 3002, '3', {item}))
        got = self.records(ItemCfg={'书签': {'type': '消耗品', 'effect': [[1, 1, '心情', 5]]}})
        self.assertEqual(([self.read('ItemCfg')[item][f] for f in ('effect', 'usingEffect')], len(got['notes'])), ([[], [[1, 1, 0, 5]]], 1), 'the game never looks at the other field of what is eaten')
        job = self.records(JobCfg={'new:j': {'name': '插画师', 'needAttrs': {'智力': .5, '情商': 1.5}}})
        self.assertEqual([self.read('JobCfg')[str(job['ids']['new:j'])][f] for f in ('weight', 'needAttrs')], [[300, 1500, 2500], [[1, .5], [2, 1.5]]])
        self.assertEqual((job['new'][0]['name'], job['new'][0]['属性评分系数']), ('插画师', '智力 0.5；情商 1.5'))
        self.assertTrue(any('没有解锁途径' in p for p in job['problems']), 'what cannot work is said at once')

    def test_names_and_new_numbers_are_understood_wherever_a_number_belongs(self):
        self.records(PersonStateCfg={'1230001': {'name': '听故事上瘾', 'duration': 2, 'effect': [[1, 11, '心情', 1]]}}, ActionCfg={'1230002': {'name': '讲古', 'map': '天台', 'cost': {'精力': 15}, 'beginTime': '2010年9月', 'effect': [[1, 1, '阅历', 3], [7, 2, '听故事上瘾']]}}, ActionEvtCfg={'讲古': {'evts': ['运动会'], 'rate': '50%'}})
        action = self.read('ActionCfg')['1230002']
        self.assertEqual({f: action[f] for f in ('map', 'cost', 'beginTime', 'effect', 'attrs')}, {'map': 7, 'cost': [[7, 15]], 'beginTime': [2010, 9], 'effect': [[1, 1, 10, 3], [7, 2, 1230001]], 'attrs': ['10']})
        self.assertEqual({f: self.read('ActionEvtCfg')['1230002'][f] for f in ('evts', 'rate')}, {'evts': [1002], 'rate': .5})
        self.assertTrue(self.ask('check_mod')['ok'], 'what an action costs is no effect')
        self.records(MapCfg={'天台': {'name': '屋顶'}})
        self.assertEqual({k: r['name'] for k, r in self.read('MapCfg').items()}, {'7': '屋顶'})
        self.assertIn('没有名为“没有这里”', self.refused('save_records', set={'ActionCfg': {'讲古': {'map': '没有这里'}}}))
        _, (line,) = self.event({'text': '一', 'effect': [[20, 1, '罗晓', 5]]})
        self.assertEqual(self.talk(line)['effect'], [[20, 1, 101, 5]])
        self.assertEqual([self.ask('list_commands', kind='effect', query=q)['items'][0]['template'] for q in ('阅历', '罗晓 好感')], [[1, 1, 10, 1], [20, 1, 101, 10]])

    # {"InteractCfg": {"1730501": …}} meant a new one and wrote over the author's own. The answer was: saved.
    def test_the_answer_says_what_was_there_before(self):
        self.friend()
        for text in ('正在和小满一起投篮', '正在和小满聊天'):
            got = self.records(InteractCfg={'1730501': {'npc': '小满', 'name': '小满', 'text': text, 'map': [7], 'cond': []}})
        self.assertEqual(got['changed'][0]['标题'], '“正在和小满一起投篮” → “正在和小满聊天”')
        self.assertIn('原为“正在和小满一起投篮”', got['problems'][0])
        self.assertIn('没有改动', self.records(InteractCfg={'1730501': {'text': '正在和小满聊天'}})['note'])

    def test_news_and_levels_are_numbered_the_way_the_game_looks_for_them(self):
        news = lambda: {k: r['big'] for k, r in self.read('NewsCfg').items()}
        got = self.records(NewsCfg={'new:a': {'round': '2008年9月', 'big': '甲'}, 'new:b': {'round': 33, 'big': '乙'}}, MinigameActionCfg={'new:c': {'game': '罗晓', 'cost': 30, 'mode': 5}})
        self.assertEqual(got['ids'], {'new:a': 3302, 'new:b': 3303, 'new:c': 4103})
        self.records(NewsCfg={'甲': {'round': 40}})
        self.assertEqual(news(), {'3302': '乙', '4001': '甲'}, 'another round is another number, and nothing behind it is lost')
        self.assertIn('4104', self.refused('save_records', set={'MinigameActionCfg': {'new:c': {'cost': 30}}}) if self.friend(minigame='音游') else '')
        self.assertIn('save_post', self.refused('save_records', set={'KZoneCommentCfg': {'new:a': {'content': '好看'}}}))

    # `next` names a group in the game, and a goal with only `before` never comes.
    def test_a_goal_leads_to_the_next_one(self):
        ids = self.records(IntentCfg={'new:a': {'name': '攒钱', 'demand': [[4, 1, '零花钱', 50]], 'condition': [[3, 1, '开学']], 'next': 'new:b'}, 'new:b': {'name': '写生'}, 'new:c': {'name': '收尾', 'before': '写生'}})['ids']
        goal = lambda k: self.read('IntentCfg')[str(ids[k])]
        self.assertEqual((goal('new:a')['next'], goal('new:c')['condition']), (goal('new:b')['group'], [[15, 1, ids['new:b']]]))
        self.assertNotIn(goal('new:b')['group'], (999, goal('new:a')['group'])); self.assertTrue(self.ask('check_mod')['ok'])
        self.assertIn('不会出现', self.records(IntentCfg={'new:d': {'name': '没人给'}})['problems'][0])

    # The game goes on with the next number, whichever way was chosen: the parts of the second option followed those of the first.
    def test_an_ending_with_a_choice_is_written_in_one_step_and_its_ways_stay_apart(self):
        part = lambda title, **more: {'title': title, 'desc': title, **more}
        got = self.records(EndingPartCfg={'new:a': part('铁门', step=5, type=1, options=['new:yes', 'new:no']), 'new:y': part('推门', after='new:a'), 'new:y2': part('栏杆', after='new:y'), 'new:n': part('转身', after='new:y2'), 'new:all': part('晚霞', after='new:a')},
                           EndingOptionCfg={'new:yes': {'txt': '推开', 'part': 'new:y'}, 'new:no': {'txt': '离开', 'part': 'new:n'}})
        yes, no, parts = got['ids']['new:yes'], got['ids']['new:no'], [r for _, r in sorted(self.read('EndingPartCfg').items())]
        self.assertEqual([(r['title'], r['cond']) for r in parts], [('铁门', []), ('推门', [[200, 7, yes]]), ('栏杆', [[200, 7, yes]]), ('转身', [[200, 7, no]]), ('晚霞', [])]); self.assertNotIn('problems', got)
        self.records(EndingPartCfg={'new:t': part('楼梯', after='转身'), 'new:s': part('天黑', after='铁门')})
        self.assertEqual([(r['title'], len(r['cond'])) for _, r in sorted(self.read('EndingPartCfg').items())][3:], [('转身', 1), ('楼梯', 1), ('天黑', 0), ('晚霞', 0)], 'what all ways go on with stands behind all of them')
        self.ask('delete_records', remove={'EndingPartCfg': ['推门']}); self.assertEqual((sorted(map(int, self.read('EndingPartCfg'))), self.ask('check_mod')['ok']), ([int(got['ids']['new:a']) + n for n in range(6)], True))
        told = self.records(EndingPartCfg={'转身': {'cond': []}})['problems']; self.assertTrue('“离开”' in told[0] and f'[[200, 7, {no}]]' in told[0], told)
        self.assertIn('互相指向', self.refused('save_records', set={'EndingPartCfg': {'new:p': part('一', after='new:q'), 'new:q': part('二', after='new:p')}}))
        job = self.records(JobCfg={'new:j': {'name': '画家', 'needAttrs': {'智力': 1}, 'result': [[0, 'new:one', 1], [900, 'new:two', 2]]}}, EndingPartCfg={'new:one': part('学徒'), 'new:two': part('成名', after='new:one')})['ids']
        self.assertGreater(abs(job['new:two'] - job['new:one']), 50, 'the results of a job are stories of their own')

    # a deadline by its date, a thing that is used, an action that is replaced: each had a trap no answer spoke of
    def test_a_goal_runs_until_a_date_and_ends_with_the_dialogue_that_was_written_for_it(self):
        self.event({'text': '走吧。'}, title='集市', time='2009年秋'); lines = [{'speaker': '罗晓', 'text': '都买齐了？'}]
        first = self.ask('create_external_dialogue', name='买齐以后', lines=lines); goal = {'name': '买草莓', 'demand': [[60, 40, '草莓', 1]], 'condition': [[3, 1, '集市']]}
        got = self.records(IntentCfg={'new:a': {**goal, 'round': '初三结束', 'finishTalk': '买齐以后'}, 'new:b': {**goal, 'name': '再买', 'round': 4}}); a, b = (self.read('IntentCfg')[str(got['ids'][k])] for k in ('new:a', 'new:b'))
        self.assertEqual((a['round'], a['targetRound'], a['finishTalk'], b['round'], got['new'][0]['截止回合']), (0, 45, first['lineIds'], 4, '2010年秋（高一）开始时未完成即失败')); self.assertIn('2010年暑假（初三）开始时未完成即失败', got['notes'][0])
        self.assertIn('没有名为“毕业”', self.refused('save_records', set={'ItemCfg': {'草莓': {'usingEffect': [[70, 1, '毕业']]}}})); self.refused('save_records', set={'IntentCfg': {'买草莓': {'targetRound': '高三结束'}}})
        other = self.ask('create_external_dialogue', name='再买以后', lines=lines)['lineIds']; again = self.ask('create_external_dialogue', name='再买以后', lines=lines, uses=[{'kind': 'goal-finish', 'goal': '再买'}])
        self.assertEqual((again['lineIds'], self.read('IntentCfg')[str(got['ids']['new:b'])]['finishTalk'], self.ask('check_mod')['problems']), (other, other, []), 'the same dialogue is bound, not written a second time')

    def test_a_thing_plays_its_story_once_and_only_when_it_can_be_used(self):
        event, _ = self.event({'text': '纸条上画着地图。'}, title='藏宝图', when='可选事件按钮', time='高三'); self.records(ItemCfg={'new:a': {'name': '纸条', 'type': 2}})
        self.assertIn('不是消耗品', str(self.ask('update_event', event=event, when='使用物品时', item='纸条', condition=[])['problems']))
        got = self.records(ItemCfg={'纸条': {'type': 1, 'btn': '展开', 'usingEffect': [[50, 1, '藏宝图']]}}); self.assertIn('连续播放两次', str(got['problems']))
        self.records(ItemCfg={'纸条': {'usingEffect': []}}); self.assertTrue(self.ask('check_mod')['ok'])

    def test_an_action_becomes_another_one_and_no_card_is_blank(self):
        got = self.records(ActionCfg={'new:a': {'name': '理货', 'map': '教室', 'beginTime': [2008, 9], 'icon': 'action/a', 'effect': [[1, 1, '智力', 1]]}})
        got = self.records(ActionCfg={'new:b': {'name': '收银', 'map': '教室'}, '理货': {'needExp': 8, 'next': 'new:b'}}); self.assertEqual((self.read('ActionCfg')[str(got['ids']['new:b'])]['icon'], got.get('problems')), ('action/a', None)); self.assertIn('做满 8 次后由“收银”取代', str(got['notes']))
        self.assertIn('needExp', str(self.records(ActionCfg={'new:c': {'name': '洗碗', 'map': '教室'}})['problems'])); self.assertTrue(next(r for r in self.read('ActionCfg').values() if r['name'] == '洗碗')['icon'])
        self.records(ItemCfg={'new:i': {'name': '碗'}}); self.assertTrue(next(r for r in self.read('ItemCfg').values() if r['name'] == '碗')['icon'])
        self.assertIn('没有名为“合影”的图片', self.refused('save_records', set={'ItemCfg': {'碗': {'icon': '合影'}}}))

    def test_a_table_is_read_in_words_and_without_guessing_numbers(self):
        event, lines = self.event({'text': '一。'}, {'text': '二。'}); self.records(IntentCfg={'new:a': {'name': '用功', 'demand': [[4, 1, '智力', 30]], 'condition': [[3, 1, event]]}})
        says = next(iter(self.ask('read_table', name='IntentCfg')['says'].values())); self.assertTrue('「智力」达到 30' in says and '「天台」' in says, says)
        got = self.ask('read_table', name='TalkCfg', ids=[*lines, *range(lines[-1] + 1, lines[-1] + 40)]); self.assertEqual((got['total'], got['missing']), (2, f'{lines[-1] + 1} 等 39 个编号不存在')); self.assertIn('get_event', got['missingNote'])
        self.assertEqual([r['name'] for r in self.ask('list_assets', kind='map', query='楼顶')['items']], ['教室', '天台'])
        self.assertEqual([self.ask('read_guide', topic=t).get('topic') for t in ('行动', '合并重复的人物')], ['其他内容', '检查与修复'])
        self.write('MapCfg', rows({'id': 103, 'name': '老城'})); self.assertIn('不会触发', self.refused('create_events', events=[{'title': '路过', 'when': '进入地点时', 'place': '老城', 'time': '高一', 'lines': [{'text': '一'}]}]))

    def test_an_entry_of_a_guestbook_gets_what_the_game_asks_for(self):
        event, (line,) = self.event({'text': '走吧。'}, title='天台', time='2008年秋')
        got = self.records(KZoneMessageBoardCfg={'new:a': {'roles': ['罗晓', '主角'], 'content': '踩踩', 'round': '2008年秋'}, 'new:b': {'roles': ['罗晓', '主角'], 'content': '那天', 'cond': [[3, 1, '天台']]}})
        entry = lambda key: self.read('KZoneMessageBoardCfg')[str(got['ids'][key])]
        self.assertEqual([(entry(k)['round'], entry(k)['cond']) for k in ('new:a', 'new:b')], [(33, [[999, 1000]]), (33, [[3, 1, event]])]); self.assertEqual((len(got['notes']), [p for p in got.get('problems', []) if '显示' in p]), (2, []))
        got = self.records(KZoneMessageBoardCfg={'new:b': {'roles': ['罗晓', '主角'], 'content': '早了', 'round': 30, 'cond': [[3, 1, '天台']]}})
        self.assertIn(f'[23, 2, {got["ids"]["new:b"]}]', str(got['problems'])); self.ask('edit_line', talk_id=line, effect=[[23, 2, got['ids']['new:b']]]); self.assertTrue(self.ask('check_mod')['ok'])

    def test_a_passage_goes_into_the_middle_of_an_ending(self):
        self.write('EndingPartCfg', rows(*({'id': 1736001 + n, 'title': t, 'desc': t, 'step': 3 * (not n), 'type': 1, 'job': 0, 'cond': [], 'options': [1736101] if t == '巷口' else [], 'texture': [], 'effect': [], 'evt': [], 'date': [2015 + n]} for n, t in enumerate(('灯', '个展', '巷口', '留下'))), {'id': 1736051, 'title': '信', 'desc': '信', 'step': 5, 'type': 1, 'cond': [[200, 5, 1736003]]}))
        self.write('EndingOptionCfg', rows({'id': 1736101, 'txt': '留下', 'part': 1736004, 'effect': []}))
        told = lambda: [r['title'] for _, r in sorted(self.read('EndingPartCfg').items())]
        points = lambda: (self.read('EndingPartCfg')[str(self.read('EndingOptionCfg')['1736101']['part'])]['title'], self.read('EndingPartCfg')[str(self.read('EndingPartCfg')['1736051']['cond'][0][2])]['title'])
        self.assertEqual(self.records(EndingPartCfg={'new:s': {'title': '雪夜', 'desc': '停电了。', 'after': '个展'}})['ids'], {'new:s': 1736003})
        self.assertEqual((told(), points()), (['灯', '个展', '雪夜', '巷口', '留下', '信'], ('留下', '巷口')))
        self.records(EndingOptionCfg={'1736101': {'part': '雪夜'}}); self.assertEqual(points()[0], '雪夜', 'a number, although its column is called an effect')
        self.records(EndingOptionCfg={'1736101': {'part': '留下'}}); self.ask('delete_records', remove={'EndingPartCfg': ['雪夜']})
        self.assertEqual((told(), points(), sorted(self.read('EndingPartCfg'))), (['灯', '个展', '巷口', '留下', '信'], ('留下', '巷口'), ['1736001', '1736002', '1736003', '1736005', '1736051']), 'behind a choice nothing runs on by itself')
        gone = self.ask('delete_records', remove={'EndingPartCfg': ['巷口']})
        self.assertEqual(([d['name'] for d in gone['deleted']], ['留下：' in p for p in gone['problems']][-1]), (['巷口', '留下'], True))

    def test_many_rows_change_in_one_step(self):
        self.records(ItemCfg={f'new:{n}': {'name': n, 'type': t} for n, t in (('糖', 1), ('伞', 2))}, ShopCfg={f'new:{n}': {'price': p} for n, p in (('糖', 3), ('伞', 12))}, BookCfg={'new:书': {'name': '书'}})
        self.records(ShopCfg={'书': {'price': 10}})
        got = self.records(ShopCfg={'*': {'where': {'type': ['消耗品', '珍视物品']}, 'price': '+20%'}})
        self.assertEqual({r['name']: r['售价'] for r in got['changed']}, {'糖': '3 → 4', '伞': '12 → 14'})

    def test_what_goes_together_is_deleted_together_and_no_more(self):
        ids = self.records(ItemCfg={'new:k': {'name': '口琴'}, 'new:l': {'name': '弹珠'}}, ShopCfg={'new:k': {'price': 6}, 'new:l': {'price': 6, 'next': '口琴'}}, IntentCfg={'new:g': {'name': '修口琴', 'demand': [[60, 1, 'new:k']], 'condition': [[3, 1, 1001]]}})['ids']
        got = self.ask('delete_records', remove={'ItemCfg': ['口琴'], 'IntentCfg': ['修口琴']})
        self.assertEqual({(d['table'], d['name']) for d in got['deleted']}, {('ItemCfg', '口琴'), ('IntentCfg', '修口琴'), ('ShopCfg', '口琴')})
        self.assertIn('仍被 1 处引用', got['problems'][0]); self.assertIn('弹珠', got['problems'][0])
        problem, = self.ask('check_mod')['problems']
        self.assertEqual((problem['id'], '接着上架' in problem['problem']), (ids['new:l'], True))

    # “文具” was unknown, and a tag that was known by name went to the row with somebody's words about it, which the game never asks.
    def test_a_person_is_what_the_author_says(self):
        got = self.ask('save_person', name='小满', gender='男', birthday='95年4月12日', social='可社交', grow_like='罗晓', start=[15, 25, 15], personality=['内向', '理性'], gifts={'文具': '最爱', '零食': '讨厌'}, minigame='音游', outfits=['便服', '校服', '主持西装'])
        who, person = self.read('PersonGrowCfg')[str(got['person'])], self.read('PersonCfg')[str(got['person'])]
        self.assertEqual((person['birthday'], who['attr'], who['grow'], who['personalitys'][:2] + who['personalitys'][4:6]), ([1995, 4, 12], [15, 25, 15], [[4, 2, 2]] * 12, [0, 10, 0, 10]))
        self.assertEqual((who['speciality'], who['trait'], who['items'], who['minigame']), (0, 0, [], 41), 'to grow like somebody is not to have their traits and things')
        self.assertEqual({k: v for k, v in who['ItemPref'] if v}, {1: 2, 3: -1})
        self.assertEqual(self.side('character-outfits.json')[str(got['person'])], {'0': {'name': '便服'}, '1': {'name': '校服'}, '2': {'name': '主持西装'}})
        self.assertEqual((got['now']['送礼喜好'], got['now']['服装']['1（在学校自动换上）']), ('最爱：学习用品；不喜欢：零食', '校服'))
        self.assertEqual({k: v for k, v in self.ask('list_persons', query='小满')['persons'][0]['detail'].items() if k in ('送礼喜好', '共同游玩')}, {'送礼喜好': '最爱：学习用品；不喜欢：零食', '共同游玩': '音游'})
        again = self.ask('save_person', name='小满', birthday='11月8日', minigame='无')
        self.assertEqual((again['person'], self.read('PersonCfg')[str(got['person'])]['birthday'], self.read('PersonGrowCfg')[str(got['person'])]['minigame']), (got['person'], [1995, 11, 8], 0))
        self.assertNotIn('problems', again, 'outfits without pictures were spoken of when they were made')
        self.assertIn('只在剧情中更换', self.ask('save_person', person='小满', outfits={'1': '便服', '2': '冬季校服'})['notes'][0])
        self.event({'text': '小满来了。'}); self.assertIn('还有 1 处写着“小满”', self.ask('save_person', person='小满', name='秦小满')['notes'][0])

    def thread(self):
        """A conversation with a button of its own and an effect."""
        return self.ask('save_messages', sender='罗晓', condition=[[3, 1, 1001]], messages=['我首发！', '来不来看？', {'replies': [{'text': '来，留个好位置', 'option': '来'}, {'text': '那天要补课', 'option': '要补课', 'effect': [[20, 1, 101, -1]], 'then': ['行吧。']}]}])['root']

    # Writing a thread anew lost every button and effect that was not repeated, and gave the messages other numbers.
    def test_a_conversation_written_anew_keeps_what_is_not_mentioned(self):
        root = self.thread(); before = self.read('PhoneMsgCfg')
        got = self.ask('save_messages', root=root, messages=['我首发！', '来不来看？', {'replies': [{'text': '来，留个好位置', 'then': ['给你留第一排']}, {'text': '能带人吗', 'then': ['带谁？']}, {'text': '那天要补课', 'then': ['行吧。']}]}])
        after = self.read('PhoneMsgCfg')
        self.assertEqual({k: {**after[k], 'next': 0} for k in before}, {k: {**r, 'next': 0} for k, r in before.items()})
        self.assertEqual([m['text'] for m in got['messages']], ['我首发！', '来不来看？', '来，留个好位置', '给你留第一排', '能带人吗', '带谁？', '那天要补课', '行吧。'])
        got = self.ask('save_messages', root=root, messages=['我首发！', '你来吗？', {'replies': [{'text': '来，留个好位置'}]}])
        self.assertEqual((self.read('PhoneMsgCfg')[str(root + 1)]['content'], {r['text'] for r in got['removed']}), ('你来吗？', {'给你留第一排', '能带人吗', '带谁？', '那天要补课', '行吧。'}), 'whatever goes is named')

    def test_a_conversation_is_added_to(self):
        root = self.thread(); before = self.read('PhoneMsgCfg')
        self.ask('save_messages', add=[{'after': '来，留个好位置', 'messages': [{'text': '给你留第一排', 'effect': [[20, 1, '罗晓', 3]]}]}, {'after': '来不来看？', 'messages': [{'replies': [{'text': '能带人吗', 'then': ['带谁？']}]}]}], condition=[[7, 1, '罗晓', 40]])
        after = self.read('PhoneMsgCfg'); told = lambda i: [after[str(i)]['content'], *(told(n) for n in after[str(i)]['next'])]
        self.assertEqual(told(root), ['我首发！', ['来不来看？', ['来，留个好位置', ['给你留第一排']], ['那天要补课', ['行吧。']], ['能带人吗', ['带谁？']]]])
        self.assertEqual((after[str(root)]['cond'], after[str(root + 3)]), ([[7, 1, 101, 40]], before[str(root + 3)]))
        self.assertIn('最多三个', self.refused('save_messages', root=root, add=[{'after': '来不来看？', 'messages': [{'replies': ['好']}]}]))
        self.assertIn('现有', self.refused('save_messages', root=root, add=[{'after': '没有这句', 'messages': ['好']}]))

    def test_somebody_answers_what_the_player_writes(self):
        """In the original 93 of 100 comments of the player get a reply, and 85 of 100 text messages."""
        notes = lambda tool, **given: ' '.join(self.ask(tool, **given).get('notes') or ())
        self.assertIn('没有人接话', notes('save_post', by='罗晓', text='今天的晚霞真好看。', comments=[{'text': '在哪拍的？'}])); self.assertNotIn('没有人接话', notes('save_post', by='罗晓', text='明天的晚霞。', comments=[{'text': '在哪拍的？', 'replies': [{'by': '罗晓', 'text': '巷口'}]}]))
        self.assertNotIn('没有人接话', notes('save_post', by='罗晓', text='后天的晚霞。', comments=[{'by': '梁超', 'text': '好看'}]))
        # “A few days later” is no condition of the game; that the line was heard, but not in this round, is one.
        event, lines = self.event({'text': '一'}, {'text': '二'}, title='校运会'); told = notes('save_post', by='罗晓', text='跑完了。', condition=[[3, 1, event]]); self.assertIn(f'[[3, 3, {lines[-1]}], [3, -30, {lines[-1]}]]', told)
        self.assertNotIn('一结束就', notes('save_post', by='罗晓', text='歇了几天。', condition=[[3, 3, lines[-1]], [3, -30, lines[-1]]])); self.assertIn('一结束就收到', notes('save_messages', sender='罗晓', messages=['睡了没'], condition=[[3, 1, event]]))
        self.assertIn('没有再说话', notes('save_messages', sender='罗晓', messages=['在吗', {'replies': [{'text': '在'}]}])); self.assertNotIn('没有再说话', notes('save_messages', sender='罗晓', messages=['走吗', {'replies': [{'text': '走', 'then': ['楼下等你']}]}]))

    def test_comments_are_added_under_a_post_without_the_others(self):
        post = self.ask('save_post', by='罗晓', text='今天的晚霞', likes=['梁超'], comments=[{'by': '梁超', 'text': '好看', 'after': 4}, {'text': '在哪拍的？', 'effect': [[1, 1, 0, 2]]}])['post']; before = self.read('KZoneCommentCfg')
        got = self.ask('save_post', post='晚霞', add_comments=[{'by': '梁超', 'text': '是巷口吧', 'replies': [{'by': '罗晓', 'text': '嗯'}]}, {'text': '送我一张', 'effect': [[20, 1, 101, 2]]}, {'by': '罗晓', 'text': '谢谢', 'to': '好看'}])
        after, row = self.read('KZoneCommentCfg'), self.read('KZoneContentCfg')[str(post)]
        self.assertEqual([(c['by'], c['text'], len(c.get('replies', []))) for c in got['comments']], [('梁超', '好看', 1), ('梁超', '是巷口吧', 1), ('主角（可选）', '在哪拍的？', 0), ('主角（可选）', '送我一张', 0)])
        self.assertEqual((row['content'], row['thumbs'], {k: {**after[k], 'comments': 0} for k in before}), ('今天的晚霞', [[3, 0]], {k: {**r, 'comments': 0} for k, r in before.items()}))
        self.assertTrue(all(int(k) // 100 == post for k in after))
        got = self.ask('save_post', post=post, comments=[{'by': '梁超', 'text': '好看'}, {'text': '在哪拍的？'}])
        self.assertEqual((self.read('KZoneContentCfg')[str(post)]['comments'][0][1], {self.read('KZoneCommentCfg')[k]['effect'] == before[k]['effect'] for k in before}, len(got['removed'])), (4, {True}, 4))

    # A gift with value -1 was saved as a draft; from then on no dialogue of the mod could be bound any more.
    def test_a_dialogue_outside_events_is_heard_or_refused(self):
        self.friend(); self.ask('save_person', name='阿婆')
        item = self.records(ItemCfg={'new:a': {'name': '护腕'}})['ids']['new:a']
        write = lambda text, use: self.ask('create_external_dialogue', name=text, lines=[{'speaker': '小满', 'text': text}], uses=[use])
        got = write('给我的？', {'kind': 'gift', 'npc': '小满', 'item': '护腕'})
        self.assertEqual((got['uses'][0]['where'], self.read('ItemCfg')[str(item)]['value'], 'problems' in got), ('把“护腕”送给小满时，收下礼物', 2, False)); self.assertIn('改为可赠送', got['notes'][0])
        for wrong in ({'kind': 'gift', 'npc': '阿婆', 'item': '护腕'}, {'kind': 'mini-win', 'npc': '小满', 'level': 1}, {'kind': 'gift', 'npc': '小满', 'item': '没有'}, {'kind': 'interact', 'npc': '小满', 'nmae': 'x'}):
            self.refused('create_external_dialogue', name='x', lines=[{'text': '一'}], uses=[wrong])
        lines = self.ask('create_external_dialogue', name='选', lines=[{'speaker': '小满', 'text': '打球去？', 'options': [{'text': '走', 'effect': [[20, 1, '小满', 2]], 'lines': [{'speaker': '小满', 'text': '球场见。'}]}, {'text': '不去', 'lines': [{'speaker': '小满', 'text': '好吧。'}]}]}], uses=[{'kind': 'interact', 'npc': '小满'}])['lineIds']
        self.assertEqual((len(self.talk(lines[0])['option']), self.ask('check_mod')['ok']), (2, True), 'small talk asks as well')
        chat = write('刚跑完两圈。', {'kind': 'interact', 'npc': '小满', 'map': '天台', 'cond': [[7, 1, '小满', 80]]})['uses'][0]['recordId']
        self.assertEqual({f: self.read('InteractCfg')[str(chat)][f] for f in ('npc', 'text', 'map')}, {'npc': self.read('GiftEvtCfg')[str(got['uses'][0]['recordId'])]['npc'][0], 'text': '正在和小满聊天', 'map': [7]})
        self.ask('delete_lines', talk_ids=got['lineIds'])
        again = write('又一个？', {'kind': 'gift', 'npc': '小满', 'item': '护腕', 'giftMode': 1})
        self.assertEqual(self.read('GiftEvtCfg')[str(again['uses'][0]['recordId'])]['talkId'], [[again['lineIds'][0]]], 'lines that are gone do not stand in the way')
        last = write('第三个。', {'kind': 'gift', 'npc': '小满', 'item': '护腕'})
        self.assertEqual((self.read('GiftEvtCfg')[str(last['uses'][0]['recordId'])]['talkId'], [f['uses'] for f in self.ask('list_external_dialogues')['folders'] if f['firstText'] == '又一个？']), ([[last['lineIds'][0]]], [[]]))

    def test_a_switch_gets_another_name_and_wrong_fields_are_not_swallowed(self):
        made = self.ask('create_switch', name='答应保密'); self.assertIn(f'[100, 10, {made["id"]}]', made['write'])
        self.ask('create_switch', name='替她保密', switch='答应保密'); self.records(ToggleCfg={'替她保密': {'name': '守口如瓶'}})
        self.assertEqual([s['name'] for s in self.ask('list_switches', query=str(made['id']))['switches']], ['守口如瓶'])
        self.refused('save_records', set={'SwitchNoteCfg': {str(made['id']): {'text': 'x'}}})
        self.assertEqual([r['name'] for r in self.ask('read_table', name='SwitchNoteCfg')['rows']], ['守口如瓶'])

    def test_a_switch_nobody_turns_on_is_named_with_the_one_that_was_meant(self):
        old, new = (self.ask('create_switch', name=n)['id'] for n in ('去过货栈（一）', '去过货栈（二）'))
        self.event({'text': '门没有锁。', 'effect': [[100, 10, new]]}, title='货栈'); event, _ = self.event({'text': '又是这里。'}, title='第二趟', after='货栈', condition=[[100, 10, old]])
        found = next(p for p in self.ask('check_mod')['problems'] if p['id'] == event); self.assertIn('“去过货栈（二）”', found['problem']); tool, given = found['fix'].split('；')[0].split(' ', 1)
        self.ask(tool, **json.loads(given)); self.assertTrue(self.ask('check_mod')['ok'])

    def test_every_place_of_a_switch_is_listed_and_its_name_goes_with_it(self):
        self.ask('create_switch', name='守口如瓶')
        for n in range(4):
            self.ask('create_switch', name=f'其他{n}'); self.event({'text': f'第{n}句', 'effect': [[100, 10, '守口如瓶']], 'options': [{'text': '好', 'condition': [[100, -10, '守口如瓶']]}, {'text': '走'}]}, title=f'第{n}天')
        one, more = self.ask('list_switches', query='守口如瓶')['switches'][0], next(s for s in self.ask('list_switches')['switches'] if s['name'] == '守口如瓶')
        self.assertEqual((one['uses'], len(one['places']), more['uses'], len(more['places'])), (8, 8, 8, 6)); self.assertIn('另有 2 处', more['morePlaces']); self.assertTrue(any('要求未开启' in p and '第0天' in p for p in one['places']), one)
        self.assertIn('仍在 8 处使用', self.refused('delete_records', remove={'ToggleCfg': ['守口如瓶']})); gone = self.ask('delete_records', remove={'ToggleCfg': ['守口如瓶']}, switch_as='关闭'); self.assertNotIn('problems', gone)
        self.assertEqual((self.ask('list_switches', query='守口如瓶')['switches'], str(one['id']) in self.side('switch-names.json')), ([], False), 'its name is gone as well')

    def test_a_file_goes_where_it_was_meant_to(self):
        from PIL import Image
        folder = self.root / '素材'; folder.mkdir()
        Image.effect_noise((420, 560), 90).convert('RGB').save(folder / '封面.png')
        with wave.open(str(folder / '琴房.wav'), 'wb') as f:
            f.setnchannels(1); f.setsampwidth(2); f.setframerate(8000); f.writeframes(b'\0\0' * 800)
        self.friend(space={'signature': '你好'}); self.records(BookCfg={'new:b': {'name': '手册'}})
        cover, tune = self.ask('import_assets', items=[{'file': str(folder / '封面.png'), 'as': 'icon', 'into': {'table': 'BookCfg', 'id': '手册', 'field': 'icon'}}, {'file': str(folder / '琴房.wav'), 'as': 'music', 'into': {'table': 'KZoneProfileCfg', 'id': '小满', 'field': 'bgm'}}])['items']
        self.assertEqual((next(iter(self.read('BookCfg').values()))['icon'], cover['size'], cover['into']), (cover['url'], [420, 560], '书籍“《手册》”的图片'))
        self.assertEqual(next(iter(self.read('KZoneProfileCfg').values()))['bgm'], tune['id'])


class Scripts(Tools):
    SCENE = """【背景：202011】【音乐：9】
放学以后，教室里只剩下两个人。
罗晓（高兴，左）：你猜我画的是谁？
主角（右）：这个歪嘴的？
- 画得还挺像 【效果：好感 +5】
  罗晓（小声）：那当然。
  她把本子又往前推了推。
- 撕了吧 【结束】
  【动作：罗晓 跳跃】罗晓（生气，摇晃）：你敢！
【退场：罗晓】她把本子塞进书包，拉链拉了两回才拉上。【效果：获得雨伞】"""

    def test_a_script_becomes_the_lines_it_describes(self):
        self.assertEqual(studio_script.read(self.SCENE), [
            {'background': '202011', 'music': '9', 'text': '放学以后，教室里只剩下两个人。'},
            {'speaker': '罗晓', 'expression': '高兴', 'enter': '左', 'text': '你猜我画的是谁？'},
            {'speaker': '主角', 'enter': '右', 'text': '这个歪嘴的？', 'options': [
                {'effect': '「罗晓」好感 +5', 'text': '画得还挺像', 'lines': [{'speaker': '罗晓', 'text': '（小声）那当然。'}, {'text': '她把本子又往前推了推。'}]},
                {'rejoin': False, 'text': '撕了吧', 'lines': [{'speaker': '罗晓', 'actions': [['罗晓', '跳跃'], ['罗晓', '摇晃']], 'expression': '生气', 'text': '你敢！'}]}]},
            {'exit': ['罗晓'], 'effect': '获得雨伞', 'text': '她把本子塞进书包，拉链拉了两回才拉上。'}])
        # Words that only look like a sign or a speaker stay what they are.
        self.assertEqual(studio_script.read('黑板上写着：今天值日的是罗晓。\n罗晓：【笑】你看：是我。\n我：嗯。\n旁白：铃响了。'), [
            {'text': '黑板上写着：今天值日的是罗晓。'}, {'speaker': '罗晓', 'text': '【笑】你看：是我。'}, {'speaker': '主角', 'text': '嗯。'}, {'text': '铃响了。'}])
        self.assertEqual(studio_script.read('（小声）罗晓：嗯。\n（她笑了）罗晓（高兴）：走吧。\n（远处）铃声响了：下课。'), [{'speaker': '罗晓', 'text': '（小声）嗯。'}, {'speaker': '罗晓', 'expression': '高兴', 'text': '（她笑了）走吧。'}, {'text': '（远处）铃声响了：下课。'}], 'a manner may stand in front of the name')
        self.assertEqual([(line.get('speaker'), line['text']) for line in studio_script.read('你想了想，决定：\n- 去\n- 不去\n信上写着：')], [(None, '你想了想，决定：'), (None, '信上写着：')])
        self.assertEqual(studio_script.read('你决定：\n- 去\n- 不去')[0]['text'], '你决定：')
        self.assertEqual(studio_script.read('【动作：罗晓 高兴，主角 转身】\n她笑了。'), [{'expressions': {'罗晓': '高兴'}, 'actions': [['主角', '转身']], 'text': '她笑了。'}], 'a feeling is a face, wherever it was written')
        self.assertEqual(studio_script.read('问。\n- 试试 【判定：智力达到 30】\n  成了。\n  失败：\n  没成。')[0]['options'], [{'check': '智力达到 30', 'text': '试试', 'fail_lines': [{'text': '没成。'}], 'lines': [{'text': '成了。'}]}])

    def test_a_script_that_can_be_read_two_ways_is_refused(self):
        for text, said in (('罗晓：来。\n罗晓：\n走吧。', '后面没有台词'), ('主角：\n走吧。', '后面没有台词'), ('- 好\n  嗯。', '前面没有对话'), ('问。\n- 好\n嗯。\n- 不好\n哦。', '没有缩进'), ('问。【背景】', '缺少内容'), ('【音乐：9】', '没有对话'), ('……\n---', '')):
            with self.subTest(text):
                self.assertIn(said, self.refused('create_events', events=[{'title': 'x', 'when': '社交时', 'who': 101, 'script': text}])) if said else self.assertEqual(studio_script.read(text), [{'text': '……'}])
        self.assertIn('只写一种', self.refused('create_events', events=[{'title': 'x', 'when': '社交时', 'who': 101, 'script': '一', 'lines': [{'text': '二'}]}]))

    def test_a_face_stands_behind_the_name_and_what_is_read_behind_the_colon(self):
        for text, line in (('罗晓（惊讶）：（压低声音）你也来了？', {'speaker': '罗晓', 'expression': '惊讶', 'text': '（压低声音）你也来了？'}), ('罗晓：（惊讶）你也来了？', {'speaker': '罗晓', 'text': '（惊讶）你也来了？'}), ('罗晓（惊讶）（压低声音）：你也来了？', {'speaker': '罗晓', 'expression': '惊讶', 'text': '（压低声音）你也来了？'}),
                           ('罗晓（笑）：（笑）好。', {'speaker': '罗晓', 'text': '（笑）好。'}), ('【气氛：低落难过／独处心事／4】她坐着。', {'mood': '低落难过／独处心事／4', 'text': '她坐着。'}), ('【屏幕：打电话 罗晓】喂？', {'screen': {'effect': '打电话', 'who': ['罗晓']}, 'text': '喂？'})):
            with self.subTest(text):
                self.assertEqual(studio_script.read(text), [line])
        self.assertIn('（惊讶）：（', studio_script.FORM); self.assertIn('【气氛：', studio_script.FORM)

    def test_of_several_who_speak_at_once_each_has_a_face_of_their_own(self):
        """“甲（惊讶）、乙、丙：不是我！” was read out by the narrator, brackets and all."""
        for text, line in (('罗晓（惊讶）、梁超、我：不是我！', {'speaker': ['罗晓', '梁超', '主角'], 'expressions': {'罗晓': '惊讶'}, 'text': '不是我！'}),
                           ('罗晓（惊讶，左）、梁超（生气，摇晃）和主角（右）：不是我！', {'speaker': ['罗晓', '梁超', '主角'], 'cast': {'罗晓': '左', '主角': '右'}, 'expressions': {'罗晓': '惊讶', '梁超': '生气'}, 'actions': [['梁超', '摇晃']], 'text': '不是我！'}),
                           ('罗晓（齐声）、梁超（齐声）：不是我！', {'speaker': ['罗晓', '梁超'], 'text': '（齐声）不是我！'}), ('罗晓、梁超：不是我！', {'speaker': ['罗晓', '梁超'], 'text': '不是我！'}),
                           ('桌上放着苹果（红的）、梨（青的）、香蕉：都是给你的。', {'text': '桌上放着苹果（红的）、梨（青的）、香蕉：都是给你的。'}), ('他说（笑）、罗晓也笑，两人都说：好。', {'text': '他说（笑）、罗晓也笑，两人都说：好。'})):
            with self.subTest(text):
                self.assertEqual(studio_script.read(text), [line])
        event, (line,) = self.event({'text': 'x'})
        self.ask('add_lines', event=event, after=line, script='罗晓（高兴，左）、梁超（右）：不是我！')
        shown = self.ask('play_event', event=event)['lines'][-1]
        self.assertEqual((shown['speaker'], shown['text'], shown['onStage']), ('罗晓、梁超', '不是我！', {'罗晓': '左（高兴）', '梁超': '右'}))
        self.assertIn('后面没有台词', self.refused('add_lines', event=event, script='罗晓（惊讶）、梁超：'))

    def test_a_sign_out_of_place_never_cuts_a_choice_in_two(self):
        """A row with nothing but signs that stood further out than its branch ended the branch: the next option hung on the line behind it, and nobody was told."""
        ways = lambda text: [[option['text'], [{k: v for k, v in line.items() if k != 'text'} | {'said': line['text']} for line in option.get('lines') or []], option.get('rejoin')] for option in studio_script.read(text)[0]['options']]
        two, stage = lambda sign: f'问？\n- 去\n  好。\n{sign}\n  到了。\n- 不去\n  算了。\n走吧。', {'background': '天台', 'mood': '温暖感动／谈心'}
        for text, first in ((two('【背景：天台】【气氛：温暖感动／谈心】'), [{'said': '好。'}, {**stage, 'said': '到了。'}]), (two('【背景：天台】\n【气氛：温暖感动／谈心】'), [{'said': '好。'}, {**stage, 'said': '到了。'}]), ('问？\n- 去\n【背景：天台】\n  到了。\n- 不去\n  算了。', [{'background': '天台', 'said': '到了。'}]),
                            ('问？\n- 去 【背景：天台】\n  到了。\n- 不去\n  算了。', [{'background': '天台', 'said': '到了。'}]), ('问？\n- 去\n  到了。\n【退场：罗晓】\n- 不去\n  算了。', [{'exit': ['罗晓'], 'said': '到了。'}])):
            with self.subTest(text):
                self.assertEqual(ways(text), [['去', first, None], ['不去', [{'said': '算了。'}], None]])
        self.assertEqual(ways('问？\n- 去\n  好。\n【结束】\n- 不去\n【结束】\n- 等等\n  嗯。\n走吧。'), [['去', [{'said': '好。'}], False], ['不去', [], False], ['等等', [{'said': '嗯。'}], None]])
        for deep in ('', '  '):
            self.assertEqual(ways(f'问？\n- 去\n  好。\n{deep}【背景：天台】\n- 不去\n  算了。'), [['去', [{'said': '好。'}], None], ['不去', [{'background': '天台', 'said': '算了。'}], None]], 'in front of an option it is where that branch begins')
        self.assertEqual(studio_script.read('问？\n- 去\n  好。\n- 不去\n  【退场：罗晓】\n  算了。\n  【背景：天台】【气氛：温暖感动／谈心】\n第二天。')[1], {**stage, 'text': '第二天。'}, 'the next scene, written as deep as the branch before it')
        self.assertEqual(studio_script.read('问？\n【音乐：9】\n- 去\n走吧。\n【退场：罗晓】\n【退场：主角】')[::2], [{'music': '9', 'text': '问？', 'options': [{'text': '去'}]}], 'between a question and its first option it is about the question')
        self.assertEqual(studio_script.read('【退场：罗晓】【效果：心情 +1】走吧。【效果：阅历 +2】\n【退场：主角】'), [{'exit': ['主角', '罗晓'], 'effect': ['心情 +1', '阅历 +2'], 'text': '走吧。'}], 'and none of several is lost')
        self.assertIn('“背景：天台”后面没有对话', self.refused('create_events', events=[{'title': 'x', 'when': '社交时', 'who': 101, 'script': '走吧。\n【背景：天台】'}]))
        self.assertIn('“背景：天台”不能写在选项上', self.refused('create_events', events=[{'title': 'x', 'when': '社交时', 'who': 101, 'script': '问？\n- 去 【背景：天台】\n- 不去'}]))

    def test_what_a_branch_gives_and_shows_stays_in_it(self):
        """A gain on a row of its own behind the last line of an answer went to whoever chose the other one. And of two scenes in one answer, with their signs at the left edge,
        the second ended it: the answers behind hung on a later line. 1392 of 4000 random scripts of that kind were read wrongly."""
        said = lambda lines: [(line['text'], {k: v for k, v in line.items() if k in ('effect', 'music', 'sound', 'mood', 'background', 'exit')}, [(o['text'], said(o.get('lines') or [])) for o in line.get('options', ())]) for line in lines]
        for pad in ('  ', ''):
            self.assertEqual(said(studio_script.read(f'问？\n- 帮\n  谢谢。\n{pad}【效果：智力 +1】【音效：雨声】\n- 不帮\n  哼。\n走吧。')), [('问？', {}, [('帮', [('谢谢。', {'effect': '智力 +1', 'sound': '雨声'}, [])]), ('不帮', [('哼。', {}, [])])]), ('走吧。', {}, [])])
        self.assertEqual(said(studio_script.read('问？\n- 帮\n  谢谢。\n【效果：智力 +1】【气氛：搞笑】\n- 不帮\n  哼。')), [('问？', {}, [('帮', [('谢谢。', {'effect': '智力 +1'}, [])]), ('不帮', [('哼。', {'mood': '搞笑'}, [])])])], 'a mood is how the next one begins')
        self.assertEqual(said(studio_script.read('问？\n- 去\n【背景：天台】\n  风大。\n【背景：教室】\n  回来了。\n- 不去\n  算了。\n走吧。')), [('问？', {}, [('去', [('风大。', {'background': '天台'}, []), ('回来了。', {'background': '教室'}, [])]), ('不去', [('算了。', {}, [])])]), ('走吧。', {}, [])])
        self.assertEqual(said(studio_script.read('问？\n- 去\n  怎么去？\n  - 跑\n    快跑。\n  - 走\n    慢走。\n【背景：天台】\n  风大。\n- 不去\n  算了。\n走吧。')),
                         [('问？', {}, [('去', [('怎么去？', {}, [('跑', [('快跑。', {}, [])]), ('走', [('慢走。', {}, [])])]), ('风大。', {'background': '天台'}, [])]), ('不去', [('算了。', {}, [])])]), ('走吧。', {}, [])], 'behind a choice inside the answer')
        self.assertEqual(said(studio_script.read('问？\n- 去\n  怎么去？\n  - 跑\n    快跑。\n【退场：罗晓】\n  - 走\n    慢走。\n- 不去\n  算了。'))[0][2][0], ('去', [('怎么去？', {}, [('跑', [('快跑。', {'exit': ['罗晓']}, [])]), ('走', [('慢走。', {}, [])])])]))
        for pad in ('  ', ''):
            self.assertEqual([(o['text'], o.get('effect'), len(o.get('lines', ()))) for o in studio_script.read(f'问？\n- 帮\n{pad}【效果：智力 +1】\n- 不帮\n  哼。\n走吧。')[0]['options']], [('帮', '智力 +1', 0), ('不帮', None, 1)], 'nobody says anything behind it: it is the option that gives it')
        with self.assertRaisesRegex(studio_script.AgentError, '选项“帮”之后还没有对话'):
            studio_script.read('问？\n- 帮\n  【音乐：微醺】\n- 不帮\n  哼。')

    def test_gains_are_understood_the_way_an_outline_words_them(self):
        made = self.ask('create_events', events=[{'title': 'x', 'when': '社交时', 'who': 101, 'script': '罗晓：画得怎么样？\n- 挺像 【效果：好感 +1 份】\n  罗晓：那当然。\n- 不像 【效果：好感 -1 份，智力 +2 份】\n  罗晓：哼。\n她把本子收了起来。【效果：智力 +1 份】'}])['events'][0]
        self.assertEqual((self.option('挺像')['effect'], self.option('不像')['effect'], self.talk(made['lineIds'][-1])['effect']), ([[20, 22, 101, 1]], [[20, 22, 101, -1], [1, 22, 1, 2]], [[1, 22, 1, 1]]))

    def test_a_condition_above_lines_set_in_holds_for_all_of_them(self):
        self.assertEqual([(line['text'], line.get('condition'), line.get('gender')) for line in studio_script.read('一。\n【条件：甲】\n  二。\n  三。\n  【条件：乙】\n    四。\n  五。\n【男】\n  六。\n  七。\n八。\n【条件：丙】\n九。\n十。')],
                         [('一。', None, None), ('二。', '甲', None), ('三。', '甲', None), ('四。', ['甲', '乙'], None), ('五。', '甲', None), ('六。', None, '男'), ('七。', None, '男'), ('八。', None, None), ('九。', '丙', None), ('十。', None, None)])
        self.assertIn('后面是选项', self.refused('create_events', events=[{'title': 'x', 'when': '社交时', 'who': 101, 'script': '问？\n【条件：看过「开学」】\n  - 去\n    好。\n- 不去'}]))

    def test_a_condition_above_lines_that_are_not_set_in_is_asked_about_once(self):
        """Two passages of three lines for two sides of one question: every player saw two thirds of both, and nobody was told."""
        both = '你来了？\n【条件：看过「开学」】\n罗晓：伞还你。\n主角：不急。\n罗晓：谢谢。\n【条件：没看过「开学」】\n罗晓：又没带伞？\n主角：忘了。\n罗晓：哎。\n你们往外走。\n天黑了。'
        rest = '\n'.join(f'这是第 {n} 句。' for n in range(9))
        self.assertEqual([(sign, len(below)) for sign, below in studio_script.loose(both)], [('条件：看过「开学」', 3), ('条件：没看过「开学」', 5)])
        self.assertEqual([sign for sign, _ in studio_script.loose('一。\n【男】\n二。\n三。\n【女】\n四。\n五。')], ['男', '女'])
        for text in ('一。\n【条件：甲】\n二。\n【条件：没甲】\n三。\n四。\n五。', '一。\n【条件：甲】\n二。\n' + rest, '一。\n【条件：甲】\n  二。\n  三。\n【条件：没甲】\n  四。\n  五。', '一。\n【条件：甲】二。\n三。\n【条件：没甲】四。', f'一。\n【条件：选过「伞.借」】\n二。\n{rest}\n【条件：选过「书.还」】\n三。\n{rest}'):
            self.assertEqual(studio_script.loose(text), [], text)
        event, _ = self.event({'text': '一'})
        other = self.another()
        other.told, given = set(), {'event': event, 'script': both}
        with mock.patch('assistant_rules.first_time', return_value=''):
            before, (wrong, answer) = self.files(), self.call('add_lines', given, other)
            self.assertEqual((wrong, answer['code'], self.files()), (True, 'read_first', before))
            for words in ('【条件：看过「开学」】之后的 3 句：“罗晓：伞还你。”“主角：不急。”', '前空两格', '原样再次提交'):
                self.assertIn(words, answer['error'])
            self.assertFalse(self.call('add_lines', given, other)[0], 'asked once, and it is as the writer says')
        self.assertFalse(self.call('add_lines', given)[0], 'on the command line there is nobody who could be asked')

    def test_a_call_that_comes_back_as_it_was_handed_out_is_asked_about_once(self):
        """The answers hand out finished calls with “……” where the new words belong. Made as they stood they turned every sentence into dots."""
        event, ids = self.event({'text': '好。'}, {'speaker': '罗晓', 'text': '不难。'}, {'text': '走吧。'})
        other = self.another(); other.told = set()
        with mock.patch('assistant_rules.first_time', return_value=''):
            for tool, given in (('batch_edit', {'events': [event], 'replace': {'好。': '……', '不难。': '……'}, 'apply': True}), ('edit_line', {'talk_id': ids[1], 'text': '……'}), ('add_lines', {'event': event, 'after': ids[0], 'script': '……'}), ('set_options', {'talk_id': ids[2], 'options': [{'text': t, 'lines': '……'} for t in ('好', '不好')]})):
                before, (wrong, answer) = self.files(), self.call(tool, given, other)
                self.assertEqual((wrong, answer['code'], self.files()), (True, 'read_first', before), tool); self.assertIn('待填写', answer['error'])
                self.assertFalse(self.call(tool, given, other)[0], 'a line may be nothing but that')
            self.assertFalse(self.call('add_lines', {'event': event, 'after': ids[0], 'script': '罗晓：……\n你没有说话。'}, other)[0])

    def test_several_people_say_the_same_at_once(self):
        """The whole list of names was measured as if it were one: 61 of the 64 lines of the original that three and more say together were taken for narration."""
        said = lambda text: (lambda line: (line.get('speaker'), line['text']))(studio_script.read(text)[0])
        self.assertEqual(said('冼绮雯、邝国栋、六仔、主角：不是我！'), (['冼绮雯', '邝国栋', '六仔', '主角'], '不是我！'))
        self.assertEqual(said('罗晓纯、梁超杰和我（小声）：不是我！'), (['罗晓纯', '梁超杰', '主角'], '（小声）不是我！'))
        for text in ('桌上摆着书、本子和铅笔盒：全是新的。', '你看着操场和教学楼：一个人也没有。', '黑板的右下角一直写着：今天值日的是罗晓。'):
            self.assertEqual(said(text), (None, text))
        made = self.ask('create_events', events=[{'title': 'x', 'when': '社交时', 'who': 101, 'script': '【背景：202011】\n晓晓、梁超和主角：老师好！\n铃响了。'}])['events'][0]
        self.assertEqual((self.talk(made['lineIds'][0])['roleIds'], self.talk(made['lineIds'][0])['content']), ([101, 3, 0], '老师好！'))
        self.assertIn('“甲、乙：”', studio_script.FORM)

    def test_a_gain_without_a_name_is_for_the_person_the_event_is_about(self):
        script = '【背景：202011】\n罗晓：伞借你。\n梁超：我也要。\n- 一起走 【效果：好感 +5】\n  梁超：好。【效果：好感 +2】\n- 不了\n你把伞撑开。【效果：智力 +1；好感 +3】\n【背景：202051】\n梁超：明天见。【效果：好感 +1】'
        made = self.ask('create_events', events=[{'title': 'x', 'when': '社交时', 'who': '罗晓', 'script': script}])['events'][0]
        gives = lambda ids: [e for t in ids for e in self.talk(t)['effect'] if e[0] == 20]
        self.assertEqual((self.option('一起走')['effect'], gives(made['lineIds'])), ([[20, 1, 101, 5]], [[20, 1, 101, 2], [20, 1, 101, 3], [20, 1, 3, 1]]), 'she is not there any more in the second scene')
        self.ask('save_outline', confirmed=True, title='伞', events=[{'key': 'a', 'title': '借伞', 'when': '社交时', 'who': '罗晓', 'time': '初一', 'plot': '两人在教室里说起借伞的事。'}])
        made = self.ask('create_events', storyline='伞', events=[{'key': 'a', 'script': script.replace('我也要', '还有我')}])['events'][0]
        self.assertEqual(gives(made['lineIds'])[0], [20, 1, 101, 2], 'the outline knows whom the chapter is about')
        self.assertEqual(gives(self.ask('add_lines', event=made['id'], script='罗晓：给。\n梁超：谢了。【效果：好感 +4】')['lineIds']), [[20, 1, 101, 4]])
        plain = self.ask('create_events', events=[{'title': 'y', 'when': '必选事件按钮', 'time': '初一', 'script': script}])['events'][0]
        self.assertEqual(gives(plain['lineIds'])[0], [20, 1, 3, 2], 'where nobody is named it is whoever spoke last')

    TALE = """【背景：教室】
放学以后，教室里只剩下两个人。
【条件：看过「开学」】
  罗晓（惊讶）：（压低声音）你也没走？
  主角：嗯。
【条件：没看过「开学」】
  罗晓：哦。
旁白：广播：请注意，{0}。
罗晓（高兴）：猜猜我画的是谁？
- 画得还挺像 【效果：「罗晓」的好感 +5】
  罗晓（平静）：（小声）那当然。
- 撕了吧 【结束】
  【背景：202172】【屏幕：打电话 罗晓】
  罗晓（生气）：你敢！
- 试试 【条件：「智力」达到 10】【判定：「智力」达到 30】
  成了。
  失败：
  没成。
她把本子塞进书包。【效果：获得「雨伞」 ×1】"""

    def test_an_event_is_told_as_the_script_somebody_would_have_written(self):
        tell = lambda event: studio_script.told(self.handler.studio, self.store.load(self.project.id) | {'_own': {}, '_busy': {}}, event)
        write = lambda title, script: self.ask('create_events', events=[{'title': title, 'when': '社交时', 'who': '罗晓', 'script': script}])['events'][0]['id']
        text, numbers = tell(write('画', self.TALE))
        self.assertEqual(text, self.TALE)
        said = {n: str((self.read('TalkCfg').get(str(n)) or self.read('OptionCfg').get(str(n)))['content']) for n in numbers if n}
        for row, n in zip(text.split('\n'), numbers):
            self.assertIn(said[n], row) if n else self.assertRegex(row, '^ *(【|失败：)')
        self.assertEqual((len(numbers), len(set(numbers) - {0})), (len(text.split('\n')), len(said)))
        self.assertEqual(tell(write('又画', text))[0], text, 'and what is told can be written once more')

    def test_the_text_says_where_a_way_leaves_it(self):
        """What a script cannot hold in its order: ways that meet at different lines, that go back to the question, that nobody comes back from."""
        line = lambda n, text, *on, **more: said(1500001000 + n, text, following=[1500001000 + x for x in on], **{'option': [] if on else [1], **more})
        pick = lambda n, text, *on, **more: {'id': 150000100 + n, 'content': text, 'talkId': [1500001000 + x for x in on], 'talkId2': [], 'effect': [], 'effect2': [], 'check': [], 'precondition': [], **more}
        tell = lambda *found: (self.write('EvtCfg', {1500001: happening(1500001, '绕路', 1500001001)}), self.write('TalkCfg', rows(*found)), studio_script.told(self.handler.studio, self.store.load(self.project.id) | {'_own': {}, '_busy': {}}, 1500001)[0])[-1]
        self.write('OptionCfg', rows(pick(1, '甲', 2), pick(2, '乙', 3), pick(3, '丙', 4), pick(4, '想想', 8)))
        self.assertEqual(tell(line(1, '问？', option=[150000101, 150000102, 150000103, 150000104]), line(2, '甲说。', 5), line(3, '乙说。', 5), line(4, '丙说。'), line(5, '一起走。', 6), line(6, '', 7), line(7, '到了。'), line(8, '再想想。', 1)),
                         '问？\n- 甲\n  甲说。\n- 乙\n  乙说。\n- 丙 【结束】\n  丙说。\n- 想想\n  再想想。\n  【接到：问？】\n一起走。\n到了。')
        # Lines without words between them: an end for some, one line for him and one for her. What is settled further up is not asked again.
        self.assertEqual(tell(line(1, '一。', 2, check=[[3, 1, 1001]], nextTalk2=[1500001003]), line(2, ''), line(3, '二。', 4), line(4, '', 5, 6), line(5, '他。', 7), line(6, '她。', 7, check=[[1, 99, 1]], nextTalk2=[1500001008]), line(7, '三。'), line(8, '还是她。', 7)),
                         '一。\n【条件：没看过「开学」】\n  二。\n  【男】\n    他。\n  【女】\n    她。\n    还是她。\n  三。')

    def test_a_script_is_taken_wherever_lines_are(self):
        made = self.ask('create_events', events=[{'key': 'a', 'title': '画', 'when': '社交时', 'who': '罗晓', 'script': self.SCENE}])['events'][0]
        self.assertEqual(self.played(made['id'], '撕了吧'), ['放学以后，教室里只剩下两个人。', '你猜我画的是谁？', '这个歪嘴的？', '你敢！'])
        self.assertEqual((self.option('画得还挺像')['effect'], self.talk(made['lineIds'][-1])['effect']), ([[20, 1, 101, 5]], [[60, 1, 5134]]))
        self.assertEqual(self.talk(made['lineIds'][0])['audio'], 9)
        self.ask('add_lines', event=made['id'], script='罗晓：明天见。\n主角：明天见。'); self.assertEqual(self.played(made['id'], '画得')[-2:], ['明天见。', '明天见。'])
        self.ask('add_lines', event=made['id'], lines='罗晓：等等。'); self.assertEqual(self.played(made['id'], '画得')[-1], '等等。', 'text where lines are expected is a script as well')
        out = self.ask('create_external_dialogue', name='收下雨伞', script='罗晓（高兴）：给我的？\n主角：嗯。', uses=[{'kind': 'gift', 'npc': 101, 'item': '雨伞', 'giftMode': 0}]); self.assertEqual(len(out['lineIds']), 2)
        self.ask('set_options', talk_id=out['lineIds'][-1], options=[{'text': '走吧', 'script': '罗晓：走。'}]); self.assertEqual(self.option('走吧')['content'], '走吧')

    def test_a_refused_call_is_mended_with_a_few_words(self):
        """Pages of text are not written again over one word."""
        long = self.SCENE + ''.join(f'\n罗晓：这是后面的第 {n} 句，说得长一些。' for n in range(30))
        send = lambda: self.call('create_events', {'events': [{'title': '画', 'when': '社交时', 'who': '罗晓', 'script': long.replace('202011', '没有这个背景')}]})
        wrong, answer = send(); self.assertEqual((wrong, 'retry=' in answer['retry']), (True, True))
        before = self.files(); wrong, answer = self.call('create_events', {'retry': {'没有这句话': 'x'}}); self.assertEqual((wrong, '找不到' in answer, self.files()), (True, True, before))
        made = self.ask('create_events', storyline='画画', retry={'没有这个背景': '202011', '主角（右）：这个歪嘴的？\n- 画得还挺像': '主角（右）：“这个”？\n- 像'})['events'][0]
        self.assertEqual((made['storyline'], self.talk(made['lineIds'][0])['bg'], self.played(made['id'], '像')[2:4]), ('画画', 202011, ['“这个”？', '（小声）那当然。']))
        self.assertIn('没有可以沿用', self.call('create_events', {'retry': {}})[1], 'it has been written')
        self.assertNotIn('retry', self.call('create_events', {'events': [{'title': 'x', 'when': '社交时', 'who': 101, 'lines': [{'speaker': '没有这个人', 'text': '一'}]}]})[1], 'a short call is simply made again')

    def test_commands_are_understood_as_people_say_them(self):
        event, lines = self.event({'text': '一', 'options': [{'text': '去'}, {'text': '不去'}]})
        for kind, said, row in (('effect', '罗晓好感+5', [20, 1, 101, 5]), ('effect', '「罗晓」的好感度 －3', [20, 1, 101, -3]), ('effect', '获得雨伞', [60, 1, 5134]), ('effect', '失去草莓×2', [60, -1, 5133, 2]),
                                ('condition', '罗晓好感达到60', [7, 1, 101, 60]), ('condition', '智力 130', [4, 1, 1, 130]), ('condition', '看过剧情「天台」', [3, 1, event]), ('condition', '选过「天台.去」', [3, 2, next(int(k) for k, r in self.read('OptionCfg').items() if r['content'] == '去')])):
            with self.subTest(said):
                self.ask('edit_line', talk_id=lines[0], **{kind: said}) if kind == 'effect' else self.ask('update_event', event=event, condition=said) if '天台' not in said else None
                self.assertEqual(self.ask('explain_commands', kind=kind, rows=[said])['items'][0]['row'] if '天台' in said else (self.talk(lines[0])['effect'] if kind == 'effect' else self.read('EvtCfg')[str(event)]['condition'])[-1], row)

    def test_a_chapter_of_few_lines_is_asked_about_once(self):
        import assistant_rules
        author, told = self.handler.get_studio(), set()
        chapter = lambda n, **more: {'mod': self.project.id, 'events': [{'title': '画', 'when': '社交时', 'who': '罗晓', 'lines': [{'speaker': '罗晓', 'text': f'第{k}句。', 'expression': '高兴'} for k in range(n)], **more}]}
        first, again, other = (assistant_rules.first_time(told, 'create_events', given, author) for given in (chapter(6), chapter(9), chapter(6, title='另一章')))
        self.assertIn('“画”还差以下内容：\n1. 一次只看到 6 句', first); self.assertNotIn('“画”', again); self.assertIn('“另一章”', other)
        for call in (chapter(45), chapter(6, state='草稿'), chapter(6, who=None), chapter(6, when='赠送生日礼物时')):
            self.assertNotIn('还差', assistant_rules.first_time(set(), 'create_events', call, author))
        both = {'text': '去吗？', 'expression': '高兴', 'options': [{'text': t, 'lines': [{'speaker': '罗晓', 'text': '走。'}] * n} for t, n in (('去', 45), ('不去', 2))]}
        self.assertNotIn('还差', assistant_rules.first_time(set(), 'create_events', chapter(1, lines=[both]), author), 'what counts is the longest way through')

    def test_the_same_call_sent_twice_writes_once(self):
        """The answer was lost, or a script ran again: a storyline must not be in the mod twice."""
        post, story = {'by': 101, 'text': '晚霞像橘子汁。'}, {'events': [{'title': '画', 'when': '社交时', 'who': '罗晓', 'script': self.SCENE}]}
        for tool, given, there in (('create_events', story, '没有重复新建'), ('save_post', post, 'post='), ('save_messages', {'sender': 101, 'messages': ['在吗', {'replies': [{'text': '在'}, {'text': '不在'}]}]}, 'root='),
                                   ('save_records', {'set': {'ItemCfg': {'new:pen': {'name': '水笔', 'desc': '很顺。', 'type': 1}}}}, '编号代替'), ('save_outline', {'title': '画的事', 'events': [{'key': 'a', 'title': '画', 'when': '社交时', 'who': 101, 'plot': '……'}]}, 'outline='),
                                   ('create_external_dialogue', {'name': '送笔', 'script': '罗晓：给我的？', 'uses': [{'kind': 'gift', 'npc': 101, 'item': '雨伞', 'giftMode': 0}]}, 'edit_line'), ('create_external_dialogue', {'name': '闲着', 'script': '罗晓：没事。'}, 'uses')):
            with self.subTest(tool):
                self.ask(tool, **given); self.assertIn(there, self.refused(tool, **given))
        self.assertIn('没有重复新建', self.refused('save_records', set={'ItemCfg': {'new:again': {'name': '水笔', 'desc': '很顺。', 'type': 1}, 'new:x': {'name': '尺子', 'desc': '有点歪。', 'type': 1}}}), 'one of two')
        self.ask('save_records', set={'ItemCfg': {'new:cap': {'name': '帽子', 'desc': '戴上以后谁都认不出来的帽子。', 'type': 1}}})
        end = {'title': '新招牌', 'desc': '门口的旧招牌换下来了，新的写着四个字。', 'step': 5, 'type': 1}; self.ask('save_records', set={'EndingPartCfg': {'new:a': end, 'new:b': {'title': '楼梯', 'desc': '你下了楼。', 'after': 'new:a'}}})
        self.assertIn('没有重复新建', self.refused('save_records', set={'EndingPartCfg': {'new:c': {**end, 'step': 0, 'after': '楼梯'}}}), 'also where it would get another number')
        self.assertIn('没有重复新建', self.refused('save_records', set={'ItemCfg': {'new:cap2': {'name': '帽子', 'desc': '戴上以后谁都认不出来的帽子。', 'type': 2}}}), 'the same words are the same thing, whatever else was changed')
        self.assertIn('去掉这几个', self.refused('create_events', events=[*story['events'], {'title': '新的', 'when': '社交时', 'who': '罗晓', 'lines': [{'text': '一'}]}]))
        # What only resembles it goes through: another choice, another storyline, another place that plays it.
        self.ask('create_events', events=[{**story['events'][0], 'script': self.SCENE.replace('撕了吧', '收起来')}])
        self.ask('create_events', storyline='另一条线', events=[{'title': '分头', 'when': '社交时', 'who': '罗晓', 'lines': [{'text': '一'}]}]); self.ask('create_events', storyline='第二条线', events=[{'title': '分头', 'when': '社交时', 'who': '罗晓', 'lines': [{'text': '一'}]}])
        self.ask('save_post', **{**post, 'by': 3}); self.ask('create_external_dialogue', name='送笔', script='罗晓：给我的？', uses=[{'kind': 'gift', 'npc': 102, 'item': '雨伞', 'giftMode': 0}])


class Habits(Tools):
    """Staging the way the original does it, and holding an event against its habits: studio_craft on top of craft."""
    STORY = [{'text': '放学后，你站在走廊里发呆。', 'background': 202051}, {'speaker': '主角', 'text': '（叹气）没带伞……'}, {'text': '罗晓抱着作业本走了过来。'},
             {'speaker': '罗晓', 'text': '（脸红）要不，一起走？'}, {'speaker': '主角', 'text': '嗯！'}, {'text': '罗晓点点头，转身离开了。'}, {'speaker': '主角', 'text': '雨好像小了一点。'}, {'text': '第二天，桌上多了一把伞。你笑了。', 'background': 202011}]

    def staged(self, lines, feelings=None, **more):
        event, ids = self.event(*lines, time={'grade': '初一'}, state='草稿')  # of a draft only the entrances are put down
        return event, ids, self.ask('suggest_staging', event=event, **({'feelings': {str(ids[n]): f for n, f in feelings.items()}} if feelings else {}), **more)

    def test_a_bare_event_is_staged_the_way_the_original_does(self):
        event, ids, found = self.staged(self.STORY, {1: '担心', 7: {'主角': '高兴'}})
        told = {line['talk_id']: line for line in found['lines']}
        self.assertEqual(told[ids[0]]['cast'], {'主角': '中'}, 'the protagonist is there before the first word')
        self.assertEqual((told[ids[1]]['enter'], told[ids[1]]['expression']), ('无', '担心'))
        self.assertEqual(told[ids[2]]['actions'], [['罗晓', '滑入', '左'], ['罗晓', '翻转']], 'on the line that brings her, not on her first words, and not behind his back')
        self.assertEqual(told[ids[3]]['expression'], '害羞', 'the direction says it')
        self.assertEqual([a[:2] for a in told[ids[5]]['actions']], [['罗晓', '转身'], ['罗晓', '滑出']])
        self.assertEqual((told[ids[7]]['cast'], told[ids[7]]['expressions']), ({'主角': '中'}, {'主角': '高兴'}))
        self.assertEqual(self.codes(ids[2]), [], 'nothing is written without being asked for')
        saved = self.ask('suggest_staging', event=event, feelings={str(ids[1]): '担心', str(ids[7]): {'主角': '高兴'}}, apply=True)
        self.assertTrue(saved['saved'])
        self.assertEqual((self.codes(ids[0]), self.codes(ids[1]), self.codes(ids[2]), self.codes(ids[5])), ([(0, 1002)], [(0, 3000)], [(101, 1001), (101, 3007)], [(101, 3005), (101, 2001)]))
        self.assertEqual(self.ask('suggest_staging', event=event)['lines'], [], 'nothing is left to add')

    def test_a_storyline_names_what_nobody_has_staged_and_what_comes_too_early(self):
        """Whoever is asked to go through a finished line without touching a word needs to hear that nobody moves in it, and that a later chapter asks for less than the one before."""
        given = {'storyline': '雨季', 'events': [{'title': title, 'who': '罗晓', 'when': '社交时', 'favor': favor, 'time': {'grade': '初一'}, 'staging': 'manual', 'lines': self.STORY} for title, favor in (('伞', 50), ('檐', 40))]}
        wrong, made = self.call('create_events', given)
        first, second = (e['id'] for e in (self.ask('create_events', **given) if wrong else made)['events'])
        said = lambda: {word: p['fix'] for p in self.ask('review_event', storyline='雨季').get('problems') or [] for word in ('没有一处表情与动作', '多半会先出现') if word in p['problem']}
        found = said()
        self.assertEqual(found, {'没有一处表情与动作': f'suggest_staging {{"event": [{first}, {second}], "apply": true}}。台词不变。', '多半会先出现': f'update_event {{"event": {second}, "after": {first}}}'})
        self.ask('suggest_staging', event=[first, second], apply=True)
        self.ask('update_event', event=second, after=first)
        self.assertEqual(said(), {}, 'both are done with the calls as they were given')

    def test_the_measured_numbers_belong_to_what_was_looked_up_by_hand(self):
        """craft.json is made by build_craft.py from the game and craft-cases.json, and holds none of the game's dialogue."""
        import craft
        cases = HERE.parent / 'tools/craft-cases.json'
        self.assertEqual(craft.data()['faces']['people'], json.loads(cases.read_text('utf-8'))['faces'])
        self.assertLess((HERE / 'craft.json').stat().st_size, 1_500_000)
        self.assertEqual([re.findall('[一-鿿]{20,}', p.read_text('utf-8')) for p in (HERE / 'craft.json', cases)], [[], []])
        self.assertEqual([craft.rounds({'condition': c}) for c in ([[1, 20, 3]], [[2, 11, 2001, 12]], [[1, 12, 0, 7], [2, 8, -1]])], [[], [4], [27, 28, 30, 31]], 'as the game reads them')

    def test_what_somebody_has_set_stays(self):
        event, ids = self.event({'text': '你在走廊遇到罗晓。', 'cast': {'罗晓': '左', '主角': '右'}, 'background': 202051}, {'speaker': '罗晓', 'text': '（脸红）你、你好。', 'expression': '生气'}, {'speaker': '主角', 'text': '你好。'})
        before = [self.talk(t)['roles'] for t in ids]
        self.ask('suggest_staging', event=event, feelings={str(ids[1]): '高兴'}, apply=True)
        self.assertEqual([self.talk(t)['roles'] for t in ids], before)
        self.ask('suggest_staging', event=event, feelings={str(ids[1]): '高兴'}, apply=True, replace=True)
        self.assertEqual(self.codes(ids[1]), [(101, 3000)])
        self.assertEqual(self.talk(ids[1])['roles'][0][2], 1)

    def test_a_draft_comes_back_ready_to_be_written(self):
        lines = [dict(line) for line in self.STORY]
        lines[1]['feeling'], lines[4]['options'] = '担心', [{'text': '一起走', 'lines': [{'speaker': '罗晓', 'text': '走吧。', 'feeling': '开心'}]}, {'text': '再等等'}]
        found, before = self.ask('suggest_staging', draft={'title': '雨天', 'when': '社交时', 'who': '罗晓', 'time': {'grade': '初一'}, 'lines': lines}), self.files()
        self.assertEqual((found['lines'][1]['expression'], 'feeling' in found['lines'][1], found['lines'][4]['options'][0]['lines'][0]['expression']), ('担心', False, '高兴'))
        self.assertEqual(self.files(), before)
        self.event(*found['lines'], time={'grade': '初一'})

    def test_a_feeling_becomes_a_face_the_person_has(self):
        """102 is 薛诗蕾 in the game's own table: at this age she has no face for joy but a smile."""
        event, (line, told) = self.event({'speaker': 102, 'text': '真好。'}, {'text': '她笑了。'}, time={'grade': '初一'})
        self.assertEqual(self.ask('suggest_staging', event=event, feelings={str(line): '开心'})['lines'][0]['expression'], '微笑')
        self.assertIn('害羞', self.refused('suggest_staging', event=event, feelings={str(line): '忧郁'}))
        self.assertIn('旁白', self.refused('suggest_staging', event=event, feelings={str(told): '高兴'}))

    def test_somebody_new_wears_the_expressions_the_mod_has_drawn(self):
        person = self.ask('save_person', name='小满', gender='女')['person']
        self.write('ModFaceCfg', {person * 1000 + n: {'id': person * 1000 + n, 'name': name, 'url': 'x'} for n, name in ((3, '大笑'), (4, '脸红'))})
        event, (first, second) = self.event({'speaker': '小满', 'text': '太好了。'}, {'speaker': '小满', 'text': '（脸红）谢、谢谢你……'}, who='罗晓', time={'grade': '初一'})
        found = {line['talk_id']: line for line in self.ask('suggest_staging', event=event, feelings={str(first): '开心'})['lines']}
        self.assertEqual((found[first]['expression'], found[second]['expression']), ('大笑', '脸红'))

    def test_a_review_names_the_line_and_a_call_that_can_be_made(self):
        odd = [{'text': '放学后，你在走廊遇到罗晓。', 'cast': {'罗晓': '右', '主角': '左'}, 'background': 202051}, {'speaker': '罗晓', 'text': '你好。', 'expression': 16}, {'speaker': '主角', 'text': '你好。', 'options': [{'text': '左', 'effect': [[1, 22, 0, 10]]}, {'text': '右', 'effect': [[1, 22, 0, 10]]}]}, {'text': '天黑了。'}]
        event, ids = self.event(*odd, time={'grade': '初一'}, place='教室')
        found = self.ask('review_event', event=event)
        said = ' '.join(f['problem'] for f in found['problems'])
        for word in ('没有编号 16', '心情一次变化 +10', '完全相同', '寒暑假也会出现'):
            self.assertIn(word, said)
        for f in found['problems']:  # what is written out as a call works as it stands
            tool, _, given = f['fix'].partition(' ')
            if tool in TOOLS and given.startswith('{'):
                self.ask(tool, **json.loads(given))
        self.assertNotIn('没有编号 16', ' '.join(f['problem'] for f in self.ask('review_event', event=event).get('problems', [])))

    def test_a_review_is_silent_where_all_is_well(self):
        event, ids = self.event({'text': '放学后，你在走廊遇到罗晓。', 'cast': {'罗晓': '右', '主角': '左'}, 'background': 202051}, {'speaker': '罗晓', 'text': '你好。'}, {'speaker': '主角', 'text': '你好。'}, {'text': '天黑了。'}, time={'grade': '初一'}, when='必选事件按钮', who=None)
        self.assertEqual((self.ask('review_event', event=event)['ok'], self.ask('review_event', event=1001).get('problems')), (True, None))
        self.ask('organize_events', storylines=[{'name': '雨季', 'events': [event]}])
        self.assertEqual(self.ask('review_event', storyline='雨季')['events'][0]['id'], event)

    def problems(self, event):
        found = self.ask('review_event', event=event)
        self.assertIn('通读', found['readThrough'], 'what no table can tell is asked for')
        return {f['problem']: f['fix'] for f in found.get('problems', ())}

    def one(self, event, words):
        """The repair of the one problem that has these words in it."""
        found = [fix for problem, fix in self.problems(event).items() if words in problem]
        self.assertEqual(len(found), 1, words)
        return found[0]

    def carry_out(self, fix):
        tool, _, given = fix.partition(' ')
        return self.ask(tool, **json.loads(given))

    def test_a_feeling_of_somebody_with_one_picture_is_shown_another_way(self):
        """Fathers, teachers and passers-by are one still picture in the original: a face written for them changes nothing."""
        self.ask('save_person', name='小满')
        event, ids = self.event({'text': '小满站在门口。', 'cast': {'小满': '右'}, 'background': 202051}, *({'speaker': '小满', 'text': t} for t in ('够了！', '你还笑！', '我不管！', '……算了。')), who=None, when='必选事件按钮', time='初一')
        person = self.talk(ids[1])['roleIds'][0]
        self.ask('json_file', path='TalkCfg', set={str(t): {'roles': [[person, 3000, n]]} for t, n in zip(ids[1:], (2, 2, 2, 14))})
        self.assertIn('一张立绘', self.ask('check_mod')['problems'][0]['problem'])
        done = self.carry_out(self.one(event, '只有一张立绘'))
        self.assertIn('4 处', done['onePicture'])
        self.assertEqual([self.codes(t) for t in ids[1:]], [[(person, 3002)], [], [], [(person, 3009)]], 'a shout shakes them, and not on every line')
        self.assertEqual((self.ask('check_mod')['ok'], [p for p in self.problems(event) if '立绘' in p]), (True, []))
        self.ask('json_file', path='TalkCfg', set={str(ids[1]): {'roles': [[person, 3002, .4, 0], [person, 3000, 2]]}})
        self.ask('suggest_staging', event=event, apply=True)
        self.assertEqual(self.codes(ids[1]), [(person, 3002)], 'they shake already')

    def test_whoever_runs_off_into_the_rain_is_gone(self):
        event, ids = self.event({'text': '你和罗晓站在走廊里躲雨。', 'cast': {'罗晓': '右', '主角': '左'}, 'background': 202051}, {'text': '你把伞塞进她手里，一头扎进了雨里。'}, {'speaker': '罗晓', 'text': '喂！'}, {'text': '你跑得很快，没有回头。'}, {'speaker': '罗晓', 'text': '……笨蛋。'}, time='初一')
        self.carry_out(self.one(event, '已经跑开'))
        self.assertEqual((self.codes(ids[1]), [p for p in self.problems(event) if '跑开' in p]), ([(0, 3005), (0, 2001)], []), 'turned to where he runs, as the staging writes it')
        self.assertEqual((self.talk(ids[3])['highlights'], [self.codes(t) for t in ids[2:]]), ([0], [[], [], []]), 'the narrator goes on about him, which does not bring him back')

    def test_a_story_that_goes_on_the_same_night_is_not_left_until_the_next_round(self):
        first, ids = self.event({'text': '夜里，罗晓发来消息。', 'background': 202051, 'options': [{'text': '马上去', 'lines': [{'speaker': '主角', 'text': '我马上过去。'}, {'text': '你抓起外套，冲出了门。'}]}, {'text': '明天再说', 'lines': [{'text': '你关上了灯。'}]}]}, title='消息')
        then, _ = self.event({'text': '罗晓坐在台阶上。', 'background': 202052}, {'speaker': '主角', 'text': '我来了。'}, title='赶到', when='必选事件按钮', after_option=[f'{first}.马上去'])
        for event in (first, then):
            self.assertIn('set_options', self.one(event, '下一回合才出现'))
        self.carry_out(self.one(first, '下一回合才出现'))
        self.assertEqual([p for e in (first, then) for p in self.problems(e) if '下一回合才出现' in p], [])
        self.assertIn('我来了。', self.played(first, '马上去') + self.played(then))
        later, _ = self.event({'text': '第二天，罗晓没来上课。', 'background': 202051}, title='隔天', when='必选事件按钮', after_option=[f'{first}.马上去'])
        self.assertEqual([p for p in self.problems(later) if '下一回合才出现' in p], [], 'time has passed, and it says so')

    def test_the_words_and_the_conditions_agree_on_the_grade(self):
        event, _ = self.event({'text': '晚饭摆上了桌。', 'background': 202051}, {'speaker': '罗晓', 'text': '初二了，成绩单你自己看看。'}, time={'grade': ['初一', '初三']})
        self.carry_out(self.one(event, '现在是“初二”'))
        self.assertEqual([p for p in self.problems(event) if '现在是' in p], [])
        self.assertIn([1, 12, 0, 8], self.read('EvtCfg')[str(event)]['condition'])

    def test_two_under_one_umbrella_stand_together(self):
        lines = [{'text': '你和罗晓站在屋檐下。', 'cast': {'罗晓': '右', '主角': '左'}, 'background': 202051}, {'speaker': '罗晓', 'text': '雨好大。'}, {'text': '你把伞往她那边偏了偏。'}, {'speaker': '罗晓', 'text': '谢谢。'}]
        event, ids = self.event(*lines, time='初一')
        self.assertEqual(json.loads(self.one(event, '挨在一起').partition(' ')[2]), {'talk_id': ids[2], 'actions': [['主角', '移动', 1300]]})
        self.ask('suggest_staging', event=event, apply=True)
        self.assertEqual((self.talk(ids[2])['roles'], [p for p in self.problems(event) if '挨在一起' in p]), ([[0, 3004, 1300, 0]], []))

    def test_whoever_is_found_in_a_corner_comes_in_there_and_crouches(self):
        event, ids = self.event({'text': '放学以后，操场空了。', 'cast': {'罗晓': '左'}, 'background': 202051}, {'text': '你绕过器材库，找到了罗晓。她抱着膝盖坐在墙角。'}, {'speaker': '主角', 'text': '怎么了？', 'enter': '右'}, {'speaker': '罗晓', 'text': '没事。'}, time='初一')
        self.assertIn('主角', self.one(event, '台上只有别人'))
        for fix in re.findall(r'(edit_line \{.*?\}\})', self.one(event, '才写到找到')):
            self.carry_out(fix)
        self.carry_out(self.one(event, '台上只有别人'))
        self.ask('suggest_staging', event=event, apply=True)
        self.assertEqual((self.codes(ids[0]), sorted(self.codes(ids[1]))), ([], [(0, 1002), (101, 1002), (101, 3007), (101, 3008)]))
        self.assertEqual([p for p in self.problems(event) if '台上' in p], [])

    def test_the_stage_of_the_review_moves_people_the_way_the_preview_does(self):
        """Order, places and turns of scene.js, which follows the game's NewTalkView; both were held against all 95,715 lines of the original."""
        import craft
        stage, line = craft.Stage({}), lambda *roles: {'content': '…', 'roleIds': [-1], 'roles': [list(r) for r in roles]}
        at = lambda *roles: (stage.step(line(*roles)), {k: (r.axis, r.x, r.y, r.face) for k, r in stage.roles.items()})[1]
        self.assertEqual(at((104, 1001, 1, 3), (3, 1001, 2, 3)), {104: (3, 0, 0, 1), 3: (3, -300, 0, 1)}, 'the second in the middle stands beside the first')
        self.assertEqual(at((104, 1001, 1, 2), (3, 1001, 1, 3)), {104: (2, 800, 0, 1), 3: (3, 0, 0, 1)}, 'another layer: the place that has become free is taken')
        self.assertEqual(at((3, 3005, 0), (3, 3005, 1)), {104: (2, 800, 0, 1), 3: (3, 0, 0, -1)}, 'both turns start from the same side')
        self.assertEqual(at((104, 1001, 1, 1), (104, 1001, 1, 3)), {104: (3, -300, 0, 1), 3: (3, 0, 0, -1)}, 'of two entrances the later one counts')
        self.assertEqual(at((201, 3000, 1)), {104: (3, -300, 0, 1), 3: (3, 0, 0, -1), 201: (1, -800, 0, 1)}, 'whoever moves without an entrance is there at once, on the free side')
        self.assertEqual([a[1:4] for a in craft.ordered([[1, 3000, 0], [1, 1001, 1, 1], [1, 1001, 1, 2], [1, 3005, 0]])], [[1001, 1, 2], [1001, 1, 1], [3000, 0], [3005, 0]], 'the sorting of the game is not stable')

    def test_whoever_is_found_is_staged_on_that_line_and_a_family_at_table_from_the_first(self):
        import craft
        event, ids, found = self.staged([{'text': '放学以后，教室空了。', 'background': 202011}, {'text': '你在角落里找到了罗晓。她抱着膝盖坐在地上。'}, {'speaker': '主角', 'text': '怎么了？'}, {'speaker': '罗晓', 'text': '没事。'}])
        told = {line['talk_id']: line for line in found['lines']}
        self.assertEqual((told[ids[1]]['cast'], told[ids[1]]['actions']), ({'罗晓': '左'}, [['罗晓', '竖直移动', -150, 0]]))
        self.assertNotIn(ids[2], [t for t in told if 'cast' in told[t]])
        table = [{'who': [-1], 'x': '晚饭摆上了桌，电视开着，没人去关。'}, {'who': [5], 'x': '吃饭。'}, {'who': [1], 'x': '先让孩子喝口汤。'}, {'who': [0], 'x': '我饿了。'}]
        self.assertEqual({(line, who) for line, who, *_ in craft.scene(table, {1: ['妈妈'], 5: ['爸爸']}, opening=True)} & {(0, 1), (0, 5)}, {(0, 1), (0, 5)})

    def test_the_picture_behind_somebody_who_telephones_is_where_they_are_at_that_hour(self):
        import craft
        self.assertEqual([craft.at_hour(204211, late) for late in (1, 2, 3)], [204213, 204211, 204212], 'the names say it, not the last digit')
        self.assertEqual([craft.at_hour(201011, late) for late in (1, 2, 3)], [201011, 201012, 201013])
        self.assertEqual([craft.ground(t, moved=m)[:1] for t, m in (('你把她扶到医务室。', True), ('他趴在课桌上。', False), ('夜里，你坐在书桌前。', False), ('她看了看课桌。', True))], [[202201], [202011], [201033], []], 'a place, things that belong to one, and nobody has gone anywhere')
        self.assertEqual((craft.whereabouts('老城区，你别问了。', '晚上十点，手机响了。'), craft.whereabouts('我在街上，风好大。', '夜里'), craft.whereabouts('我刚写完作业。', '夜里')), (204212, 204043, None))

    def test_clothes_of_the_original_go_by_name(self):
        plain, silk = self.store.catalog_rows, {'2801': {'id': 2801, 'name': 'hanfu', 'blend': [-1, 2], 'roles': [101]}}
        with mock.patch.dict(plain('PersonCfg')['101'], l2d=['a'], l2d2=['b']), mock.patch.object(self.store, 'catalog_rows', lambda table, *more: silk if table == 'ClothTypeCfg' else plain(table, *more)):
            event, (line,) = self.event({'speaker': '罗晓', 'text': '好看吗？', 'outfit': {'罗晓': '汉服'}})
            self.assertIn([101, 3006, 2801], self.talk(line)['roles'])
            self.assertIn('汉服', json.dumps(self.ask('get_event', event=event), ensure_ascii=False))
            self.assertIn('没有服装“汉服”', self.refused('edit_line', talk_id=line, outfit={'梁超': '汉服'}), 'made for somebody else')

    def test_whoever_says_that_they_go_is_somewhere_else_soon(self):
        lines = [{'text': '放学了，你收拾好书包。', 'cast': {'罗晓': '左', '主角': '右'}, 'background': 202011}, {'speaker': '主角', 'text': '走吧，去走廊看看。'}, {'text': '罗晓跟在你身后。'}, *({'speaker': w, 'text': t} for w, t in (('罗晓', '好安静。'), ('主角', '人都走光了。'), ('罗晓', '我们也走吧。')))]
        with mock.patch.dict(self.store.catalog_rows('BgCfg')['202051'], name='走廊'):
            event, ids, found = self.staged(lines)
        self.assertIn('仍停在原处', found['backgrounds'][0]['need'])
        self.carry_out(found['backgrounds'][0]['fix'])
        self.assertEqual((self.talk(ids[2])['bg'], sorted(w for w, code in self.codes(ids[2]) if code == ENTRY), self.codes(ids[3])), (202051, [0, 101], []), 'both are there at once in the new place')
        self.assertNotIn('backgrounds', self.ask('suggest_staging', event=event))

    SCENE = [{'text': '罗晓抱着作业本站在屋檐下。'}, {'speaker': '罗晓', 'text': '你来了。'}, {'speaker': '主角', 'text': '嗯。'}, {'text': '她把作业本递给你。'}, {'speaker': '主角', 'text': '谢谢。'}, {'text': '铃声响了。'}]

    def test_an_answer_that_says_saved_also_says_what_is_missing(self):
        """Whoever reads no more than “saved” takes six bare lines for a finished chapter."""
        made = self.ask('create_events', storyline='屋檐', events=[{'key': k, 'title': k, 'when': '必选事件按钮', 'who': '罗晓', 'time': time, **after, 'lines': self.SCENE} for k, time, after in (('甲', '2007年秋', {}), ('乙', '2008年秋', {'after': '甲'}), ('丙', '2009年秋', {'after': '乙'}))])
        found, ids = made['unfinished'], [e['id'] for e in made['events']]
        self.assertEqual([[w for w in ('由按钮引出', '篇幅', '演出') if w in f][:1] for f in found], [['由按钮引出'], ['篇幅'], ['演出']], 'each thing once for all of them')
        self.assertIn('还差约 45 句', found[1]); self.assertRegex(found[1], r'“甲”一次只看到 6 句.*?开场之后 after=\d+，中段 after=\d+，结尾之前 before=\d+', 'and where more can stand')
        self.assertIn('review_event {"storyline": "屋檐"}', made['next'])
        for given in re.findall(r'update_event (\{.*?\})(?=；|$)', found[0]):
            self.ask('update_event', **json.loads(given))
        rows = self.read('EvtCfg')
        self.assertEqual([(rows[str(i)]['type'], [c[3] for c in rows[str(i)]['condition'] if c[:2] == [7, 1]]) for i in ids], [(2, [60]), (2, [80]), (101, [])], 'met in person, and better and better known; the last one may be bound to its day')
        self.assertFalse([p for p in self.ask('review_event', storyline='屋檐')['problems'] if '按钮' in p['problem'] or '回合能出现' in p['problem']])
        staged = [{**line, **({'background': 202011, 'cast': {'罗晓': '右', '主角': '左'}} if not n else {}), **({'actions': [['罗晓', '移动', -100]]} if n == 3 else {})} for n, line in enumerate(self.SCENE)]
        again = self.ask('create_events', events=[{'title': '丁', 'when': '社交时', 'who': '罗晓', 'time': '初一', 'lines': staged}, {'title': '草稿', 'when': '社交时', 'who': '罗晓', 'time': '初一', 'state': '草稿', 'lines': self.SCENE}])
        self.assertEqual([f[:2] for f in again['unfinished']], ['篇幅'], 'nothing is asked for that is there, and nothing of a draft')
        # Written two at a time the chapters are looked at together all the same, and what is advised rises from one to the next.
        pair = lambda *of: self.ask('create_events', storyline='走廊', events=[{'title': t, 'when': '必选事件按钮', 'who': '罗晓', 'time': time, 'lines': [{'text': f'{t}。'}], **more} for t, time, more in of])['unfinished']
        self.assertNotIn('由按钮引出', ' '.join(pair(('一', '2007年秋', {}), ('二', '2008年秋', {'after': '一', 'favor': 90})))); told = ' '.join(pair(('三', '2010年秋', {'after': '二'})))
        self.assertIn('由按钮引出', told); self.assertEqual([json.loads(call).get('favor') for call in re.findall(r'update_event (\{.*?\})(?=；|$|“| )', told)], [60, None], 'the 90 of the author stays, and the chapter before asks for less')
        fork = self.ask('create_events', events=[{'title': '岔路', 'when': '社交时', 'who': '罗晓', 'time': '初一', 'lines': [*staged[:3], {'text': '去吗？', 'options': [{'text': '去', 'lines': [{'text': '走。'}]}, {'text': '不去', 'lines': [{'text': '算了。'}]}]}, staged[5]]}])
        ids = fork['events'][0]['lineIds']; self.assertIn(f'开场之后 after={ids[1]}，选项之前 before={ids[3]}，“去”之后 after={ids[4]}，“不去”之后 after={ids[5]}，结尾之前 before={ids[6]}', fork['unfinished'][0])
        more = self.ask('add_lines', event=self.event(*self.SCENE[:3], title='戊', time='初一')[0], lines=[{'text': '你翻开第一页。'}, {'speaker': '罗晓', 'text': '看这里。'}, {'text': '她指着角落。'}])
        self.assertIn('新写的 3 句', ' '.join(more['unfinished']))

    def test_nobody_stands_still_through_a_whole_chapter(self):
        """Twelve of 464 long chapters of the original have no movement at all. One face is not enough to pass for a staged one."""
        lines = [{'text': '放学了，罗晓和你留在教室里。', 'background': 202011, 'cast': {'罗晓': '右', '主角': '左'}}, *({'speaker': ('罗晓', '主角')[n % 2], 'text': f'第 {n} 句话，说得不紧不慢。'} for n in range(22)), {'text': '主角没再跟她争，把本子合上了。'}]
        stiff = lambda **more: self.ask('create_events', events=[{'title': str(more), 'when': '社交时', 'who': '罗晓', 'time': '初一', 'staging': 'manual', 'lines': [{**line, **(more if n == 5 else {})} for n, line in enumerate(lines)]}])
        for more, said in (({'expressions': {'罗晓': '高兴'}}, '一直站着不动'), ({'actions': [['罗晓', '跳跃']]}, '没有一处换过表情'), ({}, '没有一处表情或动作')):
            with self.subTest(said):
                self.assertIn(said, ' '.join(stiff(**more)['unfinished']))
        made = stiff(expressions={'罗晓': '微笑'}, actions=[['罗晓', '跳跃']]); told = ' '.join(made['unfinished']); self.assertNotIn('没有一处', told)
        # The player reads “你”. The word of the tools for him would be printed as it stands.
        self.assertIn('原样显示', told); fix = json.loads(re.search(r'edit_line (\{.*?\})', told)[1]); self.assertEqual(fix['text'], '你没再跟她争，把本子合上了。')
        self.ask('edit_line', **fix); found = self.ask('review_event', event=made['events'][0]['id'])['problems']; self.assertFalse([p for p in found if '原样显示' in p['problem'] or '没有一处' in p['problem']])
        self.assertEqual([bool(studio_craft.PLAYER.search(t)) and not studio_craft.FICTION.search(t) for t in ('主角没再跟她争。', '他说，主角你先走。', '漫画里，主角正在跑。', '他是世界的主角。', '主角光环。')], [True, True, False, False, False])

    def test_whose_face_can_change_is_said_and_nothing_where_nobodys_can(self):
        """“37 lines without a face” about a story in which only the protagonist has more than one: three feelings were written for the others, and it said the same."""
        self.ask('save_person', name='小满')
        talk = lambda who: [{'text': '你走进教室，小满站在窗边。', 'background': 202011, 'cast': {'小满': '右', '主角': '左'}}, *({'speaker': ('小满', who)[n % 2], 'text': ('你怎么现在才来？', '对不起，我睡过头了！')[n % 2] if n < 4 else f'第 {n} 句，说得很平常。'} for n in range(22)), {'text': '铃响了。', 'actions': [['小满', '跳跃']]}]
        event, ids = self.event(*talk('主角'), who=None, when='必选事件按钮', time='初一', staging='manual')
        said, fix = next((p, f) for p, f in self.problems(event).items() if '没有换过一次表情' in p)
        self.assertIn('能换表情的只有主角，其余人物只有一张立绘', said)
        given = json.loads(fix.partition(' ')[2]); own = {str(t) for t in ids[2::2]}
        self.assertTrue(given['feelings'] and set(given['feelings']) <= own, 'lines of the only one who has a face to change')
        told = self.ask('suggest_staging', event=event, feelings={str(ids[1]): '生气'}, apply=True); self.assertIn('小满只有一张立绘', ' '.join(told['withoutFace']))
        self.ask('suggest_staging', **{**given, 'feelings': {next(iter(given['feelings'])): '担心'}}); self.assertFalse([p for p in self.problems(event) if '没有换过一次表情' in p])
        event, _ = self.event(*talk('小满'), who=None, when='必选事件按钮', time='初一', staging='manual', title='旁听')
        self.ask('edit_line', talk_id=self.read('EvtCfg')[str(event)]['talkId'][0], cast={'主角': '无'}); self.assertFalse([p for p in self.problems(event) if '没有换过一次表情' in p])

    def test_an_excerpt_does_not_pass_for_the_whole_text(self):
        """Somebody wrote back what a search had shown, and the second half of the text was gone."""
        whole = '关掉温记以后的第一个冬天，你在门口站了很久。' + '风把旧招牌吹得直响，楼上的人探出头来看。' * 3 + '最后你把钥匙放进了信封里。'
        save = lambda key, **row: self.ask('save_records', set={'EndingPartCfg': {key: row}})
        ident = str(save('new:a', title='最后一天', desc=whole, step=5, type=1)['ids']['new:a'])
        found = self.ask('find', text='温记'); hit = next(r for r in found['results'] if r['table'] == 'EndingPartCfg'); self.assertNotIn('text', hit); self.assertIn('不是全文', found['note'])
        told = save(ident, desc=hit['excerpt'].strip('…').replace('温记', '晚来'))['problems'][0]; self.assertIn('没有保留', told); self.assertIn(whole, told)
        self.assertNotIn('没有保留', json.dumps(save(ident, desc=whole.replace('温记', '晚来')), ensure_ascii=False)); self.assertNotIn('没有保留', json.dumps(save(ident, desc='换一段完全不同的文字。'), ensure_ascii=False))
        # A piece of a line named as what stands there, and that piece written anew: the rest stays.
        _, (line, short) = self.event({'text': '话音刚落，雨点就砸了下来。你们一路跑回温记，卷帘门才拉到一半。'}, {'text': '雨停了，街上没有人。'}, title='雨')
        self.assertIn('已只改这一段', ' '.join(self.ask('edit_line', talk_id=line, expect='你们一路跑回温记，卷帘门才拉到一半。', text='你们一路跑回晚来，卷帘门才拉到一半。')['notes'])); self.assertEqual(self.talk(line)['content'], '话音刚落，雨点就砸了下来。你们一路跑回晚来，卷帘门才拉到一半。')
        self.ask('edit_line', talk_id=short, expect='雨停了', text='雨停了，街上还是没有人。'); self.assertEqual(self.talk(short)['content'], '雨停了，街上还是没有人。', 'the first words are only named to be sure of the line')
        self.assertIn('没有保留', ' '.join(self.ask('edit_line', talk_id=line, text='你们一路跑回晚来，卷帘门才拉到一半。')['problems'])); self.assertNotIn('problems', self.ask('edit_line', talk_id=line, text='天晴了，谁也没有说话。'))
        self.event({'text': '短短一句。'}); found = self.ask('find', text='短短', where='mod'); self.assertEqual((found['results'][0]['lines'][0]['text'], 'note' in found), ('短短一句。', False))

    def test_a_later_chapter_asks_for_more(self):
        """Of the pairs of chapters in the original 98 in 100 ask for more 好感 the second time. Less asks for nothing."""
        first, _ = self.event({'text': '一'}, title='甲', time='初一', favor=60); chapter = {'title': '乙', 'when': '社交时', 'who': '罗晓', 'time': '初二', 'after': '甲', 'lines': [{'text': '二'}]}
        made = self.ask('create_events', events=[{**chapter, 'favor': 40}]); self.assertIn('不起作用', ' '.join(made['notes'])); second = made['events'][0]['id']
        self.assertNotIn('problems', self.ask('update_event', event=second, favor=75))
        told = ' '.join(self.ask('update_event', event=second, favor=50)['problems']); self.assertIn('低于前一章', told, 'in the words of the review')
        found = next(p for p in self.ask('review_event', event=second)['problems'] if '触发设置' in p['where']); self.assertIn('低于前一章', found['problem']); self.assertIn('"favor": 70', found['fix'])
        self.ask('update_event', event=second, when='必选事件按钮', time='2008年秋'); self.assertIn('不起作用', json.dumps(self.ask('review_event', event=second), ensure_ascii=False), 'behind a button as well')
        self.ask('update_event', **json.loads(re.search(r'update_event (\{.*?\})', told)[1])); self.assertIn([7, 1, 101, 70], self.read('EvtCfg')[str(second)]['condition'])
        self.assertNotIn('不起作用', json.dumps(self.ask('review_event', event=second), ensure_ascii=False))

    def test_a_child_has_the_faces_of_a_child(self):
        import craft
        face = lambda time: [a[2] for t in self.event({'speaker': '罗晓', 'text': f'{time}。', 'expression': '担心'}, title=time, time=time)[1] for a in self.talk(t)['roles'] if a[1] == 3000]
        young, old = face('三年级'), face('初一')
        self.assertEqual((old, young != [12], young[0] in craft.same_face(101, '小学')), ([12], True, True))

    def test_a_whole_storyline_is_staged_in_one_call(self):
        lines = [{'text': '你和罗晓站在教室里。'}, {'speaker': '罗晓', 'text': '我先走一步。'}, {'text': '罗晓挥了挥手，回家去了。'}, {'speaker': '主角', 'text': '明天见。'}]
        events = [self.event(*lines, title=t, time='初一') for t in ('一', '二')]
        done = self.ask('suggest_staging', event=[e for e, _ in events], feelings={str(events[1][1][1]): '难过'}, apply=True)
        self.assertEqual([(e['event'], self.talk(ids[0])['bg'], (101, 2002) in self.codes(ids[2])) for e, (_, ids) in zip(done['events'], events)], [(e, 202011, True) for e, _ in events], 'the picture the words name, and whoever goes is gone')
        self.assertEqual([(101, 3000) in self.codes(ids[1]) for _, ids in events], [False, True], 'a feeling belongs to the line whose number it has')
        self.assertIn('不是这些事件', self.refused('suggest_staging', event=[e for e, _ in events], feelings={'3': '难过'}, apply=True))

    def test_whoever_leaves_in_any_words_is_gone_and_whoever_acts_is_asked_for(self):
        event, ids = self.event({'text': '院子里坐满了人。罗晓把碗推开。', 'cast': {'罗晓': '右', '主角': '左'}, 'background': 202011}, {'speaker': '罗晓', 'text': '我吃好了。'}, {'text': '罗晓慢慢站起来，回屋去了。'}, {'text': '梁超低头给你倒茶。'}, {'speaker': '主角', 'text': '她怎么了？'}, {'text': '没有人回答。'}, time='初一')
        self.carry_out(self.one(event, '写到“罗晓”离开'))
        self.assertIn((101, 2002), self.codes(ids[2]))
        found = self.ask('suggest_staging', event=event)
        self.assertEqual([(o['talk_id'], o['who']) for o in found['offStage']], [(ids[3], '梁超')])
        import craft
        people = {0: {'names': [], 'gender': None}, 7: {'names': ['小林'], 'gender': 2}}
        self.assertEqual([craft.leavers(t, [7], people) for t in ('小林上车了。', '你看着小林，没有离开。', '小林拉着你跑了。', '小林打算走了。')], [[7], [], [], []])
        self.assertEqual((craft.doing('你听不见，只看见她哥哥弯下腰，替她捡帽子。', 7, [0, 7], people), craft.low('你推开窗。麻雀蹲在电线上。', [0, 7], people)), ([], {}), 'it is about somebody else')

    # “转身写下最后一步”, “挤出一个笑容” and “只留下你和小林” were all taken for somebody who goes.
    def test_whoever_stays_is_not_said_to_leave(self):
        import craft
        people = {0: {'names': [], 'gender': None}, 7: {'names': ['小林'], 'gender': 2}, 8: {'names': ['阿杰'], 'gender': 1}}
        gone = lambda text: craft.leavers(text, [7, 8], people)
        for text in ('挤出一个笑容', '转身写下最后一步', '转身走到黑板前', '转身从柜子里取出两只杯子', '头也不回地写着作业', '一直没离开座位', '舍不得离开', '坐回去了', '离开座位，走到讲台前', '被上课铃拉回了现实', '跑出一身汗', '背上包就要离开', '的目光离开了黑板', '走出两步，又停了下来',
                     '回到座位上', '挤出人群，来到你面前', '跑掉了一只鞋', '把头探出门', '说起告别的那天', '领着你走出了小卖部'):
            with self.subTest(text):
                self.assertEqual(gone(f'小林{text}。'), [])
        for text in ('转身离开', '转身就走', '头也不回地走了', '走出教室', '转身进了屋', '转身上楼', '转身朝楼下走去', '被老师叫走了', '一溜烟跑没影了', '离开了教室', '挤出人群不见了', '回教室了', '钻进人群', '不情不愿地离开'):
            with self.subTest(text):
                self.assertEqual(gone(f'小林{text}。'), [7])
        self.assertEqual([gone(t) for t in ('阿杰飘走了，只留下你和小林面面相觑。', '阿杰走了。你和小林都没有说话。', '阿杰带着小林走了。', '阿杰和小林说说笑笑地走了。')], [[8], [8], [8, 7], [8, 7]])

    def test_somebody_who_is_still_told_of_has_not_left(self):
        told = lambda *lines: [p for p in self.problems(self.event({'text': '你和罗晓站在教室里。', 'cast': {'罗晓': '右', '主角': '左'}, 'background': 202011}, *({'text': t} for t in lines), {'speaker': '主角', 'text': '走吧。'}, time='初一', title=lines[2])[0]) if '离开' in p]
        self.assertEqual(told('罗晓跑出了教室。', '你追到走廊。', '罗晓停在窗边，背对着你。', '风很大。'), [])
        self.assertEqual(len(told('罗晓跑出了教室。', '你追到走廊。', '走廊里没有人。', '风很大。')), 1)

    def test_the_first_words_and_the_time_of_an_event_agree(self):
        event, _ = self.event({'text': '初三寒假，街上冷冷清清。', 'background': 202011}, {'speaker': '罗晓', 'text': '外面好冷。'}, {'text': '你把手缩进袖子里。'}, {'speaker': '主角', 'text': '走快点。'}, when='必选事件按钮', who=None, time='2010年春')
        self.carry_out(self.one(event, '开头写着“初三寒假”'))
        self.assertEqual((self.ask('get_event', event=event)['time'], [p for p in self.problems(event) if '开头写着' in p]), ('2010年寒假（初三）', []))
        event, _ = self.event({'text': '三年级的数学课，窗外的树叶哗哗响。', 'background': 202011}, {'speaker': '罗晓', 'text': '你在画什么？'}, time={'grade': ['三年级', '四年级']}, title='卷子')
        self.carry_out(self.one(event, '开头写着“三年级”'))
        self.assertEqual((self.ask('get_event', event=event)['time'], [p for p in self.problems(event) if '开头写着' in p]), ('2003年秋（三年级） 至 2004年夏（三年级）', []))

    def test_a_month_in_the_first_words_is_a_time_of_the_year(self):
        """“三月” was read by nobody: the chapter could come in autumn, and the call that was to open it for longer opened it for every season."""
        import craft
        talk = [{'speaker': ('罗晓', '主角')[n % 2], 'text': f'第 {n} 句。'} for n in range(10)]
        write = lambda title, words, **more: self.ask('create_events', events=[{'title': title, 'when': '社交时', 'who': '罗晓', 'lines': [{'text': words, 'background': 202011}, *talk, {'text': '铃响了，你才想起作业还没写。'}], **more}])
        made = write('木棉', '三月的风还有点冷，你在走廊上捡木棉花。', time='2008年春'); event = made['events'][0]['id']
        time = lambda e: {(r[0], r[3]) for n in craft.rounds(self.read('EvtCfg')[str(e)]) for r in [craft.data()['times']['rounds'][n]]}
        call = json.loads(re.search(r'update_event (\{.*?\})(?=；|$|“| )', ' '.join(made['unfinished']))[1])
        self.ask('update_event', **call); self.assertEqual(({sort for _, sort in time(event)}, len(time(event)) > 3), ({1}, True), 'open for longer, and still in spring')
        self.assertFalse([p for p in self.problems(event) if '开头写着' in p])
        for title, words, more in (('下雪', '寒假里，你在街上捡到一把伞。', {}), ('手机', '十二月的风像刀子一样，手机震了一下，是罗晓发来的短信。', {'time': '初一'})):
            with self.subTest(title):  # one that says nothing about the time, and one in which a message arrives
                made = write(title, words, **more); told = next(t for t in made['unfinished'] if '开头写着' in t)
                self.carry_out(re.search(r'update_event \{.*\}', told)[0]); self.assertFalse([p for p in self.problems(made['events'][0]['id']) if '开头写着' in p])
        said = lambda text: [term and term[0] for _, term, _, _ in craft.dating(text)]
        self.assertEqual([said(t) for t in ('三月底的一个下午，你在等人。', '转眼到了三月，天暖了。', '他等了三个月。', '那年三月你还小。', '比赛将在5月份举行。', '你一五一十地告诉了他。', '月考刚过。')], [['三月'], ['三月'], [], [], [], [], []])

    def test_a_chapter_that_can_only_be_missed_stays_open_longer(self):
        event, _ = self.event(*self.SCENE, time='2008年秋')
        self.carry_out(self.one(event, '只有 1 个回合能出现'))
        self.assertEqual(self.ask('get_event', event=event)['time'], '2008年秋（初二） 至 2013年夏（高三）')
        call, _ = self.event({'text': '手机响了。', 'background': 202011}, {'speaker': '罗晓', 'text': '是我。'}, {'text': '电话挂断了。'}, title='来电', when='接听来电时', time='2008年秋')
        self.carry_out(self.one(call, '还不认识此人'))
        self.assertIn([7, 1, 101, 40], self.read('EvtCfg')[str(call)]['condition'])

    def test_what_is_only_told_could_really_arrive(self):
        first, _ = self.event(*self.SCENE, title='屋檐', time='2011年秋')
        given = [{'text': '晚上，手机震了一下，是罗晓发来的短信。'}, {'speaker': '罗晓', 'text': '到家了吗？'}, {'speaker': '主角', 'text': '到了。'}]
        made = self.ask('create_events', events=[{'title': '短信', 'when': '必选事件按钮', 'who': '罗晓', 'after': '屋檐', 'lines': given}, {'title': '告别', 'when': '社交时', 'who': '罗晓', 'time': '高三', 'lines': [*self.SCENE, {'text': '后来她搬走了，你再也没有见过她。'}]}])
        told = ' '.join(made['unfinished'])
        self.assertIn('save_messages {"sender": "罗晓", "condition": [[3, 1, "屋檐"]]', told)
        self.assertIn(f'"talk_id": {made["events"][1]["lineIds"][-1]}, "effect": [[20, -521, 101]]', told)
        self.assertIn('分道扬镳', json.dumps(self.ask('list_commands', kind='effect', query='搬走'), ensure_ascii=False))

    def test_a_scene_is_no_place_on_the_map(self):
        self.write('BgCfg', {1200001: {'id': 1200001, 'name': '旧仓库', 'url': 'x', 'cloth': [0]}, 1200002: {'id': 1200002, 'name': '旧仓库（夜）', 'url': 'x', 'cloth': [0]}})
        self.assertIn('“旧仓库” 1200001', self.refused('create_events', events=[{'title': 'x', 'when': '社交时', 'who': '罗晓', 'place': '仓库', 'lines': self.SCENE}]))
        event, ids = self.event({'text': '夜里的仓库没有人。'}, {'speaker': '罗晓', 'text': '好安静。'}, {'speaker': '主角', 'text': '嗯。'}, {'text': '角落里很黑。'}, time='初一')
        self.ask('suggest_staging', event=event, apply=True)
        self.assertEqual(self.talk(ids[0])['bg'], 1200002, "the author's own picture, at the hour the words name")
        event, ids = self.event({'text': '你在旧仓库等人。'}, {'speaker': '罗晓', 'text': '来了。'}, {'speaker': '主角', 'text': '嗯。'}, {'text': '门开了。'}, time='初一')
        self.carry_out(self.one(event, '没有写背景'))
        self.assertEqual(self.talk(ids[0])['bg'], 1200001)

    def test_an_option_is_no_stage_direction(self):
        event, _ = self.event({'text': '你决定：', 'background': 202051, 'options': [{'text': '（低头扒饭）', 'lines': [{'text': '没有人说话。'}]}, {'text': '再吃一碗', 'lines': [{'text': '你把碗递了过去。'}]}]}, time='初一')
        self.assertIn('括号', self.one(event, '整句写在括号里'))

    def test_a_call_begins_when_somebody_picks_up(self):
        """In 216 calls of the original only four begin on a line that merely tells of the ringing, and none begins twice."""
        event, ids = self.event({'text': '夜里，手机突然响了。', 'background': 202011}, {'speaker': '主角', 'text': '喂？'}, {'speaker': '罗晓', 'text': '我在街上，风好大。'}, {'text': '电话挂断了。'}, when='接听来电时', time='初一')
        self.assertEqual([(self.talk(t)['screenEffect'] or [0])[0] for t in ids], [0, 4007, 0, 4008])
        event, ids = self.event({'text': '夜里，手机突然响了。', 'background': 202011}, {'speaker': '主角', 'text': '喂？', 'screen': {'effect': '打电话', 'who': '罗晓'}}, {'speaker': '罗晓', 'text': '是我。'}, {'text': '电话挂断了。'}, when='接听来电时', time='初一')
        self.assertEqual([(self.talk(t)['screenEffect'] or [0])[0] for t in ids], [0, 4007, 0, 4008], 'not once more on the first line')

    def test_a_call_is_over_before_the_picture_changes(self):
        """The telephone scene of a storyline: everybody was gone from the stage behind it, and nine findings said so without one call that mends it."""
        event, ids = self.event({'text': '夜里，手机突然响了。', 'background': 202011}, {'speaker': '主角', 'text': '喂？'}, {'speaker': '罗晓', 'text': '我在楼下。'}, {'text': '你抓起外套，跑下了楼。'}, {'text': '走廊里亮着灯。', 'background': 202051, 'cast': {'罗晓': '右', '主角': '左'}},
                                {'speaker': '罗晓', 'text': '你来了。'}, {'text': '天快亮了。'}, when='接听来电时', time='初一')
        self.assertFalse([p for p in self.problems(event) if '没有参加这次通话' in p], 'what follows from it is not said as well')
        for call in self.one(event, '通话还没有结束就换了背景').split('；'):
            self.carry_out(call)
        self.assertEqual([(self.talk(t)['screenEffect'] or [0])[0] for t in ids], [0, 4007, 0, 4008, 0, 0, 0])
        self.assertEqual([p for p in self.problems(event) if '通话' in p], [])

    def test_a_call_that_goes_on_is_taken_along(self):
        """Somebody runs out to the corridor with the telephone in his hand. It was hung up there, and the one at the other end stood beside him and said that she hangs up now."""
        event, ids = self.event({'text': '夜里，手机突然响了。', 'background': 202011, 'cast': {'主角': '右'}}, {'speaker': '主角', 'text': '喂？', 'screen': {'effect': '打电话', 'who': '罗晓', 'background': 202172}}, {'speaker': '罗晓', 'text': '我在楼下。'},
                                {'text': '你拿着手机跑到走廊上。', 'background': 202051}, {'speaker': '罗晓', 'text': '看到我了吗？'}, {'text': '电话挂断了。', 'screen': '挂电话'}, {'text': '天快亮了。'}, when='接听来电时', time='初一')
        self.carry_out(self.one(event, '通话还没有结束就换了背景'))
        self.assertEqual([(self.talk(t)['screenEffect'] or [0])[0] for t in ids], [0, 4007, 0, 4007, 0, 4008, 0])
        played = self.ask('play_event', event=event)
        self.assertEqual(([p for p in [*self.problems(event), *played['problems']] if '通话' in p], played['lines'][4]['onStage']), ([], {'白雨': '右', '罗晓': '左（通话中）'}))

    def test_two_who_turn_their_backs_are_named_once(self):
        event, ids = self.event({'text': '你和罗晓站在走廊里。', 'cast': {'罗晓': '左', '主角': '右'}, 'background': 202051}, *({'speaker': ('罗晓', '主角')[n % 2], 'text': f'第 {n} 句。'} for n in range(10)), {'text': '铃响了。'}, time='初一')
        self.ask('json_file', path='TalkCfg', set={str(ids[0]): {'roles': [[101, 1002, 1, 1, 0], [0, 1002, 1, 2, 0], [0, 3007, 0]]}})
        self.assertEqual(len([p for p in self.ask('review_event', event=event)['problems'] if '背对着对方' in p['problem']]), 1)
        self.carry_out(self.one(event, '背对着对方'))
        self.assertEqual(([p for p in self.problems(event) if '背对着对方' in p], self.talk(ids[0])['roles']), ([], [[0, 1002, 1, 2, 0], [101, 1002, 1, 1, 0], [101, 3007, 0]]))

    def test_a_double_the_game_itself_has_given_up_is_not_asked_about(self):
        """There are two rows for the grandmother; the note of one says “重复了，用338”."""
        people = {'8': {'name': '奶奶', 'note': '重复了，用338'}, '338': {'name': '奶奶'}, '9': {'name': '外公'}, '10': {'name': '小林'}, '11': {'name': '小林'}}
        self.assertEqual([studio_author.Author._namesakes({'persons': people}, name) for name in ('奶奶', '外公', '小林', '大伯')], [[338], [9], [10, 11], []])

    def test_only_faces_somebody_has_are_offered(self):
        found = self.ask('list_assets', kind='expressions', person=101)
        self.assertEqual(({f['id'] for f in found['items']} & {2, 16, 17}, found['byFeeling']['初中、高中']['生气'], found['byFeeling']['初中、高中']['难过']), (set(), '认真', '难过'))
        with mock.patch('assistant_rules.person', return_value='薛诗蕾'):
            self.assertIn('称呼：', self.ask('list_persons', query='罗晓')['persons'][0]['card'], 'how they talk comes with whoever is looked up')

    def test_somebody_from_outside_learns_what_counts_before_the_first_word_is_written(self):
        given = {'events': [{'title': 'x', 'when': '社交时', 'who': '罗晓', 'lines': [{'speaker': '罗晓', 'text': '今天的风很大。'}, {'text': '她把伞收了起来。'}]}]}
        fresh = self.another()
        fresh.told = set()  # as the server does it for every conversation
        wrong, answer = self.call('create_events', given, fresh)
        self.assertEqual((wrong, answer['code'], self.read('EvtCfg')), (True, 'read_first', {}))
        topics = re.findall('^〈(.+)〉$', answer['error'], re.M)
        self.assertEqual(topics, ['剧情规则', '写作规范 要点', '触发时机 要点', '触发条件 要点', '演出 要点', '效果与数值 要点'])
        self.assertLess(len(answer['error']), 7000)
        wrong, answer = self.call('create_events', given, fresh)
        self.assertEqual((wrong, '仍只有 2 句' in answer['error'], self.read('EvtCfg')), (True, True, {}), 'two lines are no chapter: they go back once more')
        wrong, made = self.call('create_events', given, fresh)
        self.assertEqual((wrong, '篇幅' in made['unfinished'][0], 'review_event' in made['next']), (False, True, True))
        line = made['events'][0]['lineIds'][0]
        self.assertFalse(self.call('edit_line', {'talk_id': line, 'text': '今天的风好大。'}, fresh)[0])
        other = self.another()
        other.told = set()
        self.assertIn('写剧情', self.call('get_event', {'event': made['events'][0]['id']}, other)[1]['guide'])
        self.assertEqual(re.findall('^〈(.+)〉$', self.call('update_event', {'event': made['events'][0]['id'], 'favor': 30}, other)[1]['error'], re.M), ['触发时机 要点', '触发条件 要点'])
        self.call('read_guide', {'topic': '写剧情'}, other)
        self.assertFalse(self.call('add_lines', {'event': made['events'][0]['id'], 'lines': [{'text': '雨越下越大。'}, {'text': '街上没有人了。'}]}, other)[0], 'read before, not told again')


class LargeMods(Tools):
    def fill(self, events=400, lines=3):
        wide = range(1200000, 1200000 + events)
        self.write('EvtCfg', rows(*(happening(i, f'第{i - 1200000}章', i * 1000 + 1) for i in wide)))
        self.write('TalkCfg', rows(*(said(i * 1000 + n, f'第{n}句台词', 101, [i * 1000 + n + 1] if n < lines else [], [1] if n == lines else []) for i in wide for n in range(1, lines + 1))))
        self.write('PersonCfg', rows(*({'id': 1300000 + i, 'name': f'人物{i}', 'init': [0]} for i in range(1500))))
        return list(wide)

    def test_answers_stay_short_however_large_the_mod_is(self):
        self.fill()
        for tool, given in (('mod_overview', {}), ('find', {'text': '台词'}), ('get_event', {'event': 1200000}), ('list_persons', {}), ('read_table', {'name': 'PersonCfg'}), ('check_mod', {}), ('list_commands', {'kind': 'condition'}), ('describe_table', {}), ('list_switches', {}), ('list_mods', {})):
            self.assertLess(len(json.dumps(self.ask(tool, **given), ensure_ascii=False)), 25000, tool)

    # Events outside storylines are cut off at 150, those inside are not: 400 events make 38 000 characters.
    def test_the_overview_of_a_long_storyline_stays_short(self):
        self.ask('organize_events', storylines=[{'name': '主线', 'events': self.fill()}])
        self.assertLess(len(json.dumps(self.ask('mod_overview'), ensure_ascii=False)), 25000)

    # The whole file goes into the conversation: 200 characters for every line of the story.
    def test_a_large_file_is_not_poured_into_the_conversation(self):
        self.fill()
        self.assertLess(len(json.dumps(self.call('json_file', {'path': 'Cfgs/zh-cn/TalkCfg.json'})[1], ensure_ascii=False)), 100000)

    # After saving, all lines of the mod are read again once for every new line: 300 new lines in a mod of 12 000 take 5 seconds.
    def test_a_long_event_reads_the_story_a_few_times_only(self):
        real, read = api.StudioStore.editing_rows, []
        with patch.object(api.StudioStore, 'editing_rows', lambda store, project, name: read.append(name) or real(store, project, name)):
            self.event(*({'text': f'第{n}句'} for n in range(60)))
        self.assertLess(read.count('TalkCfg'), 20)

    # _is_local builds the set of all own lines again for every line: 6 seconds for 12 000 lines, four times that for twice as many.
    def test_the_check_goes_through_the_story_a_few_times_only(self):
        class Counted(list):
            seen = 0

            def __iter__(self):
                Counted.seen += 1
                return super().__iter__()
        self.fill(events=100)
        real = studio_author.Author._load

        def load(author, mod, *more):
            project, doc = real(author, mod, *more)
            doc['localIds']['talks'] = Counted(doc['localIds']['talks'])
            return project, doc
        with patch.object(studio_author.Author, '_load', load):
            self.ask('check_mod')
        self.assertLess(Counted.seen, 20)

    # mod_check answers with “issues”, both tools look for “findings”: the overview never shows a problem, the check only its own.
    def test_what_the_editor_finds_wrong_reaches_the_ai(self):
        self.write('TVCfg', rows({'id': 1200001, 'name': '少儿节目', 'cond': [], 'effect': []}))
        for answer in (self.ask('check_mod'), self.ask('mod_overview')):
            self.assertIn('不会播出', json.dumps(answer['problems'], ensure_ascii=False))

    def test_an_event_has_room_for_999_lines(self):
        self.assertIn('拆成多个事件', self.refused('create_events', events=[{'title': 'x', 'when': '社交时', 'who': 101, 'lines': [{'text': f'第{n}句'} for n in range(1000)]}]))


class Directing(Tools):
    """A program outside directs: it reads who stands where, or sees it, gives orders and looks at what has come of them."""
    SCENE = [{'text': '你在天台上等罗晓。', 'background': 'tiantai', 'cast': {'主角': '左'}}, {'speaker': '罗晓', 'text': '等很久了吗？', 'enter': '右'}, {'speaker': '主角', 'text': '没有，刚到。'},
             {'text': '罗晓走到你身边，小声说起昨天的事。'}, {'speaker': '罗晓', 'text': '（小声）别告诉别人。', 'options': [{'text': '答应她', 'lines': [{'speaker': '主角', 'text': '好。'}]}, {'text': '不答应', 'lines': [{'speaker': '主角', 'text': '为什么？'}]}]},
             {'text': '风把她的话吹散了。'}]

    def scene(self, **more):
        return self.event(*self.SCENE, state='草稿', **more)  # nothing is laid on by itself

    def content(self, tool, handler=None, **given):
        """(the words, the pictures) of an answer."""
        answer = (handler or self.handler).handle({'method': 'tools/call', 'params': {'name': tool, 'arguments': {'mod': self.project.id, **given}}})
        self.assertFalse(answer['isError'], answer['content'][0]['text'])
        self.assertNotIn('structuredContent', answer, 'some programs show nothing but that when it is there')
        return answer['content'][0]['text'], [base64.b64decode(c['data']) for c in answer['content'][1:] if (c['type'], c['mimeType']) == ('image', 'image/jpeg')]

    def everything(self):
        return {p.relative_to(self.root).as_posix(): p.stat().st_mtime_ns for p in self.root.rglob('*') if p.is_file()}

    def test_a_rehearsal_says_where_everybody_stands_and_which_way_they_look(self):
        event, ids = self.scene()
        self.ask('edit_line', talk_id=ids[2], actions=[['罗晓', '移动', -300], ['主角', '转身']])
        self.assertEqual([line.get('places') for line in self.ask('play_event', event=event)['lines']], ['白雨 -800 朝右', '白雨 -800 朝右｜罗晓 800 朝左', '白雨 -800 朝左｜罗晓 500 朝左', *[None] * 4], 'said where it changes')
        found = self.ask('play_event', event=event)
        self.assertTrue([d for d in found['doubts'] if d.startswith(f'{ids[3]}：') and '罗晓' in d], 'she walks up to him in the words and nowhere else')
        self.assertIn('orders', found['doubtsNote'])
        self.assertNotIn('doubts', self.ask('play_event', event=1001), 'the original is no place for doubts')

    def test_a_storyboard_goes_to_whoever_asks_for_it_and_stays_nowhere(self):
        event, ids = self.scene()
        self.handler.told, blind = set(), self.another()
        before = self.everything()
        self.assertNotIn('走近 某人', self.content('play_event', event=1001, pictures=True)[0], 'the original is there to be looked at')
        told, pages = self.content('play_event', event=event, pictures=True)
        self.assertTrue(pages and all(p[:3] == b'\xff\xd8\xff' for p in pages))
        call = json.loads(re.search(r'suggest_staging (\{.*\})', told)[1])
        self.assertEqual((call['event'], [k for k in call if k not in TOOLS['suggest_staging']['inputSchema']['properties']]), (event, []))
        for part in ('走近 某人', '不要一边挤成一团', '[4] 旁白：罗晓走到你身边', f'[1] 至 [6] 为 {ids[0]} 至 {ids[5]}'):
            self.assertIn(part, told)
        again = self.content('play_event', event=event, pictures=True)[0]
        self.assertTrue('走近 某人' not in again and '[4] 旁白：罗晓走到你身边' in again, 'how one directs is said once')
        self.assertEqual(self.everything(), before, 'nothing of it lies on the disk')
        given = {'event': event, 'orders': ['[4] 罗晓 走近 主角']}
        self.assertTrue(self.content('suggest_staging', **given)[1], 'who has seen the draft sees what has come of it')
        self.assertEqual(self.content('suggest_staging', blind, event=event, orders=['[3] 主角 点头'])[1], [], 'and nobody else is sent a picture')
        self.assertFalse([name for name in self.everything() if name.endswith(('.jpg', '.jpeg', '.png'))])

    def test_orders_are_written_and_what_cannot_be_done_is_said(self):
        event, ids = self.scene()
        saved = {t: self.talk(t) for t in ids}
        before = self.files()
        self.assertIn('没有写入', self.content('suggest_staging', event=event, orders=['[4] 罗晓 走近 主角'], apply=False)[0])
        self.assertEqual(self.files(), before)
        told = self.content('suggest_staging', event=event, orders=['[4] 罗晓 走近 主角\n[5] 罗晓 点头', f'[{ids[-1]}] 白雨 转身', '[4] 罗晓 起飞', '[99] 主角 转身'])[0]
        moves = lambda t: [a[:3] for a in self.talk(t)['roles'] if a[1] in (3001, 3004, 3005)]
        self.assertEqual((moves(ids[3]), [a[:2] for a in moves(ids[4])], [a[:2] for a in moves(ids[-1])]), ([[101, 3004, -1200]], [[101, 3001]], [[0, 3005]]), 'by the number of the storyboard and by that of the line')
        self.assertTrue('起飞' in told and '[99]' in told and '[4] 旁白：罗晓走到你身边' in told, 'what was not done, and the lines as they are now')
        self.assertEqual([{k: v for k, v in self.talk(t).items() if k not in ('roles', 'highlights', 'screenEffect')} for t in ids], [{k: v for k, v in r.items() if k not in ('roles', 'highlights', 'screenEffect')} for r in saved.values()], 'not a word, not a choice')
        self.assertIn('起飞', self.refused('suggest_staging', event=event, orders=['[4] 罗晓 起飞']))
        self.assertIn('原版', self.refused('suggest_staging', event=1001, orders=['[1] 主角 转身']))
        self.assertIn('一个事件', self.refused('suggest_staging', event=[event], orders=['[1] 主角 转身']))
        self.assertIn('feelings', self.refused('suggest_staging', event=event, orders=['[1] 主角 转身'], feelings={str(ids[1]): '高兴'}))

    def test_a_line_that_is_saved_while_orders_are_worked_out_keeps_what_it_has(self):
        import assistant_eyes
        event, ids = self.scene()
        real, tries, self.handler.told = assistant_eyes.staged, [], set()

        def staged(*a):
            found = real(*a)
            if not tries:
                self.call('edit_line', {'talk_id': ids[3], 'text': '罗晓在远处朝你挥手。', 'actions': [['罗晓', '跳跃']]}, self.another())
            tries.append(1)
            return found
        with patch.object(assistant_eyes, 'staged', staged), patch('time.sleep'):
            self.content('suggest_staging', event=event, orders=['[4] 罗晓 转身'])
        self.assertEqual((len(tries), self.talk(ids[3])['content'], sorted(a[1] for a in self.talk(ids[3])['roles'])), (2, '罗晓在远处朝你挥手。', [3001, 3005]))

    def test_an_effect_of_the_screen_is_none_of_the_story(self):
        import assistant_rules
        line = {'talk_id': 1, 'screen': {'effect': '闭眼', 'value': .3}}
        self.assertEqual((assistant_rules.decisions('edit_line', line), assistant_rules.decisions('edit_line', {**line, 'effect': [[1, 1, 1, 1]]})), ([], ['效果与数值 要点']))

    def test_whoever_has_written_a_chapter_is_led_to_its_storyboard_once(self):
        self.handler.told = set()
        script = '【背景：tiantai】\n你在天台上等罗晓，风很大。\n' + '\n'.join(f'罗晓：第{n}件事，你先听我说完。\n主角：你说，我听着呢。' for n in '一二三四五六七')
        given = {'events': [{'title': '天台', 'when': '社交时', 'who': '罗晓', 'time': '初一', 'script': script}]}
        for _ in range(4):  # the handbook, then what a chapter lacks, are read first
            wrong, made = self.call('create_events', given)
            if not wrong:
                break
        event, call = made['events'][0]['id'], lambda found: re.search(r'play_event (\{.*?\})', found.get('next') or '')
        self.assertIn('review_event', made['next'])
        asked = json.loads(call(self.ask('review_event', event=event))[1])
        self.assertEqual((asked['event'], asked['pictures']), (event, True))
        self.content('play_event', event=event, pictures=True)
        self.assertIsNone(call(self.ask('review_event', event=event)))
        self.handler, there = self.another(), self.handler.told
        self.handler.told = there
        self.assertIsNone(call(self.ask('review_event', event=event)), 'what somebody else has written is left alone')


class Assistant(Tools):
    """The same tools for the assistant inside the editor window."""

    def setUp(self):
        super().setUp()
        self.steps, self.objection = [], None
        self.session = SimpleNamespace(id='s', data={'project': self.project.id, 'projectName': '测试模组', 'items': [], 'link': 'codex', 'mode': 'auto'}, work=self.root / 'work', shown={}, held={}, wrote=[])
        self.assistant = SimpleNamespace(server=SimpleNamespace(store=self.store, location_lock=threading.RLock()), settings=dict,
                                         before_write=lambda session, name, given, spec: self.steps.append(('asked', name)) or self.objection, carry_out=lambda session, spec, run, free=False, own=False: self.steps.append(('carried out', spec['name'])) or run())
        self.live = studio_mcp.LiveHandler(self.assistant, self.session)

    def say(self, tool, **given):
        with contextlib.redirect_stderr(io.StringIO()):
            answer = self.live.handle({'method': 'tools/call', 'params': {'name': tool, 'arguments': given}})
        return answer['isError'], answer['content'][0]['text']

    def test_words_the_author_changed_since_they_were_read_stay(self):
        event, _ = self.event({'text': '第一句'}, {'text': '第二句'})
        def lines(): return json.loads(self.say('get_event', event=event)[1])['lines']
        with mock.patch('assistant_rules.before_writing', return_value=''):
            first = lines()[0]['id']
            self.ask('edit_line', talk_id=first, text='作者刚改过的一句')  # saved elsewhere after the assistant had read it
            wrong, text = self.say('edit_line', talk_id=first, text='助手的一句'); self.assertTrue(wrong and '作者刚改过的一句' in text)
            self.assertEqual(lines()[0]['text'], '作者刚改过的一句')  # reading again makes it known, and then it may be changed
            self.assertFalse(self.say('edit_line', talk_id=first, text='助手的一句')[0]); self.assertFalse(self.say('edit_line', talk_id=first, text='再改一次')[0])
            self.assertEqual(lines()[0]['text'], '再改一次')

    def test_a_step_that_met_a_save_is_done_again_and_only_then(self):
        from studio_agent import AgentError
        tries = []
        def busy(times, code):
            def run():
                tries.append(code)
                if len(tries) <= times: raise AgentError('同时保存', code=code)
                return 'ok'
            return run
        with mock.patch('time.sleep'):
            self.assertEqual(studio_mcp.persistent(busy(2, 'conflict'))(), 'ok'); self.assertEqual(len(tries), 3); tries.clear()
            with self.assertRaises(AgentError): studio_mcp.persistent(busy(9, 'conflict'))()
            self.assertEqual(len(tries), 4); tries.clear()
            with self.assertRaises(AgentError): studio_mcp.persistent(busy(1, 'not_saved'))()
            self.assertEqual(len(tries), 1)

    def test_the_open_mod_goes_without_saying_and_no_other_is_changed(self):
        self.assertFalse([t['name'] for t in self.live.tools() if 'mod' in t['inputSchema'].get('required', [])])
        self.assertLess(sum(len(json.dumps({k: t[k] for k in ('name', 'description', 'inputSchema')}, ensure_ascii=False)) for t in self.live.tools()), 29600)
        other = self.ask('create_mod', name='另一个')['mod']['id']
        self.assertEqual(self.say('save_person', name='小满')[0], False)
        wrong, text = self.say('save_person', mod='另一个', name='小满')
        self.assertTrue(wrong and '另一个' in text)
        self.assertEqual((self.ask('list_persons', query='小满')['total'], self.ask('list_persons', mod=other, query='小满')['total']), (1, 0))
        self.assertFalse(self.say('mod_overview', mod='另一个')[0], 'looking is allowed')

    def test_orders_are_a_change_like_any_other_and_pictures_stay_out_of_the_conversation(self):
        import assistant_tools
        event, ids = self.event(*Directing.SCENE, state='草稿')
        self.steps.clear()
        given = {'event': event, 'orders': [f'[{ids[3]}] 罗晓 走近 主角']}
        self.assertFalse(self.say('suggest_staging', **given, apply=False)[0]); self.assertEqual(self.steps, [], 'only to look asks nobody')
        self.objection, before = '用户没有同意。', self.files()
        self.assertEqual((self.say('suggest_staging', **given), self.files()), ((True, json.dumps({'error': '用户没有同意。', 'code': 'not_allowed'}, ensure_ascii=False)), before))
        self.objection = None
        self.assertFalse(self.say('suggest_staging', **given)[0]); self.assertEqual(self.steps[1:], [('asked', 'suggest_staging'), ('carried out', 'suggest_staging')])
        self.assertEqual(assistant_tools.told(self.assistant, self.session, 'suggest_staging', given), '事件：天台\n旁白“罗晓走到你身边，小声说起昨天的事。”：罗晓 走近 主角')
        inside = next(t for t in self.live.tools() if t['name'] == 'play_event')  # what this conversation is shown is kept by the tool that runs it
        self.assertFalse('pictures' in inside['inputSchema']['properties'] or 'pictures' in inside['description'])
        self.assertIn('没有参数 pictures', self.say('play_event', event=event, pictures=True)[1])

    def test_nothing_is_written_against_the_authors_word(self):
        self.objection, before = '用户没有同意。', self.files()
        self.assertEqual((self.say('save_person', name='小满')[0], self.files(), self.steps), (True, before, [('asked', 'save_person')]))
        self.objection = None
        self.say('list_persons')
        self.say('save_person', person='没有这个人', name='x')
        self.assertEqual(self.steps[1:], [('asked', 'save_person'), ('carried out', 'save_person')], 'reading asks nobody')

    def test_lines_are_held_against_the_handbook_before_they_are_written(self):
        given = {'events': [{'title': 'x', 'when': '社交时', 'who': '罗晓', 'lines': [{'speaker': '罗晓', 'text': '今天的风很大。'}, {'text': '她把伞收了起来。'}]}]}
        wrong, text = self.say('create_events', **given)
        self.assertTrue(wrong and '尚未写入' in text and 'propose' in text, 'in story mode the author agrees first')
        self.session.data['agreed'] = {'at': 0, 'new': True}
        wrong, text = self.say('create_events', **given)
        self.assertTrue(wrong and '尚未写入' in text and '写作规范' in text)
        self.assertEqual((self.read('EvtCfg'), self.steps), ({}, []))
        wrong, text = self.say('create_events', **given)
        self.assertTrue(wrong and '写作规范' not in text and '只有 2 句' in text, 'the handbook comes once, and so short a chapter is asked about once more')
        self.assertFalse(self.say('create_events', **given)[0])
        self.assertEqual(len(self.read('EvtCfg')), 1)

    # assistant_rules.SPEECH still has the old names save_message_thread, save_space_post and write_dialogue.
    def test_messages_posts_and_dialogues_are_held_against_it_as_well(self):
        text = '周末一起去公园放风筝吧。'
        self.session.data['agreed'] = {'at': 0, 'new': True}
        for tool, given in (('save_messages', {'sender': '罗晓', 'messages': [{'text': text}, {'text': text}]}), ('create_external_dialogue', {'name': 'x', 'lines': [{'text': text}, {'text': text}]})):
            self.session.data.pop('sent', None)
            self.assertIn('写作规范', self.say(tool, **given)[1], tool)


class CommandLine(Tools):
    """The same tools without MCP."""

    def run_it(self, *arguments, typed=''):
        """(exit code, what was printed)."""
        out = io.StringIO()
        with patch.object(studio_mcp, 'Handler', lambda options: self.handler), patch('sys.stdout', out), patch('sys.stdin', io.StringIO(typed)), contextlib.redirect_stderr(io.StringIO()):
            code = studio_cli.main([str(a) for a in arguments])
        return code, json.loads(out.getvalue())

    def test_every_tool_can_be_called_with_its_own_arguments(self):
        mod, event = self.project.id, [{'title': '放学', 'when': '社交时', 'who': '罗晓', 'lines': [{'speaker': '罗晓', 'text': '走吧'}, {'text': '天黑了'}]}]
        self.assertEqual(self.run_it('list_mods')[1][0]['name'], '测试模组')
        code, made = self.run_it('create_events', mod, '--events', '-', typed=json.dumps(event, ensure_ascii=False))
        ident, (first, last) = made['events'][0]['id'], made['events'][0]['lineIds']
        file = self.root / 'lines.json'
        file.write_text(json.dumps([{'text': '到家了'}], ensure_ascii=False), encoding='utf-8')
        self.assertEqual(self.run_it('add-lines', mod, '--event', ident, '--lines', f'@{file}')[0], 0)
        self.assertEqual(self.run_it('edit_line', mod, '--talk-id', first, '--text', '改过', '--effect', '[[20, 1, 101, 5]]')[0], 0)
        self.assertEqual(self.run_it('set_music', mod, '--line-ids', f'[{first}, {last}]', '--music', '微醺', '--loop', 'false')[0], 0)
        self.assertEqual(([line['text'] for line in self.run_it('get_event', mod, '--event', '放学')[1]['lines']], self.talk(first)['effect'][0]), (['改过', '天黑了', '到家了'], [20, 1, 101, 5]))
        self.assertFalse(self.side('audio-cues.json')['bgm'][0]['loop'])
        for tool in studio_mcp.TOOLS:
            with self.subTest(tool['name']), self.assertRaises(SystemExit) as end, contextlib.redirect_stdout(io.StringIO()):
                studio_cli.main([tool['name'], '--help'])
            self.assertEqual(end.exception.code, 0)

    def test_a_storyboard_is_printed_without_its_pictures(self):
        event, _ = self.event(*Directing.SCENE, state='草稿')
        code, answer = self.run_it('play_event', self.project.id, '--event', event, '--pictures', 'true')
        self.assertEqual((code, set(answer)), (0, {'text', 'note'}))
        self.assertTrue('走近 某人' in answer['text'] and len(json.dumps(answer, ensure_ascii=False)) < 9000)

    def test_a_wrong_command_answers_in_json_too(self):
        code, answer = self.run_it('get_event', self.project.id, '--event', 5)
        self.assertEqual((code, answer['code']), (1, 'error'), 'an explanation, not an internal error')
        self.assertIn('5', answer['error'])
        self.assertIn('没有这个.json', self.run_it('add_lines', self.project.id, '--event', 5, '--lines', '@没有这个.json')[1]['error'])


if __name__ == '__main__':
    unittest.main()
