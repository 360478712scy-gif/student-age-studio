"""What AI programs do to a mod through the tools: names instead of numbers, things left out, two callers at once.

A call does what its answer says, or it writes nothing and says what to do instead. Every write goes through the
editor's own save. Tests marked as expected failures describe known defects and pass once those are gone.
"""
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
import studio_mcp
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
        self.assertLess(sum(size.values()), 21400, 'every conversation carries this list')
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
        self.assertIn('缺少参数：event', self.refused('add_lines', lines=[{'text': '一'}]))
        text = self.refused('edit_line', talk_id=1, music='微醺')
        self.assertIn('没有参数 music', text)
        self.assertIn('background', text, 'the arguments there are')
        self.assertIn('没有参数 dry_run', self.refused('create_events', events=[], dry_run=True), 'a preview is never mistaken for the real thing')

    def test_reading_changes_nothing(self):
        event, (line,) = self.event({'speaker': '罗晓', 'text': '起风了。'})
        given = {'mod_overview': {}, 'find': {'text': '起风'}, 'get_event': {'event': event}, 'list_persons': {}, 'list_assets': {'kind': 'backgrounds'}, 'list_commands': {'kind': 'effect', 'query': '好感'}, 'explain_commands': {'kind': 'effect', 'rows': [[20, 1, 101, 5]]},
                 'describe_table': {'name': 'ItemCfg'}, 'read_table': {'name': 'EvtCfg'}, 'usages': {'table': 'EvtCfg', 'id': event}, 'list_switches': {}, 'list_external_dialogues': {}, 'get_outline': {}, 'play_event': {'event': event}, 'check_mod': {}, 'read_guide': {}, 'list_mods': {}}
        self.assertEqual(set(given), READING)
        before = self.files()
        for tool, arguments in given.items():
            self.ask(tool, **arguments)
        self.ask('json_file', path='Cfgs/zh-cn/EvtCfg.json')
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
        self.assertEqual((row['mapId'], row['rate'], row['maxcount']), (7, 0.5, 2))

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
        self.assertIn('202051、202052', self.refused('edit_line', talk_id=line, background='zoulang'))
        self.assertIn('10、11', self.refused('set_music', line_ids=[line], music='心动'))
        self.assertIn('10、11', self.refused('add_lines', event=event, lines=[{'text': '二', 'music': '心动'}]))
        self.ask('edit_line', talk_id=line, background='tiantai')
        self.assertEqual(self.talk(line)['bg'], 202172, 'a word that fits one is enough')

    def test_a_refusal_says_what_would_be_right(self):
        new = lambda **more: {'events': [{'title': 'x', 'when': '社交时', 'who': '罗晓', 'lines': [{'text': '一'}], **more}]}
        for hint, tool, given in (('是否应为：社交时', 'create_events', new(when='社交')), ('天台', 'create_events', new(place='天台上')), ('displayName', 'create_events', new(lines=[{'text': '一', 'dispalyName': '？'}])), ('初一', 'create_events', new(time={'grade': '初1'})), ('春、夏', 'create_events', new(time={'season': '秋天'})),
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

        def load(author, mod):
            found = real(author, mod)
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
                ('set_music', {'line_ids': [901001001], 'music': '微醺'}, ['TalkCfg 901001001 audio']), ('organize_events', {'events': {'901001': {'state': '已完成'}}}, []), ('save_records', {'set': {'ItemCfg': {'5201': {'name': '软糖'}}}}, ['ItemCfg 5201 name']),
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
        given = {'create_events': {'events': [{'title': 'x', 'when': '社交时', 'who': '罗晓', 'lines': line}]}, 'add_lines': {'event': 901001, 'lines': line}, 'edit_line': {'talk_id': 901001001, 'text': 'x'}, 'set_options': {'talk_id': 901001001, 'options': [{'text': 'x'}]}, 'set_music': {'line_ids': [901001001], 'music': 9}, 'score_event': {'event': 901001, 'beats': [{'mood': '平淡', 'scene': '谈心'}], 'always': True},
                 'update_event': {'event': 901001, 'title': 'x'}, 'order_events': {'events': [901001, 901002]}, 'adopt_original': {'event_id': 1001}, 'organize_events': {'events': {'901001': {'state': '已完成'}}}, 'save_records': {'set': {'ItemCfg': {'new:a': {'name': 'x'}}}}, 'save_person': {'name': 'x'}, 'save_messages': {'sender': '罗晓', 'messages': ['x']}, 'save_post': {'by': '罗晓', 'text': 'x'},
                 'create_external_dialogue': {'name': 'x', 'lines': line}, 'save_outline': {'title': 'x', 'events': [{'title': 'x', 'plot': 'x'}]}, 'create_switch': {'name': 'x'}, 'import_assets': {'items': [{'file': 'x'}]}, 'backup_mod': {}, 'delete_lines': {'talk_ids': [901001001]}, 'delete_event': {'event_id': 901001}, 'delete_records': {'remove': {'ItemCfg': [5]}}, 'json_file': {'path': 'Cfgs/zh-cn/EvtCfg.json', 'text': '{}', 'confirm_overwrite': True}}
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
        for time, condition, span in (({'grade': '初一'}, [[1, 12, 0, 7]], '2007年秋（初一） 至 2008年暑假（初一）'), ({'grade': ['初三', '初一']}, [[1, 12, 101, 7, 9]], '2007年秋（初一） 至 2010年暑假（初三）'), ({'grade': '７'}, [[1, 12, 0, 7]], '2007年秋（初一） 至 2008年暑假（初一）'),
                                      ({'from': 27, 'to': 28}, [[2, 100, 27], [2, -100, 29]], '2007年秋（初一） 至 2007年冬（初一）'), ({'year': 2008, 'season': '秋'}, [[2, 3, 2008, 3]], '2008年秋（初二）')):
            with self.subTest(time):
                made = self.ask('create_events', events=[{'title': 'x', 'when': '社交时', 'who': 101, 'time': time, 'lines': [{'text': 'x'}]}])['events'][0]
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
        new = lambda **more: self.ask('create_events', events=[{'title': '续', 'when': '社交时', 'who': 101, 'lines': [{'text': '一'}], **more}]).get('problems')
        self.assertIn('[3, 1, 720110, 320110]', new(after=720110)[0])
        self.assertEqual((new(condition=[[3, 1, 720110, 320110]]), new(after=720110, condition=[[1, 99, 2]]), new(after=1001)), (None, None, None))

    def test_a_condition_may_name_events_of_the_same_call(self):
        line = {'text': '一', 'options': [{'key': 'yes', 'text': '好'}, {'text': '不'}]}
        made = self.ask('create_events', events=[{'key': 'a', 'title': '甲', 'when': '社交时', 'who': 101, 'lines': [line]}, {'key': 'b', 'title': '乙', 'when': '社交时', 'who': 101, 'lines': [line]},
                                                 {'key': 'c', 'title': '丙', 'when': '社交时', 'who': 101, 'condition': [[3, 1, 'a', 'b'], [3, 2, 'a.yes', 'b.yes'], ['4', '1', 1, 30]], 'lines': [line]}])
        (a, b, c), picks = [e['id'] for e in made['events']], made['optionIds']
        self.assertEqual(self.read('EvtCfg')[str(c)]['condition'], [[3, 1, a, b], [3, 2, picks['a.yes'], picks['b.yes']], [4, 1, 1, 30]])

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
        self.refused('create_events', events=[{'title': 'x', 'when': '社交时', 'who': '小满', 'lines': [{'speaker': '小满', 'text': '一', 'expression': '咆哮'}]}])

    def test_music_runs_until_the_next_piece_and_can_be_taken_away(self):
        _, lines = self.event({'text': '一', 'music': '微醺'}, {'text': '二'}, {'text': '三', 'music': 10}, {'text': '四', 'sound': '铃声'})
        ranges = lambda: [(g['audioId'], g['talkIds']) for g in self.side('audio-cues.json')['bgm']]
        self.assertEqual(ranges(), [(9, lines[:2]), (10, lines[2:])])
        self.ask('set_music', line_ids=lines[1:3], music='微醺', replace=True)
        self.ask('set_music', line_ids=lines[:1], replace=True)
        self.assertEqual(ranges(), [(10, lines[3:]), (9, lines[1:3])])
        self.assertEqual([self.talk(i).get('audio') for i in lines], [0, 9, 0, 10])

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
        self.assertEqual((found['左句'], found['外句'], self.option('左')['check']), (([[20, 1, 101, 5]], []), ([[20, 1, 101, 5]], [4012, 0]), CHECK))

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
    def test_a_rehearsal_reaches_the_failed_side_of_a_check(self):
        event, lines = self.event({'text': '试试：', 'options': [{'text': '解题', 'check': CHECK, 'lines': [{'text': '对了'}], 'fail_lines': [{'text': '错了'}]}]}, {'text': '后来'})
        self.assertEqual((self.played(event, '解题'), self.played(event, '解题', '失败')), (['试试：', '对了', '后来'], ['试试：', '错了', '后来']))
        self.ask('edit_line', talk_id=lines[-1], check=CHECK, next_if_failed=lines[1])
        self.assertEqual(self.played(event, '解题', '失败', '失败'), ['试试：', '错了', '后来', '对了', '后来'])

    def test_a_rehearsal_for_a_girl_starts_with_her_line(self):
        event, (his, both) = self.event({'text': '他来了。'}, {'text': '门开了。'})
        hers = event * 1000 + 3
        self.write('TalkCfg', {**self.read('TalkCfg'), hers: {**self.talk(his), 'id': hers, 'content': '她来了。'}})
        self.write('EvtCfg', {event: {**self.read('EvtCfg')[str(event)], 'talkId': [his, hers]}})
        self.assertEqual(self.played(event, gender='女'), ['她来了。', '门开了。'])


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
    def test_an_effect_must_be_a_list_of_lists(self):
        self.refused('save_records', set={'ItemCfg': {'new:a': {'name': '糖', 'effect': [1, 1, 1, 5]}}})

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
        self.assertRegex(self.ask('update_event', event=a, after=c)['problems'][0], '“甲”与“丙”.*互相等待')
        said = {p['where']: p['problem'] for p in self.ask('check_mod')['problems']}
        self.assertEqual(set(said), {'事件 甲', '事件 乙', '事件 丙', '事件 丁'}); self.assertRegex(said['事件 丁'], '要等“丙”先发生，而该事件不会触发')
        self.ask('order_events', events=[a, b, c, d]); self.assertEqual(self.ask('check_mod')['problems'], [])
        self.ask('update_event', event=a, time={'from': 40}); self.assertRegex(self.ask('update_event', event=b, time={'to': 10})['problems'][0], '晚于本事件的触发时间')

    def test_marking_an_event_by_name_keeps_its_note(self):
        event, _ = self.event({'text': '一'}, note='还差结尾')
        self.ask('organize_events', events={'天台': {'state': '已完成'}})
        self.assertEqual(self.side('event-notes.json')[str(event)], {'state': 'done', 'note': '还差结尾'})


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
        self.assertIn('import_assets', self.refused('save_post', by='罗晓', text='晴', pictures=['/tmp/a.png']))

    def test_a_dialogue_outside_events_is_played_where_it_was_bound(self):
        made = self.ask('create_external_dialogue', name='送草莓', lines=[{'speaker': '罗晓', 'text': '给我的？', 'enter': '中'}, {'text': '她收下了。'}], uses=[{'kind': 'gift', 'npc': '罗晓', 'item': 5133}])
        gift = self.read('GiftEvtCfg')[str(made['uses'][0]['recordId'])]
        self.assertEqual((gift['npc'], gift['item'], gift['talkId']), ([101], 5133, [[made['lineIds'][0]]]))
        self.assertEqual([(f['name'], f['firstText'], f['uses'][0]['npc']) for f in self.ask('list_external_dialogues')['folders']], [('送草莓', '给我的？', 101)])

    # One use without an item, and no later dialogue is bound any more: every answer repeats “礼物无效。” without saying whose.
    def test_an_unfinished_use_does_not_block_the_next_one(self):
        self.call('create_external_dialogue', {'name': '没写完', 'lines': [{'text': '一'}], 'uses': [{'kind': 'gift', 'npc': '罗晓'}]})
        self.ask('create_external_dialogue', name='送草莓', lines=[{'text': '二'}], uses=[{'kind': 'gift', 'npc': '罗晓', 'item': 5133}])
        self.assertEqual([g['item'] for g in self.read('GiftEvtCfg').values()], [5133])

    # A use given as a word is stored, and list_external_dialogues ends in an AttributeError for good.
    def test_a_use_that_is_no_object_does_not_close_the_list(self):
        self.call('create_external_dialogue', {'name': '外', 'lines': [{'text': '一'}], 'uses': ['gift']})
        self.ask('list_external_dialogues')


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

        def load(author, mod):
            project, doc = real(author, mod)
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


class Assistant(Tools):
    """The same tools for the assistant inside the editor window."""

    def setUp(self):
        super().setUp()
        self.steps, self.objection = [], None
        self.session = SimpleNamespace(id='s', data={'project': self.project.id, 'projectName': '测试模组', 'items': [], 'link': 'codex', 'mode': 'auto'}, work=self.root / 'work', shown={})
        self.assistant = SimpleNamespace(server=SimpleNamespace(store=self.store, location_lock=threading.RLock()), settings=dict,
                                         before_write=lambda session, name, given, spec: self.steps.append(('asked', name)) or self.objection, carry_out=lambda session, spec, run, free: self.steps.append(('carried out', spec['name'])) or run())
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
        self.assertLess(sum(len(json.dumps({k: t[k] for k in ('name', 'description', 'inputSchema')}, ensure_ascii=False)) for t in self.live.tools()), 27000)
        other = self.ask('create_mod', name='另一个')['mod']['id']
        self.assertEqual(self.say('save_person', name='小满')[0], False)
        wrong, text = self.say('save_person', mod='另一个', name='小满')
        self.assertTrue(wrong and '另一个' in text)
        self.assertEqual((self.ask('list_persons', query='小满')['total'], self.ask('list_persons', mod=other, query='小满')['total']), (1, 0))
        self.assertFalse(self.say('mod_overview', mod='另一个')[0], 'looking is allowed')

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
        self.assertFalse(self.say('create_events', **given)[0], 'the handbook comes once')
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

    def test_a_wrong_command_answers_in_json_too(self):
        code, answer = self.run_it('get_event', self.project.id, '--event', 5)
        self.assertEqual((code, answer['code']), (1, 'error'), 'an explanation, not an internal error')
        self.assertIn('5', answer['error'])
        self.assertIn('没有这个.json', self.run_it('add_lines', self.project.id, '--event', 5, '--lines', '@没有这个.json')[1]['error'])


if __name__ == '__main__':
    unittest.main()
