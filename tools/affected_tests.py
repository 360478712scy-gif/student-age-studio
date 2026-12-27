#!/usr/bin/env python3
"""Runs the tests that belong to what has changed since BASE; what is unchanged is not tested again.

    python tools/affected_tests.py BASE [--list] [--all]

A test belongs to a changed file when it names it. Interface files also bring the walk through all pages along."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WALK = {'editor-flow.cjs', 'no-reset.cjs'}  # every page opened, written on and saved
ALWAYS = {'test_app_updates.py', 'test_packaging.py'}  # quick, and what an update stands on


def git(*words):
    return subprocess.run(['git', '-c', 'core.quotepath=off', *words], cwd=ROOT, capture_output=True, text=True, encoding='utf-8')


def changed(base):
    known = git('rev-parse', '--verify', '--quiet', base + '^{commit}').returncode == 0
    base = base if known else git('merge-base', 'origin/main', 'HEAD').stdout.strip()  # a branch that is new
    found = git('diff', '--name-only', base, 'HEAD') if base else None
    return None if not found or found.returncode else [n for n in found.stdout.splitlines() if n]


def select(files):
    tests = {p.name: p for folder in ('standalone/tests', 'qa/tests') for p in (ROOT / folder).iterdir() if p.name.startswith('test_') and p.suffix == '.py' or p.suffix == '.cjs' and p.name not in ('run.cjs', 'app-parts.cjs', 'editor-server.cjs')}
    words = {name: p.read_text(encoding='utf-8') for name, p in tests.items()}
    chosen = set(ALWAYS)
    for path in map(Path, files):
        if path.name in tests:
            chosen.add(path.name)
        elif path.parts[0] in ('standalone', 'tools', 'desktop') and 'tests' not in path.parts:
            name = re.compile(r'\b' + re.escape(path.stem) + (r'\b' if path.suffix == '.py' else re.escape(path.suffix) + r'\b'))
            chosen |= {t for t, text in words.items() if name.search(text)}
            if path.suffix in ('.js', '.css', '.html') and path.parts[0] == 'standalone':
                chosen |= WALK
    return sorted(chosen & set(tests))


def main():
    sys.stdout.reconfigure(encoding='utf-8')  # the console of a Windows build machine knows no Chinese
    if len(sys.argv) < 2 or {'-h', '--help'} & set(sys.argv):
        print(__doc__)
        return 0
    files = None if '--all' in sys.argv else changed(sys.argv[1])
    chosen = None if files is None else select(files)
    python = ['test_*.py'] if chosen is None else [t for t in chosen if t.endswith('.py')]
    node = [] if chosen is None else [t[:-4] for t in chosen if t.endswith('.cjs')]
    print('全部测试' if chosen is None else f'{len(files)} 个文件有改动，运行 {len(chosen)} 个相关测试：' + '、'.join(chosen), flush=True)
    if '--list' in sys.argv:
        return 0
    code = 0
    for pattern in python:
        code |= subprocess.run([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'standalone/tests', '-p', pattern], cwd=ROOT).returncode
    if chosen is None or node:
        code |= subprocess.run(['node', 'standalone/tests/run.cjs', *node], cwd=ROOT).returncode
    return 1 if code else 0


if __name__ == '__main__':
    raise SystemExit(main())
