"""Build an Apple Silicon application with its own relocatable Python runtime."""
from pathlib import Path
import ast
import importlib.metadata
import os
import plistlib
import re
import shutil
import subprocess

root = Path(__file__).resolve().parent.parent
app = Path(os.environ.get('STUDIO_APP_PATH', str(Path.home() / 'Applications/拾光工坊.app'))).expanduser().absolute()
if app.exists():
    raise SystemExit('目标已存在，请用 STUDIO_APP_PATH 指定新的应用路径。')
python_root = Path(os.environ['STUDIO_MAC_PYTHON_ROOT']).resolve()
dependencies = Path(os.environ['STUDIO_MAC_DEPENDENCIES']).resolve()
python = python_root / 'bin/python3.12'
if not python.is_file() or not (dependencies/'UnityPy').is_dir():
    raise SystemExit('Mac 构建运行环境或依赖不完整。')
version = next(ast.literal_eval(n.value) for n in ast.parse((root/'standalone/error_logs.py').read_text(encoding='utf-8')).body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='APP_VERSION' for t in n.targets))
numeric = re.search(r'\d+\.\d+\.\d+',version).group()
contents = app/'Contents';resources=contents/'Resources';engine=resources/'standalone'
(contents/'MacOS').mkdir(parents=True);engine.mkdir(parents=True)
# 在仓库目录中以相对路径编译：编译器会把源文件的路径写进程序，完整路径会带上打包者的用户名。
subprocess.run(['swiftc','-target','arm64-apple-macos14.0','desktop/StudioApp.swift','-o',str(contents/'MacOS/StudentAgeStudio'),'-framework','AppKit','-framework','WebKit'],cwd=root,check=True)
# 本机听写需要 macOS 26 的开发工具；缺少时应用改用按需下载的离线模型。
ear=subprocess.run(['swiftc','-O','-target','arm64-apple-macos14.0','desktop/Ear.swift','-o',str(contents/'MacOS/StudioEar'),'-framework','Speech','-framework','AVFoundation'],cwd=root,capture_output=True,text=True)
if ear.returncode:
    reason=ear.stderr.strip().splitlines()[-1][:200] if ear.stderr.strip() else str(ear.returncode)
    if os.environ.get('CI'):raise SystemExit('发布包缺少系统听写组件：'+reason)
    print('未包含系统听写组件：',reason)
for source in (root/'standalone').iterdir():
    if source.name != 'steamworks-runtime.json' and source.is_file() and source.suffix in ('.py','.js','.json','.html','.css','.png','.svg'):
        shutil.copy2(source,engine/source.name)
for notice in ('LICENSE','THIRD_PARTY_NOTICES.md'):shutil.copy2(root/notice,resources/notice)
ignore=shutil.ignore_patterns('__pycache__','*.pyc','.DS_Store')
for name in ('ui-assets','native'):
    shutil.copytree(root/'standalone'/name,engine/name,ignore=ignore)
# 立绘绘制程序是原创代码，随应用提供。Live2D 运行库是专有组件，仅在 STUDIO_CUBISM_CORE 指定文件时放入，公开发布的客户端不包含。
subprocess.run(['swiftc','-O','-target','arm64-apple-macos14.0','desktop/PortraitMetal.swift','-o',str(engine/'native/PortraitMetal'),'-framework','Metal','-framework','MetalKit','-framework','AppKit'],cwd=root,check=True)
if os.environ.get('STUDIO_CUBISM_CORE'):
    core=Path(os.environ['STUDIO_CUBISM_CORE']).expanduser().resolve()
    for source in (core,*core.parent.glob('Live2D-LICENSE.*')):shutil.copy2(source,engine/'native'/source.name)
elif not (engine/'native/libLive2DCubismCore.dylib').is_file():print('未包含 Live2D 运行库，动态立绘显示为静态图。')
runtime=resources/'python';(runtime/'bin').mkdir(parents=True);(runtime/'lib').mkdir()
shutil.copy2(python,runtime/'bin/python3.12');(runtime/'bin/python3').symlink_to('python3.12')
shutil.copy2(python_root/'lib/libpython3.12.dylib',runtime/'lib/libpython3.12.dylib')
shutil.copytree(python_root/'lib/python3.12',runtime/'lib/python3.12',ignore=shutil.ignore_patterns('site-packages','__pycache__','*.pyc','test','tests','idlelib','tkinter','_tkinter*','turtledemo','ensurepip','config-3.12-*'))
# 命令行入口指向打包者的 Python，在应用内无法使用；测试文件不随应用发布。
shutil.copytree(dependencies,runtime/'lib/python3.12/site-packages',ignore=lambda folder,names:ignore(folder,names)|{n for n in names if n in ('tests','.lock') or n=='bin' and Path(folder)==dependencies})
# uv 安装 Python 时写入了安装位置，应用不使用这些路径。
subprocess.run(['install_name_tool','-id','@rpath/libpython3.12.dylib',str(runtime/'lib/libpython3.12.dylib')],check=True,capture_output=True)
for source in (runtime/'lib/python3.12').glob('_sysconfigdata*.py'):
    source.write_text(source.read_text(encoding='utf-8').replace(str(python_root),'/python'),encoding='utf-8')
notices=resources/'ThirdPartyNotices';notices.mkdir()
for distribution in importlib.metadata.distributions(path=[str(dependencies)]):
    name=distribution.metadata.get('Name','unknown')
    for item in distribution.files or []:
        filename=Path(str(item)).name
        if any(word in filename.lower() for word in ('license','copying','notice')):
            origin=Path(distribution.locate_file(item))
            if origin.is_file():
                target=notices/name;target.mkdir(exist_ok=True);shutil.copy2(origin,target/filename)
# The copied runtime is independent of the developer's Python and user packages.
env={k:v for k,v in os.environ.items() if k not in ('PYTHONHOME','PYTHONPATH')};env['PYTHONNOUSERSITE']='1'
subprocess.run([str(runtime/'bin/python3'),'-B','-c','import ssl,sqlite3,ctypes,PIL,numpy,UnityPy,imageio_ffmpeg,fmod_toolkit,certifi; ssl.create_default_context().load_verify_locations(certifi.where()); print("MAC_RUNTIME_OK")'],env=env,check=True)
# Compiled here once. The app must not change after signing, so otherwise every start compiles everything again.
subprocess.run([str(runtime/'bin/python3'),'-m','compileall','-q','-j','0','-s',str(resources),'--invalidation-mode','unchecked-hash',str(engine),str(runtime/'lib/python3.12')],env=env,check=True)
# 不声明语言时，系统提供的文件夹选择窗口与右键菜单显示为英文。
info={'CFBundleName':'拾光工坊','CFBundleDisplayName':'拾光工坊 2.1','CFBundleDevelopmentRegion':'zh-Hans','CFBundleLocalizations':['zh-Hans'],'CFBundleIconFile':'studio.icns','CFBundleIdentifier':'local.shiguang.workshop','CFBundleVersion':numeric,'CFBundleShortVersionString':numeric,'StudioVersion':version,'CFBundleExecutable':'StudentAgeStudio','CFBundlePackageType':'APPL','LSMinimumSystemVersion':'14.0','NSHighResolutionCapable':True,'NSAppTransportSecurity':{'NSAllowsLocalNetworking':True},'NSPrincipalClass':'NSApplication','NSMicrophoneUsageDescription':'用于向 AI 助手语音输入。声音在本机识别，或交给所选的 AI 工具识别。'}
shutil.copy2(root/'desktop/studio.icns',resources/'studio.icns')
with (contents/'Info.plist').open('wb') as f:plistlib.dump(info,f)
# Sign native helpers and extension modules before signing their enclosing app.
macho={b'\xcf\xfa\xed\xfe',b'\xce\xfa\xed\xfe',b'\xca\xfe\xba\xbe',b'\xca\xfe\xba\xbf'}
for path in sorted(contents.rglob('*')):
    if path.is_file() and not path.is_symlink():
        with path.open('rb') as f:header=f.read(4)
        if header in macho:subprocess.run(['codesign','--force','--sign','-',str(path)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
subprocess.run(['codesign','--force','--deep','--sign','-',str(app)],check=True)
subprocess.run(['codesign','--verify','--deep','--strict',str(app)],check=True)
print(app)
