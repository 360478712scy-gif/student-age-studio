"""拾光工坊命令行：不支持 MCP 的程序与脚本用它读写模组。工具与参数和 MCP 完全相同，输出为 JSON。

    python studio_cli.py list_mods
    python studio_cli.py get_event 我的模组 --event 1234567
    python studio_cli.py add_lines 我的模组 --event 1234567 --lines @lines.json

Arrays and objects are JSON, @file or - for stdin. Exit code 0 = done, 1 = refused, with the reason in `error`.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import studio_mcp
import wording


def parser():
    p = argparse.ArgumentParser(prog='studio_cli', description='拾光工坊命令行：读写《学生时代》模组。输出为 JSON。')
    p.add_argument('--mods', help='模组目录，默认使用编辑器中的设置')
    p.add_argument('--game', help='游戏目录')
    p.add_argument('--workshop', help='创意工坊目录')
    p.add_argument('--compact', action='store_true', help='输出为一行')
    tools = p.add_subparsers(dest='tool', required=True, metavar='工具')
    for tool in studio_mcp.TOOLS:
        schema = tool['inputSchema']
        c = tools.add_parser(tool['name'], aliases=[tool['name'].replace('_', '-')] if '_' in tool['name'] else [], help=tool['title'], description=tool['description'].replace('%', '%%'))
        for name, spec in schema['properties'].items():
            text = (spec.get('description') or '').replace('%', '%%')
            if name == 'mod':
                c.add_argument('mod', help=text)
            else:
                c.add_argument('--' + name.replace('_', '-'), dest='a_' + name, required=name in schema.get('required', []), help=text)
    return p


def _value(text):
    """The tools turn text into what they need themselves; only files and stdin are read here."""
    return sys.stdin.read() if text == '-' else Path(text[1:]).expanduser().read_text(encoding='utf-8') if text.startswith('@') and len(text) > 1 else text


def main(argv=None):
    studio_mcp.alone()
    options = parser().parse_args(argv)
    # Library code may print diagnostics; keep stdout for the JSON result only.
    real_stdout, sys.stdout = sys.stdout, sys.stderr
    try:
        given = {k[2:]: _value(v) for k, v in vars(options).items() if k.startswith('a_') and v is not None}
        if 'mod' in vars(options):
            given['mod'] = options.mod
        answer = studio_mcp.Handler(options).handle({'method': 'tools/call', 'params': {'name': options.tool.replace('-', '_'), 'arguments': given}})
        words = '\n'.join(c['text'] for c in answer['content'] if c['type'] == 'text')
        note = {'note': '图片只提供给通过 MCP 连接的程序，命令行只输出文字。'} if any(c['type'] == 'image' for c in answer['content']) else {}
        result = answer['structuredContent'] if 'structuredContent' in answer else {'error': words} if answer['isError'] else {'text': words, **note}
        if set(result) == {'items'} and isinstance(result['items'], list) and options.tool.replace('-', '_') == 'list_mods':
            result = result['items']
    except (OSError, UnicodeError) as error:
        answer, result = {'isError': True}, {'error': f'无法读取{" " + str(error.filename) if getattr(error, "filename", None) else "文件"}：{wording.why(error)}。'}
    finally:
        sys.stdout = real_stdout
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=None if options.compact else 2))
    return 1 if answer['isError'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
