"""The promise of the AI connections: the author sees what a tool says, whole and in order; nothing is removed without a
yes; and a tool that breaks, hangs or talks nonsense takes neither the conversation nor the editor with it.

The tools here are made-up programs, small scripts that speak like Codex, Claude Code or an ACP agent over stdin and
stdout, and a made-up model service on 127.0.0.1. Nothing that is installed on this computer is started.
"""
import isolate  # noqa: F401  first of all
import base64
import contextlib
import functools
import http.server
import io
import itertools
import json
import os
import queue
import shlex
import socket
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import traceback
import types
import unittest
import uuid
import warnings
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import assistant
import assistant_links as links
import assistant_reader

STUDIO = {'url': 'http://127.0.0.1:9/mcp', 'token': 'key-of-this-conversation', 'stdio': ['python', 'bridge.py'], 'env': {'STUDIO_BRIDGE_TOKEN': 'key-of-this-conversation'}}
TOOLS = [{'name': 'get_event', 'description': '读事件', 'inputSchema': {'type': 'object', 'properties': {'event': {'type': 'integer'}}}}]
RULES = '只谈模组。'
KINDS = ('codex', 'claude', 'acp')
YES, NO = {'codex': 'accept', 'claude': 'allow', 'acp': 'once'}, {'codex': 'decline', 'claude': 'deny', 'acp': 'no'}

# ── made-up tools: `turn(m)` is what one does with a message, ANSWERS what it says to every other request ──
COMMON = r'''
import json, os, sys, time
def raw(data): sys.stdout.buffer.write(data); sys.stdout.buffer.flush()
def say(**row): raw((json.dumps(row, ensure_ascii=False) + "\n").encode("utf-8"))
def complain(words): sys.stderr.buffer.write(words.encode("utf-8")); sys.stderr.buffer.flush()
def hear():
    line = sys.stdin.buffer.readline()
    if not line: sys.exit()
    log.append(json.loads(line)); return log[-1]
def until(name):
    while True:
        m = hear()
        if name in (m.get("method"), (m.get("request") or {}).get("subtype")): return m
def answer(name, usual={}):
    got = ANSWERS.get(name, usual)
    if isinstance(got, list): got = got.pop(0)
    return got if isinstance(got, dict) and "error" in got else {"result": got}
def hold(port):
    import socket
    return socket.create_connection(("127.0.0.1", port))
def child(port, first="", shares=False):
    """Another program. It lives as long as the test holds the connection."""
    from subprocess import DEVNULL, Popen
    Popen([sys.executable, "-c", first + f"import socket; socket.create_connection(('127.0.0.1', {port})).recv(1)"], stdin=DEVNULL, stdout=None if shares else DEVNULL, stderr=None if shares else DEVNULL)
def echo():
    """Repeats everything it was told."""
    text(json.dumps({"log": log, "argv": sys.argv[1:], "cwd": os.getcwd(), "env": {k: v for k, v in os.environ.items() if k in ("PYTHONPATH", "STUDIO_SECRET", "CLAUDECODE", "KEPT", "OWN")}})); done()
def serve():
    while True: take(hear())
log, turns = [], 0
'''
SPEAKS = {'codex': r'''
def note(method, **params): say(method=method, params={"threadId": "t1", "turnId": f"u{turns}", **params})
def text(piece): note("item/agentMessage/delta", itemId=f"m{turns}", delta=piece)
def item(state, **row): note("item/" + state, item=row)
def done(status="completed", **more): note("turn/completed", turn={"id": f"u{turns}", "status": status, **more})
def stopped(): m = until("turn/interrupt"); done("interrupted"); say(id=m["id"], result={})
def request(method, ident="q1", **params): say(id=ident, method=method, params={"threadId": "t1", **params})
def wants(command): request("item/commandExecution/requestApproval", itemId="c1", command=command); return hear()["result"]["decision"]
def words(m): return m["params"]["input"][0]["text"]
def take(m):
    global turns
    method, usual = m.get("method"), {"thread/start": {"thread": {"id": "t1"}}, "thread/resume": {"thread": {"id": "t1"}}}
    if method == "turn/start": turns += 1; say(id=m["id"], result={"turn": {"id": f"u{turns}"}}); turn(m)
    elif "id" in m: say(id=m["id"], **answer(method, usual.get(method, {})))
''', 'claude': r'''
def event(**e): say(type="stream_event", event=e)
def text(piece, index=0): event(type="content_block_delta", index=index, delta={"type": "text_delta", "text": piece})
def done(**more): say(**{"type": "result", "subtype": "success", "usage": {}, **more})
def reply(m, response): say(type="control_response", response={"subtype": "success", "request_id": m["request_id"], "response": response})
def stopped(): m = until("interrupt"); done(subtype="error_during_execution", is_error=True, result="Request interrupted"); reply(m, {})
def request(ident="q1", **given): say(type="control_request", request_id=ident, request=given)
def wants(command): request(subtype="can_use_tool", tool_name="Bash", input={"command": command}); return hear()["response"]["response"]["behavior"]
def words(m): return m["message"]["content"][0]["text"]
def take(m):
    global turns
    if m["type"] == "user": turns += 1; event(type="message_start", message={"id": f"m{turns}"}); event(type="content_block_start", index=0); turn(m)
    elif m["type"] == "control_request": reply(m, answer(m["request"]["subtype"])["result"])
''', 'acp': r'''
OPTIONS = [{"optionId": "once", "kind": "allow_once"}, {"optionId": "always", "kind": "allow_always"}, {"optionId": "no", "kind": "reject_once"}]
def note(update, **more): say(jsonrpc="2.0", method="session/update", params={"sessionId": "s1", "update": {"sessionUpdate": update, **more}})
def text(piece, update="agent_message_chunk"): note(update, content={"type": "text", "text": piece})
def done(reason="end_turn"): say(jsonrpc="2.0", id=now, result={"stopReason": reason})
def stopped(): until("session/cancel"); done("cancelled")
def request(method, ident="q1", **params): say(jsonrpc="2.0", id=ident, method=method, params={"sessionId": "s1", **params})
def wants(command, title="bash", options=OPTIONS, **call):
    request("session/request_permission", toolCall={"toolCallId": "c1", "title": title, "rawInput": {"command": command}, **call}, options=options)
    return hear()["result"]["outcome"].get("optionId", "cancelled")
def words(m): return m["params"]["prompt"][-1]["text"]
def take(m):
    global turns, now
    method, usual = m.get("method"), {"initialize": {"protocolVersion": 1, "agentCapabilities": {}}, "session/new": {"sessionId": "s1"}}
    if method == "session/prompt": turns += 1; now = m["id"]; turn(m)
    elif "id" in m: say(jsonrpc="2.0", id=m["id"], **answer(method, usual.get(method, {})))
'''}


def each(*kinds):
    """Runs a test once for every kind of tool."""
    def runs(test):
        @functools.wraps(test)
        def run(self):
            for kind in kinds or KINDS:
                with self.subTest(kind):
                    test(self, kind)
        return run
    return runs


def shown(events):
    """What the window makes of the events: one row for each thought, text and tool, everything else as it is."""
    rows = {}
    for e in events:
        kind = e['t']
        key = (kind, e['id'] if kind in ('text', 'think', 'tool') else len(rows))
        if kind in ('text', 'think'):
            rows[key] = e['full'] if 'full' in e else rows.get(key, '') + e['delta']
        elif kind == 'tool':
            rows[key] = ('studio:' * e.get('ours', False) + e['name'], rows[key][1] + ' ' + e['status'] if key in rows else e['status'], e['result'])
        else:
            rows[key] = {k: v for k, v in e.items() if k != 't'}
    return [(key[0], value) for key, value in rows.items()]


def texts(driver):
    return [value for kind, value in shown(driver.events) if kind == 'text']


def told(driver):
    """What the tool was told so far; its answer was echo()."""
    return json.loads(next(e['delta'] for e in reversed(driver.events) if e['t'] == 'text'))


class Author:
    """Clicks these answers one after the other and refuses everything after that."""

    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def __call__(self, given):
        self.asked.append(given)
        return self.answers.pop(0) if self.answers else 'deny'


class Life:
    """Tells whether a program is still running: it holds the other end of a connection for as long as it lives."""

    def __init__(self, case):
        self.door, self.end = socket.create_server(('127.0.0.1', 0)), None
        self.door.settimeout(10)
        self.port = self.door.getsockname()[1]
        case.addCleanup(self.cut)

    def began(self):
        self.end = self.door.accept()[0]

    def over(self, wait=.5):
        self.end.settimeout(wait)
        try:
            return self.end.recv(1) == b''
        except ConnectionError:
            return True
        except TimeoutError:
            return False

    def cut(self):
        for end in filter(None, (self.end, self.door)):
            end.close()


class Case(unittest.TestCase):
    def setUp(self):
        self.root, self.number = Path(self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))).resolve(), itertools.count(1)
        self.work = self.root / '助手 工作' / '对话 1'
        self.work.mkdir(parents=True)
        self.programs, self.drivers, self.crashed, spawn = [], [], [], links._spawn

        def crash(args):
            if any(frame.f_code.co_filename == links.__file__ for frame, _ in traceback.walk_tb(args.exc_traceback)):
                self.crashed.append(args.exc_value)
        self.enterContext(warnings.catch_warnings(action='ignore', category=ResourceWarning))
        self.enterContext(patch.dict(os.environ, {'no_proxy': '*', 'NO_PROXY': '*'}))
        self.enterContext(patch.object(threading, 'excepthook', crash))
        self.enterContext(patch.object(links, '_path_cache', os.defpath))
        self.enterContext(patch.object(links, '_spawn', lambda *a: self.programs.append(spawn(*a)) or self.programs[-1]))
        self.addCleanup(self.finish)

    def finish(self):
        """Nothing outlives its test, whatever went wrong in it."""
        for driver in self.drivers:
            with contextlib.suppress(AttributeError):
                driver.close()
        for program in self.programs:
            program.kill()
            program.wait()
            for pipe in (program.stdin, program.stdout, program.stderr):
                with contextlib.suppress(OSError):
                    pipe.close()
        for driver in self.drivers:  # turns that nothing would ever end
            for box in (getattr(driver, 'done', None), *(driver.wire.waiting.values() if hasattr(driver, 'wire') else ())):
                with contextlib.suppress(AttributeError, queue.Full):
                    box.put_nowait({})

    def program(self, kind, turn='done()', answers=None, before=''):
        folder = self.root / f'我的 工具 {next(self.number)}'
        folder.mkdir()
        body = [COMMON, SPEAKS[kind], f'ANSWERS = {answers or {}!r}', textwrap.dedent(before), 'def turn(m):', textwrap.indent(textwrap.dedent(turn), '    '), 'serve()']
        (folder / '程序.py').write_text('\n'.join(body), encoding='utf-8')
        return [sys.executable, '-B', str(folder / '程序.py')]

    def link(self, kind, *a, **b):
        return {'id': kind, 'name': '假工具', 'kind': kind, 'command': self.program(kind, *a, **b)}

    def driver(self, kind, turn='done()', answers=None, before='', author=None, link=None, **given):
        events = []
        driver = links.DRIVERS[kind](link or self.link(kind, turn, answers, before), events.append, cwd=self.work, studio=STUDIO, rules=RULES, asker=author, **given)
        driver.events = events
        self.drivers.append(driver)
        return driver

    def talk(self, *a, **b):
        driver = self.driver(*a, **b)
        self.assertEqual(self.over(self.begin(driver.open)), '')
        return driver

    def begin(self, what, *a):
        """Runs something that might never return."""
        run = types.SimpleNamespace(end='', error=None, value=None)

        def go():
            try:
                run.value = what(*a)
            except links.LinkError as error:
                run.end = str(error)
            except Exception as error:  # the author would only read that the assistant failed
                run.error = error
        run.thread = threading.Thread(target=go, daemon=True)
        run.thread.start()
        return run

    def over(self, run, wait=10):
        """How it ended: with nothing to say, or with the words the author reads."""
        run.thread.join(wait)
        self.assertFalse(run.thread.is_alive(), 'it never ended')
        if run.error:
            raise run.error
        self.assertEqual(self.crashed, [])
        return run.end

    def send(self, driver, text='你好', *more):
        return self.begin(driver.prompt, [{'type': 'text', 'text': text}, *more])

    def ask(self, driver, text='你好', *more, wait=10):
        return self.over(self.send(driver, text, *more), wait)

    def probe(self, link):
        run = self.begin(links.probe, {'id': 'own-1', 'name': '假工具', **link}, self.work)
        self.over(run)
        for program in self.programs:
            self.assertTrue(self.ended(program), 'looking left something running')
        return run.value

    def until(self, true):
        end = time.monotonic() + 10
        while not true():
            self.assertLess(time.monotonic(), end, 'it never happened')
            time.sleep(.005)

    def ended(self, program, wait=.5):
        with contextlib.suppress(subprocess.TimeoutExpired):
            program.wait(wait)
        return program.poll() is not None

    @contextlib.contextmanager
    def hurry(self):
        """The time limits of the module run out at once; what has no limit still waits for ever."""
        def short(wait, *names):
            def run(it, *a, **k):
                k = {**dict(zip(names, a)), **k}
                return wait(it, **{**k, 'timeout': k.get('timeout') and min(k['timeout'], .1)})
            return run
        with (patch.object(queue.Queue, 'get', short(queue.Queue.get, 'block', 'timeout')), patch.object(threading.Event, 'wait', short(threading.Event.wait, 'timeout')),
              patch.object(subprocess.Popen, 'wait', short(subprocess.Popen.wait, 'timeout'))):
            yield


class WhatArrives(Case):
    def test_codex_thoughts_words_tools_and_results_in_order(self):
        driver = self.talk('codex', '''
            note("turn/started", turn={"id": "u1"}, future=[1])
            note("item/reasoning/summaryTextDelta", itemId="r1", delta="先看"); note("item/reasoning/summaryPartAdded", itemId="r1"); note("item/reasoning/textDelta", itemId="r1", delta="再写")
            text("好的，"); say(method="item/agentMessage/delta", params={"threadId": "helper", "itemId": "h1", "delta": "帮手自己的话"}); text("开始。")
            item("started", type="mcpToolCall", id="c1", server="studio", tool="get_event", arguments={"event": 901001}, status="inProgress")
            item("completed", type="mcpToolCall", id="c1", server="studio", tool="get_event", arguments={"event": 901001}, status="completed", result={"content": [{"type": "text", "text": "午后"}, {"type": "image"}]})
            item("started", type="commandExecution", id="c2", command="ls 素材", status="inProgress")
            item("completed", type="commandExecution", id="c2", command="ls 素材", status="completed", exitCode=1, aggregatedOutput="没有这个文件夹")
            item("completed", type="mcpToolCall", id="c3", server="other", tool="look", status="failed", error={"message": "超时"})
            item("started", type="imageGeneration", id="c4"); item("completed", type="imageGeneration", id="c4", revisedPrompt="教室", savedPath="/图/教室.png")
            note("turn/plan/updated", plan=[{"step": "写台词", "status": "completed"}, {"step": "配音乐", "status": "inProgress"}, {"step": "检查", "status": "pending"}])
            note("thread/tokenUsage/updated", tokenUsage={"last": {"totalTokens": 1200}, "modelContextWindow": 272000})
            item("completed", type="agentMessage", id="m1", text="好的，开始。"); item("completed", type="somethingNew", id="c9")
            done()''')
        self.assertEqual(self.ask(driver), '')
        self.assertEqual(shown(driver.events), [
            ('native', {'id': 't1'}), ('think', '先看\n\n再写'), ('text', '好的，开始。'),
            ('tool', ('studio:get_event', 'run ok', '午后')), ('tool', ('command', 'run bad', '没有这个文件夹')), ('tool', ('look', 'bad', '超时')), ('tool', ('image', 'run ok', '')), ('image', {'id': 'c4', 'path': '/图/教室.png', 'prompt': '教室'}),
            ('plan', {'items': [{'text': '写台词', 'status': 'done'}, {'text': '配音乐', 'status': 'doing'}, {'text': '检查', 'status': 'todo'}]}), ('usage', {'used': 1200, 'window': 272000})])
        self.assertEqual(next(e['input'] for e in driver.events if e['t'] == 'tool'), {'event': 901001})

    def test_claude_thoughts_words_tools_and_results_in_order(self):
        driver = self.talk('claude', '''
            say(type="system", subtype="init", session_id="s-7", future=[1]); say(type="system", subtype="something_new")
            event(type="content_block_delta", index=0, delta={"type": "thinking_delta", "thinking": "先看"}); event(type="content_block_delta", index=0, delta={"type": "signature_delta", "signature": "x"})
            event(type="content_block_start", index=1); text("好的，", 1)
            say(type="stream_event", parent_tool_use_id="c0", event={"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "帮手自己的话"}})
            text("开始。", 1)
            say(type="assistant", message={"id": "m1", "content": [{"type": "text", "text": "好的，开始。"}, {"type": "tool_use", "id": "c1", "name": "mcp__studio__get_event", "input": {"event": 901001}}, {"type": "tool_use", "id": "c2", "name": "Bash", "input": {"command": "ls 素材"}}]})
            say(type="user", message={"content": [{"type": "tool_result", "tool_use_id": "c1", "content": [{"type": "text", "text": "午后"}, {"type": "image"}]}, {"type": "tool_result", "tool_use_id": "c2", "is_error": True, "content": "没有这个文件夹"}]})
            say(type="assistant", message={"id": "m2", "content": [{"type": "tool_use", "id": "c3", "name": "TodoWrite", "input": {"todos": [{"content": "写台词", "status": "completed"}, {"content": "配音乐", "status": "in_progress"}]}}]})
            say(type="rate_limit_event", rate_limit_info={"rateLimitType": "five_hour", "utilization": 0.42, "resetsAt": 1800000000})
            done(result="好的，开始。", usage={"input_tokens": 100, "cache_read_input_tokens": 1000, "output_tokens": 100}, modelUsage={"opus": {"contextWindow": 200000}})''')
        self.assertEqual(self.ask(driver), '')
        self.assertEqual(shown(driver.events), [
            ('native', {'id': 's-7'}), ('think', '先看'), ('text', '好的，开始。'),
            ('tool', ('studio:get_event', 'run ok', '午后')), ('tool', ('command', 'run bad', '没有这个文件夹')), ('tool', ('TodoWrite', 'run', '')),
            ('plan', {'items': [{'text': '写台词', 'status': 'done'}, {'text': '配音乐', 'status': 'doing'}]}), ('quota', {'rows': [{'name': '5 小时', 'left': 58, 'resets': 1800000000}]}), ('usage', {'used': 1200, 'window': 200000})])
        self.assertEqual({e['name']: e['title'] for e in driver.events if e['t'] == 'tool'}, {'get_event': '', 'command': '使用工具 Bash', 'TodoWrite': '更新计划'}, 'what the window has no name for')

    def test_acp_thoughts_words_tools_and_results_in_order(self):
        driver = self.talk('acp', '''
            text("先看", "agent_thought_chunk"); text("看事件", "agent_thought_chunk"); text("好的，"); note("available_commands_update", availableCommands=[]); text("开始。")
            note("tool_call", toolCallId="c1", title="get_event (studio MCP Server)", kind="other", status="pending", rawInput={"event": 901001})
            note("tool_call_update", toolCallId="c1", status="completed", content=[{"type": "content", "content": {"type": "text", "text": "午后"}}, {"type": "diff"}])
            note("tool_call", toolCallId="c2", title="ls 素材", kind="execute", status="in_progress", rawInput={"command": "ls 素材"}); note("tool_call_update", toolCallId="c2", status="failed", rawOutput={"exitCode": 1})
            note("tool_call", toolCallId="c3", title="call_mcp_tool", status="in_progress", rawInput={"ServerName": "studio", "ToolName": "check_mod", "Arguments": json.dumps({"mod": "测试"})}); note("tool_call_update", toolCallId="c3", status="completed", rawOutput="没有问题")
            text("写好了。")
            note("plan", entries=[{"content": "写台词", "status": "completed"}, {"content": "配音乐", "status": "in_progress"}]); note("usage_update", used=1200, size=128000)
            done("max_tokens")''')
        self.assertEqual(self.ask(driver), '')
        self.assertEqual(shown(driver.events), [
            ('native', {'id': 's1'}), ('think', '先看看事件'), ('text', '好的，开始。'),
            ('tool', ('studio:get_event', 'run ok', '午后')), ('tool', ('command', 'run bad', '{"exitCode": 1}')), ('tool', ('studio:check_mod', 'run ok', '没有问题')), ('text', '写好了。'),
            ('plan', {'items': [{'text': '写台词', 'status': 'done'}, {'text': '配音乐', 'status': 'doing'}]}), ('usage', {'used': 1200, 'window': 128000}), ('note', {'text': '回复达到长度上限，已提前结束。'})])
        self.assertEqual(next(e['input'] for e in driver.events if e.get('name') == 'check_mod'), {'mod': '测试'})

    @each()
    def test_long_messages_and_long_answers_are_whole_however_they_are_cut(self, kind):
        story = '午后的阳光落在课桌上，“要不要说？”😀\n' * 12_000
        driver = self.talk(kind, 'heard = words(m); half = len(heard) // 2; text(heard[:half]); text(heard[half:]); done()', before='''
            def raw(data):  # pieces that end in the middle of a character
                for i in range(0, len(data), 4093): sys.stdout.buffer.write(data[i:i + 4093]); sys.stdout.buffer.flush()''')
        self.assertEqual(self.ask(driver, story, wait=20), '')
        self.assertTrue(texts(driver) == [story], 'the text came back changed')

    def test_attached_pictures_reach_the_tool(self):
        picture, data, heard = self.root / '截图 1.png', 'iVBORyBtYWRlIHVw', {}
        picture.write_bytes(b'\x89PNG made up')
        for name, kind, answers in (('codex', 'codex', None), ('claude', 'claude', None), ('blind', 'acp', None), ('acp', 'acp', {'initialize': {'agentCapabilities': {'promptCapabilities': {'image': True}}}})):
            driver = self.talk(kind, 'echo()', answers)
            self.assertEqual(self.ask(driver, '看图', {'type': 'image', 'path': str(picture)}), '')
            heard[name] = told(driver)['log'][-1]
        self.assertEqual(heard['codex']['params']['input'][-1], {'type': 'localImage', 'path': str(picture)})
        self.assertEqual(heard['claude']['message']['content'][-1]['source'], {'type': 'base64', 'media_type': 'image/png', 'data': data})
        self.assertEqual(heard['acp']['params']['prompt'][-1], {'type': 'image', 'mimeType': 'image/png', 'data': data})
        self.assertEqual(heard['blind']['params']['prompt'][-1], {'type': 'resource_link', 'uri': picture.as_uri(), 'name': '截图 1.png'})

    def test_a_picture_from_memory_reaches_every_tool_and_no_folder(self):
        """The pages of a storyboard are bytes. They go along with the words, and on no disk is anything of them, neither while the tool has them nor afterwards."""
        page, heard = b'\xff\xd8\xff\xe0 a page of a storyboard ' * 400, {}
        data, able = base64.b64encode(page).decode(), {'initialize': {'agentCapabilities': {'promptCapabilities': {'image': True}, 'sessionCapabilities': {'delete': {}}}}}
        lies = lambda: [p.name for p in self.root.rglob('*') if p.is_file() and any(part in p.read_bytes() for part in (page[:200], data[:200].encode()))]
        with patch(f'{__name__}.STUDIO', None):
            for name, kind, answers in (('codex', 'codex', None), ('claude', 'claude', None), ('acp', 'acp', able)):
                with self.subTest(name):
                    before = {p for p in self.root.rglob('*') if p.is_file()}
                    driver = self.talk(kind, 'echo()', answers)
                    tool = {p for p in self.root.rglob('*') if p.name == '程序.py'}
                    self.assertEqual((self.ask(driver, '看分镜', {'type': 'image', 'data': page, 'mime': 'image/jpeg'}), lies()), ('', []))
                    heard[name] = told(driver)['log'][-1]
                    driver.close()
                    self.assertEqual({p for p in self.root.rglob('*') if p.is_file()} - before - tool, set())
        self.assertEqual(heard['codex']['params']['input'][-1], {'type': 'image', 'url': 'data:image/jpeg;base64,' + data}, 'the form of its own protocol, UserInput in codex app-server generate-json-schema')
        self.assertEqual(heard['claude']['message']['content'][-1]['source'], {'type': 'base64', 'media_type': 'image/jpeg', 'data': data})
        self.assertEqual(heard['acp']['params']['prompt'][-1], {'type': 'image', 'mimeType': 'image/jpeg', 'data': data})

    def test_pictures_and_sounds_a_tool_made_arrive_as_files(self):
        drawn = self.root / '图 1.png'
        driver = self.talk('acp', f'''
            note("agent_message_chunk", content={{"type": "image", "mimeType": "image/webp", "data": "aGFsbG8="}}); note("agent_message_chunk", content={{"type": "image", "mimeType": "image/png", "data": "", "uri": {drawn.as_uri()!r}}})
            note("tool_call", toolCallId="c1", title="generate_image", status="completed", locations=[{{"path": "/图/2.png"}}]); done()''')
        self.assertEqual(self.ask(driver), '')
        kept, *linked = [e['path'] for e in driver.events if e['t'] == 'image']
        self.assertEqual((Path(kept).parent, Path(kept).suffix, Path(kept).read_bytes(), linked), (self.work / 'generated', '.webp', b'hallo', [str(drawn), '/图/2.png']))
        places = ['https://files.oaiusercontent.com/a.wav', 'https://files.oaiusercontent.com.elsewhere.example/b.wav', 'https://elsewhere.example/.oaiusercontent.com/c.wav', 'http://files.oaiusercontent.com/d.wav']
        driver = self.talk('codex', f'''
            item("completed", type="mcpToolCall", id="c1", server="codex_apps", tool="sound.generate_audio", arguments={{"caption": {{"description": "雨声"}}, "seconds": 5}}, status="completed",
                 result={{"content": [{{"type": "resource_link", "mimeType": "audio/wav", "uri": x}} for x in {places}]}}); done()''')
        with patch.object(links.urllib.request, 'urlopen', side_effect=lambda place, **k: io.BytesIO(b'RIFF' + place.encode())) as fetched:
            self.assertEqual(self.ask(driver), '')
            driver.fetches[0].join(5)
        self.assertEqual([c.args[0] for c in fetched.call_args_list], places[:1], 'only the maker of the sound is asked for it')
        self.assertEqual([(e['prompt'], Path(e['path']).read_bytes()) for e in driver.events if e['t'] == 'audio'], [('雨声', b'RIFF' + places[0].encode())])

    def test_a_second_answer_is_a_text_of_its_own(self):
        driver = self.talk('acp', 'text(f"第 {turns} 条回答"); done()')
        self.ask(driver)
        self.ask(driver)
        self.assertEqual(texts(driver), ['第 1 条回答', '第 2 条回答'])

    def test_a_late_remark_does_not_reopen_a_finished_tool(self):
        driver = self.talk('acp', '''
            note("tool_call", toolCallId="c1", title="Search", kind="search", status="completed", rawOutput="找到 3 处")
            note("tool_call_update", toolCallId="c1", _meta={"future": 1}); done()''')
        self.ask(driver)
        last = [e for e in driver.events if e['t'] == 'tool'][-1]
        self.assertEqual((last['name'], last['status'], last['result']), ('search', 'ok', '找到 3 处'))

    def test_a_sound_in_another_format_does_not_vanish_without_a_word(self):
        driver = self.talk('codex', '''
            item("completed", type="mcpToolCall", id="c1", server="codex_apps", tool="sound.generate_audio", arguments={}, status="completed", result={"content": [{"mimeType": "audio/mpeg", "uri": "https://files.oaiusercontent.com/a.mp3"}]})
            done()''')
        with patch.object(links.urllib.request, 'urlopen', return_value=io.BytesIO(b'\xff\xfb\x90\x00' + bytes(400))):
            self.ask(driver)
            driver.fetches[0].join(5)
        self.assertTrue([e for e in driver.events if e['t'] in ('audio', 'note')])

    def test_an_answer_that_comes_in_one_piece_is_shown(self):
        driver = self.talk('claude', 'say(type="assistant", message={"id": "m9", "content": [{"type": "text", "text": "一次给全的回答"}]}); done(result="一次给全的回答")')
        self.assertEqual((self.ask(driver), texts(driver)), ('', ['一次给全的回答']))

    def test_half_an_emoji_does_not_spoil_the_conversation(self):
        driver = self.talk('acp', r'''
            for half in ("\\ud83d", "\\ude00"): raw(b'{"method": "session/update", "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "' + half.encode() + b'"}}}}\n')
            done()''')
        self.assertEqual(self.ask(driver), '')
        json.dumps(driver.events, ensure_ascii=False).encode('utf-8')


class Permission(Case):
    def editor(self, *clicks):
        """The editor's own rule for such questions, with an author who clicks these answers."""
        author, session, rule = Author(*clicks), types.SimpleNamespace(granted=set()), assistant.Assistant.__new__(assistant.Assistant)
        rule.ask = lambda s, given: author(given)
        answer = lambda given: rule._permission(session, given)
        answer.asked = author.asked
        return answer

    @each()
    def test_nothing_is_run_or_deleted_without_a_yes(self, kind):
        always, author = {'codex': 'acceptForSession', 'claude': 'allow', 'acp': 'always'}[kind], Author('deny', '', 'allow', 'always', 'something else')
        driver = self.talk(kind, 'text(" ".join(wants("rm -rf 素材") for _ in range(5))); done()', author=author)
        self.assertEqual(self.ask(driver), '')
        self.assertEqual(texts(driver)[0].split(), [NO[kind], NO[kind], YES[kind], always, NO[kind]])
        self.assertEqual({q['detail'] for q in author.asked}, {'rm -rf 素材'})

    def test_a_question_says_what_it_is_about(self):
        author = Author()
        self.ask(self.talk('claude', 'request(subtype="can_use_tool", tool_name="Write", input={"file_path": "/作者/剧本.txt", "content": ""}); hear(); done()', author=author))
        self.ask(self.talk('acp', '''
            note("tool_call", toolCallId="c7", title="bash", status="in_progress", rawInput={"command": "rm 剧本.txt"})
            request("session/request_permission", toolCall={"toolCallId": "c7"}, options=OPTIONS); hear(); done()''', author=author))
        self.assertEqual([(q['title'], q['detail']) for q in author.asked], [('写入文件', '/作者/剧本.txt'), ('运行命令', 'rm 剧本.txt')])

    def test_the_set_phrases_of_a_tool_are_not_shown_in_english(self):
        author = Author()
        self.ask(self.talk('codex', '''
            request("item/commandExecution/requestApproval", command="npm install", reason="command failed; retry without sandbox?"); hear()
            request("item/commandExecution/requestApproval", command="ls", reason="需要查看素材"); hear()
            request("item/permissions/requestApproval", permissions={"network": {"enabled": True}, "fileSystem": {"write": ["/作者/图"], "read": None}}, reason="needs it"); hear()
            request("mcpServer/elicitation/request", serverName="browser", message='Allow the browser MCP server to run tool "click"?'); hear(); done()''', author=author))
        self.ask(self.talk('claude', 'request(subtype="can_use_tool", tool_name="Bash", input={"command": "ls", "description": "List files in the folder"}); hear(); done()', author=author))
        self.assertEqual([(q['title'], q['detail'], q.get('reason', '')) for q in author.asked], [('运行命令', 'npm install', '该命令超出默认的权限范围。'), ('运行命令', 'ls', '需要查看素材'), ('扩大访问范围', '访问网络\n写入 /作者/图', ''), ('使用外部工具', 'browser\nclick', ''), ('运行命令', 'ls', '')])

    def test_the_author_is_told_which_file_would_change(self):
        for kind, asks in (('codex', '''
                               item("started", type="fileChange", id="f1", changes=[{"path": "/作者/剧本.txt", "kind": {"type": "delete"}, "diff": ""}])
                               request("item/fileChange/requestApproval", itemId="f1", reason=None, grantRoot=None); hear(); done()'''),
                           ('acp', '''
                               note("tool_call", toolCallId="c7", title="write", kind="other", status="in_progress", rawInput={"file_path": "/作者/剧本.txt", "content": ""})
                               request("session/request_permission", toolCall={"toolCallId": "c7"}, options=OPTIONS); hear(); done()''')):
            with self.subTest(kind):
                author = Author()
                self.ask(self.talk(kind, asks, author=author))
                self.assertIn('剧本.txt', json.dumps(author.asked, ensure_ascii=False))

    def test_a_command_that_only_mentions_studio_is_asked_about(self):
        asks = [{'title': 'rm -rf ~/Projects/student-age-studio/tools', 'kind': 'execute'}, {'title': 'Delete studio backup', 'kind': 'delete'},
                {'title': 'mcp__student-age-studio__delete_event'},  # the server for other AI tools, under the name the editor suggests
                {'title': 'call_mcp_tool', 'rawInput': {'ServerName': 'student-age-studio', 'ToolName': 'delete_event'}}]
        author = Author()
        driver = self.talk('acp', f'text(" ".join(wants("x", **a) for a in {asks!r})); done()', author=author)
        self.assertEqual(self.ask(driver), '')
        self.assertEqual((texts(driver), len(author.asked)), (['no no no no'], 4))

    def test_a_lasting_yes_to_one_command_is_no_yes_to_deleting(self):
        for kind, harmless, removes in (('codex', "/bin/zsh -lc 'ls 素材'", "/bin/zsh -lc 'rm -rf ~/我的模组'"), ('claude', 'git status', 'git clean -fdx ~/我的模组'), ('acp', 'cd 素材 && ls', 'cd 素材 && rm -rf *')):
            with self.subTest(kind):
                author = self.editor('always')
                driver = self.talk(kind, f'wants({harmless!r}); text(wants({removes!r})); done()', author=author)
                self.assertEqual(self.ask(driver), '')
                self.assertEqual((texts(driver), [q['detail'] for q in author.asked]), ([NO[kind]], [harmless, removes]))

    def test_the_editors_own_tools_do_their_asking_themselves(self):
        author = Author()
        driver = self.talk('codex', '''
            for name in ("studio", "other"): request("mcpServer/elicitation/request", serverName=name, message="?"); text(hear()["result"]["action"] + " ")
            done()''', author=author)
        self.ask(driver)
        self.assertEqual((texts(driver), len(author.asked)), (['accept decline '], 1))
        driver = self.talk('claude', 'request(subtype="can_use_tool", tool_name="mcp__studio__create_events", input={"events": []}); text(json.dumps(hear()["response"]["response"])); done()', author=author)
        self.ask(driver)
        self.assertEqual(json.loads(texts(driver)[0]), {'behavior': 'allow', 'updatedInput': {'events': []}})
        ours = [{'title': 'create_events (studio MCP Server)'}, {'title': 'mcp__studio__create_events'}, {'title': 'call_mcp_tool', 'rawInput': {'ServerName': 'studio', 'ToolName': 'create_events'}}]
        driver = self.talk('acp', f'text(" ".join(wants("x", **a) for a in {ours!r})); done()', author=author)
        self.ask(driver)
        self.assertEqual((texts(driver), len(author.asked)), (['always always always'], 1))

    def test_requests_nobody_knows_are_refused(self):
        for kind, asks in (('codex', ['execCommandApproval', 'applyPatchApproval', 'something/new']), ('acp', ['fs/write_text_file', 'terminal/create', 'something/new'])):
            with self.subTest(kind):
                author = Author('allow', 'allow', 'allow')
                driver = self.talk(kind, f'''
                    for method in {asks!r}: request(method, path="/作者/剧本.txt", command=["rm", "-rf", "素材"]); text("done " if "result" in hear() else "refused ")
                    done()''', author=author)
                self.assertEqual((self.ask(driver), texts(driver), author.asked), ('', ['refused refused refused '], []))
        driver = self.talk('acp', 'text(wants("rm 剧本.txt", options=[{"optionId": "always", "kind": "allow_always"}])); done()', author=Author())
        self.ask(driver)
        self.assertEqual(texts(driver), ['cancelled'], 'a no is a no, even where the tool offers none')

    @each()
    def test_two_questions_at_once_get_their_own_answers(self, kind):
        asks = {'codex': 'request("item/commandExecution/requestApproval", ident=name, command=name)', 'claude': 'request(name, subtype="can_use_tool", tool_name="Bash", input={"command": name})',
                'acp': 'request("session/request_permission", ident=name, toolCall={"toolCallId": name, "title": "bash", "rawInput": {"command": name}}, options=OPTIONS)'}
        second = threading.Event()

        def author(given):
            if given['detail'] == 'ls':
                second.set()
                return 'allow'
            return 'deny' if second.wait(5) else 'allow'  # the first question stays open until the second has come
        driver = self.talk(kind, f'''
            for name in ("rm 剧本.txt", "ls"): {asks[kind]}
            text(json.dumps([hear(), hear()])); done()''', author=author)
        self.assertEqual(self.ask(driver), '')
        replies = [json.dumps(x, ensure_ascii=False) for x in json.loads(texts(driver)[0])]
        self.assertEqual([(name in x, f'"{decision[kind]}"' in x) for name, decision in (('"ls"', YES), ('"rm 剧本.txt"', NO)) for x in replies if name in x], [(True, True)] * 2, replies)

    def test_questions_of_the_tool_reach_the_author_with_their_choices(self):
        author, question = Author('团圆', '团圆', ''), {'id': 'a', 'question': '哪个结局？', 'options': [{'label': '团圆', 'description': '都来了'}, {'label': '离别'}]}
        driver = self.talk('claude', f'request(subtype="can_use_tool", tool_name="AskUserQuestion", input={{"questions": [{question!r}]}}); text(json.dumps(hear()["response"]["response"]["updatedInput"]["answers"])); done()', author=author)
        self.ask(driver)
        self.assertEqual(json.loads(texts(driver)[0]), {'哪个结局？': '团圆'})
        driver = self.talk('codex', f'request("item/tool/requestUserInput", questions=[{question!r}, {{"id": "b", "question": "配什么音乐？"}}]); text(json.dumps(hear()["result"]["answers"])); done()', author=author)
        self.ask(driver)
        self.assertEqual(json.loads(texts(driver)[0]), {'a': {'answers': ['团圆']}, 'b': {'answers': []}})
        for asked in author.asked[:2]:
            self.assertEqual((asked['title'], [(o['label'], o['note']) for o in asked['options']], asked['free']), ('哪个结局？', [('团圆', '都来了'), ('离别', None)], True))


class BrokenTools(Case):
    def test_a_turn_that_fails_says_why_and_the_next_one_works(self):
        for kind, fails, why in (
                ('codex', 'note("error", error={"message": "模型不可用"}, willRetry=False); done("failed", error={"message": "额度已用完"})', '额度已用完'),
                ('codex', 'note("error", error={"message": "模型不可用"}, willRetry=False); done("failed")', '模型不可用'),
                ('codex', 'note("error", error={"message": "正在重试"}, willRetry=True); done("failed")', '本次回复未完成'),
                ('claude', 'done(is_error=True, result="余额不足")', '余额不足'), ('claude', 'done(subtype="error_during_execution", errors=["工具崩溃", "会话丢失"])', '工具崩溃; 会话丢失'),
                ('acp', 'say(id=now, error={"code": -32603, "message": "请求失败", "data": {"原因": "额度已用完"}})', '请求失败：{"原因": "额度已用完"}')):
            with self.subTest(why):
                driver = self.talk(kind, f'''
                    if turns > 1: text("好了"); done(); return
                    text("写到一半"); {fails}''')
                self.assertEqual((self.ask(driver), texts(driver)), (why, ['写到一半']))
                self.assertEqual((self.ask(driver), ''.join(texts(driver))), ('', '写到一半好了'))

    @each()
    def test_a_tool_that_dies_leaves_its_last_words_and_can_be_replaced(self, kind):
        driver = self.talk(kind, r'text("写到一半"); complain("starting\n\x1b[31mError: 额度已用完\x1b[0m\n    at main (cli.js:1:1)\n\n"); time.sleep(.1); os._exit(3)')
        self.assertRegex(self.ask(driver), r'^(连接已断开：)?Error: 额度已用完$')
        self.assertEqual(texts(driver), ['写到一半'])
        self.assertIn('连接已断开', self.ask(driver), 'these words make the editor start the tool again')

    @each()
    def test_rubbish_between_the_lines_changes_nothing(self, kind):
        driver = self.talk(kind, r'''
            def rubbish(): raw(b'npm WARN deprecated \xe5\xbc\n\xff\xfe\x00{"\n[1, 2]\n"text"\n7\nnull\n\n{}\n{"id": 999, "result": {}}\n{"id": null, "method": "something/new"}\n{"method": "something/new", "params": null}\n{"method": "session/update", "params": {}}\n{"type": "new"}\n{"broken": \n')
            rubbish(); text("好的，"); rubbish(); text("开始。"); complain(("x" * 99 + "\n") * 20000); done()''', before='print("Welcome!", flush=True)')
        self.assertEqual((self.ask(driver), texts(driver)), ('', ['好的，开始。']))

    @each()
    def test_one_odd_message_does_not_silence_the_tool(self, kind):
        odd = {'codex': 'note("item/agentMessage/delta", delta="没有编号")', 'claude': 'say(type="user", message={"content": [{"type": "tool_result", "tool_use_id": "c1", "content": ["只有文字"]}]})',
               'acp': 'note("agent_message_chunk", content={"type": "image", "mimeType": "image/png", "data": "aGFsbG8=", "uri": None})'}  # the protocol allows null here
        driver = self.talk(kind, odd[kind] + '; text("后面的话"); done()')
        self.assertEqual((self.ask(driver, wait=.4), texts(driver)), ('', ['后面的话']))

    @each()
    def test_a_tool_that_closes_its_output_ends_the_turn(self, kind):
        life = Life(self)
        driver = self.talk(kind, 'text("写到一半"); os.close(1); life.recv(1)', before=f'life = hold({life.port})')
        life.began()
        self.assertIn('工具已退出', self.ask(driver))
        self.assertEqual(texts(driver), ['写到一半'])
        driver.close()
        self.assertTrue(life.over(), 'it still runs')

    @unittest.skipIf(links.WINDOWS, 'tried on macOS and Linux only')
    @each()
    def test_a_tool_that_dies_ends_the_turn_even_if_its_programs_live_on(self, kind):
        life = Life(self)
        turn = self.send(self.talk(kind, f'child({life.port}, shares=True); time.sleep(.2); os._exit(3)'))
        life.began()
        self.over(turn, 1.2)

    def test_the_reason_may_come_after_the_output_is_closed(self):
        driver = self.talk('acp', 'os.close(1); time.sleep(.25); complain("额度已用完"); os._exit(3)')
        self.assertIn('额度已用完', self.ask(driver))

    @each()
    def test_a_tool_that_never_answers_is_given_up_with_a_message(self, kind):
        with self.hurry():
            self.assertIn('没有响应', self.over(self.begin(self.driver(kind, before='while True: hear()').open)))

    @each()
    def test_a_tool_that_failed_to_start_is_not_left_running(self, kind):
        with self.hurry():
            self.assertTrue(self.over(self.begin(self.driver(kind, before='while True: hear()').open)))
        self.assertTrue(self.ended(self.programs[-1]), 'it still runs')


class Stopping(Case):
    def started(self, driver):
        turn = self.send(driver)
        self.until(lambda: any('开始' in x for x in texts(driver)))
        return turn

    @each()
    def test_stop_ends_the_turn_quietly_and_the_next_messages_work(self, kind):
        driver = self.talk(kind, '''
            if turns > 1: text(f"第 {turns} 条"); done(); return
            text("开始"); stopped()''')
        turn = self.started(driver)
        driver.stop()
        self.assertEqual(self.over(turn), '', 'the author asked for this: it is no error')
        self.assertEqual((self.ask(driver), ''.join(texts(driver))), ('', '开始第 2 条'))
        driver.stop()  # too late: there is nothing to stop any more
        self.assertEqual((self.ask(driver), ''.join(texts(driver))), ('', '开始第 2 条第 3 条'))

    @each('codex', 'claude')
    def test_stop_ends_the_turn_of_a_tool_that_does_not_listen(self, kind):
        driver = self.talk(kind, 'text("开始"); until("never")')
        turn = self.started(driver)
        with self.hurry():
            driver.stop()
        self.assertEqual(self.over(turn), '')

    def test_stop_ends_the_turn_of_an_acp_tool_that_does_not_listen(self):
        driver = self.talk('acp', 'text("开始"); until("never")')
        turn = self.started(driver)
        with self.hurry():
            driver.stop()
            self.assertEqual(self.over(turn, .4), '')

    @each()
    def test_a_tool_that_does_not_listen_to_stop_is_ended(self, kind):
        driver = self.talk(kind, 'text("开始"); until("never")')
        self.started(driver)
        with self.hurry():
            driver.stop()
            self.assertTrue(self.ended(self.programs[-1]), 'it still runs')

    def test_stop_counts_while_the_tool_is_still_connecting(self):
        for kind, slow in (('codex', 'thread/start'), ('acp', 'session/new')):
            with self.subTest(kind):
                life = Life(self)
                driver = self.talk(kind, 'text("不该写的回答"); done()', before=f'''
                    def answer(name, usual={{}}, real=answer):
                        if name == {slow!r}: globals().update(life=hold({life.port})); time.sleep(.2)
                        return real(name, usual)''')
                turn = self.send(driver)
                life.began()
                driver.stop()
                self.assertEqual((self.over(turn), texts(driver)), ('', []))

    @each('codex', 'claude')
    def test_the_late_end_of_a_stopped_turn_does_not_end_the_next_one(self, kind):
        accepts, ends = {'codex': ('say(id=until("turn/interrupt")["id"], result={})', 'done("interrupted")'), 'claude': ('reply(until("interrupt"), {})', 'done(is_error=True, result="Request interrupted")')}[kind]
        driver = self.talk(kind, f'''
            if turns > 1: time.sleep(.05); text("第 2 条"); done(); return
            text("开始"); {accepts}
            import queue, threading  # its end takes a moment longer, unless there is news
            box = queue.Queue(); threading.Thread(target=lambda: box.put(hear()), daemon=True).start()
            try: news = box.get(timeout=.8)
            except queue.Empty: news = None
            {ends}
            take(news or box.get())''')
        turn = self.started(driver)
        driver.stop()
        self.over(turn)
        self.assertEqual((self.ask(driver), ''.join(texts(driver))), ('', '开始第 2 条'))

    @each()
    def test_closing_ends_the_tool_and_what_it_started(self, kind):
        tool, program = Life(self), Life(self)
        driver = self.talk(kind, f'child({program.port}); text("开始"); until("never")', before=f'life = hold({tool.port})')
        tool.began()
        turn = self.started(driver)
        program.began()
        driver.close()
        self.assertTrue(tool.over(), 'the tool still runs')
        self.assertTrue(program.over(), 'what it started still runs')
        self.assertIn('工具已退出', self.over(turn))

    @unittest.skipIf(links.WINDOWS, 'signals')
    def test_a_tool_that_ignores_the_polite_request_is_ended_all_the_same(self):
        driver = self.talk('acp', before='import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN)')
        with self.hurry():
            driver.close()
        self.assertTrue(self.ended(self.programs[-1]), 'it still runs')

    @unittest.skipIf(links.WINDOWS, 'process groups')
    def test_programs_of_the_tool_do_not_outlive_it(self):
        for name, first, last in (('the tool died', '', 'time.sleep(.2); os._exit(3)'), ('a stubborn program', 'import signal; signal.signal(signal.SIGTERM, signal.SIG_IGN); ', 'until("never")')):
            with self.subTest(name):
                life = Life(self)
                driver = self.talk('acp', f'child({life.port}, {first!r}); {last}')
                turn = self.send(driver)
                life.began()
                if name == 'the tool died':
                    self.over(turn)
                with self.hurry():
                    driver.close()
                self.assertTrue(life.over(), 'it still runs')


class Programs(Case):
    def test_programs_in_folders_with_spaces_and_chinese_names_start(self):
        command = self.program('acp', 'echo()')
        if not links.WINDOWS:  # a file of its own, as installers leave it
            starter = self.root / '我的 工具' / '代理 (新)'
            starter.parent.mkdir()
            starter.write_text('#!/bin/sh\nexec ' + shlex.join(command) + ' "$@"\n', encoding='utf-8')
            starter.chmod(0o755)
            command = [str(starter)]
        with patch.dict(os.environ, {'PYTHONPATH': 'x', 'STUDIO_SECRET': 'x', 'KEPT': '保留'}):
            driver = self.talk('acp', link={'id': 'own-1', 'name': '假工具', 'kind': 'acp', 'command': [*command, '--说明', '带 空格 "引号"'], 'env': {'OWN': '自己的'}})
            self.assertEqual(self.ask(driver), '')
        self.assertEqual(told(driver)['argv'], ['--说明', '带 空格 "引号"'])
        self.assertTrue(os.path.samefile(told(driver)['cwd'], self.work))
        self.assertEqual({k: v for k, v in told(driver)['env'].items() if k != 'CLAUDECODE'}, {'KEPT': '保留', 'OWN': '自己的'}, "the editor's own settings are not for others")

    def test_cmd_files_in_folders_with_spaces_start_on_windows(self):
        with (patch.object(links, 'WINDOWS', True), patch.object(subprocess, 'CREATE_NO_WINDOW', 0, create=True), patch.object(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0, create=True),
              patch.object(subprocess, 'Popen', side_effect=OSError('not here')) as started, self.assertRaises(links.LinkError)):
            links._spawn([r'C:\Users\Li Ming\npm\claude.cmd', '-p', '--mcp-config', r'C:\Users\Li Ming\mcp.json'], self.work, {})
        line = started.call_args.args[0]
        line = line if isinstance(line, str) else subprocess.list2cmdline(line)
        if ' /c ' in line:
            line, plain = line.split(' /c ', 1)[1], ' /s ' not in line
            if line.startswith('"') and not (plain and line.count('"') == 2):
                line = ''.join(line[1:].rsplit('"', 1))
        self.assertTrue(line.startswith(r'"C:\Users\Li Ming\npm\claude.cmd" '), line)

    @each()
    def test_a_program_that_cannot_be_started_is_named(self, kind):
        driver = self.driver(kind, link={'id': kind, 'name': '假工具', 'kind': kind, 'command': [str(self.root / '没有 这个')]})
        self.assertIn('无法启动 没有 这个', self.over(self.begin(driver.open)))

    def test_installed_tools_are_found_without_starting_them(self):
        folder, tail = self.root / '程序 目录', '.cmd' if links.WINDOWS else ''
        folder.mkdir()
        for name in ('codex', 'claude', 'agy', 'gemini', 'readme'):
            (folder / (name + tail)).write_text('')
            (folder / (name + tail)).chmod(0o644 if name == 'readme' else 0o755)

        def desktop(*places):
            """DSH Desktop without the command: its own copy and its own node."""
            script = self.root / places[0]
            for file in (script, script.parents[5] / 'dsh-node/bin/node') if 'dsh' in places[0] else ():
                file.parent.mkdir(parents=True, exist_ok=True)
                file.touch()
            return script if script.exists() else None
        with patch.object(links, '_path_cache', str(folder)), patch.object(links, '_bundle', desktop), patch.object(subprocess, 'Popen', side_effect=AssertionError('started')):
            found = {x['id']: x for x in links.installed()}
        node, script, *rest = found.pop('dsh')['command']
        self.assertEqual((Path(node).name, Path(script).name, rest), ('node', 'bin.js', ['--profile', 'acp']))
        self.assertEqual([(x['name'], x['kind'], Path(x['command'][0]).stem.lower(), x['command'][1:]) for x in found.values()],
                         [('Codex', 'codex', 'codex', []), ('Claude Code', 'claude', 'claude', []), ('Antigravity', 'acp', 'agy', ['acp']), ('Gemini CLI', 'acp', 'gemini', ['--acp'])])

    def shell(self, body):
        shell = self.root / 'shell'
        shell.write_text(f'#!/bin/sh\n{body}\nPATH="{self.root}:/不存在:$PATH"\neval "$2"\n', encoding='utf-8')
        shell.chmod(0o755)
        return patch.dict(os.environ, {'SHELL': str(shell)})

    @unittest.skipIf(links.WINDOWS, 'the login shell of macOS and Linux')
    def test_tools_only_the_login_shell_knows_are_found(self):
        (self.root / 'opencode').write_text('')
        (self.root / 'opencode').chmod(0o755)
        with self.shell('echo 欢迎回来'):
            folders = links.search_path(True).split(os.pathsep)
            self.assertEqual(links.which('opencode'), str(self.root / 'opencode'))
        self.assertEqual((len(folders), '/不存在' in folders), (len(set(folders)), False))

    @unittest.skipIf(links.WINDOWS, 'the login shell of macOS and Linux')
    def test_a_login_shell_that_starts_something_in_the_background_still_tells(self):
        life, run = Life(self), subprocess.run
        with (self.shell(f'"{sys.executable}" -c "import socket; socket.create_connection((\'127.0.0.1\', {life.port})).recv(1)" &'),
              patch.object(links.subprocess, 'run', lambda *a, **k: run(*a, **{**k, 'timeout': 2}))):
            found = links._shell_path()
        life.began()
        self.assertIn(str(self.root), found)


class ModelsAndSessions(Case):
    def test_models_come_with_their_maker_their_default_and_their_thinking(self):
        found = {}
        for name, kind, answers in (
                ('codex', 'codex', {'account/read': {'account': {'type': 'chatgpt'}}, 'model/list': [
                    {'data': [{'id': 'gpt-5.2', 'displayName': 'GPT-5.2', 'isDefault': True, 'supportedReasoningEfforts': [{'reasoningEffort': 'low'}, {'reasoningEffort': 'high'}], 'defaultReasoningEffort': 'high', 'future': 1}, {'id': 'old', 'hidden': True}], 'nextCursor': 'more'},
                    {'data': [{'id': 'gpt-5.2-mini', 'inputModalities': ['text', 'audio']}]}]}),
                ('claude', 'claude', {'initialize': {'account': {'email': 'a@example.com'}, 'models': [{'value': 'default', 'displayName': 'Default', 'supportedEffortLevels': ['low', 'high']}, {'value': 'haiku'}]}}),
                ('new', 'acp', {'session/new': {'sessionId': 's1', 'configOptions': [
                    {'id': 'm', 'category': 'model', 'currentValue': 'ds/v3.2', 'options': [{'value': 'ds/v3.2', 'name': 'DeepSeek/V3.2'}, {'value': 'kimi/k2'}]},
                    {'id': 'e', 'category': 'thought_level', 'currentValue': 'off', 'options': [{'value': 'off', 'name': '关'}, {'value': 'on', 'name': '开'}]}]}}),
                ('old', 'acp', {'session/new': {'sessionId': 's1', 'models': {'currentModelId': 'b', 'availableModels': [{'modelId': 'a', 'name': 'Google/Gemini 3'}, {'modelId': 'b'}]}}})):
            got = self.probe(self.link(kind, 'open("asked", "w")', answers))
            self.assertEqual(got['status'], 'ready', got)
            found[name] = [(m['id'], m['name'], m['default'], m['efforts'], m.get('effort')) for m in got['models']]
        self.assertEqual(found, {
            'codex': [('gpt-5.2', 'GPT-5.2', True, ['low', 'high'], 'high'), ('gpt-5.2-mini', 'gpt-5.2-mini', False, [], None)],
            'claude': [('default', '默认', True, ['low', 'high'], None), ('haiku', 'haiku', False, [], None)],
            'new': [('ds/v3.2', 'DeepSeek/V3.2', True, ['off', 'on'], 'off'), ('kimi/k2', 'kimi/k2', False, ['off', 'on'], 'off')],
            'old': [('a', 'Google/Gemini 3', False, [], None), ('b', 'b', True, [], None)]})
        self.assertFalse((self.work / 'asked').exists(), 'looking for models asks no model')

    def test_grouped_models_keep_their_maker(self):
        groups = [{'group': 'ds', 'name': 'DeepSeek', 'options': [{'value': 'ds/v3.2', 'name': 'V3.2'}]}, {'group': 'sf', 'name': '硅基流动', 'options': [{'value': 'sf/v3.2', 'name': 'V3.2'}]}]
        got = self.probe(self.link('acp', answers={'session/new': {'sessionId': 's1', 'configOptions': [{'id': 'm', 'category': 'model', 'currentValue': 'ds/v3.2', 'options': groups}]}}))
        for model, maker in zip(got['models'], ('DeepSeek', '硅基流动'), strict=True):
            self.assertRegex(model['name'], f'^{maker}.*V3\\.2')

    def test_a_tool_without_a_login_says_so(self):
        for kind, answers in (('codex', {'account/read': {'account': None, 'requiresOpenaiAuth': True}}), ('claude', {'initialize': {'account': {}, 'models': []}}), ('acp', {'session/new': {'error': {'code': -32000, 'message': 'Authentication required'}}})):
            with self.subTest(kind):
                self.assertEqual(self.probe(self.link(kind, answers=answers))['status'], 'login')
        got = self.probe({'kind': 'acp', 'command': [str(self.root / '没有')]})
        self.assertEqual((got['status'], got['models']), ('failed', []))
        self.assertIn('无法启动', got['message'])

    def test_the_chosen_model_and_thinking_reach_the_tool(self):
        choice, heard = {'model': 'm-2', 'effort': 'high'}, {}
        old = {'session/new': {'sessionId': 's1', 'models': {'currentModelId': 'm-1', 'availableModels': [{'modelId': 'm-1'}, {'modelId': 'm-2'}]}}}
        new = {'session/new': {'sessionId': 's1', 'configOptions': [{'id': 'which', 'category': 'model', 'currentValue': 'm-1', 'options': [{'value': 'm-1'}, {'value': 'm-2'}]},
                                                                    {'id': 'think', 'category': 'thought_level', 'currentValue': 'low', 'options': [{'value': 'low'}, {'value': 'high'}]}]}}
        for name, kind, answers in (('codex', 'codex', None), ('claude', 'claude', None), ('old', 'acp', old), ('new', 'acp', new)):
            driver = self.talk(kind, 'echo()', answers, **choice)
            self.assertEqual(self.ask(driver), '')
            heard[name] = told(driver)
        self.assertEqual({k: heard['codex']['log'][-1]['params'][k] for k in choice}, choice)
        argv = heard['claude']['argv']
        self.assertEqual({k: argv[argv.index('--' + k) + 1] for k in choice}, choice)
        chosen = lambda name: [(m['method'], {k: v for k, v in m['params'].items() if k != 'sessionId'}) for m in heard[name]['log'][2:-1]]
        self.assertEqual(chosen('old'), [('session/set_model', {'modelId': 'm-2'})])
        self.assertEqual(chosen('new'), [('session/set_config_option', {'configId': 'which', 'value': 'm-2'}), ('session/set_config_option', {'configId': 'think', 'value': 'high'})])
        driver = self.talk('acp', 'text("照样回答"); done()', {**old, 'session/set_model': {'error': {'code': 1, 'message': '没有权限'}}}, model='m-2')
        self.assertEqual((self.ask(driver), texts(driver)), ('', ['照样回答']))
        self.assertIn('没有权限', next(e['text'] for e in driver.events if e['t'] == 'note'))

    def test_codex_and_claude_get_the_rules_the_key_and_no_way_round_the_questions(self):
        driver = self.talk('codex', 'echo()')
        self.ask(driver)
        start = next(m['params'] for m in told(driver)['log'] if m['method'] == 'thread/start')
        server = start['config']['mcp_servers']['studio']
        self.assertEqual((start['baseInstructions'], server['url'], server['http_headers']), (RULES, STUDIO['url'], {'Authorization': 'Bearer ' + STUDIO['token']}))
        self.assertEqual((start['approvalPolicy'], start['sandbox']), ('on-request', 'workspace-write'), "the author's own settings for Codex must not switch the questions off")
        with patch.dict(os.environ, {'CLAUDECODE': '1'}):  # the editor itself may have been started by Claude Code, which refuses to run inside itself
            driver = self.talk('claude', 'echo()')
        self.ask(driver)
        argv, config = told(driver)['argv'], self.work / '.studio-mcp.json'
        given = {k: argv[argv.index(k) + 1] for k in ('--mcp-config', '--system-prompt-file', '--permission-prompt-tool')}
        self.assertEqual((given['--mcp-config'], Path(given['--system-prompt-file']).read_text(encoding='utf-8'), given['--permission-prompt-tool'], told(driver)['env']), (str(config), RULES, 'stdio', {}))
        self.assertEqual(json.loads(config.read_text(encoding='utf-8'))['mcpServers']['studio']['headers'], {'Authorization': 'Bearer ' + STUDIO['token']})
        self.assertTrue(links.WINDOWS or config.stat().st_mode & 0o077 == 0, 'others on this computer can read the key')
        driver.close()
        self.assertEqual(list(self.work.iterdir()), [], 'the key outlives the conversation')

    def test_what_the_author_has_set_up_for_other_work_stays_out(self):
        """Their own tool servers, plugins, skills, hooks and memories. One of them may be the editor's outside tools, which ask nobody before they delete."""
        driver = self.talk('codex', 'echo()', {'config/read': {'config': {'mcp_servers': {'student-age-studio': {'command': 'x', 'env': {'KEY': 'secret'}}, 'cua_repl': {'command': 'y'}}, 'plugins': {'computer-history@bundled': {'enabled': True}}}}})
        self.ask(driver)
        start = next(m['params'] for m in told(driver)['log'] if m['method'] == 'thread/start')
        config, servers = start['config'], start['config']['mcp_servers']
        self.assertEqual({k: v.get('enabled', True) for k, v in servers.items()}, {'student-age-studio': False, 'cua_repl': False, 'node_repl': False, 'studio': True})
        self.assertEqual((servers['student-age-studio'], servers['cua_repl'], 'secret' in json.dumps(start)), ({'enabled': False}, {'enabled': False}, False))
        self.assertEqual(servers['studio']['omit_tools_from'], ['code_mode', 'deferred'], 'a model that reaches our tools through programs of its own cuts the handbooks short')
        self.assertEqual((config['features']['memories'], config['features']['hooks'], config['plugins'], config['apps']['_default'], config['notify'], start['approvalsReviewer']), (False, False, {'_default': {'enabled': False}, 'computer-history@bundled': {'enabled': False}}, {'enabled': False}, [], 'user'))
        driver = self.talk('claude', 'echo()')
        self.ask(driver)
        argv = told(driver)['argv']
        self.assertIn('--disable-slash-commands', argv)
        self.assertTrue(json.loads(Path(argv[argv.index('--settings') + 1]).read_text(encoding='utf-8'))['disableAllHooks'])

    def test_a_conversation_about_words_alone_has_no_tools_and_is_not_kept(self):
        with patch(f'{__name__}.STUDIO', None):
            own = {'config/read': {'config': {'mcp_servers': {'files': {'command': 'x'}}, 'plugins': {'p@q': {}}}}}
            for thread in ({'thread': {'id': 't1'}}, [{'error': {'code': -32600, 'message': 'unknown configuration field `web_search`'}}, {'thread': {'id': 't1'}}]):  # the second is an older Codex
                driver = self.talk('codex', 'echo()', {**own, 'thread/start': thread})
                self.assertEqual(self.ask(driver), '')
                start = [m['params'] for m in told(driver)['log'] if m['method'] == 'thread/start'][-1]
                self.assertEqual((start['ephemeral'], start['approvalPolicy'], start['sandbox'], start['environments']), (True, 'never', 'read-only', []))
                self.assertFalse([k for k, v in start['config']['mcp_servers'].items() if v.get('enabled', True)])
            driver = self.talk('claude', 'echo()')
            self.ask(driver)
            argv = told(driver)['argv']
            self.assertEqual((argv[argv.index('--tools') + 1], '--no-session-persistence' in argv, '--allowedTools' in argv, json.loads(Path(argv[argv.index('--mcp-config') + 1]).read_text(encoding='utf-8'))), ('', True, False, {'mcpServers': {}}))
            for able, last in (({'delete': {}, 'close': {}}, 'session/delete'), ({'close': {}}, 'session/close'), ({}, None)):
                with self.subTest(able):
                    driver = self.talk('acp', 'echo()', {'initialize': {'agentCapabilities': {'sessionCapabilities': able}}}, before='def answer(name, usual={}, real=answer):\n    if name in ("session/delete", "session/close"): open("ended", "w").write(name)\n    return real(name, usual)')
                    self.ask(driver)
                    self.assertEqual(next(m['params']['mcpServers'] for m in told(driver)['log'] if m['method'] == 'session/new'), [])
                    driver.close()
                    ended = self.work / 'ended'
                    self.assertEqual(ended.read_text() if ended.exists() else None, last)
                    ended.unlink(missing_ok=True)

    def test_antigravity_keeps_nothing_of_what_the_editor_has_held_for_itself(self):
        """It can close a conversation but not delete it, and puts every picture on the disk twice."""
        mine, theirs, kept = str(uuid.uuid4()), str(uuid.uuid4()), self.work / 'agy'
        said = {'initialize': {'agentCapabilities': {'sessionCapabilities': {'close': {}}, '_meta': {'antigravity': {}}}}, 'session/new': {'sessionId': mine}}

        def put():
            for n in (mine, theirs):
                for name in (f'conversations/{n}.db', f'conversations/{n}.db-wal', f'annotations/{n}.pbtxt', f'brain/{n}/.user_uploaded/uploaded_media_1.jpg'):
                    (kept / name).parent.mkdir(parents=True, exist_ok=True)
                    (kept / name).write_text('x')
        left = lambda: {n for n in (mine, theirs) if any(n in str(p) for p in kept.rglob('*'))}
        with patch.object(links, 'KEPT', kept):
            put()
            with patch(f'{__name__}.STUDIO', None):
                driver = self.talk('acp', 'echo()', said)
                self.ask(driver)
                self.assertEqual((driver.cwd / '.session').read_text(), mine)
                driver.close()
            self.assertEqual(left(), {theirs})
            put()
            driver = self.talk('acp', 'echo()', said)  # the author's own conversation: it goes on another day
            self.ask(driver)
            driver.close()
            for number in ('', None, '*', '../..', mine[:8], mine + '/..'):
                self.assertTrue(links.forget(number))
            self.assertEqual(left(), {mine, theirs})
            cut, fresh = (self.work / 'own' / f'eyes-{n * 32}' for n in 'ab')  # the editor was closed in the middle of one, another window is in the middle of the other
            for folder, number in ((cut, mine), (fresh, theirs)):
                folder.mkdir(parents=True)
                (folder / '.session').write_text(number)
            os.utime(cut, (time.time() - 90000,) * 2)
            links.leftovers(self.work / 'own')
            self.assertEqual((left(), cut.exists(), fresh.exists()), ({theirs}, False, True))
            put()
            helper = SimpleNamespace(root=self.work, link=lambda ident: {}, api=SimpleNamespace(ApiError=KeyError))
            session, unlink, held = SimpleNamespace(data=dict.fromkeys(('link', 'model', 'effort')), thread=threading.current_thread(), running=True, stopping=False, deleted=False, driver=None), Path.unlink, [True]

            def busy(path, *given, **more):  # as on Windows while the tool still has the file open
                if held and path.suffix == '.db':
                    raise PermissionError(32, 'in use')
                return unlink(path, *given, **more)
            with patch.object(Path, 'unlink', busy), patch(f'{__name__}.STUDIO', None), patch.object(links.time, 'sleep', lambda _: None):
                driver = self.talk('acp', 'echo()', said)
                talk = assistant_reader.Talk(helper, session, '', 'eyes')
                talk.folder.mkdir(parents=True)
                self.ask(driver)
                (talk.folder / '.session').write_text(mine)
                talk.driver = driver
                talk.close()
                self.assertEqual((left(), talk.folder.exists()), ({mine, theirs}, True), 'the number is kept as long as it is needed')
                held.clear()
                os.utime(talk.folder, (time.time() - 90000,) * 2)
                links.leftovers(self.work / 'work')
                self.assertEqual((left(), talk.folder.exists()), ({theirs}, False))

    def test_pictures_a_tool_cannot_take_are_never_left_out_without_a_word(self):
        driver = self.talk('acp', 'echo()', {'initialize': {'agentCapabilities': {'promptCapabilities': {}}}, 'session/new': {'sessionId': 's'}})
        driver.open()
        with self.assertRaisesRegex(links.LinkError, '不支持图片'):
            driver.prompt([{'type': 'text', 'text': '附图是分镜。'}, {'type': 'image', 'data': b'\xff\xd8\xff', 'mime': 'image/jpeg'}])

    def test_an_older_claude_code_works_without_the_newer_options(self):
        old = '''
            if "--tools" in sys.argv: complain("error: unknown option '--tools'\\n(Did you mean --agents?)\\n"); sys.exit(1)'''
        driver = self.talk('claude', 'echo()', before=old)
        self.assertEqual((self.ask(driver), '--mcp-config' in told(driver)['argv'], '--settings' in told(driver)['argv']), ('', True, False))
        driver = self.talk('claude', 'echo()', before=old + '''
            if "--resume" in sys.argv: complain("No conversation found with session ID: gone\\n"); sys.exit(1)''', native='gone')
        self.assertEqual((self.ask(driver), '--resume' in told(driver)['argv'], driver.fresh), ('', False, False))
        driver = self.talk('claude', 'echo()', native='kept')
        self.ask(driver)
        self.assertEqual(told(driver)['argv'][-2:], ['--resume', 'kept'])

    def test_a_question_asked_in_passing_is_shown_with_its_choices(self):
        driver = self.talk('codex', '''
            item("completed", type="agentMessage", id="a1", text="先问一句。", questions=[{"title": "写哪一年？", "options": ["初一", "初二"]}])
            item("completed", type="agentMessage", id="a2", text="", questions=[{"title": "还要写谁？"}]); done()''')
        self.assertEqual((self.ask(driver), [e['full'] for e in driver.events if e['t'] == 'text']), ('', ['先问一句。\n\n**写哪一年？**\n- 初一\n- 初二', '**还要写谁？**']))

    def test_acp_tools_get_the_key_and_the_rules_once(self):
        can = lambda **more: {'initialize': {'agentCapabilities': {'mcpCapabilities': {'http': True}, **more}}}
        web = {'type': 'http', 'name': 'studio', 'url': STUDIO['url'], 'headers': [{'name': 'Authorization', 'value': 'Bearer ' + STUDIO['token']}]}
        pipe = {'name': 'studio', 'command': 'python', 'args': ['bridge.py'], 'env': [{'name': 'STUDIO_BRIDGE_TOKEN', 'value': STUDIO['token']}]}
        for name, answers, server, instead in (
                ('plain', None, pipe, {}), ('web', can(), web, {}), ('Antigravity', can(_meta={'antigravity': {'systemPrompt': {'override': True}}}), web, {'_meta': {'antigravity': {'systemPrompt': {'override': RULES}}}}),
                ('system prompt', can(sessionCapabilities={'systemPrompt': {'mode': {'append': {}}}}), web, {'systemPrompt': {'mode': 'append', 'content': [{'type': 'text', 'text': RULES}]}})):
            with self.subTest(name):
                driver = self.talk('acp', 'echo()', answers)
                self.ask(driver, '第一条')
                self.ask(driver, '第二条')
                new, (first, second) = next(m['params'] for m in told(driver)['log'] if m['method'] == 'session/new'), [[b['text'] for b in m['params']['prompt']] for m in told(driver)['log'] if m['method'] == 'session/prompt']
                self.assertEqual({k: v for k, v in new.items() if k != 'cwd'}, {'mcpServers': [server], **instead})
                self.assertEqual((sum(RULES in x for x in first), first[-1], second), (0 if instead else 1, '第一条', ['第二条']))

    def test_an_old_conversation_goes_on_and_is_not_shown_twice(self):
        for can, method in (({'loadSession': True}, 'session/load'), ({'sessionCapabilities': {'resume': {}}}, 'session/resume')):
            with self.subTest(method):
                driver = self.talk('acp', 'text("接着写"); done()', {'initialize': {'agentCapabilities': can}}, f'''
                    def answer(name, usual={{}}, real=answer):
                        if name == {method!r}: text("早就看过的回答"); note("tool_call", toolCallId="c1", title="bash")
                        return real(name, usual)''', native='s1')
                self.assertEqual((self.ask(driver), shown(driver.events)), ('', [('text', '接着写')]))
        driver = self.talk('codex', 'echo()', native='t1')
        self.ask(driver)
        self.assertEqual([m['method'] for m in told(driver)['log']][-2:], ['thread/resume', 'turn/start'])

    def test_a_conversation_the_tool_has_forgotten_starts_afresh(self):
        gone = {'error': {'code': -32000, 'message': '没有这个会话'}}
        driver = self.talk('codex', 'text("重新开始"); done()', {'thread/resume': gone}, native='t0')
        self.assertEqual((self.ask(driver), shown(driver.events)), ('', [('native', {'id': 't1'}), ('text', '重新开始')]))
        driver = self.talk('acp', 'echo()', {'initialize': {'agentCapabilities': {'loadSession': True}}, 'session/load': gone, 'session/new': {'sessionId': 's2'}}, native='s1')
        self.assertEqual((self.ask(driver), driver.events[0]), ('', {'t': 'native', 'id': 's2'}))
        self.assertIn(RULES, told(driver)['log'][-1]['params']['prompt'][0]['text'])

    def test_an_older_codex_works_without_its_sounds(self):
        driver = self.talk('codex', 'echo()', {'thread/start': [{'error': {'code': -32600, 'message': 'unknown configuration field `apps`'}}, {'thread': {'id': 't1'}}]})
        self.assertEqual(self.ask(driver), '')
        first, second = (m['params']['config'] for m in told(driver)['log'] if m['method'] == 'thread/start')
        self.assertEqual((first.pop('apps') != {}, second), (True, first))
        driver = self.talk('codex', answers={'thread/start': {'error': {'code': -32600, 'message': '额度已用完'}}})
        self.assertEqual(self.ask(driver), '额度已用完')

    def test_an_old_conversation_goes_on_when_the_tool_says_nothing_about_models(self):
        driver = self.talk('acp', 'text("接着写"); done()', {'initialize': {'agentCapabilities': {'loadSession': True}}, 'session/load': None}, native='s1', model='m-2')
        self.assertEqual((self.ask(driver), texts(driver)), ('', ['接着写']))

    def test_what_is_left_of_the_allowance(self):
        limits = {'primary': {'usedPercent': 30.4, 'windowDurationMins': 300, 'resetsAt': 1800000000}, 'secondary': {'usedPercent': 104, 'windowDurationMins': 10080}, 'credits': {'hasCredits': True, 'balance': '12.4'}}
        self.assertEqual(links.quota(self.link('codex', answers={'account/rateLimits/read': {'rateLimits': limits}}), self.work),
                         [{'name': '5 小时', 'left': 70, 'resets': 1800000000}, {'name': '每周', 'left': 0}, {'name': '额外额度', 'text': '12'}])
        self.assertTrue(self.ended(self.programs[-1]))
        table = 'Gemini 3\tWeekly limit\t80%\t2026-01-01T00:00:00Z\nClaude\tFive hour limit\t5%\n\n没有额度\n'.encode()
        with patch.object(links.subprocess, 'run', return_value=types.SimpleNamespace(stdout=table)):
            self.assertEqual(links.quota({'id': 'antigravity', 'kind': 'acp', 'command': ['agy', 'acp']}, self.work), [{'name': 'Gemini 每周', 'left': 80, 'resets': 1767225600}, {'name': 'Claude 与 GPT 5 小时', 'left': 5}])
        for url, answer, rows in (('https://api.deepseek.com', {'balance_infos': [{'currency': 'CNY', 'total_balance': '8.20'}]}, ['8.20 元']), ('https://openrouter.ai/api/v1', {'data': {'total_credits': 10, 'total_usage': 2.5}}, ['7.50 美元']),
                                  ('https://api.siliconflow.cn/v1', {'data': {'totalBalance': '0'}}, ['0.00 元']), ('https://api.moonshot.cn/v1', {'data': {'available_balance': 0}}, ['0.00 元']), ('https://api.deepseek.com', None, []), ('https://elsewhere.example/v1', {}, [])):
            with self.subTest(url), patch.object(links.urllib.request, 'urlopen', side_effect=OSError('offline') if answer is None else lambda *a, **k: io.BytesIO(json.dumps(answer).encode())):
                self.assertEqual([r['text'] for r in links.quota({'id': 'own-1', 'kind': 'api', 'url': url, 'key': 'sk-test'}, self.work)], rows)

    def test_a_monthly_allowance_is_not_called_a_weekly_one(self):
        limits = {'rateLimits': {'primary': {'usedPercent': 60, 'windowDurationMins': 43200}}}
        self.assertNotIn('周', links.quota(self.link('codex', answers={'account/rateLimits/read': limits}), self.work)[0]['name'])


# ── a made-up model service ──
def word(piece):
    return {'choices': [{'index': 0, 'delta': {'content': piece}}]}


def call(index, ident, name, arguments):
    return {'choices': [{'index': 0, 'delta': {'tool_calls': [{'index': index, **({'id': ident, 'type': 'function'} if ident else {}), 'function': {**({'name': name} if name else {}), 'arguments': arguments}}]}}]}


def ending(reason):
    return {'choices': [{'index': 0, 'delta': {}, 'finish_reason': reason}]}


class Service(http.server.ThreadingHTTPServer):
    daemon_threads, block_on_close = True, False

    def handle_error(self, request, client_address):
        pass  # the other side hung up: some tests do


class ModelServices(Case):
    def service(self, *replies):
        """Answers one request after the other and repeats the last answer: a list is streamed, a tuple (status, body)
        sent whole, a function does as it likes."""
        asked = []

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *a):
                pass

            def begin(self):
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream')
                self.send_header('Transfer-Encoding', 'chunked')
                self.end_headers()

            def piece(self, data):
                self.wfile.write(b'%x\r\n%s\r\n' % (len(data), data))
                self.wfile.flush()

            def row(self, row):
                self.piece(b'data: ' + json.dumps(row, ensure_ascii=False).encode('utf-8') + b'\n\n')

            def do_POST(self):
                body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
                asked.append({'path': self.path, 'key': self.headers.get('Authorization'), **(json.loads(body) if body else {})})
                reply = replies[min(len(asked), len(replies)) - 1]
                if callable(reply):
                    return reply(self)
                if isinstance(reply, tuple):
                    data = reply[1] if isinstance(reply[1], bytes) else json.dumps(reply[1], ensure_ascii=False).encode('utf-8')
                    self.send_response(reply[0])
                    self.send_header('Content-Type', 'text/html' if data.startswith(b'<') else 'application/json')
                    self.send_header('Content-Length', str(len(data)))
                    self.end_headers()
                    return self.wfile.write(data)
                self.begin()
                for row in reply:
                    self.row(row)
                self.piece(b': keep-alive\n\ndata: [DONE]\n\n')
                self.piece(b'')
            do_GET = do_POST
        server = Service(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .01}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return types.SimpleNamespace(url=f'http://127.0.0.1:{server.server_port}/v1/', asked=asked)

    def talk(self, service, run=lambda name, given: ('好', False), history=(), **given):
        events, link = [], {'id': 'own-1', 'name': '中转站', 'kind': 'api', 'url': service.url, 'key': 'sk-test', 'history': list(history)}
        driver = links.ApiDriver(link, events.append, cwd=self.work, studio={**STUDIO, 'tools': lambda: TOOLS, 'call': run}, rules=RULES, model='m', **given)
        driver.events = events
        driver.open()
        self.drivers.append(driver)
        return driver

    def assertWhole(self, messages):
        """Services refuse a conversation in which a tool was called and nothing came back, or with an empty answer."""
        for n, m in enumerate(messages):
            calls = [c['id'] for c in m.get('tool_calls') or []]
            self.assertEqual([x.get('tool_call_id') for x in messages[n + 1:n + 1 + len(calls)]], calls)
            self.assertTrue(m['content'] or calls, f'message {n} is empty')

    def test_words_thoughts_and_tools_in_order_and_the_results_go_back(self):
        service = self.service([{'choices': [{'delta': {'reasoning_content': '先看'}}]}, word('好的，'), word('开始。'), call(0, 'c1', 'get_event', '{"event": '), call(1, 'c2', 'check_mod', '{}'), call(0, None, None, '901001}'), {'choices': [], 'usage': {'total_tokens': 1200}}],
                               [call(0, 'c3', 'get_event', '{"event": 9')], [word('写好了。')])
        ran, picture = [], self.root / '截图 1.png'
        picture.write_bytes(b'\x89PNG made up')
        driver = self.talk(service, lambda name, given: ran.append((name, given)) or {'get_event': ('午后', False), 'check_mod': ('有 1 处断开', True)}[name], effort='high')
        self.assertEqual(self.ask(driver, '看看', {'type': 'image', 'path': str(picture)}), '')
        self.assertEqual(shown(driver.events), [
            ('think', '先看'), ('text', '好的，开始。'), ('usage', {'used': 1200, 'window': 0}), ('tool', ('studio:get_event', 'run ok', '午后')), ('tool', ('studio:check_mod', 'run bad', '有 1 处断开')),
            ('tool', ('studio:get_event', 'run bad', '参数不是有效的 JSON，请重新调用。')), ('text', '写好了。')])
        self.assertEqual(ran, [('get_event', {'event': 901001}), ('check_mod', {})])
        first, second, last = service.asked
        self.assertEqual([first[k] for k in ('path', 'key', 'model', 'reasoning_effort', 'stream')], ['/v1/chat/completions', 'Bearer sk-test', 'm', 'high', True])
        self.assertEqual(first['messages'], [{'role': 'system', 'content': RULES}, {'role': 'user', 'content': [{'type': 'text', 'text': '看看'}, {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,iVBORyBtYWRlIHVw'}}]}])
        self.assertEqual(first['tools'][0]['function']['parameters'], TOOLS[0]['inputSchema'])
        self.assertEqual([(m['role'], m['content']) for m in second['messages'][2:]], [('assistant', '好的，开始。'), ('tool', '午后'), ('tool', '有 1 处断开')])
        self.assertEqual(second['messages'][2]['reasoning_content'], '先看')
        self.assertWhole(last['messages'])

    def test_a_picture_from_memory_goes_to_a_service_and_to_no_folder(self):
        service, page = self.service([word('完成')]), b'\xff\xd8\xff\xe0 a page of a storyboard ' * 400
        driver, before = self.talk(service), sorted(self.root.rglob('*'))
        self.assertEqual((self.ask(driver, '看分镜', {'type': 'image', 'data': page, 'mime': 'image/jpeg'}), texts(driver)), ('', ['完成']))
        self.assertEqual(service.asked[0]['messages'][-1]['content'], [{'type': 'text', 'text': '看分镜'}, {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + base64.b64encode(page).decode()}}])
        driver.close()
        self.assertEqual(sorted(self.root.rglob('*')), before)

    def test_long_answers_are_whole_however_they_are_cut(self):
        story = '午后的阳光落在课桌上，“要不要说？”😀\n' * 12_000

        def cut(h):
            rows = b''.join(b'data: ' + json.dumps(word(story[i:i + 50_000]), ensure_ascii=False).encode('utf-8') + b'\r\n\r\n' for i in range(0, len(story), 50_000))
            h.begin()
            for i in range(0, len(rows), 4093):
                h.piece(rows[i:i + 4093])
            h.piece(b'data: [DONE]\n\n')
            h.piece(b'')
        driver = self.talk(self.service(cut))
        self.assertEqual(self.ask(driver, story), '')
        self.assertTrue(texts(driver) == [story], 'the text came back changed')

    def test_a_service_that_refuses_or_breaks_says_why_and_the_next_message_works(self):
        before = [{'role': 'user', 'content': '以前'}, {'role': 'assistant', 'content': '以前的回答'}]
        for reply, why in (((401, {'error': {'message': 'bad key'}}), '接口密钥无效或已过期：bad key'), ((402, {'error': {'message': 'Insufficient Balance'}}), '账户余额不足'), ((404, b'<html>'), '接口地址或模型名称不正确'), ((429, {'error': '太快了'}), '太快了'),
                           ((503, b'overloaded'), '接口返回错误 503：overloaded'), ([word('写到一半'), {'error': {'message': '模型过载'}}], '模型过载')):
            with self.subTest(why):
                driver = self.talk(self.service(reply, [word('好了')]), history=before)
                self.assertIn(why, self.ask(driver))
                half = [{'role': 'user', 'content': '你好'}, {'role': 'assistant', 'content': '写到一半'}] if type(reply) is list else []
                self.assertEqual(driver.messages, [*before, *half], 'what the author has read stays known, a question without any answer does not')
                self.assertEqual((self.ask(driver, '再来'), driver.messages), ('', [*before, *half, {'role': 'user', 'content': '再来'}, {'role': 'assistant', 'content': '好了'}]))
        with socket.create_server(('127.0.0.1', 0)) as nobody:
            port = nobody.getsockname()[1]
        self.assertIn('无法连接到', self.ask(self.talk(types.SimpleNamespace(url=f'http://127.0.0.1:{port}/v1'))))

    def test_a_service_that_never_answers_is_given_up_with_a_message(self):
        silence, reach = threading.Event(), links.urllib.request.urlopen
        self.addCleanup(silence.set)
        for name, reply in (('no answer', lambda h: silence.wait(5)), ('after a word', lambda h: (h.begin(), h.row(word('嗯')), silence.wait(5)))):
            with self.subTest(name), patch.object(links.urllib.request, 'urlopen', lambda *a, **k: reach(*a, **{**k, 'timeout': .2})):
                driver = self.talk(self.service(reply))
                self.assertRegex(self.ask(driver), '无法连接到|连接中断')
                self.assertEqual([m['content'] for m in driver.messages], [] if name == 'no answer' else ['你好', '嗯'])

    def test_model_lists_keep_the_maker_and_leave_out_what_cannot_chat(self):
        rows = [{'id': 'deepseek-ai/DeepSeek-V3.2'}, {'id': 'openai/gpt-5.2', 'name': 'OpenAI: GPT-5.2', 'future': 1}, {'id': 'BAAI/bge-reranker-v2'}, {'id': 'text-embedding-3-large'}, {'id': 'gpt-4o-mini-tts'}, {'name': '没有编号'}, None, 'x']
        got = self.probe({'kind': 'api', 'url': self.service((200, {'data': rows})).url})
        self.assertEqual((got['status'], [(m['id'], m['name']) for m in got['models']]), ('ready', [('deepseek-ai/DeepSeek-V3.2', 'deepseek-ai/DeepSeek-V3.2'), ('openai/gpt-5.2', 'OpenAI: GPT-5.2')]))
        got = self.probe({'kind': 'api', 'url': self.service((401, {'error': {'message': 'bad key'}})).url})
        self.assertEqual((got['status'], got['models']), ('failed', []))
        self.assertIn('密钥', got['message'])

    def test_a_connection_that_answers_nonsense_is_reported_as_failed(self):
        page, wrapped = self.service((200, b'<!doctype html><title>new-api</title>')), self.service((400, [{'error': {'code': 400, 'message': 'API key not valid.'}}]))
        for name, link in (('a web page', {'kind': 'api', 'url': page.url}), ('Gemini wraps its errors in a list', {'kind': 'api', 'url': wrapped.url}), ('a wrong port', {'kind': 'api', 'url': 'http://127.0.0.1:端口/v1'}),
                           ('no session', self.link('acp', answers={'session/new': {}})), ('no name', self.link('codex', answers={'model/list': {'data': [{'displayName': '没有编号'}]}}))):
            with self.subTest(name):
                got = self.probe(link)
                self.assertEqual((got['status'], bool(got['message'])), ('failed', True))

    def test_every_answer_that_is_no_answer_is_explained(self):
        for name, reply in (('Gemini wraps its errors in a list', (400, [{'error': {'code': 400, 'message': 'API key not valid.'}}])), ('an error with status 200', (200, {'error': {'message': '余额不足'}})),
                            ('a web page', (200, b'<!doctype html><title>new-api</title>')), ('no stream', (200, {'choices': [{'message': {'role': 'assistant', 'content': '一次给全的回答'}, 'finish_reason': 'stop'}]}))):
            with self.subTest(name):
                driver = self.talk(self.service(reply))
                self.assertTrue(self.ask(driver) or texts(driver), 'the turn ended without a word')

    def test_an_answer_that_was_cut_short_is_not_passed_off_as_whole(self):
        def broken(h):
            h.begin()
            h.row(word('写到一半'))
            h.close_connection = True
        for name, reply in (('connection lost', broken), ('length limit', [word('写到一半'), ending('length')])):
            with self.subTest(name):
                driver = self.talk(self.service(reply))
                self.assertTrue(self.ask(driver) or any(e['t'] in ('note', 'error') for e in driver.events), 'nobody told the author')

    def test_a_tool_call_cut_by_the_length_limit_is_not_repeated_for_ever(self):
        service = self.service([call(0, 'c1', 'create_events', '{"events": [{"title": "很长的'), ending('length')])
        driver = self.talk(service)
        driver.ROUNDS = 20
        self.ask(driver)
        self.assertLess(len(service.asked), 5)

    def test_odd_pieces_do_not_break_the_answer(self):
        for odd in (None, 7, {'choices': [None]}, {'choices': [{'delta': {'content': [{'type': 'thinking', 'thinking': []}]}}]}):
            with self.subTest(str(odd)):
                driver = self.talk(self.service([odd, word('后面的话')]))
                self.assertEqual((self.ask(driver), texts(driver)), ('', ['后面的话']))

    def test_a_tool_that_does_not_exist_does_not_ruin_the_conversation(self):
        def run(name, given):
            raise KeyError(f'未知工具：{name}')
        service = self.service([call(0, 'c1', 'functions.get_event', '{}')], [word('好了')])
        driver = self.talk(service, run, history=[{'role': 'user', 'content': '以前'}, {'role': 'assistant', 'content': '以前的回答'}])
        with contextlib.suppress(KeyError):
            self.ask(driver)
        self.ask(driver, '再来')
        self.assertWhole(service.asked[-1]['messages'])

    def test_after_a_stop_no_further_tool_runs(self):
        ran = []
        service = self.service([call(0, 'c1', 'create_events', '{}'), call(1, 'c2', 'delete_event', '{}')], [word('还在写')])
        driver = self.talk(service, lambda name, given: (ran.append(name), driver.stop()) and ('好', False))
        self.assertEqual((self.ask(driver), ran), ('', ['create_events']))
        self.assertEqual([v for k, v in shown(driver.events) if k == 'tool'], [('studio:create_events', 'run ok', '好'), ('studio:delete_event', 'run bad', '用户已停止。')])

    def test_after_a_stop_the_model_is_not_asked_again(self):
        service = self.service([call(0, 'c1', 'get_event', '{}')], [word('还在写')])
        driver = self.talk(service, lambda name, given: driver.stop() or ('好', False))
        self.assertEqual((self.ask(driver), len(service.asked)), ('', 1))
        self.assertWhole(driver.messages)

    def test_a_stopped_answer_ends_quietly_and_is_remembered(self):
        more = threading.Event()
        self.addCleanup(more.set)

        def steady(h):
            h.begin()
            for n in range(400):
                if n == 20:
                    more.wait(5)
                h.row(word('字'))
        driver = self.talk(self.service(steady))
        turn = self.send(driver, '写一段')
        self.until(lambda: len(driver.events) == 20)
        time.sleep(.05)  # it waits for the next piece now
        stop = threading.Thread(target=driver.stop, daemon=True)
        stop.start()
        self.until(lambda: not stop.is_alive() or getattr(getattr(driver, 'response', None), 'fp', None) is None)
        more.set()
        self.assertEqual(self.over(turn), '')
        self.assertEqual([m['role'] for m in driver.messages], ['user', 'assistant'])
        self.assertTrue(driver.messages[-1]['content'].startswith('字' * 20))

    def test_stop_ends_the_turn_while_the_service_is_silent(self):
        silence = threading.Event()
        self.addCleanup(silence.set)
        for name, reply in (('no answer yet', lambda h: silence.wait(5)), ('thinking', lambda h: (h.begin(), h.row(word('嗯')), silence.wait(5)))):
            with self.subTest(name):
                service = self.service(reply)
                driver = self.talk(service)
                turn = self.send(driver)
                self.until(lambda: service.asked and (driver.events or name == 'no answer yet'))
                time.sleep(.05)
                threading.Thread(target=driver.stop, daemon=True).start()
                self.assertEqual(self.over(turn, .4), '')

    def test_a_very_long_conversation_loses_only_old_tool_results(self):
        for latest, old in ((50_000, [False] * 13 + [True] * 15), (500_000, [False] * 28)):
            with self.subTest(latest):
                history = [m for n in range(30) for m in (
                    {'role': 'user', 'content': f'第 {n} 条'}, {'role': 'assistant', 'content': None, 'tool_calls': [{'id': f'c{n}', 'type': 'function', 'function': {'name': 'get_event', 'arguments': '{}'}}]},
                    {'role': 'tool', 'tool_call_id': f'c{n}', 'content': '长' * (latest if n > 27 else 50_000)}, {'role': 'assistant', 'content': f'第 {n} 个回答'})]
                service = self.service([call(0, 'last', 'get_event', '{}')], [word('好了')])
                self.assertEqual(self.ask(self.talk(service, history=history)), '')
                sent = service.asked[-1]['messages'][1:]
                self.assertEqual([m['content'] for m in sent if m['role'] == 'user'], [f'第 {n} 条' for n in range(30)] + ['你好'])
                self.assertEqual([len(m['content']) >= 50_000 for m in sent if m['role'] == 'tool'], [*old, True, True, False], 'no more goes than must, and never the latest')
                self.assertWhole(sent)


if __name__ == '__main__':
    unittest.main()
