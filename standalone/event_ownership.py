"""Editor ownership survives disconnected runtime edges; never inferred by title."""
def ids(value):
    if not value: return []
    if type(value) is int: return [str(value)]  # the game takes a bare number for a list of one
    return [str(v) for v in value if type(v) is int or isinstance(v,str) and v.isdigit()] if isinstance(value,list) else []


def _number(value):
    return int(value) if isinstance(value,str) and value.isdigit() else None


def _links(talks, options, folders):
    """What each line leads to."""
    edges,choices_to={},{}
    for t,r in talks.items():  # most lines have one follower and nothing else: ask only for what is there
        out=ids(r.get('nextTalk'))
        other,choices=r.get('nextTalk2'),r.get('option')
        if other: out+=ids(other)
        if choices:
            for oid in ids(choices):
                to=choices_to.get(oid)
                if to is None:
                    option=options.get(oid) or {}
                    to=choices_to[oid]=ids(option.get('talkId'))+ids(option.get('talkId2'))
                out+=to
        edges[t]=out
    for folder in folders.values():
        parent=str(folder.get('parentTalkId'))
        edges.setdefault(parent,[]).extend(ids(folder.get('talkIds'))+[str(folder[k]) for k in ('routerId','exitId','endId') if folder.get(k)])
    return edges


def _forward(events, talks, options, edges):
    """Lines reached by walking forward from an event entry. This is real membership."""
    reached={}
    for event,row in events.items():
        todo,seen=ids(row.get('talkId'))+[dest for oid in ids(row.get('options')) for field in ('talkId','talkId2') for dest in ids(options.get(oid,{}).get(field))],set()
        while todo:
            t=todo.pop()
            if t in seen or t not in talks: continue
            seen.add(t)
            if t in reached: reached[t].add(event)
            else: reached[t]={event}
            todo+=edges.get(t,())
    return reached


def _beside(events, talks, options, edges, forward, band=None):
    """{line: events} of what is shown with an event although its entry does not lead there. A line that does belong to
    an event leads on only to lines that do as well, so nothing new is found by walking on from it."""
    more,loose={},[t for t in talks if t not in forward]
    def add(t,event):
        if t in more: more[t].add(event)
        else: more[t]={event}
    if loose:  # a chain that runs into the event, and what leaves that chain
        back={}
        for src in loose:
            for dest in edges.get(src,()):
                if dest in talks: back.setdefault(dest,[]).append(src)
        entries={}
        for dest in back:
            for event in forward.get(dest,()): entries.setdefault(event,[]).append(dest)
        for event,todo in entries.items():
            seen=set()
            while todo:
                for prev in back.get(todo.pop(),()):
                    if prev not in seen: seen.add(prev);todo.append(prev)
            todo,seen=list(seen),set()
            while todo:
                t=todo.pop()
                if t in seen or t not in talks or t in forward: continue
                seen.add(t);add(t,event);todo+=edges.get(t,())
    # The event's number block. Bucketed once: scanning every talk for each event is quadratic on large mods.
    allowed,seeds=set(events) if band is None else {str(v) for v in band if str(v) in events},{}
    numbers={_number(e):e for e in allowed if _number(e)}
    for t in talks:
        event=numbers.get(n//1000) if (n:=_number(t)) is not None else None
        if event is not None and event not in forward.get(t,()): seeds.setdefault(event,[]).append(t)
    for oid,row in options.items():
        event=numbers.get(n//100) if (n:=_number(oid)) is not None else None
        if event is not None: seeds.setdefault(event,[]).extend(ids(row.get('talkId'))+ids(row.get('talkId2')))
    for event,todo in seeds.items():
        seen=set()
        while todo:
            t=todo.pop()
            if t in seen or t not in talks: continue
            seen.add(t)
            owned=forward.get(t)
            if owned is None: add(t,event);todo+=edges.get(t,())
            elif event not in owned: add(t,event)
    return more


def _listed(forward, more):
    out={t:[int(next(iter(v)))] if len(v)==1 else sorted(map(int,v)) for t,v in forward.items() if t not in more}
    for t,v in more.items():
        if both:=v|forward.get(t,set()): out[t]=sorted(map(int,both))
    return out


def still_used(events, talks, options, owners, gone, doomed):
    """(lines, options) of deleted events that what stays leads to: from the entries of the other events and from the lines that belong to them."""
    stays={e for e in events if e not in gone}
    edges=_links(talks,options,{})
    todo=[t for e in stays for t in ids(events[e].get('talkId'))+[d for o in ids(events[e].get('options')) for f in ('talkId','talkId2') for d in ids((options.get(o) or {}).get(f))]]
    todo+=[t for t in talks if t not in doomed and ((n:=_number(t)) is not None and str(n//1000) in stays or any(e in stays for e in ids((owners or {}).get(t))))]
    seen=set()
    while todo:
        t=todo.pop()
        if t in seen or t not in talks: continue
        seen.add(t);todo+=edges.get(t,())
    return seen&set(doomed),{o for t in seen for o in ids(talks[t].get('option'))}|{o for e in stays for o in ids(events[e].get('options'))}


def display_ownership(events, talks, options, folders, band=None):
    """Lines to show while an event is open. This does not make them members of the event.

    A line that runs into the event, continues out of it, or sits in the event's number
    block (talk = event×1000+n, option = event×100+n) is listed with that event. It stays
    an external dialogue unless the event entry actually reaches it.
    ``band`` limits the number block to those event ids.
    """
    edges=_links(talks, options, folders)
    forward=_forward(events, talks, options, edges)
    return _listed(forward, _beside(events, talks, options, edges, forward, band))


def ownership(events, talks, options, folders, previous=None, band=None, anchor=None):
    """Real membership: the event entry's own forward chain, plus lines authored into the event.

    Lines that are only shown beside an event (a chain that runs into it, or a matching
    number with no link from the entry) stay out of this map, so the external-dialogue
    list keeps them. ``anchor`` ids were just created inside the event and stay members
    even when their number would otherwise only be a display hint.
    """
    previous=previous or {}
    anchored={str(v) for v in (anchor or []) if str(v) in talks}
    edges=_links(talks, options, folders)
    forward=_forward(events, talks, options, edges)
    # A saved owner that exists only because an older build treated display lines as
    # members is dropped, otherwise the external list stays empty after one save.
    retained,more={},{}
    kept=[t for t in previous if t in talks and t not in forward]
    if kept:
        beside=_beside(events, talks, options, edges, forward, band)
        for t in kept:
            if t in beside and t not in anchored: continue
            for e in set(ids(previous[t])):
                if e in events: retained.setdefault(e,[]).append(t)
    for event,todo in retained.items():
        seen=set()
        while todo:
            t=todo.pop()
            if t in seen or t not in talks or t in forward: continue
            seen.add(t)
            if t in more: more[t].add(event)
            else: more[t]={event}
            todo+=edges.get(t,())
    for t in anchored:
        for e in set(ids(previous.get(t))):
            if e in events: more.setdefault(t,set()).add(e)
    return _listed(forward, more)


def deletion(events,talks,options,folders,previous,removed,interactions=None,reference_talks=None,band=None):
    owners=ownership(events,talks,options,folders,previous,band)
    removed=set(map(str,removed))
    # Remove only dialogues owned by the explicitly removed events. A line still
    # owned by a surviving event (shared continuations, merged branches) stays.
    doomed={t for t in talks if (owned := set(map(str,owners.get(t,[])))) and owned <= removed}
    option_ids={o for e in removed for o in ids(events.get(e,{}).get('options'))}
    option_ids.update(o for t in doomed for o in ids(talks[t].get('option')))
    kept_options={o for e,row in events.items() if e not in removed for o in ids(row.get('options'))}
    kept_options.update(o for t,row in talks.items() if t not in doomed for o in ids(row.get('option')))
    return doomed,option_ids-kept_options


def interaction_talks(interactions,talks,options=None):
    """Reachability from native idle chats, separate from event ownership."""
    pending=[str(r.get('talkId')) for r in interactions.values() if isinstance(r,dict) and r.get('talkId')]
    found=set();options=options or {}
    while pending:
        key=pending.pop()
        if key in found or key not in talks:continue
        found.add(key);row=talks[key]
        pending+=ids(row.get('nextTalk'))+ids(row.get('nextTalk2'))
        for oid in ids(row.get('option')):
            pending+=ids(options.get(oid,{}).get('talkId'))+ids(options.get(oid,{}).get('talkId2'))
    return found
