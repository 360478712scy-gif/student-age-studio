"""Regular WebView2 edition. The optional bundled edition uses electron-backend.py."""
import argparse
import json
import os
from pathlib import Path
import runpy
import sys
import threading
import time
import uuid

ROOT = Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parents[2]))
WORKER = '--extract' in sys.argv or '--server-only' in sys.argv or '--diagnose-runtime' in sys.argv
WINDOW_SHOWN = False
BASE_WEB = ROOT / 'standalone'
sys.path.insert(0,str(BASE_WEB))
from update_bootstrap import select_web, RESTART_EXIT
os.environ['STUDIO_BASE_WEB']=str(BASE_WEB)
os.environ['STUDIO_INSTALL_ROOT']=str(Path(sys.executable).resolve().parent.parent) if getattr(sys,'frozen',False) else str(ROOT)
# Source/QA runs cannot install remote updates. The supervising launcher enables packaged runs.
if not getattr(sys,'frozen',False):os.environ['STUDIO_UPDATE_MANAGED']='0'
WEB = Path(os.environ['STUDIO_ACTIVE_WEB']) if WORKER and os.environ.get('STUDIO_ACTIVE_WEB') else select_web(BASE_WEB)
os.environ['STUDIO_ACTIVE_WEB']=str(WEB)
sys.path.insert(0,str(WEB))
if hasattr(sys.stdout,'reconfigure'): sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr,'reconfigure'): sys.stderr.reconfigure(encoding='utf-8')

WEBVIEW_REQUIREMENT = ('未检测到可用的 Microsoft Edge WebView2 Runtime。\n'
    '编辑器不能使用旧的 IE 内核，否则会出现布局错乱并停在“正在读取模组”。\n\n'
    '请安装或修复微软 WebView2 Evergreen Runtime 后重新打开编辑器：\n'
    'https://developer.microsoft.com/zh-cn/microsoft-edge/webview2/\n\n'
    '本次未打开模组，也未修改模组文件。')

# pywebview's own words, should it come to show one of them.
WORDS = {'global.quitConfirmation': '退出拾光工坊', 'global.ok': '确定', 'global.quit': '退出', 'global.cancel': '取消', 'global.saveFile': '保存文件',
         'windows.fileFilter.allFiles': '所有文件', 'windows.fileFilter.otherFiles': '其他文件类型'}
# What a folder panel asks for, as in StudioApp.swift.
FOLDERS = {'portrait': '人物立绘', 'background': '场景', 'cg': 'CG', 'audio': '声音', 'video': '视频素材', 'social': '动态配图', 'avatar': '人物头像', 'item': '物品图片', 'mods': '可编辑模组', 'game': '游戏', 'cache': '缓存', 'backup': '备份', 'comfyui': 'ComfyUI '}
panel = {'title': '选择文件夹'}

def speak_chinese():
    """WebView2 and Windows have words of their own: menus, dialogs, hints on fields, the page for an address that does not answer, folder
    panels. They take the language of Windows unless they are told. None of this may keep the editor from starting."""
    os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS']=(os.environ.get('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS','')+' --lang=zh-CN').strip()
    try:  # pywebview has no setting for the language
        from webview.platforms import edgechromium
        create = edgechromium.CoreWebView2CreationProperties
        def properties():
            made = create()
            try: made.Language = 'zh-CN'
            except Exception: pass
            return made
        edgechromium.CoreWebView2CreationProperties = properties
    except Exception: pass
    try:  # nor for the title of a folder panel
        from webview.platforms.winforms import OpenFolderDialog
        show = OpenFolderDialog.show
        OpenFolderDialog.show = lambda parent=None, folder=None, several=False, title=None: show(parent, folder, several, title or panel['title'])
    except Exception: pass
    try:  # the panels of Windows, where its Chinese texts are installed
        import ctypes
        ctypes.WinDLL('kernel32').SetProcessPreferredUILanguages(8, ctypes.create_unicode_buffer('zh-CN\0'), None)
    except Exception: pass

def explain_empty_window():
    """Windows that share a profile need equal settings. While a version from before the Chinese ones is still open, WebView2 refuses this
    window, and pywebview would leave it empty without a word."""
    try:
        from webview.platforms import edgechromium
        ready = edgechromium.EdgeChrome.on_webview_ready
        def answered(self, sender, args):
            ready(self, sender, args)
            try:
                if args.IsSuccess or self.form.IsDisposed or not self.form.Visible: return
                from error_logs import ErrorLogs
                logs, detail = ErrorLogs(), str(args.InitializationException)
                name = logs.write(detail=detail, operation='创建编辑器窗口')
                notice(('另一个拾光工坊窗口仍在运行，且版本或缓存设置不同，无法同时显示。请关闭该窗口后重新打开。' if '8007139f' in detail.lower()  # ERROR_INVALID_STATE
                    else 'WebView2 未能启动，编辑器无法显示。请重新打开；仍无法显示时，修复或重新安装 WebView2 Runtime。')
                    +'\n\n详细日志：\n'+(str(logs.root / name) if name else '错误日志无法写入：' + str(logs.root)), '拾光工坊 2.1 · 启动诊断')
                self.form.Close()
            except Exception: pass
        edgechromium.EdgeChrome.on_webview_ready = answered
    except Exception: pass

def notice(text, title):
    """A message of Windows. Its button speaks the language of Windows, so it is named while the message opens; whatever happens to that, the message appears."""
    import ctypes
    from ctypes import wintypes
    user, hook = ctypes.WinDLL('user32'), None
    try:
        Watcher = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
        user.SetDlgItemTextW.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.LPCWSTR]
        user.SetWindowsHookExW.argtypes, user.SetWindowsHookExW.restype = [ctypes.c_int, Watcher, wintypes.HINSTANCE, wintypes.DWORD], wintypes.HHOOK
        user.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
        @Watcher
        def opening(code, window, _):
            if code == 5:  # HCBT_ACTIVATE. The only button of a message has the number of OK or of Cancel
                for button in (1, 2): user.SetDlgItemTextW(window, button, '确定')
            return 0
        hook = user.SetWindowsHookExW(5, opening, None, ctypes.WinDLL('kernel32').GetCurrentThreadId())  # WH_CBT, for this thread only
    except Exception: pass
    user.MessageBoxW(None, text, title, 16)
    if hook: user.UnhookWindowsHookEx(hook)

def require_modern_webview():
    import importlib
    guilib = importlib.import_module('webview.guilib')
    guilib.forced_gui_ = 'edgechromium'
    from webview.platforms import winforms
    if winforms.renderer != 'edgechromium':
        raise RuntimeError('WEBVIEW_REQUIREMENT: ' + WEBVIEW_REQUIREMENT)

def starting_theme(settings):
    """Night or day before the page is up: the author's choice, else the Windows app mode."""
    try: chosen = json.loads(Path(settings).read_text(encoding='utf-8')).get('theme')
    except (OSError, ValueError, AttributeError): chosen = None
    if chosen in ('night', 'day'): return chosen
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
            return 'day' if winreg.QueryValueEx(key, 'AppsUseLightTheme')[0] else 'night'
    except (ImportError, OSError): return 'day'

def allow_microphone(window, origin):
    """The page asks for the microphone for voice input. Without an answer here WebView2 would ask again at every start,
    because the address has a new port each time. Windows' own privacy switch still applies."""
    try:
        from System import Action
        from Microsoft.Web.WebView2.Core import CoreWebView2PermissionKind, CoreWebView2PermissionState
        from webview.platforms.winforms import BrowserView
        form = BrowserView.instances[window.uid]
        def decide(sender, args):
            if args.PermissionKind == CoreWebView2PermissionKind.Microphone and str(args.Uri).startswith(origin + '/'):
                args.State = CoreWebView2PermissionState.Allow
        def attach(): form.browser.webview.CoreWebView2.PermissionRequested += decide
        if form.InvokeRequired: form.Invoke(Action(attach))
        else: attach()
    except Exception: pass  # WebView2 then shows its own question

def dress(window, shown):
    """Title bar and taskbar icon follow the page. Cosmetic only: a failure must never reach the author."""
    try:
        import ctypes
        from System import Action
        from System.Drawing import Icon
        form = window.native
        picture = ROOT / 'icons' / ('studio-day.ico' if shown == 'day' else 'studio.ico')
        if not picture.is_file(): picture = ROOT / 'desktop/windows' / picture.name
        def apply():
            if picture.is_file(): form.Icon = Icon(str(picture))
            dark = ctypes.c_int(0 if shown == 'day' else 1)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(ctypes.c_void_p(form.Handle.ToInt64()), 20, ctypes.byref(dark), ctypes.sizeof(dark))
        if form.InvokeRequired: form.BeginInvoke(Action(apply))
        else: apply()
    except Exception: pass

def main():
    if '--diagnose-runtime' in sys.argv:
        from startup_diagnostics import diagnostic_cli
        raise SystemExit(diagnostic_cli(sys.argv[1:]))
    if '--extract' in sys.argv:
        i=sys.argv.index('--extract'); name=sys.argv[i+1]
        # Any script of the selected version. A fixed list would refuse workers that an online update brings along later.
        if not name.isidentifier() or not (WEB/(name+'.py')).is_file(): raise ValueError('后台组件缺失，请重新安装完整客户端。')
        sys.argv=[str(WEB/(name+'.py')),*sys.argv[i+2:]]
        runpy.run_path(sys.argv[0],run_name='__main__'); return
    import webbrowser
    from child_processes import Outside, own_children, responds
    child_job = own_children()
    webbrowser.register('outside', None, Outside(), preferred=True)
    import server
    if '--server-only' in sys.argv:
        sys.argv.remove('--server-only'); server.main(); return
    p=argparse.ArgumentParser(); p.add_argument('--port',type=int,default=0)
    for name in ('game','mods','workshop','qa-ready','qa-script','qa-result','qa-location-settings','qa-storage'): p.add_argument('--'+name)
    p.add_argument('--qa-debug-port',type=int)
    args=p.parse_args(); args.web_root=str(WEB)
    if args.qa_debug_port: os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS']='--remote-debugging-port='+str(args.qa_debug_port)
    from storage_paths import user_data_root, cache_root
    storage=Path(args.qa_storage) if args.qa_storage else user_data_root()/'WebView2'
    browser_cache=cache_root()/'WebView2'
    try:
        browser_cache.mkdir(parents=True,exist_ok=True)
    except OSError:
        pass  # Keep the settings UI available when the chosen drive is offline.
    else:
        os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS']=(os.environ.get('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS','')+' --disk-cache-dir="'+str(browser_cache)+'"').strip()
    storage.mkdir(parents=True,exist_ok=True)
    import ctypes
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("StudentAgeStudio.WebView2")
    os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS']=(os.environ.get('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS','')+' --autoplay-policy=no-user-gesture-required').strip()
    require_modern_webview()
    speak_chinese(); explain_empty_window()
    host=server.create_server(args)
    threading.Thread(target=host.serve_forever,daemon=True).start()
    import webview
    close_state={'approved':False,'checking':False,'request':None}
    class Bridge:
        def close_result(self, request_id, allowed, error=''):
            if not close_state['checking'] or request_id != close_state['request']: return False
            close_state['checking']=False
            if allowed is True and not error:
                close_state['approved']=True; window.destroy()
            return True
        def show_theme(self, shown):
            dress(window, 'day' if shown == 'day' else 'night')
        def choose_game(self): return self.choose_folder('game')
        def choose_mods(self): return self.choose_folder('mods')
        def choose_folder(self, kind=None):
            panel['title']='选择'+FOLDERS.get(kind,'素材')+'文件夹'
            result=window.create_file_dialog(webview.FileDialog.FOLDER)
            return result[0] if result else None
    from error_logs import APP_VERSION, display_version
    theme=starting_theme(host.display_path)
    window=webview.create_window(('拾光工坊 · ' if display_version(APP_VERSION).startswith('1.') else '拾光工坊 2.1 · ')+'学生时代模组编辑器 · '+display_version(APP_VERSION),host.origin+'/#'+host.token,js_api=Bridge(),width=1440,height=920,min_size=(1040,700),background_color='#f1f7fc' if theme=='day' else '#060b10',text_select=True,maximized=True)
    def restart_update():
        host.update_restart_requested=True;close_state['approved']=True;window.destroy()
    host.request_update_restart=restart_update
    loaded=threading.Event(); window.events.loaded += loaded.set
    window.events.loaded += lambda: allow_microphone(window, host.origin)
    def mark_shown():
        global WINDOW_SHOWN
        WINDOW_SHOWN = True
        dress(window, theme)
        ready_path = os.environ.get('STUDIO_STARTUP_READY')
        if ready_path:
            try: Path(ready_path).write_text('shown', encoding='ascii')
            except OSError: pass
    window.events.shown += mark_shown
    def closing():
        if close_state['approved'] or not loaded.is_set(): return True
        if close_state['checking']: return False
        close_state['checking']=True
        request_id=uuid.uuid4().hex; close_state['request']=request_id
        def decide():
            if not responds(window):
                close_state['checking']=False
                if window.create_confirmation_dialog('退出拾光工坊','界面没有响应。退出后，未保存的修改将在下次打开时从草稿恢复。'):
                    close_state['approved']=True; window.destroy()
                return
            try:
                script="""(async()=>{let allowed=false,error='';try{allowed=window.STUDIO_REQUEST_CLOSE?await window.STUDIO_REQUEST_CLOSE():!(window.STUDIO_HAS_UNSAVED_CHANGES&&window.STUDIO_HAS_UNSAVED_CHANGES());}catch(e){error=String(e.message||e);}await window.pywebview.api.close_result(%s,allowed===true,error);})();true;""" % json.dumps(request_id)
                window.evaluate_js(script)
            except Exception: close_state['checking']=False
        threading.Thread(target=decide,daemon=True).start(); return False
    window.events.closing += closing
    def ready():
        if args.qa_ready: Path(args.qa_ready).write_text(json.dumps({'url':host.origin,'token':host.token,'pid':os.getpid(),'frozen':getattr(sys,'frozen',False),'executable':sys.executable}),encoding='utf-8')
        if args.qa_script:
            try:
                time.sleep(5);result=window.evaluate_js(Path(args.qa_script).read_text(encoding='utf-8'))
                Path(args.qa_result).write_text(json.dumps({'ok':True,'result':result},ensure_ascii=False),encoding='utf-8')
            except Exception as e: Path(args.qa_result).write_text(json.dumps({'ok':False,'error':str(e)}),encoding='utf-8')
    try: webview.start(ready,localization=WORDS,gui='edgechromium',private_mode=False,storage_path=str(storage))
    finally:
        host.shutdown();host.server_close()
        import portraits
        portraits.shutdown()
    if host.update_restart_requested:raise SystemExit(RESTART_EXIT)

if __name__=='__main__':
    try: main()
    except Exception as error:
        from update_bootstrap import rollback_failed_start
        if not WORKER and rollback_failed_start():raise SystemExit(RESTART_EXIT)
        from error_logs import ErrorLogs
        logs = ErrorLogs()
        name = logs.write(error, operation='启动 Windows 应用')
        diagnostic = str(logs.root / name) if name else '错误日志无法写入：' + str(logs.root)
        if not WORKER and not WINDOW_SHOWN:
            from startup_diagnostics import classify_failure, write_report
            report = classify_failure(error, os.environ.get('STUDIO_INSTALL_ROOT', ROOT.parent))
            report['logPath'] = str(logs.root / name) if name else ''
            report_path = os.environ.get('STUDIO_STARTUP_REPORT')
            if report_path:
                try:
                    write_report(report, report_path)
                    raise SystemExit(43)  # The supervising launcher owns the one failure window.
                except OSError: pass
            launcher = Path(os.environ.get('STUDIO_INSTALL_ROOT', ROOT.parent)) / '拾光工坊.exe'
            if launcher.is_file():
                import subprocess
                import tempfile
                with tempfile.TemporaryDirectory(prefix='studio-startup-error-') as directory:
                    report_path = write_report(report, Path(directory) / 'report.json')
                    subprocess.run([str(launcher), '--startup-error', str(report_path)], check=False)
                raise SystemExit(43)
            notice(report['summary']+'\n\n详细日志：\n'+diagnostic,'拾光工坊 2.1 · 启动诊断')
        elif not WORKER:
            from startup_diagnostics import cause
            why = cause(error)
            notice('编辑器意外停止'+('：'+why if why else '')+'。未保存的修改保留在草稿中，重新打开后恢复。\n\n详细日志：\n'+diagnostic,'拾光工坊 2.1')
        raise
