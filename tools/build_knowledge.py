"""Pack tools/knowledge/*.md into standalone/ai-knowledge.json, the assistant's handbook.

Each topic is one Markdown file that starts with two comments: what it is about, and the words that lead to it. What stands
between <!-- 要点 --> and <!-- 要点完 --> is also kept by itself: the part that is handed over before anything is written.
<!-- 守则与指令 --> stands for what the director in the editor is told (RULES of assistant_eyes.py), so that everybody directs by the same text.
人物.md holds one card per person (## 名字). The assistant never gets the whole file: assistant_rules.py hands out single topics when
they are needed. Run this after editing a topic; tests check that the packed file is up to date.
"""
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE, TARGET = ROOT / 'tools/knowledge', ROOT / 'standalone/ai-knowledge.json'


def orders():
    """The rules of the director and the orders there are, one heading further down."""
    tree = ast.parse((ROOT / 'standalone/assistant_eyes.py').read_text(encoding='utf-8'))
    text = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'RULES')
    return re.sub('(?m)^# ', '### ', text[text.index('# 舞台'):])


def pack():
    topics, people = {}, {}
    for path in sorted(SOURCE.glob('*.md')):
        text = path.read_text(encoding='utf-8').replace('<!-- 守则与指令 -->', orders()).strip() + '\n'
        if path.stem == '人物':
            for card in re.split(r'(?m)^## ', text)[1:]:
                name, _, body = card.partition('\n')
                name = name.strip()
                other = re.search(r'(?m)^别名：(.*)$', body)
                names = [n for n in re.split(r'[、，,/]\s*', re.sub(r'（[^）]*）', '', other[1])) if n and n not in ('无', name) and len(n) > 1] if other else []
                people[name] = {'names': names, 'text': body.strip()}
            continue
        about, words = (re.search(rf'<!-- {k}：(.*?) -->', text) for k in ('关于', '关键词'))
        bare, brief = lambda part: re.sub(r'<!--.*?-->\n?', '', part).strip(), re.search(r'<!-- 要点 -->(.*?)<!-- 要点完 -->', text, re.S)
        topics[path.stem] = {'about': about[1] if about else '', 'words': words[1] if words else '', 'text': bare(text), **({'brief': bare(brief[1])} if brief else {})}
    return json.dumps({'topics': topics, 'people': people}, ensure_ascii=False, indent=1) + '\n'


if __name__ == '__main__':
    packed = pack()
    if '--check' in sys.argv:
        sys.exit(0 if TARGET.is_file() and TARGET.read_text(encoding='utf-8') == packed else 'standalone/ai-knowledge.json is out of date: run tools/build_knowledge.py')
    TARGET.write_text(packed, encoding='utf-8')
    print(TARGET.name, len(packed))
