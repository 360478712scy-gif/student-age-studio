"""What other AI programs are told: how to connect (the install prompt) and how to work (the guide).

Both are made from the tool list and the handbook, so they cannot fall behind. The repository's copies are written with
    python3 standalone/ai_guide.py --write
"""
import json
import os
import re
import sys
from pathlib import Path


EXAMPLE = [  # a weaker program writes what it is shown: what 你 is busy with and gets wrong, short lines beside long ones, two different things to do, everybody there from the first line, effects on lines, only faces somebody has, the narrator last
    {'speaker': '旁白', 'text': '轮到你值日，你拎着两袋垃圾下楼，只想赶在门卫室关门前去拿表哥寄来的漫画，没想到肖清雅还站在走廊里，一看见你就低头去翻书包。', 'background': 202172, 'cast': {'主角': '右', '肖清雅': '中'}, 'mood': '暧昧心动／日常闲聊'},
    {'speaker': '肖清雅', 'text': '（小声）那个……你今天，要一个人回家吗？', 'expression': '害羞'},
    {'speaker': '主角', 'text': '（举起垃圾袋）还有它们俩呢！你怎么还没走，不会是作业本又锁在教室里了吧？'},
    {'speaker': '旁白', 'text': '你回头看了看，走廊里没有别人，这才反应过来她是在等你。你决定：', 'options': [
        {'text': '分她一袋垃圾', 'lines': [{'speaker': '肖清雅', 'text': '啊？我、我等了你半个小时，你就让我干这个！', 'expression': '惊讶'},
                                     {'speaker': '旁白', 'text': '她嘴上抱怨，还是挑了轻的那一袋，小跑两步跟上来，说漫画得让她先看。', 'effect': [[20, 1, 105, 5]]}]},
        {'text': '先跑去门卫室', 'lines': [{'speaker': '主角', 'text': '帮我看着垃圾，我马上回来！'},
                                     {'speaker': '旁白', 'text': '等你抱着包裹跑回来，她正蹲在垃圾袋旁边，一脸的哭笑不得。'}]}]},
    {'speaker': '旁白', 'text': '你们一路抢着翻那本漫画，差点走过了路口。到了家你才想起来，还没问她到底为什么等你。', 'background': 204032, 'cast': {'主角': '中', '肖清雅': '中'}}]


def guide():
    """The whole text for people who hand it to an AI, and for AIs without the server's own instructions."""
    import assistant_rules
    import studio_mcp
    topics = assistant_rules.topic()['topics']
    lines = ['# 拾光工坊 AI 使用说明', '',
             '本说明供通过 MCP 或命令行操作“拾光工坊 · 学生时代模组编辑器”的 AI 助手阅读。接入方法见 [AI安装MCP提示词.md](AI安装MCP提示词.md)。编辑器内置的 AI 助手使用同一套工具，无需接入。', '',
             '## 工作方式', '', *studio_mcp.INSTRUCTIONS.split('\n')[1:], '',
             '补充说明：', '',
             '- 订阅的模组只读。需要修改时，先用 `create_mod` 的 `copy_from` 复制一份。',
             '- 每次写入之前，编辑器都会自动备份受影响的文件。',
             '- 返回 `code: "conflict"` 表示模组刚被编辑器或其他程序修改，重新读取后再提交一次即可。',
             '- 编辑器窗口打开时也可以使用，窗口会自动显示新的内容；作者正在输入、尚未保存的内容不会被覆盖。',
             '- 演出在写入时只打好初稿。文字定稿后用 `play_event` 写 `pictures: true` 取得分镜，对照文字逐句看，再把指令写进 `suggest_staging` 的 `orders`，例如 `["[16] 主角 站到 麦彦华 右侧"]`；写入后返回改过的几句与现在的画面。模型不能看图时不写 `pictures`，照 `places` 中的坐标与朝向导演。守则与全部指令见专题“演出”。', '',
             '## 一句对话的写法', '', re.sub('；(?=(?:enter|background|music|paper|options)\\b)', '；\n\n', studio_mcp.LINES['description']), '',
             '```json', '[', *[' ' + json.dumps(line, ensure_ascii=False) + ',' for line in EXAMPLE[:-1]], ' ' + json.dumps(EXAMPLE[-1], ensure_ascii=False), ']', '```', '',
             '站位、登场、表情与动作不必写全，写入时由工具打好初稿；换背景会让所有人退场。`mood` 写每场的“情绪／场面”，写入时按它配乐。效果写在台词上，不写在选项上；表情只写此人真正有的，配角只有一张立绘，不写表情。整章用 `script` 写更省，见专题“剧本格式”。', '',
             '## 资料库', '', '调用 `read_guide` 并写 `topic` 查看：', '', *[f'- **{k}**：{v}' for k, v in topics.items()], '',
             '## 工具一览', '', '| 工具 | 用途 |', '|---|---|']
    lines += [f"| `{t['name']}` | {t['title']}。" + t['description'].replace('\n', ' ').replace('|', '\\|') + ' |' for t in studio_mcp.TOOLS]
    lines += ['', '## 命令行', '', '不支持 MCP 的程序可以用命令行调用同样的工具，输出为 JSON，图片除外：', '', '```', 'python standalone/studio_cli.py list_mods', 'python standalone/studio_cli.py get_event 我的模组 --event 1234567', 'python standalone/studio_cli.py add_lines 我的模组 --event 1234567 --lines @lines.json', '```', '',
              '参数与上表的工具相同。数组与对象写 JSON，也可以写 `@文件名` 或 `-`（从标准输入读取）。', '']
    return '\n'.join(lines)


def launch_commands(web_root):
    """Commands that start the CLI and MCP server with this installation's own runtime.

    Installed clients go through their stable launcher, which picks the current update, so the
    command survives editor updates. A source checkout runs the scripts directly."""
    web_root = Path(web_root).resolve()
    managed = os.environ.get('STUDIO_UPDATE_MANAGED') == '1'
    env = {'STUDIO_UPDATE_MANAGED': '1'} if managed else {}
    if getattr(sys, 'frozen', False):  # Windows client engine
        base = [sys.executable, '--server-only']
    elif managed:  # Mac client: bundled Python + the app's own update bootstrap
        env['PYTHONNOUSERSITE'] = '1'
        base = [sys.executable, '-B', str(Path(os.environ.get('STUDIO_BASE_WEB') or web_root) / 'update_bootstrap.py')]
    else:
        base = None
    mcp = base + ['--mcp'] if base else [sys.executable, '-B', str(web_root / 'studio_mcp.py')]
    cli = base + ['--cli'] if base else [sys.executable, '-B', str(web_root / 'studio_cli.py')]

    def shell(parts):
        return ' '.join(f'"{p}"' if (' ' in p or not p) else p for p in parts)
    env_flags = ''.join(f' -e {k}={v}' for k, v in env.items())
    codex = '[mcp_servers.student-age-studio]\ncommand = ' + json.dumps(mcp[0]) + '\nargs = ' + json.dumps(mcp[1:], ensure_ascii=False) + '\ntool_timeout_sec = 600'  # by itself it gives up after a minute, while several chapters in a large mod are still being written and staged
    if env:
        codex += '\nenv = { ' + ', '.join(f'{k} = {json.dumps(v)}' for k, v in env.items()) + ' }'
    server = {'command': mcp[0], 'args': mcp[1:], **({'env': env} if env else {})}
    env_prefix = (' '.join(f'{k}={v}' for k, v in env.items()) + ' ') if env and os.name != 'nt' else ''
    if os.name == 'nt':  # agents on Windows usually run PowerShell; cmd needs its own form
        check = ''.join(f"$env:{k}='{v}'; " for k, v in env.items()) + '& ' + shell(mcp + ['--check'])
        check_cmd = ''.join(f'set {k}={v}&& ' for k, v in env.items()) + shell(mcp + ['--check'])
    else:
        check = check_cmd = env_prefix + shell(mcp + ['--check'])
    result = {'mcp': mcp, 'cli': cli, 'env': env,
              'claudeCode': 'claude mcp add student-age-studio' + env_flags + ' -- ' + shell(mcp),
              'codex': codex, 'json': {'mcpServers': {'student-age-studio': server}},
              'cliExample': env_prefix + shell(cli) + ' list_mods', 'check': check, 'checkCmd': check_cmd}
    result['prompt'] = install_prompt(result)
    result['promptFile'] = bool(getattr(sys, 'frozen', False) and os.name == 'nt')
    return result


def install_prompt(c):
    """Step-by-step instructions an AI agent can follow to connect itself, with this computer's exact commands."""
    server = c['json']['mcpServers']['student-age-studio']
    yaml_env = ''.join(f"\n        env: {{ {k}: '{v}' }}" for k, v in c['env'].items())
    yaml = ("- insert:\n    - id: student-age-studio-mcp\n      name: '@deepseek-ai/dsh-mcp-client'\n      config:\n        transport: stdio\n"
            f"        serverName: student-age-studio\n        command: {json.dumps(server['command'], ensure_ascii=False)}\n"
            f"        args: {json.dumps(server['args'], ensure_ascii=False)}{yaml_env}\n        toolCallTimeoutMs: 120000")
    return f"""# 给 AI 助手：接入「拾光工坊」MCP（学生时代模组编辑器）

请为用户接入拾光工坊的 MCP 服务。下面的命令和配置已经按这台电脑生成好，直接照做即可，一般两分钟内完成。

## 不要做
- 不要安装 Python、pip、Node 包，不要克隆仓库，也不要自己编写 MCP 服务：编辑器已经自带，下面的命令就是它。
- 不要改动命令路径和参数，不要去掉环境变量（如果有）。
- 不要用 npx、uvx、docker 或 HTTP/SSE 方式，它是 stdio 服务。
- 第 1 步失败时，不要换别的方法反复尝试，把报错原文告诉用户即可。

## 第 1 步：确认服务能启动
在终端运行下面这条命令，几秒内会输出一段 JSON 并自动退出：

{c['check']}
{'''
（上面是 PowerShell 写法；如果终端是 cmd，用这一条：）
''' + c['checkCmd'] + '''
''' if c['checkCmd'] != c['check'] else ''}
输出里有 "ok": true 就说明服务正常。

## 第 2 步：写进你所在客户端的 MCP 配置
- 服务名：student-age-studio
- 方式：stdio
- 命令：{server['command']}
- 参数：{json.dumps(server['args'], ensure_ascii=False)}
- 环境变量：{json.dumps(c['env'], ensure_ascii=False) if c['env'] else '无'}

按你自己是哪个客户端，只做其中一种：

**Claude Code**：在终端运行
{c['claudeCode']}

**Codex**：追加到 ~/.codex/config.toml 末尾
{c['codex']}

**Cursor、Claude 桌面版、Cline、Roo Code、Windsurf、Cherry Studio、Gemini CLI 等使用 mcpServers 的客户端**：把下面的 JSON 合并进客户端的 MCP 配置文件（已有 mcpServers 时只加入 student-age-studio 这一项，不要覆盖其他服务）。Windows 路径里的反斜杠已经转义好，请原样复制：
{json.dumps(c['json'], ensure_ascii=False, indent=2)}

常见配置文件位置：Cursor 为 ~/.cursor/mcp.json；Claude 桌面版为「设置 → 开发者 → 编辑配置」打开的 claude_desktop_config.json；Gemini CLI 为 ~/.gemini/settings.json；Cline、Roo Code、Cherry Studio 在各自的 MCP 设置界面中编辑。

**DeepSeek 桌面版（DSH）**：编辑 DSH 数据目录下的 harness/profiles/web/cordis.patch.yml（Mac 为 ~/Library/Application Support/dsh-desktop/，Windows 为 %APPDATA%\\dsh-desktop\\）。文件里只有 [] 时整行替换为下面内容；已有其他条目时把这一项加进列表：
{yaml}

## 第 3 步：重启客户端并验证
重启或重新加载客户端后，调用 student-age-studio 的 list_mods 工具，能看到模组列表就完成了。告诉用户：已接入，可以让你读写模组剧情了。

## 之后怎么用
服务连接后会带使用说明。先调用 list_mods 找到模组，再用 mod_overview 与 get_event 了解现状，然后修改。不确定写法时调用 read_guide。删除内容前必须征得用户同意。
"""


def write_install_prompt(directory, web_root):
    """Keep an up-to-date install prompt and guide next to the installed client, for users to hand to their AI."""
    written = None
    for name, text in (('AI安装MCP提示词.txt', launch_commands(web_root)['prompt']), ('AI使用说明.md', guide())):
        try:
            target = Path(directory) / name
            data = text.replace('\n', '\r\n' if sys.platform == 'win32' else '\n').encode('utf-8-sig')
            if not target.exists() or target.read_bytes() != data:
                target.write_bytes(data)
            written = written or target
        except OSError:
            pass
    return written


if __name__ == '__main__':
    if '--write' in sys.argv:
        (Path(__file__).resolve().parent.parent / 'AI使用说明.md').write_text(guide(), encoding='utf-8')
    else:
        print(guide())
