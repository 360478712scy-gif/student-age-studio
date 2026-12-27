"""Check a built client: its files, then its runtime with an empty game and its own data folder. The client itself is left as it was."""
import argparse,ast,json,os,plistlib,re,signal,subprocess,sys,tempfile,time,urllib.request
from pathlib import Path

SOURCE=Path(__file__).resolve().parents[1]
KINDS=('.py','.js','.json','.html','.css','.png','.svg')
PERSONAL=re.compile(rb'/(?:Users|home|private/tmp)/[^\s"\'`<>\\)]{1,80}')


def files(package):return {p for p in package.rglob('*') if p.is_symlink() or p.is_file()}


def same_sources(engine,mac):
    """Everything the packagers take from standalone/ is there as it is here, and nothing older is left."""
    here={p.name:p for p in (SOURCE/'standalone').iterdir() if p.is_file() and p.suffix in KINDS and not (mac and p.name=='steamworks-runtime.json')}
    packed={p.name:p for p in engine.iterdir() if p.is_file()}
    wrong=sorted(set(here)-set(packed))+sorted(n+' (old)' for n in set(packed)-set(here))+sorted(n+' (differs)' for n in set(here)&set(packed) if here[n].read_bytes()!=packed[n].read_bytes())
    assert not wrong,'The engine is not the one of this checkout: '+', '.join(wrong[:20])
    told=sorted(name+': '+found[0].decode(errors='replace') for name,path in packed.items() if (found:=PERSONAL.findall(path.read_bytes())))
    assert not told,'A folder of the author\'s computer is mentioned in '+'; '.join(told)
    assert not mac or any((engine/'__pycache__').glob('server.*.pyc')),'The engine was not compiled, every start would do it again'


def mac_parts(package,version):
    contents=package/'Contents';info=plistlib.loads((contents/'Info.plist').read_bytes())
    assert info['CFBundleShortVersionString']==re.search(r'\d+\.\d+\.\d+',version).group() and info['StudioVersion']==version,'The version of the bundle is not '+version
    assert info.get('NSMicrophoneUsageDescription') and info.get('CFBundleDevelopmentRegion')=='zh-Hans',info
    assert (contents/'Resources'/info['CFBundleIconFile']).stat().st_size>100000,'The icon is missing'
    for path in (contents/'MacOS'/info['CFBundleExecutable'],contents/'MacOS/StudioEar',contents/'Resources/standalone/native/PortraitMetal'):
        assert not PERSONAL.search(path.read_bytes()),path.name+' mentions a folder of the computer it was built on'
    heard=json.loads(subprocess.run([str(contents/'MacOS/StudioEar'),'--check'],capture_output=True,timeout=30,check=True).stdout.splitlines()[0])
    assert heard.get('state') in ('ready','needsDownload','unsupported'),heard


def missing(python,engine):
    """Every module that is imported anywhere in the engine can be found by the runtime that is shipped."""
    code='import sys;sys.path[:0]=[sys.argv[2],sys.argv[1]];from startup_diagnostics import missing_modules;print(",".join(missing_modules(sys.argv[1])))'
    out=subprocess.run([str(python),'-B','-c',code,str(engine),str(SOURCE/'desktop/windows')],capture_output=True,text=True,timeout=60,check=True,env=alone()).stdout.strip()
    assert not out,'The runtime lacks '+out


def alone(**more):
    env={k:v for k,v in os.environ.items() if not k.startswith(('STUDIO_','PYTHON'))}
    return {**env,'PYTHONNOUSERSITE':'1','PYTHONDONTWRITEBYTECODE':'1','STUDIO_UPDATE_MANAGED':'1',**more}


def check(package):
    package=Path(package).resolve();mac=package.suffix=='.app';before=files(package)
    version=next(ast.literal_eval(n.value) for n in ast.parse((SOURCE/'standalone/error_logs.py').read_text(encoding='utf-8')).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='APP_VERSION' for t in n.targets))
    if mac:
        resources=package/'Contents/Resources';engine=resources/'standalone';python=resources/'python/bin/python3'
        command=[str(python),'-B',str(engine/'update_bootstrap.py')]
        mac_parts(package,version);missing(python,engine)
    else:
        engine=package/'runtime/_internal/standalone';command=[str(package/'runtime/StudioEngine.exe'),'--server-only']
        for name in ('icons/studio.ico','icons/studio-day.ico'):assert (package/'runtime/_internal'/name).is_file(),name+' is missing'
    same_sources(engine,mac)
    with tempfile.TemporaryDirectory(prefix='studio-package-check-',ignore_cleanup_errors=True) as d:
        root=Path(d);ready=root/'ready.json'
        for n in ('Game','Mods','Workshop','Cache'):(root/n).mkdir()
        env=alone(STUDIO_USER_DATA_ROOT=str(root/'User'),STUDIO_CACHE_ROOT=str(root/'Cache'),STUDIO_BACKUP_ROOT=str(root/'Backups'))
        places=['--game',str(root/'Game'),'--mods',str(root/'Mods'),'--workshop',str(root/'Workshop')]
        # The command that AI tools are given to connect with.
        tools=subprocess.run([*command,'--mcp','--check',*places],env=env,capture_output=True,timeout=120)
        assert tools.returncode==0,'The MCP service does not start: '+(tools.stdout+tools.stderr).decode('utf-8','replace')[-2000:]
        with (root/'backend.log').open('w',encoding='utf8') as log:
            # A background job inherits an ignored interrupt; the window never does.
            heed={'preexec_fn':lambda:signal.signal(signal.SIGINT,signal.SIG_DFL)} if mac else {}
            process=subprocess.Popen([*command,'--ready-file',str(ready),*places],env=env,stdout=log,stderr=log,**heed)
            try:
                deadline=time.monotonic()+60
                while not ready.exists() and time.monotonic()<deadline:
                    if process.poll() is not None:raise RuntimeError((root/'backend.log').read_text(encoding='utf8'))
                    time.sleep(.1)
                if not ready.exists():raise RuntimeError('Packaged backend did not start')
                url=json.loads(ready.read_text(encoding='utf8'))['url'];origin,token=url.split('/#')
                def get(path,auth=True):
                    req=urllib.request.Request(origin+path,headers={'X-Studio-Token':token} if auth else {})
                    with urllib.request.urlopen(req,timeout=20) as response:return response.read()
                # The page loads its scripts and styles in packs; a file that did not travel along is simply missing in there.
                packs=json.loads((SOURCE/'standalone/desk-packs.json').read_text(encoding='utf-8'))
                assert re.search(rb'/pack/core\.js\?v=[0-9a-f]+',get('/')),'The start page does not load the core pack'
                for name,pack in packs.items():
                    for kind in ('js','css'):
                        body=get(f'/pack/{name}.{kind}').decode() if pack.get(kind) else ''
                        lost=[file for file in pack.get(kind,[]) if '/* '+file+' */' not in body]
                        assert not lost,f'{name}.{kind} lacks '+', '.join(lost)
                status=json.loads(get('/api/updates'));assert status['managed'] is True and status['currentVersion']==version,status
                if mac:  # the way the window ends it
                    process.send_signal(signal.SIGINT);assert process.wait(timeout=15)==0,'The backend did not leave in order'
                print(json.dumps({'result':'NATIVE_RUNTIME_SMOKE_OK','version':version,'managedUpdates':True,'nativeWindowInteraction':'not tested'},ensure_ascii=False))
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:process.wait(timeout=10)
                    except subprocess.TimeoutExpired:process.kill();process.wait()
                # On Windows a start writes the prompt for AI tools next to the program, with the folder of this computer in it.
                for path in files(package)-before:path.unlink()
    if mac:subprocess.run(['codesign','--verify','--deep','--strict',str(package)],check=True)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('package');check(p.parse_args().package)
