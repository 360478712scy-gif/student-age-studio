"""Pack tools/knowledge/*.md into standalone/ai-knowledge.json, the assistant's handbook.

Each topic is one Markdown file that starts with two comments: what it is about, and the words that lead to it. 人物.md holds
one card per person (## 名字). The assistant never gets the whole file: assistant_rules.py hands out single topics when
they are needed. Run this after editing a topic; tests check that the packed file is up to date.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE, TARGET = ROOT / 'tools/knowledge', ROOT / 'standalone/ai-knowledge.json'


def pack():
    topics, people = {}, {}
    for path in sorted(SOURCE.glob('*.md')):
        text = path.read_text(encoding='utf-8').strip() + '\n'
        if path.stem == '人物':
            for card in re.split(r'(?m)^## ', text)[1:]:
                name, _, body = card.partition('\n')
                name = name.strip()
                other = re.search(r'(?m)^别名：(.*)$', body)
                names = [n for n in re.split(r'[、，,/]\s*', re.sub(r'（[^）]*）', '', other[1])) if n and n not in ('无', name) and len(n) > 1] if other else []
                people[name] = {'names': names, 'text': body.strip()}
            continue
        about, words = (re.search(rf'<!-- {k}：(.*?) -->', text) for k in ('关于', '关键词'))
        topics[path.stem] = {'about': about[1] if about else '', 'words': words[1] if words else '', 'text': re.sub(r'<!--.*?-->\n?', '', text).strip()}
    return json.dumps({'topics': topics, 'people': people}, ensure_ascii=False, indent=1) + '\n'


if __name__ == '__main__':
    packed = pack()
    if '--check' in sys.argv:
        sys.exit(0 if TARGET.is_file() and TARGET.read_text(encoding='utf-8') == packed else 'standalone/ai-knowledge.json is out of date: run tools/build_knowledge.py')
    TARGET.write_text(packed, encoding='utf-8')
    print(TARGET.name, len(packed))
