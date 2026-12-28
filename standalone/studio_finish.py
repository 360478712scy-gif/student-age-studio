"""What needs no writer. As soon as an event has been written from a script the program brings its people on and off the stage, gives them faces and
movements, a first picture and the music of the moods the script names, puts right whatever the review finds that is only a matter of what is seen, and
tries every way through. What is left afterwards needs somebody who knows the story.

  create, add    create_events and add_lines with everything that follows from them
  lay            one event, or only some lines of it
  moods, beat    the signs 【气氛：…】 of a script, and what one of them means for score_event
  scenes         who is there by the plan of the writer: `there` on the first line of a scene, names or “关伯、罗晓纯”

What somebody has staged stays. Short events, drafts and events with staging="manual" are left as they were written.
"""
import json
import re
import sys
import traceback
from contextlib import contextmanager, nullcontext

import mod_advice
import scoring
import studio_craft
import studio_lines
import studio_stage
from plain import clone
from studio_agent import ENTRY, NOTHING, AgentError, acts, choices, ids, speaker_of

LEAST, ROUNDS, CALLS, WAYS = 8, 2, 24, 12  # lines from which on an event is staged by itself; how often the review is asked, and so many calls each time; ways through that are tried at most
SEEN = {'talk_id', 'background', 'cast', 'enter', 'exit', 'expression', 'expressions', 'actions', 'highlights', 'screen'}
USUAL = {'平淡': 1, '轻松日常': 2, '搞笑': 2, '温柔深情': 4, '沉重哀痛': 4, '紧张对抗': 4, '振奋热血': 4}  # how strong a mood is when the script does not say; 3 for the others


def moods(author, e):
    """Takes the moods out of the lines of an event: [(which line in the order they are written, the words of the sign)]."""
    flat = author._flat(e['lines']) if isinstance(e.get('lines'), list) and all(isinstance(s, dict) for s in e['lines']) else []
    return [(n, str(s.pop('mood'))) for n, s in enumerate(flat) if isinstance(s, dict) and 'mood' in s]


def scenes(author, e):
    """Takes `there` out of the lines of an event, the people the plan of its writer has in the scene that begins with that line: [(which line, their names)]."""
    flat = author._flat(e['lines']) if isinstance(e.get('lines'), list) and all(isinstance(s, dict) for s in e['lines']) else []
    return [(n, s.pop('there')) for n, s in enumerate(flat) if isinstance(s, dict) and 'there' in s]


def brought(author, e):
    """The lines of an event on which the script itself brings somebody on the stage."""
    flat = author._flat(e['lines']) if isinstance(e.get('lines'), list) and all(isinstance(s, dict) for s in e['lines']) else []
    comes = lambda a: isinstance(a, list) and len(a) > 1 and (studio_stage.MOVES.get(str(a[1]).strip()) or a[1]) in ENTRY
    return [n for n, s in enumerate(flat) if s.get('enter') not in NOTHING or s.get('cast') or any(map(comes, s['actions'] if isinstance(s.get('actions'), list) else ()))]


def quiet(value):
    """The arguments of a tool that knows nothing of moods and of plans, without them."""
    if isinstance(value, dict):
        return {k: quiet(v) for k, v in value.items() if not (k in ('mood', 'there') and 'text' in value)}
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


def ways(author, doc, event, play):
    """An event played on so many ways that every option is chosen once: ([what `play`(picks) gives for each], whether there was a way to every option). A question on the way is met
    or not: which one is chosen is decided when it comes up, first what nobody has chosen yet, then what leads to a question where that is so."""
    tried, out = set(), []
    fresh = lambda t: any(o not in tried for o in choices(doc['talks'][str(t)]) if str(o) in doc['options'])

    def choose(at, options, open_):
        behind = lambda n: author._walk(doc, ids((doc['options'].get(str(options[n])) or {}).get('talkId')))
        n = next((n for n in open_ if options[n] not in tried), None)
        n = next((n for n in open_ if any(map(fresh, behind(n)))), open_[0]) if n is None else n
        tried.add(options[n])
        return n
    for _ in range(WAYS):
        before = len(tried)
        out.append(play(choose))
        if len(tried) == before or not any(map(fresh, author._chain(doc, event))):
            break
    return out, not any(map(fresh, author._chain(doc, event)))


def rehearsed(author, mod, event):
    """What play_event says of all these ways, and whether every option was reached."""
    def play(picks):
        try:
            return studio_stage.play(author, mod, event, picks=picks)
        except AgentError as error:  # what was staged stays, and so does what was found on the other ways
            return {'lines': [], 'problems': [error.message]}
    return ways(author, author._load(mod)[1], event, play)


@contextmanager
def _in_one_go(author, mod):
    """Every step on one copy of the story: what one has changed the next one finds, nothing is read again, and all of it is saved in one go at the end. To read and save a
    mod of 30,000 lines takes seconds, and a staging has a dozen steps. One within another belongs to it."""
    if '_draft' in author.__dict__:
        yield author._load(mod)[1]
        return
    whole, steps = author._draft(mod), []
    doc = whole.doc

    def undone():
        """A step that was refused half way, or only looked, leaves nothing behind."""
        for step in steps:
            for (key, ident), row in step.was.items():
                doc[key].pop(ident, None) if row is None else doc[key].update({ident: row})
            doc['branchFolders'] = step.folders_were
            if step.cues_were is not None:
                doc['audioCues'] = step.cues_were
        steps.clear()

    def draft(*_):
        undone()
        steps.append(type(whole)(whole.project, doc))
        return steps[0]

    def save(step, summary, tables=None):
        studio_lines.settle(author, step)
        if tables or step.tables or step.redirect or step.outside or any(step.moved.values()) or step.order != step.order_was:
            raise RuntimeError('a staging changes what lines carry and the music, nothing else is taken along here')
        for key, row in step.was.items():
            whole.was.setdefault(key, row)
        whole.cues_were = step.cues_were if whole.cues_were is None else whole.cues_were
        steps.clear()
        return {'saved': True, **summary}
    mine = {'_load': lambda *_: (whole.project, doc), '_draft': draft, '_save': save}
    author.__dict__.update(mine, _faults=lambda *_: None)  # what the check of the whole mod would say about a staging nobody reads
    try:
        yield doc
        undone()
        for name in mine:
            author.__dict__.pop(name)
        author._save(whole, {})
    finally:
        for name in (*mine, '_faults'):
            author.__dict__.pop(name, None)


def lay(author, mod, event, beats=(), only=None, there=None, by_hand=None):
    """One event, or of an event that was there already `only` the lines that are new. `there`: {line: names}, see `scenes`; `by_hand`: lines, see `brought`.
    ([findings that need a writer], [what a player stumbles over])."""
    return _laid(author, mod, event, beats, only, there, by_hand)[:2]


def _laid(author, mod, event, beats=(), only=None, there=None, by_hand=None):
    with _in_one_go(author, mod) as doc:
        return _staged(author, mod, doc, event, beats, only, there, by_hand)


def _staged(author, mod, doc, event, beats, only, there, by_hand):
    look = lambda: [f for f in studio_craft.review(author, mod, event=event).get('problems') or [] if not f['where'].endswith('的文字')]  # of words nothing is said here

    def mend(found, fits=lambda given: True):
        """Carries out what is ready in these findings, and says whether there was anything."""
        todo = [x for f in found for x in map(kept, ready(f)) if len(x) > 1 and (only is None or x['talk_id'] in only) and fits(x)][:CALLS]
        for given in todo:
            try:
                author.edit_line(mod, **given)
            except AgentError:  # what was put right before has changed the line
                author._draft(mod)  # the next step begins, and of this one nothing is left
        return bool(todo)
    chain = author._chain(doc, event)
    faces = lambda t: {int(a[0]): a[2] for a in acts(doc['talks'][str(t)]) if a[1] == 3000 and len(a) > 2}
    written = {(t, w): n for t in chain for w, n in faces(t).items()}

    def kept(given):
        """A call without what would take a face back that the script has named: how much is too much is its writer's business, here only what was laid on goes."""
        off = lambda who, value: value in ('无', None) and (given['talk_id'], who) in written
        some = {name: v for name, v in (given.get('expressions') or {}).items() if not off(author._speaker(doc, name), v)}
        alone = 'expression' in given and off(speaker_of(doc['talks'][str(given['talk_id'])]), given['expression'])
        return {k: some if k == 'expressions' else v for k, v in given.items() if not (k == 'expression' and alone or k == 'expressions' and not some)}
    if any((doc['talks'][str(t)].get('screenEffect') or [0])[0] == 4007 for t in chain):  # as long as somebody is on the telephone nobody else is staged
        mend(look(), lambda given: 'screen' in given)
    done = studio_craft.suggest(author, mod, event=event, apply=True, fresh=True, only=only, there=_known(author, doc, there), brought=by_hand)
    written |= {(p, w): n for p in chain for t in author._following(doc, p) for w, n in faces(p).items() if written.get((t, w)) == n and w not in faces(t)}  # shown on the narration before the words now
    scored, found = author.score_event(mod, event, beats) if beats else {}, look()
    for _ in range(ROUNDS):
        if not mend(found):
            break
        found = look()
    played, every = rehearsed(author, mod, event)
    return ([f for f in found if not ready(f)], list(dict.fromkeys(problem for p in played for problem in p['problems'])),
            {'opened': bool(done.get('opens')), 'scored': bool(scored.get('music')) and not scored.get('kept'), 'every': every, 'ways': len({tuple(line['id'] for line in p['lines']) for p in played})})


def _known(author, doc, there):
    """The people of a plan by their numbers. Whoever nobody knows is told of by the narrator and stands nowhere."""
    def one(name):
        try:
            return author._speaker(doc, name)
        except AgentError:
            return -1
    return {t: {w for name in (names if isinstance(names, list) else re.split('[、，,；;\\s]+', str(names))) if name for w in [one(name)] if w > 0} for t, names in (there or {}).items()}


@contextmanager
def _quietly(author):
    """create_events and add_lines look for what is missing as soon as they have saved. Here that is asked for once, when the staging is done, by whoever answers."""
    author._unfinished = lambda *_, **__: {}
    try:
        yield
    finally:
        author.__dict__.pop('_unfinished', None)


def create(author, mod, events, storyline=None, step=None):
    """create_events and everything that follows from it. `step` carries out one part that writes: in between nobody is kept waiting. Without it the staging of all events
    is saved in one go. The answer is the one of create_events, without `unfinished` and `next`, with `left` {event: findings}, `stumbles` {event: sentences} and `staged`, one sentence about what was done."""
    events = clone(events)
    signs = [(moods(author, e), scenes(author, e), brought(author, e)) if isinstance(e, dict) else ([], [], []) for e in events] if isinstance(events, list) else []

    def write():
        with _quietly(author):
            return author.create_events(mod, events, storyline=storyline)
    done = step(write) if step else write()
    some = [(made['id'], [beat(words, made['lineIds'][n]) for n, words in found if n < len(made['lineIds'])], None, {made['lineIds'][n]: names for n, names in cast if n < len(made['lineIds'])}, [made['lineIds'][n] for n in by_hand if n < len(made['lineIds'])])
            for e, (found, cast, by_hand), made in zip(events, signs, done.get('events') or ()) if e.get('lines') and e.get('state') != '草稿' and e.get('staging') != 'manual' and len(made.get('lineIds') or ()) >= LEAST]
    return {**done, **_finished(author, mod, some, step)}


def add(author, mod, step=None, **given):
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
        return done, [] if draft or len(author._chain(doc, event)) < LEAST else [(event, [], lines, None, None)]
    done, some = step(write) if step else write()
    return {**done, **_finished(author, mod, some, step)}


def _finished(author, mod, some, step):
    left, stumbles, did = {}, {}, {}

    def failed(event, error):  # the lines are written: whatever goes wrong from here on is no reason to say otherwise
        if not isinstance(error, AgentError):
            traceback.print_exc(file=sys.stderr)
        did.pop(event, None)
        left[event], stumbles[event] = [{'where': '演出', 'problem': '演出没有编排完' + (f'：{error.message}' if isinstance(error, AgentError) else '。'), 'fix': mod_advice.call('suggest_staging', event=event, apply=True)}], []
    try:
        with _in_one_go(author, mod) if some and not step else nullcontext():
            for event, *how in some:
                def run(event=event, how=how):
                    return _laid(author, mod, event, *how)
                run.event = event  # for whoever tells the author what is being done
                try:
                    left[event], stumbles[event], did[event] = step(run) if step else run()
                except Exception as error:
                    failed(event, error)
    except Exception as error:  # nothing of it could be saved
        for event, *_ in some:
            failed(event, error)
    return {'left': left, 'stumbles': stumbles, **({'staged': _told([*did.values()], len(some) - len(did))} if did else {})}


def _told(did, failed):
    """What was laid on, in one sentence, and what therefore need not be done."""
    parts, count = ['站位、表情与动作', *(['开场背景'] if any(d['opened'] for d in did) else []), *(['音乐'] if any(d['scored'] for d in did) else [])], sum(d['ways'] for d in did)
    return (f'{len(did)} 个事件的' if len(did) > 1 or failed else '') + ('、'.join(parts[:-1]) + '和' if len(parts) > 1 else '') + parts[-1] + f'已按原版习惯编排，{("每个选项都" if all(d.get("every", True) for d in did) else f"{count} 种走法都") if count > 1 else ""}试播过。不必重做，个别句子用 edit_line 改。'
