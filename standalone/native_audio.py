"""Keep native TalkCfg.audio authoritative across editor round trips."""
from plain import clone
from collections import deque

# TalkCfg.audio of -1 starts and stops nothing: when the story closes, the season's music is back at once instead of after
# the piece has run out. It may stand on any line behind the one the last piece starts on (NewTalkView.PlayAudio).
BACK = -1


def reconcile(cues, talks):
    cues = clone(cues)
    # Unfinished, valid-JSON drafts are retained until the author completes them.
    # Reconciliation must never discard empty ranges or fail while opening them.
    if (not isinstance(cues.get('sfx', {}), dict) or not isinstance(cues.get('nativeAudio', {}), dict)
            or not isinstance(cues.get('nativeSnapshot', {}), dict) or not isinstance(cues.get('bgm', []), list)
            or any(not isinstance(g, dict) or 'audioId' not in g or not isinstance(g.get('talkIds'), list)
                   or not isinstance(g.get('loop'), bool) or not g.get('talkIds') for g in cues.get('bgm', []))):
        return cues
    snapshot = cues.get('nativeSnapshot', {})
    expected = {str(i):g['audioId'] for g in cues.get('bgm', []) for i in g.get('talkIds', [])}
    expected.update({k:v for k,v in cues.get('nativeAudio', {}).items() if k not in expected})
    for key, row in talks.items():
        actual = row.get('audio', 0)
        if actual == BACK: continue  # says what follows the story; what is heard until then stays as it was
        changed = actual != snapshot[key] if key in snapshot else actual not in (0, expected.get(key, actual))
        if not changed: continue
        # A built-in edit (including clearing music) supersedes stale Studio cues.
        cues.get('sfx', {}).pop(key, None)
        cues.get('nativeAudio', {}).pop(key, None)
        for group in cues.get('bgm', []):
            group['talkIds'] = [i for i in group.get('talkIds', []) if str(i) != key]
    cues['bgm'] = [g for g in cues.get('bgm', []) if g.get('talkIds')]
    return cues


def export(cues, previous, talks, original, audios, events=None, options=None):
    music = {str(i):g['audioId'] for g in cues['bgm'] for i in g['talkIds']}
    native = cues.setdefault('nativeAudio', {})
    managed = set(music) | set(cues['sfx']) | set(native)
    for key in managed:
        old_audio = original.get(key, {}).get('audio', 0)
        if key in previous.get('nativeSnapshot', {}) and old_audio == previous['nativeSnapshot'][key]:
            old_audio = previous.get('nativeAudio', {}).get(key, 0)
        kind = audios.get(str(old_audio), {}).get('type')
        if key in cues['sfx'] and key not in music and kind == 1:
            native.setdefault(key, old_audio)
        if key in music:
            native.pop(key, None)
            if kind == 2 and key not in cues['sfx']:
                cues['sfx'][key] = [{'audioId':old_audio,'volume':1}]
    # Native BlackBg stops music whenever this line has audio != 0.
    # Emit a range BGM only at entry/change boundaries, including branch joins.
    predecessors = {key:set() for key in talks}
    for key,row in talks.items():
        targets = list(row.get('nextTalk') or []) + list(row.get('nextTalk2') or [])
        for oid in row.get('option') or []:
            option = (options or {}).get(str(oid), {})
            targets += list(option.get('talkId') or []) + list(option.get('talkId2') or [])
        for target in targets:
            if str(target) in predecessors:predecessors[str(target)].add(key)
    roots = {str(i) for row in (events or {}).values() for i in row.get('talkId') or []}
    if events is None:roots.update(str(g['talkIds'][0]) for g in cues['bgm'] if g['talkIds'])
    # A native SFX in TalkCfg.audio also stops the music in BlackBg. Keep it in
    # the native field only when no music can arrive through any story branch.
    children = {}
    for key, parents in predecessors.items():
        for parent in parents: children.setdefault(parent, []).append(key)
    music_possible = set()
    for key, row in talks.items():
        old_value = row.get('audio', 0)
        if key in previous.get('nativeSnapshot', {}) and old_value == previous['nativeSnapshot'][key]: old_value = 0
        value = music.get(key, native.get(key, old_value))
        if value and (key in music or key in native or audios.get(str(value), {}).get('type') == 1):
            music_possible.add(key)
        if any(isinstance(e, list) and len(e) >= 3 and e[0] == 1163 and e[1] in (1, 2, 10, 20)
               for e in row.get('effect') or []):
            music_possible.add(key)
    queue = deque(music_possible)
    while queue:
        for child in children.get(queue.popleft(), []):
            if child not in music_possible: music_possible.add(child); queue.append(child)
    # Compute the music arriving through continuation lines as well as directly
    # adjacent ranges. A 0 or a gap between two ranges of the same track must not
    # turn the next range into a restart. Ambiguous joins keep an entry command.
    # A line without words is passed over in the game, music and all: the piece begins on the next one that has some.
    # (A piece with a volume or an end of its own starts by an effect, and effects do run on such a line.)
    silent = {str(i) for g in cues['bgm'] if g.get('loop', True) and g.get('volume', 1) == 1 for i in g['talkIds']
              if 'content' in talks.get(str(i), {}) and not str(talks[str(i)]['content'] or '').strip()}
    planned = {}
    for key, row in talks.items():
        if key in silent: value = 0
        elif key in music: value = music[key]
        elif key in native: value = native[key]
        elif cues['sfx'].get(key):
            first = cues['sfx'][key][0]
            value = first['audioId'] if key not in music_possible and row.get('audio', 0) != BACK and first.get('volume', 1) == 1 and not first.get('loop') else 0
        elif row.get('audio', 0) == BACK or key in previous.get('nativeSnapshot', {}) and row.get('audio', 0) == previous['nativeSnapshot'][key]: value = 0
        else: value = row.get('audio', 0)
        planned[key] = value
    signatures = {str(i): (g['audioId'], g.get('loop', True), g.get('volume', 1))
                  for g in cues['bgm'] for i in g['talkIds'] if g['audioId']}
    outgoing, dependents, waiting = {}, {}, {}
    for key, value in planned.items():
        parents = predecessors[key]
        if value:
            outgoing[key] = signatures.get(key, (value, True, 1)) if key in music or key in native or audios.get(str(value), {}).get('type') == 1 else None
        elif key in roots or not parents:
            outgoing[key] = None
        else:
            waiting[key] = len(parents)
            for parent in parents: dependents.setdefault(parent, []).append(key)
    queue = deque(outgoing)
    while queue:
        parent = queue.popleft()
        for key in dependents.get(parent, []):
            waiting[key] -= 1
            if waiting[key] == 0:
                arriving = {outgoing[p] for p in predecessors[key]}
                outgoing[key] = next(iter(arriving)) if len(arriving) == 1 else None
                queue.append(key)
    snapshot, row_back = {}, {key: row.get('audio', 0) == BACK for key, row in talks.items()}
    for key in managed | set(previous.get('nativeSnapshot', {})):
        if key not in talks: continue
        value = planned[key]
        if key in music and value:
            parents = predecessors[key]
            if key not in roots and parents and all(outgoing.get(parent) == signatures[key] for parent in parents): value = 0
        if not value and row_back[key]: value = BACK
        talks[key]['audio'] = value
        snapshot[key] = value
    cues['nativeSnapshot'] = snapshot
    return {'predecessors': predecessors, 'children': children, 'roots': roots,
            'signatures': signatures, 'outgoing': outgoing, 'musicPossible': music_possible}
