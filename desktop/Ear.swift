@preconcurrency import AVFoundation
import Foundation
import Speech

// 本机听写。由编辑器的服务进程启动，自己不碰麦克风：声音由界面收好，经标准输入送来，文字逐行写到标准输出。
//
//   StudioEar --check      {"state":"ready|needsDownload|unsupported"}
//   StudioEar --download   {"progress":0.42} …… {"state":"ready"}
//   StudioEar              先写一行 {"ready":true}，随后每收到一帧回一行
//
// 出错时回 {"error":"…"}，内容是给作者看的中文说明；系统的原文写进错误日志。
//
// 每帧是一个字母、四字节长度（小端）和内容：S 开始，内容为 {"names":[…],"handsFree":false}；A 一段 16 kHz 单声道 PCM16；E 结束。
// 用 macOS 26 的 DictationTranscriber：在本机识别，支持名词表，不需要“语音识别”权限。更早的系统由服务端换成离线模型。

let output = FileHandle.standardOutput
func say(_ row: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: row) else { return }
    output.write(data + Data([10]))
}
/// 出错的说明，写法同 standalone/wording.py。系统自己的说明随语言变化，还会带出内部名称，不交给界面
@available(macOS 26.0, *)
func told(_ error: Error, _ other: String) -> String {
    keep("\(error)")
    var e = error as NSError; while let inner = e.userInfo[NSUnderlyingErrorKey] as? NSError { e = inner }
    if let speech = error as? SFSpeechError {
        switch speech.code {
        case .noModel, .assetLocaleNotAllocated: return "系统听写组件尚未下载。"
        case .cannotAllocateUnsupportedLocale: return "此电脑不支持中文听写。"
        case .tooManyAssetLocalesAllocated: return "系统听写的语言数量已达上限。"
        case .insufficientResources: return "系统资源不足，请关闭其他程序后重试。"
        case .timeout: return "等待时间过长，请重试。"
        default: break
        }
    }
    switch (e.domain, e.code) {
    case (NSURLErrorDomain, NSURLErrorTimedOut): return "等待时间过长，请重试。"
    case (NSURLErrorDomain, _): return "无法连接，请检查网络后重试。"
    case (NSPOSIXErrorDomain, Int(ENOSPC)), (NSCocoaErrorDomain, CocoaError.fileWriteOutOfSpace.rawValue): return "磁盘空间不足。"
    case (NSCocoaErrorDomain, CocoaError.featureUnsupported.rawValue): return "此电脑不支持中文听写。"
    case (NSCocoaErrorDomain, CocoaError.fileNoSuchFile.rawValue): return "系统听写组件尚未下载。"
    default: return other
    }
}
/// 原文写进编辑器的错误日志，文件名与格式同 standalone/error_logs.py。一句话里每 0.1 秒来一帧，同样的一条只写一次
nonisolated(unsafe) var kept = Set<String>()
func keep(_ original: String) {
    guard let folder = ProcessInfo.processInfo.environment["STUDIO_ERROR_LOG_ROOT"], kept.insert(original).inserted else { return }
    let clock = DateFormatter(); clock.locale = Locale(identifier: "en_US_POSIX"); clock.timeZone = TimeZone(identifier: "UTC"); clock.dateFormat = "yyyyMMdd'T'HHmmssSSSSSS'Z'"
    let file = URL(fileURLWithPath: folder).appendingPathComponent("error-\(clock.string(from: Date()))-\(UUID().uuidString.lowercased().suffix(12)).log")
    try? FileManager.default.createDirectory(atPath: folder, withIntermediateDirectories: true)
    try? "拾光工坊 2.1 · 学生时代模组编辑器 · 错误日志\n系统：macOS \(ProcessInfo.processInfo.operatingSystemVersionString)\n操作：系统听写\n\n错误详情 / 堆栈：\n\(original)".write(to: file, atomically: true, encoding: .utf8)
}

@available(macOS 26.0, *)
enum Mandarin {
    static func locale() async -> Locale? { await DictationTranscriber.supportedLocale(equivalentTo: Locale(identifier: "zh-CN")) }
    static func module(_ locale: Locale) -> DictationTranscriber {
        DictationTranscriber(locale: locale, contentHints: [], transcriptionOptions: [.punctuation], reportingOptions: [.volatileResults], attributeOptions: [])
    }
    // 不用 AssetInventory.status：模型在磁盘上、只是本程序没有登记时，它也返回 .supported
    static func state() async -> String {
        guard let locale = await locale() else { return "unsupported" }
        return await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [module(locale)]) == nil ? "needsDownload" : "ready"
    }
    static func download() async throws {
        guard let locale = await locale(), let request = try await AssetInventory.assetInstallationRequest(supporting: [module(locale)]) else { return }
        let watch = request.progress.observe(\.fractionCompleted) { @Sendable value, _ in say(["progress": value.fractionCompleted]) }
        defer { watch.invalidate() }
        try await request.downloadAndInstall()
    }
}

/// 一句话用一个识别器
@available(macOS 26.0, *)
@MainActor final class Sentence {
    private let analyzer: SpeechAnalyzer, input: AsyncStream<AnalyzerInput>.Continuation, format: AVAudioFormat
    private var reading: Task<String, Error>!, converter: AVAudioConverter?, heard = false
    private(set) var text = ""

    init(_ words: [String]) async throws {
        guard let locale = await Mandarin.locale() else { throw CocoaError(.featureUnsupported) }
        let module = Mandarin.module(locale)
        guard let format = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: [module]) else { throw CocoaError(.fileNoSuchFile) }
        self.format = format
        analyzer = SpeechAnalyzer(modules: [module], options: .init(priority: .userInitiated, modelRetention: .lingering))
        let context = AnalysisContext()
        if !words.isEmpty { context.contextualStrings[.general] = words }
        try await analyzer.setContext(context)
        let (sequence, input) = AsyncStream.makeStream(of: AnalyzerInput.self)
        self.input = input
        reading = Task { [weak self] in
            var settled = "", rough = ""
            for try await result in module.results {
                let piece = String(result.text.characters)
                if result.isFinal { settled += piece; rough = "" } else { rough = piece }
                self?.text = settled + rough
            }
            return settled + rough      // 定稿时文字没有变化，系统可能不再重发
        }
        try await analyzer.start(inputSequence: sequence)
    }
    func hear(_ buffer: AVAudioPCMBuffer) throws {
        if converter == nil { converter = AVAudioConverter(from: buffer.format, to: format); converter?.primeMethod = .none }
        let room = AVAudioFrameCount(Double(buffer.frameLength) * format.sampleRate / buffer.format.sampleRate) + 32
        guard buffer.frameLength > 0, let converter, let out = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: room) else { return }
        nonisolated(unsafe) var given = false
        var problem: NSError?
        converter.convert(to: out, error: &problem) { _, status in
            status.pointee = given ? .noDataNow : .haveData
            defer { given = true }
            return given ? nil : buffer
        }
        if let problem { throw problem }
        if out.frameLength > 0 { heard = true; input.yield(AnalyzerInput(buffer: out)) }
    }
    func finish() async -> String {
        input.finish()
        guard heard else { await analyzer.cancelAndFinishNow(); return "" }
        do { try await analyzer.finalizeAndFinishThroughEndOfInput(); return try await reading.value } catch { return text }
    }
}

/// 从音量判断一句话是否说完
struct Pause {
    private var floor: Float = -50, voiced = 0.0, quiet = 0.0
    mutating func ended(_ samples: UnsafeBufferPointer<Int16>) -> Bool {
        guard !samples.isEmpty else { return false }
        var sum: Float = 0
        for s in samples { let v = Float(s) / 32768; sum += v * v }
        let db = 10 * log10(max(sum / Float(samples.count), 1e-9)), seconds = Double(samples.count) / 16000
        let talking = db > max(floor, -70) + 10
        floor = min(db, floor + 3 * Float(seconds), -30)     // 环境声：降得快，升得慢
        if talking { voiced += seconds; quiet = 0 } else { quiet += seconds }
        guard voiced >= 0.3, quiet >= 0.9 else { return false }
        voiced = 0; quiet = 0
        return true
    }
}

@available(macOS 26.0, *)
@MainActor final class Listener {
    private let format = AVAudioFormat(commonFormat: .pcmFormatInt16, sampleRate: 16000, channels: 1, interleaved: true)!
    private var words: [String] = [], handsFree = false, now: Sentence?, pause = Pause(), done: [String] = [], closing: [Task<Void, Never>] = []

    func start(_ given: [String: Any]) async throws {
        var seen = Set<String>()     // 官方上限 100 个。用全部人物名实测：给 97 个听对 28/30，只给 50 个听对 21/30
        words = Array((given["names"] as? [String] ?? []).filter { (2...12).contains($0.count) && seen.insert($0).inserted }.prefix(100))
        handsFree = given["handsFree"] as? Bool ?? false
        pause = Pause(); done = []; closing = []
        now = try await Sentence(words)
    }
    func hear(_ data: Data) async throws -> [String: Any] {
        guard let sentence = now else { return ["error": "尚未开始"] }
        let count = data.count / 2
        guard count > 0, let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(count)) else { return ["text": tidy(sentence.text), "final": ""] }
        buffer.frameLength = AVAudioFrameCount(count)
        data.withUnsafeBytes { raw in buffer.int16ChannelData![0].update(from: raw.bindMemory(to: Int16.self).baseAddress!, count: count) }
        try sentence.hear(buffer)
        if pause.ended(UnsafeBufferPointer(start: buffer.int16ChannelData![0], count: count)), handsFree {
            now = try await Sentence(words)
            closing.append(Task { let text = tidy(await sentence.finish()); if !text.isEmpty { done.append(text) } })
        }
        return ["text": tidy(now?.text ?? ""), "final": done.isEmpty ? "" : done.removeFirst()]
    }
    func end() async -> [String: Any] {
        let last = now; now = nil
        for task in closing { await task.value }
        let text = tidy(await last?.finish() ?? "")
        let all = (done + [text]).filter { !$0.isEmpty }
        done = []
        return ["text": "", "final": all.joined(separator: "，")]
    }
    /// 去掉汉字和标点之间多余的空格，以及句首的标点
    private func tidy(_ text: String) -> String {
        var out = text.trimmingCharacters(in: .whitespacesAndNewlines).replacingOccurrences(of: "\\s+(?=[，。！？、；：])", with: "", options: .regularExpression)
        while let first = out.first, "，。、；：".contains(first) { out.removeFirst() }
        return out
    }
}

@available(macOS 26.0, *)
@MainActor func work(_ wish: String?) async {
    if wish == "--check" { say(["state": await Mandarin.state()]); exit(0) }
    if wish == "--download" {
        do { try await Mandarin.download(); say(["state": await Mandarin.state()]); exit(0) } catch { say(["error": told(error, "系统听写组件未能下载。")]); exit(1) }
    }
    let state = await Mandarin.state()
    guard state == "ready" else { say(["state": state, "error": state == "unsupported" ? "此电脑不支持中文听写。" : "系统听写组件尚未下载。"]); exit(3) }
    let listener = Listener()
    say(["ready": true])
    // 读标准输入会一直等着，放在另一条线程；一帧处理完、回过话才读下一帧
    Thread.detachNewThread {
        let input = FileHandle.standardInput, turn = DispatchSemaphore(value: 0)
        func take(_ count: Int) -> Data? {
            var data = Data()
            while data.count < count { guard let more = try? input.read(upToCount: count - data.count), !more.isEmpty else { return nil }; data.append(more) }
            return data
        }
        while let head = take(5) {
            let bytes = [UInt8](head), length = bytes[1...4].enumerated().reduce(0) { $0 | Int($1.element) << (8 * $1.offset) }
            guard length < 32 << 20, let body = length > 0 ? take(length) : Data() else { break }
            let op = bytes[0]
            Task { @MainActor in
                do {
                    switch op {
                    case UInt8(ascii: "S"): try await listener.start((try? JSONSerialization.jsonObject(with: body)) as? [String: Any] ?? [:]); say(["ok": true])
                    case UInt8(ascii: "A"): say(try await listener.hear(body))
                    default: say(await listener.end())
                    }
                } catch { say(["error": told(error, "系统听写未能完成。")]) }
                turn.signal()
            }
            turn.wait()
        }
        exit(0)
    }
}

if #available(macOS 26.0, *) { let wish = CommandLine.arguments.dropFirst().first; Task { @MainActor in await work(wish) } } else { say(["state": "unsupported", "error": "此电脑不支持中文听写。"]); exit(3) }
RunLoop.main.run()
