@preconcurrency import AVFoundation
import AppKit
import WebKit

final class StudioWindow: NSWindow {
    override func cancelOperation(_ sender: Any?) { /* Escape is handled by the editor. */ }
}

final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate, WKUIDelegate, WKNavigationDelegate, WKScriptMessageHandler {
    var window: NSWindow!
    var web: WKWebView!
    var server: Process?
    var readyFile: URL!
    var attempts = 0
    var readyTimer: Timer?
    var allowedOrigin: String?
    var page: URL?                                                       // 已打开的界面地址，含本次会话的令牌
    var restarts: [Date] = []
    var isClosing = false
    var assetFolderPanel: NSOpenPanel?
    var closeRequestID: String?
    var closeErrorBanner: NSBox?
    var iconRoot: URL?
    var microphone: MicrophoneBridge?
    var terminationReply: (Bool) -> Void = { NSApp.reply(toApplicationShouldTerminate: $0) }
    let userData = ProcessInfo.processInfo.environment["STUDIO_USER_DATA_ROOT"].map { URL(fileURLWithPath: ($0 as NSString).expandingTildeInPath) }
        ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("StudentAgeStudio")
    var logFolder: URL { ProcessInfo.processInfo.environment["STUDIO_ERROR_LOG_ROOT"].map { URL(fileURLWithPath: ($0 as NSString).expandingTildeInPath) } ?? userData.appendingPathComponent("ErrorLogs") }
    var serviceOutput: URL { readyFile.appendingPathExtension("log") }    // 编辑服务启动期间的报错，只用来写错误日志
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        let menu = NSMenu(); let appItem = NSMenuItem(); menu.addItem(appItem)
        let appMenu = NSMenu(); appMenu.addItem(withTitle: "退出拾光工坊", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q"); appItem.submenu = appMenu
        let editItem = NSMenuItem(); menu.addItem(editItem); let edit = NSMenu(title: "编辑"); editItem.submenu = edit
        edit.addItem(withTitle: "撤销", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "重做", action: Selector(("redo:")), keyEquivalent: "Z")
        edit.addItem(withTitle: "剪切", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "复制", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "粘贴", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "全选", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        NSApp.mainMenu = menu
        window = StudioWindow(contentRect: NSRect(x: 0,y: 0,width: 1440,height: 920), styleMask: [.titled,.closable,.miniaturizable,.resizable], backing: .buffered, defer: false)
        let version = Bundle.main.object(forInfoDictionaryKey: "StudioVersion") as? String ?? "2.1.0"
        window.title = "拾光工坊 2.1 · 学生时代模组编辑器 · \(version)"; window.minSize = NSSize(width: 1000,height: 680); if let screen = NSScreen.main { window.setFrame(screen.visibleFrame, display: false) }; window.delegate = self
        // 固定了日间或夜间时按设置来，否则跟随系统；网页打开后由网页告知当前主题
        let settings = userData.appendingPathComponent("display-settings.json")
        let saved = ((try? Data(contentsOf: settings)).flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String:Any])?["theme"] as? String
        let systemIsLight = NSApp.effectiveAppearance.bestMatch(from: [.aqua,.darkAqua]) == .aqua
        let config = WKWebViewConfiguration(); config.websiteDataStore = .nonPersistent()
        config.mediaTypesRequiringUserActionForPlayback = []
        config.userContentController.add(self, name: "studioCloseDecision")
        config.userContentController.add(self, name: "studioAssetFolder")
        config.userContentController.add(self, name: "studioTheme")
        config.userContentController.addUserScript(WKUserScript(
            source: "window.STUDIO_NATIVE_CAPABILITIES = Object.freeze({videoFolder: true, microphone: true, moreFolders: true});",
            injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: window.contentView!.bounds, configuration: config)
        microphone = MicrophoneBridge(web: web)
        web.autoresizingMask = [.width,.height]; web.uiDelegate = self; web.navigationDelegate = self
        window.contentView!.addSubview(web); window.makeKeyAndOrderFront(nil); NSApp.activate(ignoringOtherApps: true)
        let sourceRoot = ProcessInfo.processInfo.environment["STUDIO_SOURCE_ROOT"]
        let resourceRoot = sourceRoot.map { URL(fileURLWithPath:$0) } ?? Bundle.main.resourceURL!
        if sourceRoot != nil { window.title = "拾光工坊 2.1 · 源码预览（未打包）" }
        iconRoot = resourceRoot.appendingPathComponent("standalone")
        let mode = ["night","day"].contains(saved ?? "") ? saved! : "auto"
        showTheme(mode: mode, day: mode == "day" || (mode == "auto" && systemIsLight))
        // 与网页里的进场画面同一构图、同一底色，换页时看不出接缝
        let mark = { (name: String) in "url(data:image/svg+xml;base64,\((try? Data(contentsOf: self.iconRoot!.appendingPathComponent(name)).base64EncodedString()) ?? ""))" }
        web.loadHTMLString("""
        <meta name='color-scheme' content='light dark'><style>:root{--eye:46%;--c:#f0b053;--m:\(mark("mark-night.svg"))}body{margin:0;height:100vh;overflow:hidden;font-family:-apple-system,"PingFang SC";color:#f0ede4;background:radial-gradient(circle at 50% var(--eye),#0b171e,#03050a 78vh)}
        i{position:absolute;left:calc(50% - 106px);top:calc(var(--eye) - 106px);width:212px;height:212px;border-radius:50%;background:conic-gradient(var(--c) 0 34%,transparent 34% 50%,var(--c) 50% 62%,transparent 62%);-webkit-mask:radial-gradient(closest-side,transparent calc(100% - 3px),#000 calc(100% - 2.3px) calc(100% - .7px),transparent);animation:t 2.6s linear infinite}
        b{position:absolute;left:calc(50% - 74px);top:calc(var(--eye) - 74px);width:148px;height:148px;background:var(--m) center/contain no-repeat}h1{position:absolute;left:0;right:0;top:calc(var(--eye) + 126px);margin:0;padding-left:.32em;text-align:center;font-size:25px;line-height:1.4;font-weight:600;letter-spacing:.32em}em{margin-left:.2em;font-size:.7em;font-style:normal;letter-spacing:.06em;color:var(--c)}@keyframes t{to{rotate:360deg}}
        @media(max-height:760px){:root{--eye:38%}i,b{scale:.86}h1{top:calc(var(--eye) + 108px);font-size:22px}}
        @media(prefers-color-scheme:light){:root{--c:#f39a1f;--m:\(mark("mark-day.svg"))}body{color:#24323a;background:radial-gradient(circle at 50% var(--eye),#fff 14vh,#cfe2f1 112vh)}em{color:#a8570a}}</style><i></i><b></b><h1>拾光工坊<em>2.1</em></h1>
        """, baseURL: nil)
        startServer(resourceRoot: resourceRoot, sourceRoot: sourceRoot)
    }
    /// 窗口底色、标题栏与程序坞图标随界面的日间、夜间切换
    func showTheme(mode: String, day: Bool) {
        window.appearance = mode == "auto" ? nil : NSAppearance(named: day ? .aqua : .darkAqua)
        window.backgroundColor = day ? NSColor(red: 0.90,green: 0.945,blue: 0.975,alpha: 1) : NSColor(red: 0.024,green: 0.043,blue: 0.063,alpha: 1)
        guard let folder = iconRoot, let picture = NSImage(contentsOf: folder.appendingPathComponent(day ? "icon-day.png" : "icon.png")) else { return }
        // 系统图标四周留白，网页用的图片没有，这里补上
        NSApp.applicationIconImage = NSImage(size: NSSize(width: 1024,height: 1024), flipped: false) { _ in picture.draw(in: NSRect(x: 100,y: 100,width: 824,height: 824)); return true }
    }
    func startServer(resourceRoot: URL, sourceRoot: String?, port: Int = 0) {
        do {
            let resource = resourceRoot
            let program = resource.appendingPathComponent("standalone/update_bootstrap.py")
            let bundledPython = Bundle.main.resourceURL!.appendingPathComponent("python/bin/python3").path
            let executable = ProcessInfo.processInfo.environment["STUDIO_PYTHON"] ?? (FileManager.default.fileExists(atPath: bundledPython) ? bundledPython : "/Library/Frameworks/Python.framework/Versions/3.14/bin/python3")
            guard FileManager.default.fileExists(atPath: executable) else { return fail("应用运行环境不完整，请重新解压完整的 Mac 版应用。") }
            if readyFile != nil { try? FileManager.default.removeItem(at: serviceOutput) }
            readyFile = FileManager.default.temporaryDirectory.appendingPathComponent("student-age-studio-\(UUID().uuidString).json")
            let p = Process(); p.executableURL = URL(fileURLWithPath: executable)
            p.arguments = ["-B","-u",program.path,"--port",String(port),"--ready-file",readyFile.path]
            var environment = ProcessInfo.processInfo.environment
            environment.removeValue(forKey: "PYTHONHOME"); environment.removeValue(forKey: "PYTHONPATH")
            environment["PYTHONNOUSERSITE"] = "1"; environment["PYTHONDONTWRITEBYTECODE"] = "1"
            environment["STUDIO_UPDATE_MANAGED"] = sourceRoot == nil ? "1" : "0"; environment["STUDIO_ERROR_LOG_ROOT"] = logFolder.path
            // 语音输入：本机识别由旁边的小程序完成，麦克风只由界面使用
            let ear = Bundle.main.executableURL!.deletingLastPathComponent().appendingPathComponent("StudioEar").path
            if environment["STUDIO_EAR"] == nil && FileManager.default.isExecutableFile(atPath: ear) { environment["STUDIO_EAR"] = ear }
            // 服务中途退出后重新启动时沿用原来的令牌，已打开的界面可以继续使用
            if let token = page?.fragment { environment["STUDIO_SESSION_TOKEN"] = token }
            p.terminationHandler = { [weak self] child in
                DispatchQueue.main.async { self?.serverLeft(child, resourceRoot: resourceRoot, sourceRoot: sourceRoot) }
            }
            p.environment = environment; p.currentDirectoryURL = resource
            FileManager.default.createFile(atPath: serviceOutput.path, contents: nil)
            p.standardOutput = FileHandle.nullDevice; p.standardError = (try? FileHandle(forWritingTo: serviceOutput)) ?? FileHandle.nullDevice
            try p.run(); server = p
            readyTimer = Timer.scheduledTimer(withTimeInterval: 0.15,repeats: true) { [weak self] _ in self?.checkReady() }
        } catch { serviceFailed(error) }
    }
    /// 窗口还开着而服务已经结束。退出码 42 表示换到了新版本，需要重新载入界面；其余为意外退出，用原来的端口和令牌重新启动，界面接着使用
    func serverLeft(_ child: Process, resourceRoot: URL, sourceRoot: String?) {
        guard !isClosing, child === server else { return }
        let updated = child.terminationReason == .exit && child.terminationStatus == 42, starting = readyTimer?.isValid == true
        var port = 0
        if updated { page = nil; allowedOrigin = nil }
        else {
            guard let old = page?.port else { return }                   // 界面还没有打开过，由 checkReady 说明原因
            if !starting { port = old }                                  // 刚才没能启动，说明原来的端口尚未释放，换一个新的
        }
        microphone?.stop(); readyTimer?.invalidate(); attempts = 0
        if updated || mayRetry() { startServer(resourceRoot: resourceRoot, sourceRoot: sourceRoot, port: port) }
        else { web.evaluateJavaScript("window.STUDIO_NOTIFY?.('编辑服务无法启动。重新打开应用后，由草稿恢复内容。',true)", completionHandler: nil) }
    }
    /// 一分钟内最多重试五次，避免反复重启
    func mayRetry() -> Bool { restarts = restarts.filter { $0.timeIntervalSinceNow > -60 } + [Date()]; return restarts.count <= 5 }
    func checkReady() {
        attempts += 1
        if let bytes = try? Data(contentsOf: readyFile), let json = try? JSONSerialization.jsonObject(with: bytes) as? [String:Any], let text = json["url"] as? String, let url = URL(string:text) {
            readyTimer?.invalidate(); for file in [readyFile!, serviceOutput] { try? FileManager.default.removeItem(at:file) }
            if url == page { return }                                    // 地址与令牌都没有变，界面接着使用
            page = url; allowedOrigin = "\(url.scheme!)://\(url.host!):\(url.port!)"; web.load(URLRequest(url:url))
            // 在线更新与版本回退之后，标题显示实际运行的版本
            if let running = json["version"] as? String, ProcessInfo.processInfo.environment["STUDIO_SOURCE_ROOT"] == nil { window.title = (running.hasPrefix("1.") ? "拾光工坊 · " : "拾光工坊 2.1 · ") + "学生时代模组编辑器 · \(running)" }
        } else if page == nil && (attempts > 800 || server?.isRunning == false) { serviceFailed() }
    }
    /// 编辑服务没有启动：说明原因与错误日志的位置。系统的报错与服务停止前的输出写进日志，不显示
    func serviceFailed(_ error: Error? = nil) {
        readyTimer?.invalidate()
        let late = error == nil && server?.isRunning == true, output = (try? Data(contentsOf: serviceOutput)).map { String(decoding: $0.suffix(20000), as: UTF8.self) } ?? ""
        let number = output.components(separatedBy: "[Errno ").dropFirst().last.flatMap { Int32($0.prefix { $0.isNumber }) }
        let reason = late ? "等待时间过长" : error.flatMap(Self.why) ?? number.flatMap { Self.causes[$0] } ?? (output.range(of: "ModuleNotFoundError|ImportError|Library not loaded", options: .regularExpression) == nil ? nil : "应用文件不完整")
        let ended = late ? "进程仍在运行，没有回应" : "进程已退出，" + (server?.terminationReason == .uncaughtSignal ? "信号" : "代码") + " \(server?.terminationStatus ?? 0)"
        let log = record(error.map { "\($0)" } ?? output + "\n" + ended, "启动编辑服务")
        fail("编辑服务未能启动" + (reason.map { "：" + $0 } ?? "") + "。" + (ProcessInfo.processInfo.environment["STUDIO_SOURCE_ROOT"] == nil ? "再次打开仍失败时，请重新解压完整的 Mac 版应用包。" : "可从项目目录运行 standalone/server.py 查看原因。") + (log.map { "\n错误日志：" + $0 } ?? ""))
    }
    /// 系统的报错只取编号，换成中文原因，写法同 standalone/wording.py。系统自己的说明随语言变化，还会带出内部名称，不直接显示
    static let causes: [Int32:String] = [EPERM:"没有访问权限", EACCES:"没有访问权限", ENOENT:"文件或文件夹不存在", ENOTDIR:"文件或文件夹不存在", ENOSPC:"磁盘空间不足", EDQUOT:"磁盘空间不足", EROFS:"磁盘为只读", EIO:"磁盘读写出错", EMFILE:"打开的文件过多", ENFILE:"打开的文件过多", ENOMEM:"内存不足", ENOEXEC:"程序无法在此系统上运行", EBADARCH:"程序无法在此系统上运行", EADDRINUSE:"端口已被占用"]
    static func why(_ error: Error) -> String? {
        var e = error as NSError; while let inner = e.userInfo[NSUnderlyingErrorKey] as? NSError { e = inner }
        let cocoa: [CocoaError.Code:Int32] = [.fileNoSuchFile:ENOENT, .fileReadNoSuchFile:ENOENT, .fileReadNoPermission:EACCES, .fileWriteNoPermission:EACCES, .fileWriteOutOfSpace:ENOSPC, .fileWriteVolumeReadOnly:EROFS]
        return e.domain == NSPOSIXErrorDomain ? causes[Int32(e.code)] : e.domain == NSCocoaErrorDomain ? cocoa[CocoaError.Code(rawValue: e.code)].flatMap { causes[$0] } : nil
    }
    /// 原文写进错误日志，返回文件位置。文件夹、文件名与格式同 standalone/error_logs.py，设置页、自动清理与 AI 助手都能认出
    @discardableResult func record(_ original: String, _ operation: String) -> String? {
        let clock = DateFormatter(); clock.locale = Locale(identifier: "en_US_POSIX"); clock.timeZone = TimeZone(identifier: "UTC"); clock.dateFormat = "yyyyMMdd'T'HHmmssSSSSSS'Z'"
        let file = logFolder.appendingPathComponent("error-\(clock.string(from: Date()))-\(UUID().uuidString.lowercased().suffix(12)).log")
        let head = "拾光工坊 2.1 · 学生时代模组编辑器 · 错误日志\n软件版本：\(Bundle.main.object(forInfoDictionaryKey: "StudioVersion") as? String ?? "源码")\n系统：macOS \(ProcessInfo.processInfo.operatingSystemVersionString)\n操作：\(operation)\n\n错误详情 / 堆栈：\n"
        let text = head + (page?.fragment.map { original.replacingOccurrences(of: $0, with: "[已隐藏]") } ?? original)
        do { try FileManager.default.createDirectory(at: logFolder, withIntermediateDirectories: true); try text.write(to: file, atomically: true, encoding: .utf8); return file.path } catch { return nil }
    }
    func fail(_ text:String) {
        let escaped = text.replacingOccurrences(of: "&", with: "&amp;").replacingOccurrences(of: "<", with: "&lt;").replacingOccurrences(of: ">", with: "&gt;").replacingOccurrences(of: "\"", with: "&quot;")
        web.loadHTMLString("""
        <!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="color-scheme" content="light dark"><style>
        body{margin:0;min-height:100vh;display:grid;place-items:center;font:15px/1.8 -apple-system,"PingFang SC";color:#f0ede4;background:radial-gradient(circle at 50% 40%,#1b2a31,#060b10 90vh)}
        main{box-sizing:border-box;width:min(620px,calc(100vw - 48px));padding:26px 32px;background:rgba(24,29,33,.92);border:1px solid rgba(255,255,255,.16);border-top:2px solid #f0b053}h1{margin:0 0 10px;font-size:19px;letter-spacing:.06em}p{margin:0;white-space:pre-wrap;overflow-wrap:anywhere}.hint{margin-top:14px;opacity:.66;font-size:13px}
        @media(prefers-color-scheme:light){body{color:#24323a;background:radial-gradient(circle at 50% 40%,#fff 14vh,#cfe2f1 112vh)}main{background:rgba(255,255,255,.94);border-color:rgba(52,112,156,.28);border-top-color:#f39a1f}}
        </style><main><h1>编辑器启动失败</h1><p>\(escaped)</p><p class="hint">关闭此窗口后可重新打开。未保存的修改仍保留在草稿中。</p></main></html>
        """,baseURL:nil)
    }
    /// 只允许编辑器自己的页面使用麦克风。系统会先以本应用的名义询问一次，这里不再重复询问
    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin, initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType, decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(type == .microphone && "\(origin.protocol)://\(origin.host):\(origin.port)" == allowedOrigin ? .grant : .deny)
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool { true }
    func applicationShouldTerminate(_ sender:NSApplication)->NSApplication.TerminateReply {
        if isClosing || web == nil { return .terminateNow }
        if closeRequestID != nil { return .terminateLater }
        dismissCloseError()
        let requestID = UUID().uuidString; closeRequestID = requestID
        // evaluateJavaScript cannot return a JavaScript Promise as a Swift Bool.
        // Resolve the complete editor/workshop guard in the page, then reply once.
        web.evaluateJavaScript("""
        (() => {
          const id = '\(requestID)';
          const reply = (allowed, error) => window.webkit.messageHandlers.studioCloseDecision.postMessage({id, allowed: allowed === true, error: error || ''});
          if (typeof window.STUDIO_REQUEST_CLOSE !== 'function') { reply(true); return; }
          Promise.resolve().then(() => window.STUDIO_REQUEST_CLOSE()).then(value => reply(value), error => reply(false, window.STUDIO_TELL?.(error) || error?.message || String(error)));
        })();
        """) { [weak self] _,error in
            if let error=error { self?.record("\(error)", "关闭窗口"); self?.finishClose(requestID, allowed:false, error:"页面暂时无法响应。") }
        }
        return .terminateLater
    }
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        if message.name == "studioAssetFolder" {
            guard message.frameInfo.isMainFrame, message.webView === web,
                  let request = message.body as? [String:Any], let id = request["id"] as? String,
                  let kind = request["kind"] as? String, ["portrait", "background", "cg", "audio", "video", "social", "avatar", "item", "mods", "game", "cache", "backup", "comfyui"].contains(kind) else { return }
            chooseAssetFolder(id, kind:kind)
            return
        }
        if message.name == "studioTheme" {
            guard message.frameInfo.isMainFrame, message.webView === web, let theme = message.body as? [String:Any], let shown = theme["shown"] as? String else { return }
            showTheme(mode: theme["mode"] as? String ?? "auto", day: shown == "day")
            return
        }
        guard message.name == "studioCloseDecision", message.frameInfo.isMainFrame, message.webView === web,
              let result=message.body as? [String:Any], let requestID=result["id"] as? String,
              requestID == closeRequestID else { return }
        finishClose(requestID, allowed:result["allowed"] as? Bool == true, error:result["error"] as? String)
    }
    func chooseAssetFolder(_ id:String, kind:String) {
        guard assetFolderPanel == nil else { finishAssetFolder(id, path:nil); return }
        let panel=NSOpenPanel();assetFolderPanel=panel
        panel.canChooseDirectories=true;panel.canChooseFiles=false;panel.allowsMultipleSelection=false;panel.canCreateDirectories=true
        panel.title="选择" + (["portrait":"人物立绘", "background":"场景", "cg":"CG", "audio":"声音", "video":"视频素材", "social":"动态配图", "avatar":"人物头像", "item":"物品图片", "mods":"可编辑模组", "game":"游戏", "cache":"缓存", "backup":"备份", "comfyui":"ComfyUI "][kind] ?? "素材") + "文件夹"
        panel.prompt="使用此文件夹"
        panel.beginSheetModal(for:window) { [weak self] result in
            self?.assetFolderPanel=nil
            self?.finishAssetFolder(id,path:result == .OK ? panel.url?.path : nil)
        }
    }
    func finishAssetFolder(_ id:String, path:String?) {
        let response:[String:Any] = ["id":id, "path":path as Any? ?? NSNull()]
        guard let data=try? JSONSerialization.data(withJSONObject:response, options:[.fragmentsAllowed]), let json=String(data:data,encoding:.utf8) else { return }
        web.evaluateJavaScript("window.STUDIO_ASSET_FOLDER_CHOSEN?.(" + json + ")",completionHandler:nil)
    }
    func finishClose(_ requestID:String, allowed:Bool, error:String? = nil) {
        guard requestID == closeRequestID else { return }
        closeRequestID=nil
        let hasError = !(error?.isEmpty ?? true)
        isClosing=allowed && !hasError
        if hasError { showCloseError(error ?? "保存未完成") }
        terminationReply(isClosing)
    }
    func showCloseError(_ message:String) {
        dismissCloseError()
        var message=message
        if message.range(of:"\\p{Han}",options:.regularExpression) == nil { record(message,"关闭窗口");message="关闭前的保存未能完成，修改内容仍然保留。" }   // 1.x 的界面交来的可能是原文
        guard let data=try? JSONSerialization.data(withJSONObject:[message]), let json=String(data:data,encoding:.utf8) else { return }
        web.evaluateJavaScript("window.STUDIO_NOTIFY?.((" + json + ")[0],true)",completionHandler:nil)
    }

    @objc func dismissCloseError() { closeErrorBanner?.removeFromSuperview();closeErrorBanner=nil }
    func applicationWillTerminate(_ notification:Notification) { microphone?.stop();readyTimer?.invalidate();stopServer();if let file=readyFile{for left in [file,serviceOutput]{try? FileManager.default.removeItem(at:left)}} }
    /// 先请服务自行收尾，由它结束启动过的 AI 工具与 ComfyUI；几秒内没有退出时强制结束，最后清理仍在读取素材的子进程
    func stopServer() {
        guard let server = server, server.isRunning else { return }
        window?.orderOut(nil); server.interrupt()
        let limit = Date(timeIntervalSinceNow: 6)
        while server.isRunning && Date() < limit { RunLoop.current.run(mode: .default, before: Date(timeIntervalSinceNow: 0.05)) }
        if server.isRunning { server.terminate() }
        kill(-server.processIdentifier, SIGTERM)
    }
    func windowShouldClose(_ sender:NSWindow)->Bool {
        if isClosing { return true }
        if closeRequestID == nil { NSApp.terminate(nil) }
        return false
    }
    func webViewWebContentProcessDidTerminate(_ webView:WKWebView) {
        microphone?.stop()
        if let requestID=closeRequestID { finishClose(requestID,allowed:false,error:"页面暂时无法响应。") }
        if page != nil, mayRetry() { webView.reload() }                              // 页面进程被系统结束后画面是空白的；重新载入后由草稿恢复内容
    }
    func webView(_ webView:WKWebView,decidePolicyFor navigationAction:WKNavigationAction,decisionHandler:@escaping(WKNavigationActionPolicy)->Void) {
        guard let url=navigationAction.request.url else{decisionHandler(.cancel);return}
        if url.scheme == "about" || allowedOrigin == nil || "\(url.scheme ?? "")://\(url.host ?? ""):\(url.port ?? 0)" == allowedOrigin {decisionHandler(.allow);return}
        if navigationAction.navigationType == .linkActivated, url.scheme == "https" || url.scheme == "http" {NSWorkspace.shared.open(url)}   // 点击的外部链接交给系统浏览器，窗口仍留在编辑器
        decisionHandler(.cancel)
    }
    func webView(_ webView:WKWebView,runOpenPanelWith parameters:WKOpenPanelParameters,initiatedByFrame frame:WKFrameInfo,completionHandler:@escaping([URL]?)->Void){let panel=NSOpenPanel();panel.canChooseFiles=true;panel.canChooseDirectories=false;panel.allowsMultipleSelection=parameters.allowsMultipleSelection;panel.beginSheetModal(for:window){result in completionHandler(result == .OK ? panel.urls:nil)}}
}
/// 收音。WKWebView 自己的网页收音实测会断续，所以由主程序收好，每 0.1 秒交给网页一段 16 kHz 单声道 PCM16，之后的步骤与 Windows 相同。
/// 网页：webkit.messageHandlers.studioMicrophone.postMessage({action: "start" | "stop" | "settings", id})
/// 主程序：window.STUDIO_MICROPHONE({id, pcm}) 或 ({id, problem: "usageText" | "denied" | "noDevice"})
@MainActor final class MicrophoneBridge: NSObject, WKScriptMessageHandler {
    static let name = "studioMicrophone"
    private weak var web: WKWebView?
    private let source: AudioSource
    private var id = 0                                                   // 正在为哪一次说话收音，0 表示没有

    init(web: WKWebView, source: AudioSource? = nil) {
        self.web = web; self.source = source ?? Microphone()
        super.init()
        web.configuration.userContentController.add(self, name: Self.name)
    }
    /// 页面重新载入、网页进程退出、应用退出时也要调用。
    func stop() { id = 0; source.stop() }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, message.webView === web,
              let request = message.body as? [String: Any], let action = request["action"] as? String else { return }
        let id = request["id"] as? Int ?? 0
        switch action {
        case "start": stop(); self.id = id; Task { await begin(id) }     // 先记下编号：紧跟着的 stop 才认得出它
        case "stop": if id == self.id { stop() }
        case "settings": NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.settings.PrivacySecurity.extension?Privacy_Microphone")!)
        default: break
        }
    }
    private func begin(_ id: Int) async {
        if let problem = await Self.permit() { return tell(id, "problem", problem) }
        for attempt in 0..<6 {                                           // 刚授权时设备可能还没就绪
            guard self.id == id else { return }                          // 询问权限时已经松手：不能再开始录音
            do {
                try source.start(deliver: { [weak self] block in
                    let pcm = block.withUnsafeBytes { Data($0) }.base64EncodedString()
                    DispatchQueue.main.async { self?.tell(id, "pcm", pcm) }
                }, lost: { [weak self] in self?.tell(id, "problem", "noDevice"); self?.stop() })
                return
            } catch {
                if attempt == 5 { tell(id, "problem", "noDevice"); return stop() }
                try? await Task.sleep(nanoseconds: 100_000_000)
            }
        }
    }
    private func tell(_ id: Int, _ key: String, _ value: String) {
        guard self.id == id else { return }
        web?.evaluateJavaScript("window.STUDIO_MICROPHONE?.({id:\(id),\(key):\"\(value)\"})", completionHandler: nil)
    }
    private static func permit() async -> String? {
        switch AVCaptureDevice.authorizationStatus(for: .audio) {
        case .authorized: return nil
        case .notDetermined:
            // 没有用途说明时继续请求，系统会直接结束进程
            guard !((Bundle.main.object(forInfoDictionaryKey: "NSMicrophoneUsageDescription") as? String) ?? "").isEmpty else { return "usageText" }
            return await AVCaptureDevice.requestAccess(for: .audio) ? nil : "denied"
        default: return "denied"
        }
    }
}

@MainActor protocol AudioSource: AnyObject {
    /// deliver 在采集线程上调用，每次 1600 个采样；lost 在主线程上调用，表示设备没有了。
    func start(deliver: @escaping @Sendable ([Int16]) -> Void, lost: @escaping @MainActor @Sendable () -> Void) throws
    func stop()
}

/// 用 AVCaptureSession 而不是 AVAudioEngine：后者的 installTap 遇到格式不符会抛出 Objective-C 异常，直接结束整个编辑器。
@MainActor final class Microphone: AudioSource {
    private var session: AVCaptureSession?, device: AVCaptureDevice?, tap: Tap?, observers: [NSObjectProtocol] = []
    private let control = DispatchQueue(label: "studio.microphone.control"), audio = DispatchQueue(label: "studio.microphone.audio")

    func start(deliver: @escaping @Sendable ([Int16]) -> Void, lost: @escaping @MainActor @Sendable () -> Void) throws {
        try open(deliver)
        // 拔掉耳机或设备出错：换到系统当前的输入设备继续，换不了才算没有设备
        for name in [AVCaptureDevice.wasDisconnectedNotification, AVCaptureSession.runtimeErrorNotification] {
            observers.append(NotificationCenter.default.addObserver(forName: name, object: nil, queue: .main) { [weak self] note in
                let origin = (note.object as AnyObject?).map(ObjectIdentifier.init)
                MainActor.assumeIsolated {
                    guard let self, let origin, origin == self.session.map(ObjectIdentifier.init) || origin == self.device.map(ObjectIdentifier.init) else { return }
                    self.shut()
                    do { try self.open(deliver) } catch { lost() }
                }
            })
        }
    }
    func stop() {
        observers.forEach(NotificationCenter.default.removeObserver); observers = []
        shut()
    }
    private func open(_ deliver: @escaping @Sendable ([Int16]) -> Void) throws {
        let session = AVCaptureSession(), output = AVCaptureAudioDataOutput(), tap = Tap(deliver)
        guard let device = AVCaptureDevice.default(for: .audio) else { throw CocoaError(.fileNoSuchFile) }
        let input = try AVCaptureDeviceInput(device: device)
        output.setSampleBufferDelegate(tap, queue: audio)
        guard session.canAddInput(input), session.canAddOutput(output) else { throw CocoaError(.featureUnsupported) }
        session.addInput(input); session.addOutput(output)
        (self.session, self.device, self.tap) = (session, device, tap)
        control.async { session.startRunning() }                         // 会等到设备启动，不能放在主线程或采集线程
    }
    private func shut() {
        if let session { control.async { session.stopRunning() } }
        (session, device, tap) = (nil, nil, nil)
    }
}

/// 把设备给的任何 PCM 变成 16 kHz 单声道 PCM16，凑满 0.1 秒交出去。只在采集线程上使用。
final class Tap: NSObject, AVCaptureAudioDataOutputSampleBufferDelegate, @unchecked Sendable {
    static let format = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: true)!
    private let deliver: @Sendable ([Int16]) -> Void
    private var converter: AVAudioConverter?, rest: [Int16] = []
    init(_ deliver: @escaping @Sendable ([Int16]) -> Void) { self.deliver = deliver }

    func captureOutput(_ output: AVCaptureOutput, didOutput sample: CMSampleBuffer, from connection: AVCaptureConnection) { take(sample) }
    func take(_ sample: CMSampleBuffer) {
        let frames = CMSampleBufferGetNumSamples(sample)
        guard frames > 0, let kind = CMSampleBufferGetFormatDescription(sample),
              let buffer = AVAudioPCMBuffer(pcmFormat: AVAudioFormat(cmAudioFormatDescription: kind), frameCapacity: AVAudioFrameCount(frames)) else { return }
        buffer.frameLength = AVAudioFrameCount(frames)
        guard CMSampleBufferCopyPCMDataIntoAudioBufferList(sample, at: 0, frameCount: Int32(frames), into: buffer.mutableAudioBufferList) == noErr else { return }
        take(buffer)
    }
    func take(_ buffer: AVAudioPCMBuffer) {
        if converter?.inputFormat != buffer.format {                     // 换过输入设备后格式会变
            converter = AVAudioConverter(from: buffer.format, to: Self.format)
            converter?.primeMethod = .none
            if buffer.format.channelCount > 1 { converter?.channelMap = [0] }
        }
        let room = AVAudioFrameCount(Double(buffer.frameLength) * 16000 / buffer.format.sampleRate) + 32
        guard let converter, let out = AVAudioPCMBuffer(pcmFormat: Self.format, frameCapacity: room) else { return }
        nonisolated(unsafe) var given = false
        converter.convert(to: out, error: nil) { _, status in
            status.pointee = given ? .noDataNow : .haveData
            defer { given = true }
            return given ? nil : buffer
        }
        rest += UnsafeBufferPointer(start: out.int16ChannelData![0], count: Int(out.frameLength))
        while rest.count >= 1600 { deliver(Array(rest.prefix(1600))); rest.removeFirst(1600) }
    }
}

let app=NSApplication.shared
let delegate=AppDelegate();app.delegate=delegate;app.run()
