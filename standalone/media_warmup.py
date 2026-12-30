"""One bounded, incremental media warmer independent of the visible editor page."""
import copy
import json
import os
from pathlib import Path
import threading
import time

import wording
from storage_paths import auxiliary_cache, game_cache
from headshots import preview_image

IMAGES = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tga'}
# One item gets this many attempts in a row before the rest is cached; after everything
# else is done the deferred items automatically get RETRY_TRIES more (only the parts that
# are still missing are touched), then they are given up until their source changes.
MAX_TRIES = 5
RETRY_TRIES = 1
MEDIA = IMAGES | {'.wav', '.mp3', '.ogg', '.flac', '.m4a', '.aac', '.mp4', '.webm', '.moc3'}


class MediaWarmup:
    def __init__(self, server):
        self.server = server
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.stop = threading.Event()
        self.thread = None
        self.checkpoints = {}
        self.process = None
        self.state = {'status': 'idle', 'percent': 0, 'done': 0, 'total': 0, 'warnings': [], 'abandoned': []}
        self.attempts = None
        self.originals = {}  # what the failures of this pass said themselves, for one report in the error log at its end
        self._scan_active = False
        self._scan_not_before = 0.0

    def get(self):
        with self.lock: return copy.deepcopy(self.state)

    def update(self, **values):
        with self.lock: self.state.update(values)

    def start(self):
        with self.lock:
            if self.thread and self.thread.is_alive():
                if self.state['status'] != 'running':
                    # Explicit retry bypasses the automatic failure cooldown.
                    for saved in self.checkpoints.values():
                        if saved.get('warnings'):saved['retryAt']=0
                    # A manual retry also gives the abandoned items a fresh start.
                    self.attempts={}
                    try: self.attempts_path().unlink(missing_ok=True)
                    except (OSError, AttributeError): pass
                    self.update(status='running',phase='检查全部素材',percent=0);self.wake.set()
                return self.get()
            self.update(status='running', phase='检查全部素材', percent=0)
            self.thread = threading.Thread(target=self.loop, daemon=True, name='all-media-cache')
            self.thread.start()
        return self.get()

    # ---- Failure policy: try an item MAX_TRIES times, move on, retry the deferred items once
    # (RETRY_TRIES) after everything else, then give the item up until its source changes (or a manual retry). ----
    def attempts_path(self):
        return game_cache(self.server.store.game)/'warmup-attempts-v1.json'

    def load_attempts(self):
        if self.attempts is None:
            try: data=json.loads(self.attempts_path().read_text(encoding='utf-8'))
            except (OSError, ValueError): data={}
            self.attempts=data if isinstance(data, dict) else {}
        return self.attempts

    @staticmethod
    def _index_write(api, path, data):
        # Recomputable warmup indexes skip fsync; same eventual bytes.
        try: api.atomic_write(path, data, fsync=False)
        except TypeError: api.atomic_write(path, data)

    def save_attempts(self, store):
        try: self._index_write(store.asset_catalog.api, self.attempts_path(), store.asset_catalog.api.json_bytes(self.load_attempts()))
        except OSError: pass

    def missed(self, what, error, printed=''):
        """What is shown of a failure. `printed`: what a helper process had to say about it."""
        said=wording.output(printed,'缓存失败') if printed else wording.why(error,'缓存失败')
        if printed or not wording.chinese(error): self.originals[what]=str(printed or f'{type(error).__name__}: {error}')[-600:]
        return said

    @staticmethod
    def said(record):
        # Earlier versions wrote down the original itself.
        return wording.words(record.get('message') or '缓存失败','缓存失败')

    def abandoned(self, key, signature):
        record=self.load_attempts().get(key)
        return record if isinstance(record, dict) and record.get('gaveUp') and record.get('signature')==signature else None

    def attempt(self, store, key, signature, work, tries=MAX_TRIES):
        """Run work() up to `tries` times. Returns (ok, message). Success clears the record."""
        attempts=self.load_attempts()
        record=attempts.get(key) if isinstance(attempts.get(key), dict) and attempts.get(key, {}).get('signature')==signature else {'signature': signature, 'count': 0}
        message=''
        for n in range(tries):
            if self.stop.is_set(): return False, '已停止'
            try:
                work()
                if key in attempts: attempts.pop(key, None); self.save_attempts(store)
                return True, ''
            except Exception as error:
                message=self.missed(key.removeprefix('file:'),error)
                record['count']=record.get('count', 0)+1; record['message']=message
                attempts[key]=record; self.save_attempts(store)
                # A stalled worker already waited a long time: defer it right away instead of stalling five times.
                if '长时间没有进展' in message: break
                if n+1<tries: self.stop.wait(min(10, 2*(n+1)))
        return False, message

    def give_up(self, store, key, signature, message):
        attempts=self.load_attempts()
        attempts[key]={'signature': signature, 'count': attempts.get(key, {}).get('count', 0) if isinstance(attempts.get(key), dict) else 0, 'message': message, 'gaveUp': True, 'at': time.time()}
        self.save_attempts(store)

    def request_scan(self):
        # A picker asks for change detection, never invalidates existing media.
        with self.lock:
            if self.thread and self.thread.is_alive(): self.wake.set()

    def close(self):
        self.stop.set(); self.wake.set();self.update(status="cancelled")
        with self.lock:
            if self.process and self.process.poll() is None: self.process.terminate()

    def loop(self):
        while not self.stop.is_set():
            self.wake.clear()
            self._scan_active = True
            try: self.scan()
            except Exception as error:
                self.update(status='error', phase='部分素材缓存未完成', warnings=['素材缓存未完成：'+self.missed('全部素材',error)+'。'])
            finally:
                if self.originals: wording.keep('\n'.join(f'{what}：{said}' for what,said in list(self.originals.items())[:60]),'素材缓存')
                self.originals={}
                self._scan_not_before = time.monotonic() + 30
                self._scan_active = False
            # Nothing to do until a picker opens, new pictures were extracted, or something failed and is due again.
            self.wake.wait(300 if self.get()['status'] != 'complete' else None)
            self.stop.wait(max(0, self._scan_not_before - time.monotonic()))  # an open picker asks often; twice a minute is plenty

    SKIP = {'Backups', 'ModBackups', 'Exports', 'node_modules', '__pycache__'}

    def files(self, roots, excluded):
        """Every picture and sound below the folders, with size and times, from the folder listings alone."""
        real = lambda p: os.path.normcase(str(Path(p).resolve()))
        found, skip = {}, {real(p) for p in excluded}

        def walk(folder):
            if self.stop.is_set() or os.path.normcase(folder) in skip: return
            try:
                with os.scandir(folder) as listing: entries = list(listing)
            except OSError: return
            for entry in entries:
                try:
                    if entry.is_symlink() or hasattr(entry, 'is_junction') and entry.is_junction(): continue
                    if entry.is_dir(follow_symlinks=False):
                        if not entry.name.startswith('.') and entry.name not in self.SKIP: walk(entry.path)
                    elif os.path.splitext(entry.name)[1].lower() in MEDIA:
                        s = entry.stat(follow_symlinks=False); found[entry.path] = [s.st_size, s.st_mtime_ns, s.st_ctime_ns]
                except OSError: pass
        for root in roots:
            if root.is_dir() and not root.is_symlink(): walk(str(root.resolve()))
        return found

    def checkpoint(self, store, kind, signature, warnings=None):
        # Persist completed checks across launches in the chosen game cache.
        # Failed optional assets retry after a pause, or immediately on change.
        path=game_cache(store.game)/('warmup-'+kind+'-v2.json')
        if warnings is None:
            try: saved=self.checkpoints.get(str(path)) or json.loads(path.read_text(encoding='utf-8'))
            except (OSError,ValueError): return None
            if not isinstance(saved,dict): return None
            self.checkpoints[str(path)]=saved
            if saved.get('signature')==signature and (not saved.get('warnings') or saved.get('retryAt',0)>time.time()):
                return saved.get('warnings',[])
            return None
        saved={'signature':signature,'warnings':warnings,'retryAt':time.time()+300 if warnings else 0}
        self._index_write(store.asset_catalog.api,path,store.asset_catalog.api.json_bytes(saved))
        self.checkpoints[str(path)]=saved
        return warnings

    def ui_assets(self, store):
        import subprocess
        from platform_support import worker_command,process_options,quiet_command
        sources=list((store.game/'StudentAge_Data/StreamingAssets').rglob('*.bundle'))+list((store.game/'DLC').rglob('*.bundle'))
        if not sources: return []
        def snapshot():
            outputs=[p for name in ['preview-ui-v1','space-ui-v1','social-media-v1','minigame-images-v1'] for p in (game_cache(store.game)/name).rglob('*') if p.is_file()]
            outputs += [game_cache(store.game)/name for name in ['paper-catalog.json','gift-catalog.json'] if (game_cache(store.game)/name).is_file()]
            return [[str(p),p.stat().st_size,p.stat().st_mtime_ns] for p in sorted(sources+outputs)]
        # Items given up earlier stay given up while the game files are unchanged; they are listed, not retried.
        source_signature=[[str(p),p.stat().st_size,p.stat().st_mtime_ns] for p in sorted(sources)]
        known={key[3:]:record for key,record in self.load_attempts().items() if key.startswith('ui:') and isinstance(record,dict) and record.get('gaveUp') and record.get('signature')==source_signature}
        if known: self.update(abandoned=list(dict.fromkeys(self.get().get('abandoned',[])+[f'界面配图 {name}：{self.said(record)}' for name,record in known.items()])))
        signature=snapshot()
        saved=self.checkpoint(store,'ui',signature)
        if saved is not None:return saved
        self.update(status='running',phase='缓存原版界面与小游戏配图',percent=30)
        failed=[]
        with self.lock:
            if self.stop.is_set():return []
            command=worker_command(Path(__file__).with_name('warm_ui_assets.py'),store.game)+['--skip',json.dumps(sorted(known),ensure_ascii=False)]
            process=subprocess.Popen(quiet_command(command),stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',**process_options(quiet=True))
            self.process=process;self.built=True
        tail=[]
        try:
            # Progress lines arrive per finished item; anything else is error text.
            # The worker never occupies store.lock.
            for line in process.stdout:
                try:value=json.loads(line)
                except ValueError:
                    tail=(tail+[line.strip()])[-8:];continue
                if not isinstance(value,dict):continue
                if isinstance(value.get('failed'),list): failed=[(str(e[0]),str(e[1])) for e in value['failed'] if isinstance(e,list) and len(e)==2]
                done,total=value.get('done') or 0,value.get('total') or 0
                phase='重试未缓存的界面配图' if value.get('retrying') else '缓存原版界面与小游戏配图'
                self.update(status='running',phase=phase+(f' · {done}/{total}' if total else ''),percent=30+int(5*done/max(1,total)),done=done,total=total)
            process.wait()
            if process.returncode and not self.stop.is_set():raise RuntimeError('原版界面缓存未完成：'+self.missed('原版界面',None,'\n'.join(tail) or f'退出码 {process.returncode}'))
            if self.stop.is_set(): return []
            # The worker already tried each failing item MAX_TRIES times and once more at the end:
            # what is still missing is given up (until the game files change or a manual retry).
            abandoned=[]
            for name,message in failed:
                message=self.missed('界面配图 '+name,None,message)
                self.give_up(store,'ui:'+name,source_signature,message); abandoned.append(f'界面配图 {name}：{message}')
            if abandoned: self.update(abandoned=list(dict.fromkeys(self.get().get('abandoned',[])+abandoned)))
            self.checkpoint(store,'ui',snapshot(),[])
            return []
        finally:
            if process.poll() is None:process.kill();process.wait()
            with self.lock:self.process=None

    def wait_for(self,poll,label,on_progress=None,stall=900,retry=False):
        """Poll a worker until ready. Time out only while nothing changes; waiting
        behind the editor page's own requests never counts as a stall."""
        last=None;since=time.monotonic();retried=not retry
        while not self.stop.is_set():
            status=poll()
            if on_progress:on_progress(status)
            if status.get('status')=='ready' or (status.get('complete') and not status.get('active')):return status
            if status.get('status') in ('error','unavailable') and not status.get('active'):
                if status.get('status')=='error' and not retried:
                    # One transient failure (a killed worker, a busy disk) gets a second attempt.
                    retried=True;self.stop.wait(max(1,min(30,status.get('retryAfter') or 3)));since=time.monotonic();continue
                raise RuntimeError(status.get('message') or label+'缓存失败')
            mark=(status.get('status'),len(status.get('available') or []))
            if mark!=last or status.get('status')=='queued':last=mark;since=time.monotonic()
            if time.monotonic()-since>stall:raise RuntimeError(label+'长时间没有进展，已跳过，稍后自动重试')
            self.stop.wait(.3)
        return {}

    def scan(self):
        store=self.server.store
        # Prewarm only the project the user opened. Subscriptions remain available
        # through explicit pickers, without decoding every installed mod at startup.
        projects=[]
        active=getattr(store, 'active_project_id', None)
        if active:
            try: projects=[store.project(active)]
            except Exception: pass
        warnings=[];self.update(abandoned=[])
        # Live2D preview and model prewarming are temporarily paused.
        # Static portrait rendering remains available on demand.
        self.built=False
        assets=self.scan_media(store,projects,warnings)
        if self.stop.is_set(): return
        for name,label,stage in (('ui','原版界面与小游戏配图',self.ui_assets),):
            if self.stop.is_set(): return
            self.run_stage(store,name,label,stage,warnings)
        if self.stop.is_set(): return
        if self.built: assets=self.scan_media(store,projects,warnings,90,9)  # only when new pictures were just made
        if self.stop.is_set(): return
        abandoned=self.get().get('abandoned',[])
        phase='后台缓存完成' if not warnings else '部分素材缓存未完成'
        if not warnings and abandoned: phase=f'后台缓存完成 · 已放弃 {len(abandoned)} 项多次失败的素材'
        self.update(status='complete' if not warnings else 'error',phase=phase,percent=100 if not warnings else self.get()['percent'],assets=assets,warnings=list(dict.fromkeys(warnings))[:12],abandoned=abandoned[:12])

    def run_stage(self,store,name,label,stage,warnings):
        """A whole stage that keeps crashing follows the same policy as one item: after
        MAX_TRIES+RETRY_TRIES failed scans it is given up (listed, no longer blocking completion)."""
        key='stage:'+name;signature=[str(store.game)]
        given=self.abandoned(key,signature)
        if given:
            self.update(abandoned=list(dict.fromkeys(self.get().get('abandoned',[])+[f'{label}：{self.said(given)}'])));return
        try: warnings.extend(stage(store))
        except Exception as error:
            if self.stop.is_set(): return
            message=self.missed(label,error);attempts=self.load_attempts()
            record=attempts.get(key) if isinstance(attempts.get(key),dict) and attempts.get(key,{}).get('signature')==signature else {'signature':signature,'count':0}
            record['count']=record.get('count',0)+1;record['message']=message;attempts[key]=record;self.save_attempts(store)
            if record['count']>=MAX_TRIES+RETRY_TRIES:
                self.give_up(store,key,signature,message);self.update(abandoned=list(dict.fromkeys(self.get().get('abandoned',[])+[f'{label}：{message}'])))
            else: warnings.append(message)
        else:
            attempts=self.load_attempts()
            if key in attempts: attempts.pop(key,None);self.save_attempts(store)

    def scan_media(self,store,projects,warnings,start=0,span=30):
        cache=game_cache(store.game)
        manifest=auxiliary_cache(store.asset_catalog.settings_path.parent,'AssetCache/media-warmup-v1.json')
        try: previous=json.loads(manifest.read_text(encoding='utf-8'))
        except (OSError,ValueError): previous={}
        roots=[cache/name for name in ['assets','audio-cache','portrait-cache','minigame-images-v1','preview-ui-v1','space-ui-v1','social-media-v1']] + [p.path for p in projects]
        roots += [Path(row['path']) for row in store.asset_catalog.folders()['folders'].values() if row.get('path')]
        # Original assets and local mod media stay in their source location;
        # only their indexes and generated previews live in the selected cache.
        policy=getattr(store, 'project_preferences', None)
        ignored={Path(p) for p in policy.roots} if policy else set()
        roots=[p for p in roots if not policy or not policy.blocked(p)]
        found=self.files(roots,{cache.resolve(),manifest.parent.resolve(),*ignored})
        # Preserve dormant caches without reading their source files.
        from project_preferences import under
        scanned={os.path.normcase(os.path.abspath(p)) for p in roots}
        entries={p:r for p,r in previous.items() if p not in found and not under(p,scanned) and (not policy or not policy.blocked(p))};pending=[]
        previews=auxiliary_cache(store.asset_catalog.settings_path.parent,'PreviewCache')
        try:
            with os.scandir(previews) as listing: made={os.path.join(str(previews),entry.name) for entry in listing}
        except OSError: made=set()
        for path,stamp in found.items():
            old=previous.get(path,{})
            if old.get('stamp')==stamp and 'validation' in old and all(p in made or os.path.isfile(p) for p in old.get('outputs',[])): entries[path]=old
            else: pending.append((path,stamp))
        # Pickers read these answers when they need one; filling their memory with every picture would ask for each file again.
        store.asset_catalog.checked=entries
        if pending: self.update(status='running',phase='缓存全部图片与模组素材',percent=start,done=0,total=len(pending))
        def cache_file(path,stamp):
            outputs=[]
            if Path(path).suffix.lower() in IMAGES:
                outputs.append(str(preview_image(path,auxiliary_cache(store.asset_catalog.settings_path.parent,'PreviewCache'))))
            current=Path(path).stat()
            if stamp != [current.st_size,current.st_mtime_ns,current.st_ctime_ns]:
                self.wake.set();return
            from asset_catalog import IMAGES as PICKER_IMAGES, AUDIO
            validation=None
            if Path(path).suffix.lower() in PICKER_IMAGES|AUDIO:
                validation=store.asset_catalog._validate_file(Path(path),'audio' if Path(path).suffix.lower() in AUDIO else 'cg',Path(path).parent)
            entries[path]={'stamp':stamp,'outputs':outputs,'validation':validation}
        deferred=[];abandoned=[]
        for i,(path,stamp) in enumerate(pending):
            if self.stop.is_set(): return
            key='file:'+path;signature=json.dumps(stamp)
            given=self.abandoned(key,signature)
            if given: abandoned.append(Path(path).name+'：'+self.said(given))
            else:
                ok,message=self.attempt(store,key,signature,lambda:cache_file(path,stamp))
                if not ok and not self.stop.is_set(): deferred.append((path,stamp,message))
            self.update(done=i+1,total=len(pending),percent=start+int(span*.7*(i+1)/max(1,len(pending))))
            self.stop.wait(.005)
        for n,(path,stamp,message) in enumerate(deferred):
            if self.stop.is_set(): return
            key='file:'+path;signature=json.dumps(stamp)
            self.update(status='running',phase=f'重试未缓存的素材 · {n+1}/{len(deferred)} · '+Path(path).name)
            ok,message=self.attempt(store,key,signature,lambda:cache_file(path,stamp),tries=RETRY_TRIES)
            if not ok and not self.stop.is_set():
                self.give_up(store,key,signature,message); abandoned.append(Path(path).name+'：'+message)
        if abandoned: self.update(abandoned=list(dict.fromkeys(self.get().get('abandoned',[])+abandoned)))
        if pending or entries!=previous or not store.asset_catalog.hash_index_path.is_file():
            images=[{'_path':Path(p),'assetId':p,'name':Path(p).name} for p in found if p in entries and Path(p).suffix.lower() in IMAGES]
            store.asset_catalog._deduplicate_backgrounds(images)
        while store.asset_catalog.hash_progress()['running'] and not self.stop.is_set():
            status=store.asset_catalog.hash_progress()
            self.update(status='running',phase=f"整理全部素材索引 · {status['done']}/{status['total']}",percent=start+int(span*(.7+.3*status['percent']/100)),done=status['done'],total=status['total'])
            self.stop.wait(.2)
        if self.stop.is_set(): return
        # Delete only outputs owned by this manifest, never source images.
        live_outputs={p for row in entries.values() for p in row['outputs']}
        preview_root=auxiliary_cache(store.asset_catalog.settings_path.parent,'PreviewCache').resolve()
        for row in previous.values():
            for output in row.get('outputs',[]):
                p=Path(output)
                if output not in live_outputs and p.resolve().parent==preview_root: p.unlink(missing_ok=True)
        if entries!=previous:
            manifest.parent.mkdir(parents=True,exist_ok=True)
            self._index_write(store.asset_catalog.api,manifest,store.asset_catalog.api.json_bytes(entries))
        return len(entries)
