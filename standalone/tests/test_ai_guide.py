"""What other AI programs are told about connecting and working is always what the tools really are."""
import isolate  # noqa: F401  first of all
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import ai_guide
import studio_mcp

HERE = Path(studio_mcp.__file__).resolve().parent


class Guide(unittest.TestCase):
    def test_the_copy_in_the_repository_is_up_to_date(self):
        copy = HERE.parent / 'AI使用说明.md'
        self.assertEqual(copy.read_text(encoding='utf-8'), ai_guide.guide(), 'python3 standalone/ai_guide.py --write')

    def test_the_guide_names_every_tool_and_every_topic(self):
        import assistant_rules
        text = ai_guide.guide()
        self.assertEqual([t['name'] for t in studio_mcp.TOOLS if f"| `{t['name']}` |" not in text], [])
        self.assertEqual([k for k in assistant_rules.topic()['topics'] if f'- **{k}**' not in text], [])

    def test_the_example_is_written_the_way_the_original_is(self):
        """Weaker programs write what they are shown."""
        import craft
        from studio_agent import FACES
        options = [o for line in ai_guide.EXAMPLE for o in line.get('options', ())]
        lines = [*ai_guide.EXAMPLE, *[line for o in options for line in o['lines']]]
        self.assertEqual([o['text'] for o in options if 'effect' in o or len(o['text']) > 10 or o['text'][-1] in '。！？'], [], 'one of 4 119 options ends with a full stop, 27 of 3 415 carry an effect')
        self.assertEqual({line['expression'] for line in lines if 'expression' in line and FACES.index(line['expression']) not in craft.faces(105, '初中', 0)}, set())
        self.assertEqual(([line['speaker'] for line in (ai_guide.EXAMPLE[0], ai_guide.EXAMPLE[-1])], set(ai_guide.EXAMPLE[0]['cast'])), (['旁白', '旁白'], {'主角', '肖清雅'}))
        self.assertEqual([line for line in lines if 'music' in line or 'sound' in line], [], 'music comes from score_event, and sounds are played in two places of the whole game')


class Handbook(unittest.TestCase):
    """What the handbook shows is written the way it asks for: a model copies an example before it follows a rule. The figures are those of the
    original, where two lines of narration in five have more than 35 letters and one spoken line in five has a remark in front."""

    def setUp(self):
        self.topics = json.loads((HERE / 'ai-knowledge.json').read_text(encoding='utf-8'))['topics']

    def reads_like_the_original(self, lines):
        every = lambda some: [x for line in some for x in (line, *every([y for o in line.get('options', ()) for y in o['lines']]))]
        told, said = [[line['text'] for line in every(lines) if (line.get('speaker', '旁白') == '旁白') == narrated] for narrated in (True, False)]
        self.assertGreaterEqual(5 * sum(len(t) > 35 for t in told), 2 * len(told) - 2, told)
        self.assertGreater(sum('你' in t for t in told), .7 * len(told))
        self.assertEqual([t for t in told if re.search('[他她]把|攥|影子', t)] + [t for t in told if t[0] in '他她'][1:], [])
        self.assertTrue([t for t in said if t.startswith('（')] and [t for t in said if len(t) > 35] and [t for t in said if '！' in t])
        self.assertIn('你', lines[0]['text'])
        self.assertRegex(lines[-1]['text'], '你.*才')  # what 你 finds out too late, not a picture
        self.assertTrue(lines[0].get('mood') and lines[0].get('background'))

    def test_the_example_of_the_guide(self):
        self.reads_like_the_original(ai_guide.EXAMPLE)

    def test_the_scene_that_shows_the_form_of_a_script(self):
        import studio_script
        scene = re.search('```\n(.*?)```', self.topics['剧本格式']['text'], re.S)[1]
        lines = studio_script.read(scene)
        self.reads_like_the_original(lines)
        self.assertEqual([(o['text'], bool(o.get('effect')), o.get('rejoin')) for line in lines for o in line.get('options', ())], [('画得还挺像', True, None), ('擦掉它', True, False)])

    def test_the_outline_it_shows_holds_what_it_asks_for(self):
        text = self.topics['大纲写法']['text']
        new = [e for e in json.loads(text[text.index('{\n"title"'):])['events'] if 'original' not in e]
        self.assertEqual([e['favor'] for e in new], sorted(e['favor'] for e in new), 'every chapter where people meet, each asking for more')
        self.assertEqual([e['key'] for e in new if not re.search('你以为.*过了一半.*[，。]', e['plot']) or not 90 < len(e['plot']) < 170], [], 'a wrong guess that turns, not before the middle')
        self.assertEqual([c['text'] for e in new for c in e.get('choices', ()) if not c.get('leads') or len(c['text']) > 10], [])

    def test_everybody_directs_by_the_same_text(self):
        import assistant_eyes
        rules = re.sub('(?m)^# ', '### ', assistant_eyes.RULES[assistant_eyes.RULES.index('# 舞台'):])
        self.assertIn(rules, self.topics['演出']['text'], 'python3 tools/build_knowledge.py')
        offered = [w for row in re.findall('(?m)^- (.*)$', rules[rules.index('### 指令'):]) for w in re.split('[；｜，]', re.sub('（[^）]*）', '', row.replace('或写横坐标，如 ', '')))]
        stage = SimpleNamespace(names={0: '主角', 101: '某人'}, doc={'persons': {}}, steps=[], n={}, lines=[*range(9)])
        given, lost = assistant_eyes.orders('\n'.join('[1] ' + '主角 ' * (not w.startswith('画面')) + w for w in offered), stage)
        self.assertEqual((len(given), lost), (len(offered), []), 'every order it offers is understood')
        self.assertGreater(len(offered), 25)

    def test_what_is_read_before_every_chapter_stays_short(self):
        import assistant_rules
        outside = ['剧情规则', *(n + assistant_rules.BRIEF for n in ('写作规范', '触发时机', '触发条件', '演出', '效果与数值'))]
        self.assertLess(len(assistant_rules._text(assistant_rules.WRITING)), 11_500)
        self.assertLess(len(assistant_rules._text(outside)), 6_400)


class Connecting(unittest.TestCase):
    def test_a_client_can_start_list_and_call(self):
        sent = [{'id': 1, 'method': 'initialize', 'params': {'protocolVersion': '2025-06-18'}}, {'method': 'notifications/initialized'}, {'id': 2, 'method': 'tools/list'},
                {'id': 3, 'method': 'tools/call', 'params': {'name': 'nope', 'arguments': {}}}, {'id': 4, 'method': 'ping'}]
        out, printed = io.StringIO(), sys.stdout
        try:
            studio_mcp.serve(studio_mcp.argparse.Namespace(mods=None, game=None, workshop=None), stdin=io.StringIO('\n'.join(map(json.dumps, sent)) + '\n'), stdout=out)
        finally:
            sys.stdout = printed
        replies = [json.loads(line) for line in out.getvalue().splitlines()]
        self.assertEqual([r['id'] for r in replies], [1, 2, 3, 4], 'a notification gets no reply')
        self.assertEqual(replies[0]['result']['protocolVersion'], '2025-06-18')
        self.assertEqual([t['name'] for t in replies[1]['result']['tools']], [t['name'] for t in studio_mcp.TOOLS])
        self.assertEqual((replies[2]['error']['code'], replies[3]['result']), (-32602, {}))

    def test_the_self_check_says_what_is_missing(self):
        with patch('sys.stdout', io.StringIO()) as out:
            code = studio_mcp.check(studio_mcp.argparse.Namespace(mods=None, game='/nonexistent-game', workshop=None))
        self.assertEqual((code, json.loads(out.getvalue())['ok']), (1, False))

    def test_the_install_prompt_holds_the_commands_of_this_computer(self):
        commands = ai_guide.launch_commands(HERE)
        self.assertIn('--check', commands['check'])
        for part in ('claudeCode', 'codex', 'check'):
            self.assertIn(commands[part], commands['prompt'])
        with tempfile.TemporaryDirectory() as folder:
            first = ai_guide.write_install_prompt(folder, HERE)
            self.assertIn('list_mods', first.read_text(encoding='utf-8-sig'))
            self.assertEqual((Path(folder) / 'AI使用说明.md').read_text(encoding='utf-8-sig').replace('\r\n', '\n'), ai_guide.guide())


if __name__ == '__main__':
    unittest.main()
