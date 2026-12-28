#!/usr/bin/env python3
"""Runs the tests that belong to what has changed since BASE; what is unchanged is not tested again.

    python tools/affected_tests.py BASE [--list] [--all]

A test belongs to a changed file when it names it. Interface files also bring the walk through all pages along."""
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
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


CLASSES = """import json, sys, unittest
found = {}
def walk(some, name):
    for t in some:
        if isinstance(t, unittest.TestSuite):
            walk(t, name)
        else:
            found[name][type(t).__name__] = found[name].get(type(t).__name__, 0) + 1
for name in sys.argv[1:]:
    found[name] = {}
    walk(unittest.TestLoader().discover('standalone/tests', pattern=name), name)
sys.stdout.write('\\n' + json.dumps(found))"""
OWN = {'STUDIO_USER_DATA_ROOT': 'User', 'STUDIO_CACHE_ROOT': 'Cache', 'STUDIO_BACKUP_ROOT': 'Backups'}


def unittests(name, group=None, env=None):
    """(whether all is fine, what was said) for a file of tests, or one class of it."""
    try:
        ran = subprocess.run([sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'standalone/tests', '-p', name, *(['-k', f'*.{group}.*'] if group else [])], cwd=ROOT, env=env, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=1200)
        return ran.returncode == 0, (ran.stdout + ran.stderr).strip()
    except subprocess.TimeoutExpired:
        return False, '20 分钟内没有结束'


def python_tests(names):
    """The names of what has failed. Every class in a process and with folders of its own, as many at a time as there are processors. Whatever fails next to so many others is run once more by
    itself, and only that counts: a busy machine must not hold up a release."""
    listed = subprocess.run([sys.executable, '-B', '-c', CLASSES, *names], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', errors='replace')
    try:
        found = json.loads(listed.stdout.rsplit('\n', 1)[-1])
    except ValueError:
        found = {}
    jobs = []
    for name in names:
        groups = found.get(name) or {}
        whole = not groups or any(g.startswith('_') for g in groups)  # a file that cannot be read says so itself
        jobs += [(sum(groups.values()), name, None)] if whole else [(n, name, g) for g, n in groups.items()]

    def one(job):
        start = time.time()
        with tempfile.TemporaryDirectory(prefix='studio-tests-', ignore_cleanup_errors=True) as own:
            for folder in OWN.values():
                (Path(own) / folder).mkdir()
            return job, *unittests(*job[1:], {**os.environ, **{k: str(Path(own) / v) for k, v in OWN.items()}}), time.time() - start
    again = []
    with ThreadPoolExecutor(os.cpu_count() or 2) as pool:
        for done in as_completed([pool.submit(one, job) for job in sorted(jobs, key=lambda j: -j[0])]):
            (count, name, group), fine, said, took = done.result()
            print(f'{"✓" if fine else "✗"} {name}{" " + group if group else ""}  {count} 项  {took:.1f} s', flush=True)
            if not fine:
                again.append((name, group))
                print('\n'.join(said.split('\n')[-40:]), flush=True)
    failed = []
    for name, group in again:
        fine, said = unittests(name, group)
        print(f'{"✓ 单独运行后通过" if fine else "✗ 单独运行仍未通过"}：{name}{" " + group if group else ""}' + ('' if fine else '\n' + '\n'.join(said.split('\n')[-60:])), flush=True)
        failed += [] if fine else [f'{name} {group or ""}'.strip()]
    print(f'Python：{sum(j[0] for j in jobs)} 项，' + (f'{len(failed)} 组未通过：{"、".join(failed)}' if failed else '全部通过'), flush=True)
    return failed


def main():
    sys.stdout.reconfigure(encoding='utf-8')  # the console of a Windows build machine knows no Chinese
    if len(sys.argv) < 2 or {'-h', '--help'} & set(sys.argv):
        print(__doc__)
        return 0
    files = None if '--all' in sys.argv else changed(sys.argv[1])
    chosen = None if files is None else select(files)
    python = sorted(p.name for p in (ROOT / 'standalone/tests').glob('test_*.py')) if chosen is None else [t for t in chosen if t.endswith('.py')]
    node = [] if chosen is None else [t[:-4] for t in chosen if t.endswith('.cjs')]
    print('全部测试' if chosen is None else f'{len(files)} 个文件有改动，运行 {len(chosen)} 个相关测试：' + '、'.join(chosen), flush=True)
    if '--list' in sys.argv:
        return 0
    code = bool(python and python_tests(python))
    if chosen is None or node:
        code |= subprocess.run(['node', 'standalone/tests/run.cjs', *node], cwd=ROOT).returncode
    return 1 if code else 0


if __name__ == '__main__':
    raise SystemExit(main())
