"""Editor music, with bundled tracks and a separate personal library; never written into Mods."""
import base64
import hashlib
import json
from functools import lru_cache
import threading
from pathlib import Path
from storage_paths import user_data_root
from user_preferences import latest, read
_lock=threading.RLock()
TITLE='遠い空へ'
SOURCE='https://cnt.kingrecords.co.jp/high-resolution/anime/3233.html'

@lru_cache(maxsize=1)
def builtin_tracks():
    path=Path(__file__).with_name('editor-music-builtin.json')
    return json.loads(path.read_text('utf-8')) if path.is_file() else []

def builtin_media(api, row):
    target=folder()/'Builtin'/(row['sha256']+'.m4a')
    with _lock:
        if target.is_file() and target.stat().st_size==row['bytes']:return target
        data=json.loads(Path(__file__).with_name(row['file']).read_text('utf-8'))
        raw=base64.b64decode(data['audio'],validate=True)
        if len(raw)!=row['bytes'] or hashlib.sha256(raw).hexdigest()!=row['sha256']:
            raise api.ApiError('内置音乐校验失败，请重新安装更新。',422)
        target.parent.mkdir(parents=True,exist_ok=True);api.atomic_write(target,raw)
        return target

def folder():return user_data_root()/'EditorMusic'
def settings(api,write=False):
    """A damaged file never silences the player: it counts as empty and stays beside the new one."""
    path=folder()/'player.json';value=(latest(path,api,'播放器设置') if write else read(path)) or {};rows=value.get('library')
    if rows is not None:value['library']=[r for r in rows if isinstance(r,dict) and all(isinstance(r.get(k),str) for k in ('id','file','name'))] if isinstance(rows,list) else []
    return {'mode':'list','collapsed':False,'volume':0.35,'playing':True,**value}
def access(store,api,payload=None):
    with _lock:
        pref=settings(api,payload is not None)
        if payload is not None:
            if 'data' in payload:
                try:raw=base64.b64decode(payload['data'],validate=True)
                except (ValueError,TypeError):raise api.ApiError('音乐文件无法读取。')
                suffix=Path(str(payload.get('fileName',''))).suffix.lower()
                if not raw or len(raw)>40*1024*1024 or suffix not in ('.mp3','.ogg','.wav','.m4a','.flac'):raise api.ApiError('请选择 40 MB 内的 MP3、OGG、WAV、M4A 或 FLAC。')
                valid=(raw[:3]==b'ID3' or raw[:2] in (b'\xff\xfb',b'\xff\xf3',b'\xff\xf2') or raw[:4] in (b'OggS',b'fLaC',b'RIFF') or raw[4:8]==b'ftyp')
                if not valid:raise api.ApiError('文件不是可识别的音频。')
                track_id=payload.get('trackId','tooi-sora')
                if track_id not in ('tooi-sora','odoriko','local'):raise api.ApiError('曲目无效。')
                if payload.get('transcode') == 'aac':
                    _,_,raw=api.prepare_audio_import(payload)
                    suffix='.m4a'
                digest=hashlib.sha256(raw).hexdigest();name=digest+suffix
                api.atomic_write(folder()/name,raw)
                if track_id=='tooi-sora':pref['track']=name
                elif track_id=='odoriko':pref['odoriko']=name
                else:
                    library=pref.setdefault('library',[])
                    if not any(r.get('id')=='local-'+digest for r in library):
                        library.append({'id':'local-'+digest,'file':name,'name':Path(str(payload.get('fileName','音乐')).replace('\\','/')).stem[:200] or '本地音乐','artist':'本地音乐'})
            for key in ('mode','collapsed','volume','playing'):
                if key not in payload:continue
                v=payload[key]
                if key=='mode' and v not in ('single','list','shuffle'):raise api.ApiError('播放模式无效。')
                if key=='collapsed' and type(v)!=bool:raise api.ApiError('收起状态无效。')
                if key=='playing' and type(v)!=bool:raise api.ApiError('播放状态无效。')
                if key=='volume' and (type(v) not in (float,int) or not 0<=v<=1):raise api.ApiError('音量无效。')
                pref[key]=v
            folder().mkdir(parents=True,exist_ok=True);api.atomic_write(folder()/'player.json',api.json_bytes(pref))
        tracks=[{'id':r['id'],'name':r['name'],'artist':r['artist'],'local':True,'bundled':True} for r in builtin_tracks()]
        if not tracks or (pref.get('track') and (folder()/pref['track']).is_file()):tracks.append({'id':'tooi-sora','name':TITLE,'artist':'市川淳 · 缘之空','source':SOURCE,'local':bool(pref.get('track') and (folder()/pref['track']).is_file())})
        if pref.get('odoriko') and (folder()/pref['odoriko']).is_file():tracks.append({'id':'odoriko','name':'踊り子','artist':'VAUNDY','local':True})
        for row in pref.get('library',[]):
            if isinstance(row,dict) and row.get('file') and api.safe_path(folder(),row['file']).is_file():
                tracks.append({'id':row['id'],'name':row['name'],'artist':row.get('artist','本地音乐'),'local':True})
        for ident,row in store.catalog_rows('AudioCfg').items():
            if row.get('type',1)==1 and 8 in (row.get('group') or []) and row.get('url'):
                tracks.append({'id':str(ident),'name':row.get('name') or row['url'],'artist':'原版空间 BGM','assetPath':row['url']})
        return {'tracks':tracks,'preferences':{k:pref[k] for k in ('mode','collapsed','volume','playing')}}
def media(api,track_id="tooi-sora"):
    row=next((r for r in builtin_tracks() if r['id']==track_id),None)
    if row:return builtin_media(api,row)
    pref=settings(api)
    if track_id in ('tooi-sora','odoriko'):name=pref.get('track' if track_id=='tooi-sora' else 'odoriko','')
    else:name=next((r.get('file','') for r in pref.get('library',[]) if isinstance(r,dict) and r.get('id')==track_id),'')
    path=api.safe_path(folder(),name)
    if not name or not path.is_file():raise api.ApiError('请先导入本地音乐。',404)
    return path
