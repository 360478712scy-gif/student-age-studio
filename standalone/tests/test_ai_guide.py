"""What other AI programs are told about connecting and working is always what the tools really are."""
import isolate  # noqa: F401  first of all
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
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
