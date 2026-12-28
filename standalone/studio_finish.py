"""What needs no writer. As soon as an event has been written from a script the program brings its people on and off the stage, gives them faces and
movements, a first picture and the music of the moods the script names, puts right whatever the review finds that is only a matter of what is seen, and
tries every way through. What is left afterwards needs somebody who knows the story.

  create, add    create_events and add_lines with everything that follows from them
  lay            one event, or only some lines of it
  moods, beat    the signs 【气氛：…】 of a script, and what one of them means for score_event

What somebody has staged stays. Short events, drafts and events with staging="manual" are left as they were written.
"""
import itertools
import json
import re
import sys
import traceback
from contextlib import contextmanager

import mod_advice
import scoring
import studio_craft
import studio_stage
from plain import clone
from studio_agent import AgentError, choices

LEAST, ROUNDS, CALLS, WAYS = 8, 2, 24, 12  # lines from which on an event is staged by itself; how often the review is asked, and so many calls each time; ways through that are tried
SEEN = {'talk_id', 'background', 'cast', 'enter', 'exit', 'expression', 'expressions', 'actions', 'highlights', 'screen'}
USUAL = {'平淡': 1, '轻松日常': 2, '搞笑': 2, '温柔深情': 4, '沉重哀痛': 4, '紧张对抗': 4, '振奋热血': 4}  # how strong a mood is when the script does not say; 3 for the others


def moods(author, e):
    """Takes the moods out of the lines of an event: [(which line in the order they are written, the words of the sign)]."""
    flat = author._flat(e['lines']) if isinstance(e.get('lines'), list) and all(isinstance(s, dict) for s in e['lines']) else []
    return [(n, str(s.pop('mood'))) for n, s in enumerate(flat) if isinstance(s, dict) and 'mood' in s]


def quiet(value):
    """The arguments of a tool that knows nothing of moods, without them."""
    if isinstance(value, dict):
        return {k: quiet(v) for k, v in value.items() if not (k == 'mood' and 'text' in value)}
    return [quiet(v) for v in value] if isinstance(value, list) else value


def beat(words, line):
    """“低落难过／独处心事／4” as score_event takes it, from this line on. A word nobody knows says nothing."""
    said = [w for w in re.split(r'[\s／/｜|，,、；;]+', str(words)) if w]
    known = lambda some: [k for w in said if len(w) > 1 for k in some if w == k or w in k or k in w]
    felt, scene = known(scoring.data()['moods'])[:2] or ['平淡'], known(scoring.data()['scenes'])[:2] or ['日常闲聊']
    return {'from': line, 'mood': felt, 'scene': scene, 'strength': next((int(w) for w in said if w in '12345'), USUAL.get(felt[0], 3))}


def ready(finding):
    """The calls in a finding of review_event that only touch what is seen and need nobody's judgement: a face may be taken back, or given another picture
    where somebody does not have the one that was written, but which feeling it is nobody can tell from here."""
    fix, plain = str(finding.get('fix') or ''), ('无', '默认', None)
    out = [{k: v for k, v in x.items() if k != 'text'} for x in finding.get('lines') or []]
    for m in re.finditer(r'edit_line (?=\{)', fix):
        try:
            out.append(json.JSONDecoder().raw_decode(fix[m.end():])[0])
        except ValueError:
            continue
    chosen = lambda x: any(v not in plain for v in (x.get('expression'), *(x.get('expressions') or {}).values()))
    return [x for x in out if isinstance(x.get('talk_id'), int) and len(x) > 1 and set(x) <= SEEN and (not chosen(x) or '的画面，显示的是默认' in finding['problem'])]


def ways(author, doc, event):
    """The choices to be made on every way through an event, the first dozen of them."""
    asks = [len([o for o in choices(doc['talks'][str(t)]) if str(o) in doc['options']]) for t in author._chain(doc, event)]
    return [list(way) for way in itertools.islice(itertools.product(*(range(n) for n in asks if n > 1)), WAYS)]


def lay(author, mod, event, beats=(), only=None):
    """One event, or of an event that was there already `only` the lines that are new. ([findings that need a writer], [what a player stumbles over])."""
    return _laid(author, mod, event, beats, only)[:2]


def _laid(author, mod, event, beats=(), only=None):
    look = lambda: [f for f in studio_craft.review(author, mod, event=event).get('problems') or [] if not f['where'].endswith('的文字')]  # of words nothing is said here

    def mend(found, fits=lambda given: True):
        """Carries out what is ready in these findings, and says whether there was anything."""
        todo = [x for f in found for x in ready(f) if (only is None or x['talk_id'] in only) and fits(x)][:CALLS]
        for given in todo:
            try:
                author.edit_line(mod, **given)
            except AgentError:  # what was put right before has changed the line
                continue
        return bool(todo)
    doc = author._load(mod)[1]
    if any((doc['talks'][str(t)].get('screenEffect') or [0])[0] == 4007 for t in author._chain(doc, event)):  # as long as somebody is on the telephone nobody else is staged
        mend(look(), lambda given: 'screen' in given)
    done = studio_craft.suggest(author, mod, event=event, apply=True, fresh=True, only=only)
    scored, found = author.score_event(mod, event, beats) if beats else {}, look()
    for _ in range(ROUNDS):
        if not mend(found):
            break
        found = look()
    played = [studio_stage.play(author, mod, event, picks=way) for way in ways(author, author._load(mod)[1], event)]
    return ([f for f in found if not ready(f)], list(dict.fromkeys(problem for p in played for problem in p['problems'])),
            {'opened': bool(done.get('opens')), 'scored': bool(scored.get('music')) and not scored.get('kept'), 'ways': len({tuple(line['id'] for line in p['lines']) for p in played})})


@contextmanager
def _quietly(author):
    """create_events and add_lines look for what is missing as soon as they have saved. Here that is asked for once, when the staging is done, by whoever answers."""
    author._unfinished = lambda *_, **__: {}
    try:
        yield
    finally:
        author.__dict__.pop('_unfinished', None)


def create(author, mod, events, storyline=None, step=lambda run: run()):
    """create_events and everything that follows from it. `step` carries out one part that writes: in between nobody is kept waiting. The answer is the one of
    create_events, without `unfinished` and `next`, with `left` {event: findings}, `stumbles` {event: sentences} and `staged`, one sentence about what was done."""
    events = clone(events)
    signs = [moods(author, e) if isinstance(e, dict) else [] for e in events] if isinstance(events, list) else []

    def write():
        with _quietly(author):
            return author.create_events(mod, events, storyline=storyline)
    done = step(write)
    some = [(made['id'], [beat(words, made['lineIds'][n]) for n, words in found if n < len(made['lineIds'])], None)
            for e, found, made in zip(events, signs, done.get('events') or ()) if e.get('lines') and e.get('state') != '草稿' and e.get('staging') != 'manual' and len(made.get('lineIds') or ()) >= LEAST]
    return {**done, **_finished(author, mod, some, step)}


def add(author, mod, step=lambda run: run(), **given):
    """add_lines, the new lines staged like those of a new event."""
    given = quiet(clone(given))

    def write():
        with _quietly(author):
            done = author.add_lines(mod, **given)
        event, lines = done.get('eventId'), set(done.get('lineIds') or ())
        if given.get('move') is not None or not event or len(lines) < 3:
            return done, []
        project, doc = author._load(mod)
        draft = (author._side(project['id'], 'EventNoteCfg').get(str(event)) or {}).get('state') == 'draft'
        return done, [] if draft or len(author._chain(doc, event)) < LEAST else [(event, [], lines)]
    done, some = step(write)
    return {**done, **_finished(author, mod, some, step)}


def _finished(author, mod, some, step):
    left, stumbles, did, failed = {}, {}, [], []
    for event, beats, only in some:
        def run(event=event, beats=beats, only=only):
            return _laid(author, mod, event, beats, only)
        run.event = event  # for whoever tells the author what is being done
        try:
            left[event], stumbles[event], what = step(run)
            did.append(what)
        except Exception as error:  # the lines are written: whatever goes wrong from here on is no reason to say otherwise
            if not isinstance(error, AgentError):
                traceback.print_exc(file=sys.stderr)
            left[event], stumbles[event] = [{'where': '演出', 'problem': '演出没有编排完' + (f'：{error.message}' if isinstance(error, AgentError) else '。'), 'fix': mod_advice.call('suggest_staging', event=event, apply=True)}], []
            failed.append(event)
    return {'left': left, 'stumbles': stumbles, **({'staged': _told(did, len(failed))} if did else {})}


def _told(did, failed):
    """What was laid on, in one sentence, and what therefore need not be done."""
    parts, count = ['站位、表情与动作', *(['开场背景'] if any(d['opened'] for d in did) else []), *(['音乐'] if any(d['scored'] for d in did) else [])], sum(d['ways'] for d in did)
    return (f'{len(did)} 个事件的' if len(did) > 1 or failed else '') + ('、'.join(parts[:-1]) + '和' if len(parts) > 1 else '') + parts[-1] + f'已按原版习惯编排，{f"{count} 种走法都" if count > 1 else ""}试播过。' + \
        '不必再用 suggest_staging、play_event' + (' 与 score_event' if any(d['scored'] for d in did) else '') + '；要求不同的演出时用 edit_line 改。'
