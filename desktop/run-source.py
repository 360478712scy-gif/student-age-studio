#!/usr/bin/env python3
"""Run the existing Mac WKWebView host against source; produces no app/package."""
import os
import plistlib
from pathlib import Path
import subprocess
import sys
import tempfile


def main():
    if sys.platform != 'darwin':
        raise SystemExit('此入口用于 Mac 原生源码预览。Windows 请使用现有 WebView2 开发入口。')
    root=Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='student-age-source-host-') as temporary:
        binary=Path(temporary)/'StudentAgeSource'
        # 没有应用包时，用途说明要嵌进程序本身，否则系统会在请求麦克风时直接结束进程。
        info=Path(temporary)/'Info.plist'
        info.write_bytes(plistlib.dumps({'CFBundleIdentifier':'local.shiguang.workshop.source','CFBundleName':'拾光工坊（源码预览）','CFBundleDevelopmentRegion':'zh-Hans','CFBundleLocalizations':['zh-Hans'],'NSMicrophoneUsageDescription':'用于向 AI 助手语音输入。声音在本机识别，或交给所选的 AI 工具识别。'}))
        subprocess.run(['swiftc',str(root/'desktop/StudioApp.swift'),'-o',str(binary),'-framework','AppKit','-framework','WebKit','-Xlinker','-sectcreate','-Xlinker','__TEXT','-Xlinker','__info_plist','-Xlinker',str(info)],check=True)
        subprocess.run(['swiftc','-O',str(root/'desktop/Ear.swift'),'-o',str(Path(temporary)/'StudioEar'),'-framework','Speech','-framework','AVFoundation'],stderr=subprocess.DEVNULL)
        # The host strips PYTHONPATH and disables user site-packages; the source
        # tree's decoders (tools/asset-reader, built for python.org 3.14) and any
        # user-installed packages reach the server through this wrapper, as does the
        # PYTHONPATH this script was started with.
        wrapper=Path(temporary)/'python-with-source-libs.sh'
        extra=':'.join([*(str(d) for d in (root/'tools/asset-reader',root/'standalone/vendor') if d.is_dir()),*filter(None,[os.environ.get('PYTHONPATH')])])
        wrapper.write_text('#!/bin/sh\nexport PYTHONPATH="%s${PYTHONPATH:+:$PYTHONPATH}"\nunset PYTHONNOUSERSITE\nexec "%s" "$@"\n'%(extra,sys.executable),encoding='utf-8')
        wrapper.chmod(0o755)
        env={**os.environ,'STUDIO_SOURCE_ROOT':str(root),'STUDIO_PYTHON':str(wrapper)}
        print('已启动源码预览；关闭窗口时仍会检查未保存草稿。',flush=True)
        subprocess.run([str(binary)],env=env,check=True)


if __name__=='__main__': main()
