"""Original game preview UI resources, read from the installed game into a small cache."""
from storage_paths import game_cache
from pathlib import Path
import json
import threading

_lock = threading.Lock()
_VERSION = 7
_SPRITES = {'dialogue':'common5/img_talk_content','name':'common5/img_talk_name','history':'common2/img_duihua3','aside':'common3/img_box_2','history-name':'main/img_bianyuanmohu', **{'option-'+state:'evt/btn_option_'+state for state in ('normal','highlight','select','disable')}}
_SPRITES.update({'plane':'item/img_zfj','key-bg':'common5/img_key_bg', **{'key-'+key:'keys/icon_key_'+key for key in ('tab','shift','ctrl','esc')}})
# 限时条、效果提示、悬停说明、人格标签、物品底板、日志的关闭按钮；括号里的中文包放着带字的那一份。
_SPRITES.update({'side-tips':'keys/img_side_tips','clock':'keys/img_clock_2','desc':'keys/img_desc_bg_3','tag':'evt/img_tag','item-box':'common5/img_talk_item2','close':'common4/btn_close3','close-hover':'common4/btn_close','close-press':'common4/btn_close2','key-shape':'common5/img_key_bg'})
# 整张的贴图：鼠标、文字里的图标、留言桌面和纸条。(资源包开头, 路径结尾, 最长边)
_TEXTURES = {'cursor':('textures_assets__','/cursor/hand2_normal.png',0),'cursor-down':('textures_assets__','/cursor/hand2_click.png',0),'icons':('textures_assets_icon_','/icon/icon202312.png',1024),'desk':('textures_assets_big_','/bg_desk.png',0),**{f'msg-{n}':('textures_assets__',f'/msg/img_msg_{n}.png',0) for n in range(10501,10506)}}
_FONTS = {'sans':'SourceHanSansCN-Medium','serif':'SourceHanSerifCN-Heavy'}
_NUMBER = 'Righteous-Regular'  # 倒计时的数字
# 有几张底图在原版里乘过固定的底色：物品底板、日志里旁白的底框。
_TINTS = {'item-box':'#f8f2e8','aside':'#ffffed'}
_COLORS = {'male':[1603,1604,1614,1615], 'female':[1605,1606,1616,1617], 'neutral':[1607,1608,1609,1610]}

def _bundles(game):
    """读游戏包的一套工具：load 读一个包，connected 连同它依赖的包一起读，sources 记下读过哪些文件。"""
    from extract_game_assets import UnityPy,connect_dependencies,bundle_members
    folder=game/'StudentAge_Data/StreamingAssets/aa/StandaloneWindows64';bundles=list(folder.rglob('*.bundle'));sources={};index={}
    def load(path):
        st=path.stat();sources[str(path.relative_to(game))]=[st.st_size,st.st_mtime_ns];return UnityPy.load(str(path))
    def connected(path):
        if not index:
            for item in bundles:
                for member in bundle_members(item):index[member.lower()]=item
        env=load(path);connect_dependencies(env,dict(index));return env
    return folder,bundles,sources,load,connected

def _pictures(folder,connected,wanted):
    images={}
    for group in {v.split('/')[0] for v in wanted.values()}:
        path=next(folder.glob('localization-assets-chinese(simplified)*.bundle')) if group=='keys' else next(folder.rglob(group+'_*.bundle'));env=connected(path)
        names={v.split('/')[1]:k for k,v in wanted.items() if v.startswith(group+'/')}
        for obj in list(env.objects):
            if obj.type.name=='Sprite':
                sprite=obj.parse_as_object()
                if sprite.m_Name in names:images[names[sprite.m_Name]]=sprite.image.convert('RGBA')
    if len(images)!=len(wanted):raise FileNotFoundError('游戏对话界面贴图不完整')
    return images

def _write(path,data):
    tmp=path.with_name(path.name+'.tmp')
    data.save(tmp,format='PNG') if hasattr(data,'save') else tmp.write_bytes(data)
    tmp.replace(path)

def _textures(folder,load,wanted):
    out={}
    for start in {_TEXTURES[k][0] for k in wanted}:
        env=load(next(p for p in folder.glob('*.bundle') if p.name.startswith(start)));entries=dict(env.container.items());whole={o.peek_name():o for o in env.objects if o.type.name=='Texture2D'}
        for key in wanted:
            group,tail,limit=_TEXTURES[key]
            if group!=start:continue
            ptr=next((v for n,v in entries.items() if n.lower().endswith(tail)),None)
            if ptr is None:continue
            # 路径指向的可能是图集里的一格，要取整张贴图
            image=(whole.get(tail.rsplit('/',1)[1].removesuffix('.png')) or ptr.deref()).parse_as_object().image.convert('RGBA')
            if limit and max(image.size)>limit:image.thumbnail((limit,limit))
            out[key]=image
    return out

def _number_font(folder,load):
    for path in folder.glob('prefabs_assets_evt_*.bundle'):
        for obj in load(path).objects:
            if obj.type.name=='Font':
                font=obj.parse_as_object()
                if font.m_Name==_NUMBER:return bytes(font.m_FontData)
    return None

def _extra(game,cache,have):
    """旧缓存缺的图片和字体单独补上，不必把整套界面重取一遍。每一项各自成败，取不到的界面用画出来的样子代替。"""
    files,sources=[],{}
    sprites={k:v for k,v in _SPRITES.items() if k+'.png' not in have and not any(f.startswith(k+'-') for f in have)};textures=[k for k in _TEXTURES if k+'.png' not in have]
    if not sprites and not textures and 'number.otf' in have:return files,sources
    folder,_,sources,load,connected=_bundles(game)
    def keep(name,data):_write(cache/name,data);files.append(name)
    for group in {v.split('/')[0] for v in sprites.values()}:
        try:
            for key,picture in _pictures(folder,connected,{k:v for k,v in sprites.items() if v.split('/')[0]==group}).items():keep(key+'.png',_tinted(key,picture))
        except Exception:pass
    if textures:
        try:
            for key,picture in _textures(folder,load,textures).items():keep(key+'.png',picture)
        except Exception:pass
    if 'number.otf' not in have:
        try:
            data=_number_font(folder,load)
            if data:keep('number.otf',data)
        except Exception:pass
    return files,sources

def _tinted(key,picture):
    if key not in _TINTS:return picture
    from PIL import Image,ImageChops
    out=ImageChops.multiply(picture,Image.new('RGBA',picture.size,_TINTS[key]));out.putalpha(picture.getchannel('A'));return out

def _complete(game,cache,saved):
    """补上旧缓存缺的几项；补不上就照旧用，下次启动不再重试同一版本。"""
    old=[f for f in saved['files'] if f.startswith('aside-')];kept=[f for f in saved['files'] if f not in old]  # 旁白底框原先按性别染成三张，颜色也不对
    try:files,sources=_extra(game,cache,set(kept))
    except Exception:return saved  # 没有游戏文件或格式不同时，界面用画出来的样子代替
    if files or saved.get('version')!=_VERSION:
        saved={**saved,'version':_VERSION,'files':[*kept,*files],'sources':{**saved['sources'],**sources}}
        _write(cache/'manifest.json',json.dumps(saved,ensure_ascii=False).encode('utf8'))
        for name in old:(cache/name).unlink(missing_ok=True)
    return saved

def resources(game):
    game=Path(game);cache=game_cache(game) / 'preview-ui-v1';manifest=cache/'manifest.json'
    with _lock:
        if manifest.is_file():
            saved=json.loads(manifest.read_text(encoding='utf8'))
            if saved.get('version') in (4,5,6,_VERSION) and saved.get('reference')==[2560,1440] and all((cache/name).is_file() for name in saved['files']) and all((game/path).is_file() and [(game/path).stat().st_size,(game/path).stat().st_mtime_ns]==stamp for path,stamp in saved['sources'].items()):return saved if saved['version']==_VERSION else _complete(game,cache,saved)
        from PIL import Image,ImageChops
        folder,bundles,sources,load,connected=_bundles(game);files=[];palette={};cache.mkdir(parents=True,exist_ok=True)
        for path in folder.glob('*cfgs*.bundle'):
            env=load(path)
            for name,obj in env.container.items():
                if name.lower().endswith('/zh-cn/colorcfg.json'):palette=json.loads(obj.read().m_Script);break
            if palette:break
        if not palette:raise FileNotFoundError('未能读取游戏的界面颜色配置')
        # Resolve only these atlases and fonts; never enumerate or cache mod content.
        first={k:v for k,v in _SPRITES.items() if k in ('dialogue','name','history','history-name','plane','key-bg') or k.startswith(('option-','key-')) and k!='key-shape'}
        images=_pictures(folder,connected,first)
        def save(name,picture):
            _write(cache/name,picture);files.append(name)
        colors={}
        for gender,ids in _COLORS.items():
            colors[gender]=[palette[str(i)]['color'] for i in ids]
            for key in ('dialogue','name','history','history-name'):
                color=colors[gender][2 if key in ('name','history-name') else 0]
                original=images[key];tint=Image.new('RGBA',original.size,color);tinted=ImageChops.multiply(original,tint);tinted.putalpha(original.getchannel('A'));save(key+'-'+gender+'.png',tinted)
        for key in images:
            if key=='key-bg':
                bg=Image.new('RGBA',images[key].size,(0,0,0,0));bg.putalpha(images[key].getchannel('A').point(lambda a:round(a*.298039)));save(key+'.png',bg)
            elif key.startswith(('option-','key-')) or key=='plane':save(key+'.png',images[key])
        fonts={}
        # The serif source font is an Addressables dependency, not always in fonts_assets.
        font_paths=[p for p in bundles if p.name.startswith(('fonts_assets_','prefabs_assets_evt_'))]
        for path in font_paths:
            env=connected(path)
            for obj in list(env.objects):
                if obj.type.name=='MonoBehaviour':
                    try:
                        d=obj.read_typetree()
                        if d.get('m_Name')=='SourceHanSerifCN-Heavy SDF':
                            from UnityPy.classes import PPtr
                            ptr=PPtr(**d['m_SourceFontFile'],assetsfile=obj.assets_file);font=ptr.deref().parse_as_object();fonts['serif']=bytes(font.m_FontData)
                    except (ValueError,KeyError,FileNotFoundError):pass
                elif obj.type.name=='Font':
                    font=obj.parse_as_object()
                    for key,name in _FONTS.items():
                        if font.m_Name==name:fonts[key]=bytes(font.m_FontData)
            if len(fonts)==2:break
        if len(fonts)!=2:raise FileNotFoundError('未能读取游戏原版字体')
        for key,data in fonts.items():
            name=key+'.otf';_write(cache/name,data);files.append(name)
        from paper_ui import extract
        paper_files,paper_sources=extract(game,cache);files.extend(paper_files);sources.update(paper_sources)
        more,seen=_extra(game,cache,set(files));files.extend(more);sources.update(seen)
        result={'version':_VERSION,'files':files,'colors':colors,'sources':sources,'source':'installed-game','reference':[2560,1440]}
        _write(manifest,json.dumps(result,ensure_ascii=False).encode('utf8'));return result

def resource_file(game,name):
    result=resources(game)
    if name not in result['files']:raise FileNotFoundError('未知的预览界面资源')
    return game_cache(Path(game)) / 'preview-ui-v1'/name
