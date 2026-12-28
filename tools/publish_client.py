#!/usr/bin/env python3
"""Puts clients on the page of their version on GitHub.

    python tools/publish_client.py release/StudentAgeStudio-….zip …

Windows and Mac each come when they are ready. The page lists what is there by then, and says so when the Mac client of the version is still to come."""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'standalone'))
from error_logs import APP_VERSION, display_version  # noqa: E402


def gh(*words, needed=True):
    done = subprocess.run(['gh', *map(str, words)], cwd=ROOT, capture_output=True, text=True, encoding='utf-8')
    if needed and done.returncode:
        raise SystemExit(f'gh {" ".join(map(str, words[:3]))}: {done.stderr.strip()}')
    return done.stdout if needed else not done.returncode


def page(version, tag, repo, there, platforms):
    """The words of the page. `there`: the names of the files on it, `platforms`: those the version is made for."""
    base = f'https://github.com/{repo}/releases/download/{tag}/'
    windows, mac = f'StudentAgeStudio-Windows-x64-{version}.zip', f'StudentAgeStudio-Mac-arm64-{version}.zip'
    downloads = []
    if windows in there:
        downloads.append(f'- **[Windows 64 位客户端]({base}{windows})**：完整解压后打开“拾光工坊.exe”。需要 WebView2 Runtime，多数系统已自带。')
    if mac in there:
        downloads.append(f'- **[Mac Apple Silicon 客户端（M1/M2/M3/M4 等）]({base}{mac})**：macOS 14 及以上，解压后将“拾光工坊.app”拖入“应用程序”。目前未经 Apple 公证，首次打开被拦截时，在“系统设置 › 隐私与安全性”中选择“仍要打开”。')
    elif 'mac' in platforms:
        downloads.append('- Mac Apple Silicon 客户端：随后上传。')
    notes = (ROOT / 'docs/releases' / f'v{display_version(version).replace(".", "")}.md').read_text(encoding='utf-8')
    notes = re.sub(r'(?m)^#', '##', re.sub(r'\A# [^\n]*\n+', '', notes)).strip()  # the file has a title of its own; here it is one section of the page
    return '\n\n'.join(['## 下载客户端', '\n'.join(downloads),
                        '客户端自带运行环境，无需安装 Python。首次启动时自动查找游戏与模组文件夹，确认后即可使用。界面素材从本机的游戏中读取，安装包不含游戏数据。请勿解压到游戏的模组文件夹内。',
                        '## 本版更新', notes, '## 应用内更新', '启动后自动检查更新，下载完成后在“工坊设置 › 版本与反馈”中选择“保存并重启”。']) + '\n'


def main():
    tag, title = os.environ['TAG'], f'拾光工坊 {display_version(APP_VERSION)} · 完整客户端'
    if not gh('release', 'view', tag, needed=False):
        gh('release', 'create', tag, '--target', os.environ['GITHUB_SHA'], '--prerelease', '--title', title, '--notes', '正在上传客户端。')
    gh('release', 'upload', tag, *sys.argv[1:], '--clobber')
    there = [a['name'] for a in json.loads(gh('release', 'view', tag, '--json', 'assets'))['assets']]
    platforms = json.loads((ROOT / '.github/desktop-release.json').read_text(encoding='utf-8')).get('platforms', ['windows', 'mac'])
    with tempfile.TemporaryDirectory() as own:
        words = Path(own) / 'page.md'
        words.write_text(page(APP_VERSION, tag, os.environ['GITHUB_REPOSITORY'], there, platforms), encoding='utf-8')
        gh('release', 'edit', tag, '--title', title, '--notes-file', words, '--prerelease=false', '--latest')
    print(', '.join(there))


if __name__ == '__main__':
    main()
