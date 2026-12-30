"""Allocate native-compatible IDs and rename typed references in one transaction."""
from __future__ import annotations
from plain import clone
import math
import json
import os
import secrets
import gameplay_features
import references
from pathlib import Path
from platform_support import file_fingerprint

POST = 'KZoneContentCfg'
COMMENT = 'KZoneCommentCfg'
LINKED = {'LoveVindicateRateCfg':'PersonCfg','LoveBadmintonCfg':'PersonCfg','DIYCfg':'ItemCfg','BirthdayPaintGuessCfg':'PersonCfg','PersonGrowCfg': 'PersonCfg', 'KZoneProfileCfg': 'PersonCfg',
          'ModFaceCfg': 'PersonCfg', 'ActionEvtCfg': 'ActionCfg', 'ShopCfg': 'ItemCfg / BookCfg'}
OWNER = {'PersonCfg': '人物', 'ItemCfg': '物品', 'ActionCfg': '行动', 'ItemCfg / BookCfg': '物品或书籍'}
DERIVED = {'TalkCfg': ('EvtCfg', 1000), 'OptionCfg': ('EvtCfg', 100),
           COMMENT: (POST, 100), 'ModFaceCfg': ('PersonCfg', 1000)}
CHILDREN = {'PersonCfg': ['PersonGrowCfg', 'KZoneProfileCfg', 'BirthdayPaintGuessCfg', 'LoveVindicateRateCfg', 'LoveBadmintonCfg'], 'ActionCfg': ['ActionEvtCfg'],
            'ItemCfg': ['ShopCfg','DIYCfg'], 'BookCfg': ['ShopCfg']}


def rule(table, ident=None, owner=None):
    if table in DERIVED:
        parent, factor = DERIVED[table]
        owner = int(owner if owner is not None else int(ident or 0) // factor)
        # min/max are what the game accepts; start/end is only where automatic numbering looks first.
        return {'min': 1, 'max': 2147483647, 'start': owner * factor + 1, 'end': min(2147483647, owner * factor + factor - 1),
                'owner': owner, 'parent': parent, 'factor': factor, 'step': 1}
    return {'min': 1, 'max': 2147483647, 'start': 3000000 if table == 'BookCfg' else 1000000,
            'end': 3999999 if table == 'BookCfg' else 1999999, 'step': 1000 if table == 'PhoneMsgCfg' else 1}


def spans(ids):
    """[first, how many, first, how many ...]. Ids come in long runs: a hundred thousand of them are a few thousand runs."""
    out = []
    for ident in sorted(ids):
        if out and out[-2] + out[-1] == ident: out[-1] += 1
        else: out += [ident, 1]
    return out


def spread(runs):
    found = set()
    for first, count in zip(runs[::2], runs[1::2]): found.update(range(first, first + count))
    return found


class RecordIds:
    def __init__(self, store, backend):
        self.store, self.b = store, backend
        self.cache, self.reserved, self.history = {}, set(), {}
        self.moves = {}  # {mod: every change of numbers since the start of the program}. Windows bring what they hold along by it
        self.files, self.changed, self.base = None, False, None

    def shelf(self):
        """What is known about every table file from earlier runs: reading forty subscribed mods anew at each start took seconds."""
        from storage_paths import cache_root
        return cache_root() / 'AssetCache/record-ids-v1.json'

    def listing(self, project):
        """{table: (path, stamp)} of a mod, from one folder listing. Links are left out, nothing reads them."""
        out = {}
        try:
            with os.scandir(self.b.safe_path(project.path, 'Cfgs/zh-cn')) as entries:
                for entry in entries:
                    if not entry.name.endswith('.json') or entry.name.casefold() == 'customkeymap.json' or entry.is_symlink(): continue
                    state = entry.stat(follow_symlinks=False)
                    out[entry.name[:-5]] = (entry.path, [state.st_size, state.st_mtime_ns, state.st_ctime_ns, state.st_ino])
        except (OSError, self.b.ApiError): return {}  # one mod that cannot be read costs its own numbers, not the editor
        return out

    def runs(self, path, stamp):
        if self.files is None:
            try: saved = json.loads(self.shelf().read_text(encoding='utf-8'))
            except (OSError, ValueError): saved = {}
            self.files = saved if isinstance(saved, dict) else {}
        known = self.files.get(path)
        if not known or known[0] != stamp:
            known = self.files[path] = [stamp, spans(self.keys(Path(path)))]
            self.cache.pop(Path(path), None)  # the runs say the same in a fraction of the memory
            self.changed = True
        return known[1]

    def keep(self, seen):
        """Write what was learned, without files that no longer take part."""
        if not self.changed: return
        self.changed = False
        try: self.b.atomic_write(self.shelf(), json.dumps({p: v for p, v in self.files.items() if p in seen}, separators=(',', ':')).encode(), fsync=False)
        except OSError: pass

    def occupied_runs(self):
        """The same as occupied(), as runs and without building a set of every number."""
        stamp = self.store.table_stamp()
        if not self.base or self.base[0] != stamp:
            self.base = (stamp, {name: spans(ids) for name, ids in self.originals().items()})
        out, seen = {name: list(runs) for name, runs in self.base[1].items()}, set()
        for project in self.store.projects():
            for name, (path, state) in self.listing(project).items():
                seen.add(path)
                try: out.setdefault(name, []).extend(self.runs(path, state))
                except (self.b.ApiError, OSError): continue
        self.keep(seen)
        return out

    def keys(self, path):
        stamp = file_fingerprint(path)
        if path not in self.cache or self.cache[path][0] != stamp:
            rows = self.b.read_json(path, {})
            if not isinstance(rows,dict): raise self.b.ApiError('配置表不是有效对象。')
            # Native loaders use dictionary keys; reserve them even when another
            # editor serializes a redundant row.id as a string or stale value.
            self.cache[path] = (stamp, {int(k) for k in rows if str(k).isdecimal()})
        return self.cache[path][1]

    def check_exclusions(self):
        from storage_paths import preference_path
        from user_preferences import load
        saved = load(preference_path()).get('idCheckExcludedProjects', [])
        return {v for v in saved if isinstance(v, str)} if isinstance(saved, list) else set()

    def originals(self, tables=None):
        catalog = self.store.catalog()
        names = set(catalog.get('tables', {})) | set(catalog.get('schemas', {})) | set(gameplay_features.NAMES)
        names.update(['EvtCfg', 'TalkCfg', 'OptionCfg', 'PersonCfg', POST, COMMENT, 'ModFaceCfg'])
        if tables is not None: names.intersection_update(tables)
        occupied = {n.removesuffix('.json'): {int(k) for k in self.store.catalog_rows(n.removesuffix('.json')) if str(k).isdecimal()} for n in names}
        if tables is None or 'TalkCfg' in tables:
            occupied.setdefault('TalkCfg', set()).update(int(k) for k in catalog.get('baseTalkIds', []) if str(k).isdecimal())
        if tables is None or 'OptionCfg' in tables:  # the choices of the original only live beside its dialogue
            occupied.setdefault('OptionCfg', set()).update(self.store.original_dialogue.numbers('OptionCfg'))
        return occupied

    def occupied(self, exclude=None, exclude_projects=(), tables=None, include_catalog=True):
        occupied = self.originals(tables) if include_catalog else {}
        for project in self.store.projects():
            if project.id == exclude or project.id in exclude_projects: continue
            for name, (path, state) in self.listing(project).items():
                if tables is not None and name not in tables: continue
                try: occupied.setdefault(name, set()).update(spread(self.runs(path, state)))
                except (self.b.ApiError, OSError): continue  # Only known, readable configurations participate.
        return occupied

    def public(self, project_id, wire=False):
        """wire: runs instead of plain lists, for the window. The list of a normal game is otherwise a megabyte."""
        # Scanning every mod's tables reads the disk and is slow while the game cache is being written, so it
        # runs outside the store lock (which dialogue loading and saving also need). The project's revision,
        # read before and after, shows whether a save landed during the scan; then the scan runs again.
        for _ in range(3):
            with self.store.lock:
                before = self.store.revision(self.store.project(project_id))
            with self.store.catalog_scope():
                used = self.occupied_runs() if wire else self.occupied()
            with self.store.lock:
                project = self.store.project(project_id)
                revision = self.store.revision(project)
                if revision == before:
                    break
        with self.store.lock:
            # IDs allocated server-side since startup (e.g. by another window's
            # asset import) are not on disk yet; publish them so scaffolds in
            # this window never claim them.
            return {'projectId': project.id, 'revision': revision,
                    **({'runs': {n: v for n, v in used.items() if v}} if wire else {'tables': {n: sorted(v) for n, v in used.items() if v}}), 'linked': LINKED,
                    'rules': {n: rule(n) for n in used if n not in DERIVED},
                    'reservedIds': sorted(self.reserved)}

    def allocate(self, table, rows=None, owner=None):
        with self.store.catalog_scope(): used = self.occupied()
        blocked = set().union(*used.values(), self.reserved, getattr(self, 'draft_reserved', set()), {int(k) for k in (rows or {}) if str(k).isdecimal()})
        if table in ('EvtCfg', POST, 'PersonCfg'):
            for child, (parent, factor) in DERIVED.items():
                if parent == table: blocked.update(i // factor for i in used.get(child, ()))
        if table == 'PhoneMsgCfg':
            blocked.update(i // 1000 * 1000 + 1 for i in used.get(table, ()))
        r = rule(table, owner=owner)
        low, high, step = r['start'], r['end'], r['step']
        if step == 1000: low += 1
        count = (high - low) // step + 1
        if count <= 0: raise self.b.ApiError('所属内容的编号超出可用范围。')
        start = 0 if table == 'TalkCfg' else secrets.randbelow(count)
        for offset in range(count):
            ident = low + (start + offset) % count * step
            if ident not in blocked:
                self.reserved.add(ident)
                return ident
        # The preferred block is full: fall back to the rest of the game's range.
        # Probes stay bounded so a saturated registry raises instead of hanging
        # the request thread in a billions-long scan.
        for ident in range(low + count * step, min(2147483647, low + (count + 100000) * step), step):
            if ident not in blocked:
                self.reserved.add(ident)
                return ident
        raise self.b.ApiError('这一类可用编号已用尽。')

    def validate_created(self, project, changes, allowed_ids=None):
        """Report (never refuse) new IDs that another mod already uses."""
        candidates = {}
        with self.store.catalog_scope():
            for relative, data in changes.items():
                if not relative.startswith('Cfgs/zh-cn/') or not relative.endswith('Cfg.json'): continue
                table = Path(relative).stem
                path = self.b.safe_path(project.path, relative)
                old = self.keys(path) if path.exists() else set()
                new = {int(k) for k in json.loads(data) if str(k).isdecimal()} - old
                # Only an explicit manual rename (including its undo/redo) may
                # reuse external IDs. Automatically created records still check.
                new -= set((allowed_ids or {}).get(table, ()))
                # A native override is deliberate; its ID is owned by the game.
                new -= {int(k) for k in self.store.catalog_rows(table) if str(k).isdecimal()}
                if new: candidates[table] = new
            if not candidates: return []
            occupied = self.occupied(exclude=project.id, exclude_projects=self.check_exclusions(), tables=set(candidates), include_catalog=False)
            notes = []
            for table, ids in candidates.items():
                conflict = sorted(ids & occupied.get(table, set()))
                if conflict: notes.append(f'{table} 的编号 {"、".join(map(str, conflict[:5]))}{"…" if len(conflict) > 5 else ""} 已被其他模组使用，同时启用时会互相覆盖。')
            return notes

    def _id(self, value):
        if isinstance(value, bool) or not isinstance(value, (int, str)) or not str(value).isdecimal() or not 0 < int(value) <= 2147483647:
            raise self.b.ApiError('编号必须是 1 至 2147483647 之间的整数。')
        return int(value)

    @staticmethod
    def remap(value, mapping):
        if isinstance(value, list): return [RecordIds.remap(v, mapping) for v in value]
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value): return mapping.get(str(int(value)), value) if value == int(value) else value
        return value

    def orders(self):
        """Conditions and effects that only this version of the game knows, by their first number."""
        stamp = self.store.table_stamp()
        if getattr(self, '_orders', (None,))[0] != stamp:
            found = {}
            for kind in ('condition', 'effect'):
                for row in self.store.catalog().get('commands', {}).get(kind) or []:
                    if isinstance(row, dict) and row.get('template'): found.setdefault(kind, {}).setdefault(row['template'][0], []).append(row)
            self._orders = (stamp, {'condition': {}, 'effect': {}, **found})
        return self._orders[1]

    def rewrite(self, table, rows, mappings):
        result = clone(rows)
        fields = {f['name']: f for f in self.store.table_schema(table).get('fields', [])}
        orders, extra = references.commands(fields.values()), self.orders()

        def follow(value, targets):  # in one step: a second one could turn two numbers that change places back again
            return self.remap(value, {old: new for target in reversed(targets) for old, new in mappings.get(target, {}).items()})

        def place(row, places):
            """One small list: only these places are numbers of records, and each is looked up as it was before."""
            before, found = row[:], {}
            for index, target in places: found.setdefault(index, []).append(target)
            for index, targets in found.items():
                if index < len(row): row[index] = follow(before[index], targets)
        for row in result.values():
            if not isinstance(row, dict): continue
            for name, value in list(row.items()):
                if name == 'id': continue
                if table == 'TalkCfg' and name == 'studioSocialEffects' and isinstance(value,dict):
                    row[name]={str(self.remap(int(k),mappings.get('EvtCfg',{}))):self.rewrite('EvtCfg',{'0':{'id':0,'effect':v}},mappings)['0']['effect'] for k,v in value.items()}
                    continue
                if table == 'TalkCfg' and name == 'studioLighting' and isinstance(value,dict):
                    row[name]={str(self.remap(int(k),mappings.get('PersonCfg',{}))):v for k,v in value.items()}
                    continue
                if table == 'EvtCfg' and name == 'studioEventBindingDraft' and isinstance(value, dict):
                    for binding in value.get('actions', []) if isinstance(value.get('actions', []), list) else []:
                        if isinstance(binding, dict) and 'id' in binding:
                            target = 'ActionCfg' if binding.get('mode') == 'direct' else 'ActionEvtCfg'
                            binding['id'] = self.remap(binding['id'], mappings.get(target, {}))
                    if isinstance(value.get('interactions'), list):
                        value['interactions'] = [self.rewrite('InteractCfg', {'0': entry}, mappings)['0'] if isinstance(entry, dict) else entry for entry in value['interactions']]
                        for entry in value['interactions']:
                            if isinstance(entry, dict) and 'id' in entry: entry['id'] = self.remap(entry['id'], mappings.get('InteractCfg', {}))
                    for binding in value.get('gifts', []) if isinstance(value.get('gifts', []), list) else []:
                        if isinstance(binding, dict):
                            for field, target in [('id', 'GiftEvtCfg'), ('npc', 'PersonCfg')]:
                                if field in binding: binding[field] = self.remap(binding[field], mappings.get(target, {}))
                            if 'item' in binding: binding['item'] = self.remap(binding['item'], {**mappings.get('ItemCfg', {}), **mappings.get('BookCfg', {})})
                    if isinstance(value.get('social'), dict):
                        value['social'] = self.rewrite('EvtCfg', {'0': {'studioSocial': value['social']}}, mappings)['0']['studioSocial']
                    continue
                if table == 'EvtCfg' and name == 'studioSocial' and isinstance(value,dict):
                    for field,target in [('actionId','ActionCfg'),('unlockedActionId','ActionCfg'),('interactionId','InteractCfg'),('minigameActionId','MinigameActionCfg'),('previousStartTalk','TalkCfg')]:
                        if field in value:value[field]=self.remap(value[field],mappings.get(target,{}))
                    nested=self.rewrite('EvtCfg',{'0':{'id':0,'condition':value.get('conditions',[]),'effect':value.get('effects',[])}},mappings)['0']
                    value.update(conditions=nested['condition'],effects=nested['effect'])
                    if 'entryConditions' in value:value['entryConditions']=self.rewrite('EvtCfg',{'0':{'id':0,'condition':value['entryConditions']}},mappings)['0']['condition']
                    continue
                if table == 'EvtCfg' and name == 'studioGiftBindings' and isinstance(value, list):
                    for binding in value:
                        if isinstance(binding, dict):
                            binding['id'] = self.remap(binding.get('id'), mappings.get('GiftEvtCfg', {}))
                            if 'npc' in binding: binding['npc'] = self.remap(binding['npc'], mappings.get('PersonCfg', {}))
                    continue
                f = fields.get(name, {})
                pairs = references.PAIRS.get(table, {}).get(name) or [(p['index'], target) for p in f.get('itemFields') or [] for target in references.tables((p.get('range') or {}).get('table'))]
                if pairs:
                    for pair in value if isinstance(value, list) else ():
                        if isinstance(pair, list): place(pair, pairs)
                    continue
                kind = orders.get(name) or ('effect' if name in references.GIVING else 'condition' if name in references.ASKING else None)
                if kind and isinstance(value, list):
                    for command in value:
                        if isinstance(command, list): place(command, references.named(kind, command, extra[kind].get(command[0], ()) if command and isinstance(command[0], (int, float)) else ()))
                    continue
                if table == 'TalkCfg' and name == 'screenEffect':
                    if isinstance(value, list): place(value, references.screen(value))
                    continue
                targets = references.points(table, name, row) or references.tables((f.get('range') or {}).get('table'))
                if targets: row[name] = follow(value, targets)
        return result

    def editor_changes(self, project, mappings, only=()):
        m = lambda table,v:self.remap(v,mappings.get(table,{}))
        result = {}
        for filename in ('switch-names.json','event-notes.json','event-folders.json','outlines.json','editor-state.json','audio-cues.json','deleted-talks.json','social-state.json','character-outfits.json','character-romance.json','space-layouts.json','goal-images.json','message-state.json'):
            if only and filename not in only: continue
            relative = 'StudentAgeStudio/'+filename
            path = self.b.safe_path(project.path,relative)
            if not path.exists(): continue
            old = self.b.read_json(path,{})
            if not isinstance(old,dict): raise self.b.ApiError('编辑记录格式异常，不能安全修改编号。')
            data = clone(old)
            if filename in ('switch-names.json','event-notes.json'):
                table='ToggleCfg' if filename=='switch-names.json' else 'EvtCfg'
                data={str(m(table,int(k))) if str(k).isdecimal() else k:v for k,v in data.items()}
            elif filename=='event-folders.json':
                for row in data.values():
                    if isinstance(row,dict) and isinstance(row.get('events'),list):row['events']=m('EvtCfg',row['events'])
            elif filename=='outlines.json':
                # A chapter may point at events and options by number; keys and titles stay as they are.
                def moved(table,v):return [moved(table,x) for x in v] if isinstance(v,list) else m(table,v) if isinstance(v,int) and not isinstance(v,bool) else v
                for row in data.values():
                    for part in (row,row.get('next')) if isinstance(row,dict) else ():
                        for e in part.get('events') or [] if isinstance(part,dict) else ():
                            for field in ('link','original','after','not_after','then'):
                                if field in e:e[field]=moved('EvtCfg',e[field])
                            if 'after_option' in e:e['after_option']=moved('OptionCfg',e['after_option'])
                            lines=mappings.get('TalkCfg',{})
                            for mark in e.get('marks') or [] if lines and isinstance(e.get('marks'),list) else ():
                                # A line that is gone leaves its number to another one: the mark stays, but no longer leads there.
                                if isinstance(mark,dict) and 'line' in mark:
                                    if str(mark['line']) in lines or mark['line'] not in lines.values():mark['line']=m('TalkCfg',mark['line'])
                                    else:del mark['line']
                            if isinstance(e.get('condition'),list):e['condition']=self.rewrite('EvtCfg',{'0':{'id':0,'condition':e['condition']}},mappings)['0']['condition']
            elif filename=='message-state.json':
                for field in ('titles','previewDelays'):
                    if field in data:data[field]={str(m('PhoneMsgCfg',int(k))):v for k,v in data[field].items()}
            elif filename in ('goal-images.json','space-layouts.json','character-romance.json'):
                data={str(m('PersonCfg',int(k))):v for k,v in data.items()}
                if filename=='character-romance.json':
                    for key,row in data.items():
                        if 'conditions' in row:row['conditions']=self.rewrite('EvtCfg',{'0':{'id':0,'condition':row['conditions']}},mappings)['0']['condition']
            elif filename=='character-outfits.json':
                data={str(m('PersonCfg',int(k))):v for k,v in data.items()}
                for outfits in data.values():
                    for outfit in outfits.values():
                        if 'backgrounds' in outfit:outfit['backgrounds']=m('BgCfg',outfit.get('backgrounds',[]))  # older files, dropped when next saved
            elif filename=='editor-state.json':
                if 'externalDialogueIds' in data:data['externalDialogueIds']=m('TalkCfg',data['externalDialogueIds'])
                for folder in data.get('externalDialogueFolders',{}).values():
                    if 'giftEventId' in folder:folder['giftEventId']=m('EvtCfg',folder['giftEventId'])
                    if 'talkIds' in folder:folder['talkIds']=m('TalkCfg',folder['talkIds'])
                    from external_usages import KINDS
                    for use in folder.get('uses',[]):
                        definition=KINDS.get(use.get('kind'))
                        if not definition:continue
                        target_table=definition['table']
                        if 'entryId' in use:use['entryId']=m('TalkCfg',use['entryId'])
                        if 'recordId' in use:use['recordId']=m(target_table,use['recordId'])
                        if 'npc' in use:use['npc']=m('PersonCfg',use['npc'])
                        if 'item' in use:use['item']=self.remap(use['item'],{**mappings.get('ItemCfg',{}),**mappings.get('BookCfg',{})})
                        for field in ('params','baseParams'):
                            if field in use:use[field]=self.rewrite(target_table,{'0':use[field]},mappings)['0']
                        target=use.get('_target')
                        if target:
                            target['recordId']=m(target_table,target['recordId'])
                            target['previous']=m('TalkCfg',target['previous'])
                            target['written']=m('TalkCfg',target['written'])
                if 'talkOwners' in data:data['talkOwners']={str(m('TalkCfg',int(k))):m('EvtCfg',v) for k,v in data['talkOwners'].items()}
                if 'order' in data: data['order']=m('TalkCfg',data['order'])
                if 'lighting' in data:data['lighting']={str(m('TalkCfg',int(k))):{str(m('PersonCfg',int(role))):v for role,v in actors.items()} for k,actors in data['lighting'].items()}
                folders={}
                for key,f in data.get('branchFolders',{}).items():
                    parts=key.split(':');parts[0]=str(m('TalkCfg',int(parts[0])))
                    if len(parts)==2 and parts[1].isdecimal():parts[1]=str(m('OptionCfg',int(parts[1])))
                    for field in ('parentTalkId','routerId','exitId','endId','talkIds','baseNext','failureNext'):
                        if field in f:f[field]=m('TalkCfg',f[field])
                    if 'optionId' in f:f['optionId']=m('OptionCfg',f['optionId'])
                    c=f.get('continuation',{})
                    for field,table in [('eventId','EvtCfg'),('talkId','TalkCfg'),('targets','TalkCfg')]:
                        if field in c:c[field]=m(table,c[field])
                    folders[':'.join(parts)]=f
                if 'branchFolders' in data:data['branchFolders']=folders
                for p in data.get('premises',{}).values():
                    if 'eventId' in p:p['eventId']=m('EvtCfg',p['eventId'])
                    if 'event' in p:p['event']=m('EvtCfg',p['event'])
                for p in data.get('premises',{}).values():
                    if 'talkId' in p:p['talkId']=m('TalkCfg',p['talkId'])
                for key,table in [('talks','TalkCfg'),('options','OptionCfg'),('events','EvtCfg')]:
                    if key in data.get('pinnedIds',{}):data['pinnedIds'][key]=m(table,data['pinnedIds'][key])
                associations=data.get('assetAssociations',{})
                if 'cg' in associations:
                    associations['cg']={str(m('CGCfg',int(k))):v for k,v in associations['cg'].items()}
                    for v in associations['cg'].values():
                        if 'personIds' in v:v['personIds']=m('PersonCfg',v['personIds'])
            elif filename=='audio-cues.json':
                if 'nativeSnapshot' in data:data['nativeSnapshot']={str(m('TalkCfg',int(k))):m('AudioCfg',v) for k,v in data['nativeSnapshot'].items()}
                if 'nativeAudio' in data:data['nativeAudio']={str(m('TalkCfg',int(k))):m('AudioCfg',v) for k,v in data['nativeAudio'].items()}
                if 'sfx' in data:
                    data['sfx']={str(m('TalkCfg',int(k))):v for k,v in data['sfx'].items()}
                    for entries in data['sfx'].values():
                        for item in entries:item['audioId']=m('AudioCfg',item['audioId'])
                for item in data.get('bgm',[]):
                    item['audioId']=m('AudioCfg',item['audioId']);item['talkIds']=m('TalkCfg',item.get('talkIds',[]))
            elif filename=='deleted-talks.json':
                data={str(m('TalkCfg',int(k))):m('TalkCfg',v) for k,v in data.items()}
            elif filename=='social-state.json':
                disabled={}
                for key,values in data.get('disabledOptions',{}).items():
                    kind,ident=key.split(':');disabled[kind+':'+str(m(POST if kind=='post' else COMMENT,int(ident)))]=m(COMMENT,values)
                if 'disabledOptions' in data:data['disabledOptions']=disabled
            if data!=old:result[relative]=self.b.json_bytes(data)
        return result

    def rename(self, payload):
        with self.store.lock, self.store.catalog_scope():
            project=self.store.project(payload.get('projectId'),writable=True)
            revision=self.store.revision(project)
            if payload.get('revision')!=revision:raise self.b.ApiError('模组已变化，请重新打开编号设置。',409,'conflict')
            table=self.store.table_name(payload.get('table'));old=self._id(payload.get('oldId'));new=self._id(payload.get('newId'))
            if table in LINKED:raise self.b.ApiError(f'此编号与所属的{OWNER.get(LINKED[table],"内容")}相同，请在{OWNER.get(LINKED[table],"所属内容")}中修改编号。')
            files=self.store.cfg_table_files(project)
            originals={name[:-5]:self.b.read_json(path,{}) for name,path in files.items()}
            for name,values in originals.items():
                if not isinstance(values,dict) or any(not str(k).isdecimal() or not isinstance(v,dict) for k,v in values.items()):raise self.b.ApiError('配置表格式异常，不能安全修改编号。')
            if str(old) not in originals.get(table,{}):raise self.b.ApiError('只能修改当前模组内已有内容的编号，请先保存。')
            r=rule(table,old)
            if old==new:return {'ok':True,'revision':revision,'mappings':{},'updatedTables':[]}
            if not 1<=new<=2147483647:raise self.b.ApiError('编号应为 1 到 2147483647 之间的整数。')
            if table=='PhoneMsgCfg' and old%1000==1 and new%1000!=1:raise self.b.ApiError('短信首句的编号必须以 001 结尾。')
            rows=clone(originals);mappings={table:{str(old):new}}
            # A number already used inside this mod is never refused: the two records swap
            # places (their derived children move with them) instead of blocking the change.
            swap=str(new) in originals.get(table,{}) and not (table=='PhoneMsgCfg' and old%1000==1)
            if swap:mappings[table][str(new)]=old
            for values in rows.values():
                for k,v in values.items():v['id']=int(k)
            def derive(child,factor):
                merged={**self.store.catalog_rows(child),**rows.get(child,{})} if str(old) in self.store.catalog_rows(table) else rows.get(child,{})
                for key,row in list(merged.items()):
                    if int(key)//factor==old:
                        mappings.setdefault(child,{})[key]=new*factor+int(key)%factor
                        rows.setdefault(child,{})[key]=clone(row)
                    elif swap and int(key)//factor==new and key in rows.get(child,{}):
                        mappings.setdefault(child,{})[key]=old*factor+int(key)%factor
            if table=='EvtCfg':derive('TalkCfg',1000);derive('OptionCfg',100)
            if table==POST:derive(COMMENT,100)
            if table=='PersonCfg':derive('ModFaceCfg',1000);derive('LoveDrawCfg',100);derive('LoveRibbonCfg',100)
            if table=='EndingPartCfg':
                # The game tells an ending by going on with the next number until a part begins another one. All of them move together.
                merged={**self.store.catalog_rows(table),**rows[table]};begins=lambda number:merged[str(number)].get('step') or 0
                def story(first):
                    parts=[first]
                    while str(parts[-1]+1) in merged and not begins(parts[-1]+1):parts.append(parts[-1]+1)
                    return parts
                own=story(old);there=story(new) if swap and new not in own else [];swap=bool(there)
                places=range(new,new+len(own));alien=lambda number:str(number) in merged and number not in own and number not in there
                if swap and len(own)!=len(there) or any(alien(number) for number in places[1:]) or not begins(old) and alien(new-1) or alien(places[-1]+1) and not begins(places[-1]+1):
                    raise self.b.ApiError(f'该故事共 {len(own)} 段，须使用连续的空编号，且不得与其他故事相接。')
                for part,place in [*zip(own,places),*zip(there,own)]:
                    rows[table].setdefault(str(part),clone(merged[str(part)]));mappings[table][str(part)]=place
            for child in CHILDREN.get(table,[]):
                row=rows.get(child,{}).get(str(old))
                if row is None and str(old) in self.store.catalog_rows(table):row=self.store.catalog_rows(child).get(str(old))
                if row is not None:rows.setdefault(child,{})[str(old)]=clone(row);mappings.setdefault(child,{})[str(old)]=new
                if swap and str(new) in rows.get(child,{}):mappings.setdefault(child,{})[str(new)]=old
            if table=='PhoneMsgCfg' and old%1000==1:
                for key in rows.get(table,{}):
                    if int(key)//1000==old//1000:mappings[table][key]=new//1000*1000+int(key)%1000
            if table=='PhoneMsgCfg' and old%1000==1 and old//1000!=new//1000:
                for key in list(rows.get(table,{})):
                    if int(key)//1000==new//1000:mappings[table][key]=old//1000*1000+int(key)%1000
            if any(after>2147483647 for mapping in mappings.values() for after in mapping.values()):
                raise self.b.ApiError('关联记录的编号超出游戏范围。')
            for name,mapping in mappings.items():
                # Anything still in the way trades places with the record moving there.
                for before,after in list(mapping.items()):
                    if str(after) in rows.get(name,{}) and str(after) not in mapping:mapping[str(after)]=int(before)
            changes={}
            for name,values in rows.items():
                revised=self.rewrite(name,values,mappings)
                if name in mappings:
                    revised={str(mappings[name].get(key,int(key))):{**row,'id':mappings[name].get(key,int(key))} for key,row in revised.items()}
                if revised!=originals.get(name,{}):changes['Cfgs/zh-cn/'+name+'.json']=self.b.json_bytes(revised)
            changes.update(self.editor_changes(project,mappings))
            return self.commit(project,changes,revision,mappings)

    def commit(self,project,changes,revision,mappings):
        original={name:(self.b.safe_path(project.path,name).read_bytes() if self.b.safe_path(project.path,name).exists() else b'{}') for name in changes}
        backup=self.store.commit(project,changes,revision,allowed_record_ids={name:set(mapping.values()) for name,mapping in mappings.items()})
        import save_all
        save_all.renumbered(project,mappings,self.b)  # words another save has replaced belong to the same record
        self.moves.setdefault(project.id,[]).append(mappings)
        after=self.store.revision(project);token=secrets.token_hex(16)
        self.history[token]={'project':project.id,'revision':after,'changes':original,'mappings':{table:{str(v):int(k) for k,v in m.items()} for table,m in mappings.items()}}
        while len(self.history)>1 and (len(self.history)>30 or sum(len(raw) for entry in self.history.values() for raw in entry['changes'].values())>64*1024*1024):self.history.pop(next(iter(self.history)))
        return {'ok':True,'revision':after,'mappings':mappings,'undoToken':token,'backup':backup,
                'updatedTables':[Path(name).stem for name in changes if name.startswith('Cfgs/')]}

    def moved(self,project_id,after=0):
        return self.moves.get(project_id,[])[max(0,after):]

    def loose(self,payload):
        """Rows a window still holds, unsaved or to go back to, with the new numbers of what they refer to."""
        mappings={self.store.table_name(table):{str(self._id(before)):self._id(after) for before,after in mapping.items()} for table,mapping in (payload.get('mappings') or {}).items()}
        rows=payload.get('loose') or []
        if any(not isinstance(entry,list) or len(entry)!=2 or not isinstance(entry[1],dict) for entry in rows):raise self.b.ApiError('待改写的内容格式无效。')
        return {'loose':[self.rewrite(self.store.table_name(table),{'0':row},mappings)['0'] for table,row in rows]}

    def undo(self,payload):
        with self.store.lock:
            project=self.store.project(payload.get('projectId'),writable=True);entry=self.history.get(payload.get('token'))
            if not entry or entry['project']!=project.id:raise self.b.ApiError('这次编号修改的撤销记录已不可用。')
            if self.store.revision(project)!=entry['revision']:raise self.b.ApiError('编号修改后已有其他保存，不能直接撤销这次编号修改。',409,'conflict')
            result=self.commit(project,entry['changes'],entry['revision'],entry['mappings'])
            del self.history[payload['token']]
            return result
