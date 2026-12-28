import SwiftUI
import UIKit

// On a Mac the Documents and Application Support folders are shared by all apps, and using Documents
// asks the user for permission, so each app keeps its files in a folder of its own.
enum DragonFolders {
    static var support: URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        #if targetEnvironment(macCatalyst)
        return base.appendingPathComponent(Bundle.main.bundleIdentifier ?? "dragon", isDirectory: true)
        #else
        return base
        #endif
    }
    static var documents: URL {
        #if targetEnvironment(macCatalyst)
        return support
        #else
        return FileManager.default.urls(for: .documentDirectory, in: .userDomainMask)[0]
        #endif
    }
}

final class DragonHost: ObservableObject {
    @Published var frame: [String: Any]? = nil
    @Published var fatalError: String? = nil
    @Published var drawers: [String: Bool] = [:]
    @Published var scrollCommands: [Int: [String: Any]] = [:]

    private var started = false
    private var rapidTick = false
    private var mediaJson = ""
    private var timer: Timer?
    private var perfStart = CACurrentMediaTime()
    private var perfTicks = 0
    private var perfRenders = 0
    private var perfTickTime = 0.0
    private var perfRenderTime = 0.0
    private var perfRenderMax = 0.0
    private var perfParseTime = 0.0
    private var perfPlatformTime = 0.0
    private func reportPerf() {
        let now = CACurrentMediaTime(), elapsed = now - perfStart
        if elapsed < 2 { return }
        let ticks = Double(max(1, perfTicks)), renders = Double(max(1, perfRenders))
        NSLog("DragonPerf ticks/s=%.1f renders/s=%.1f tickAvgMs=%.2f nativeRenderAvgMs=%.2f nativeRenderMaxMs=%.2f parseAvgMs=%.2f platformMsPerTick=%.2f",
              Double(perfTicks)/elapsed, Double(perfRenders)/elapsed, 1000*perfTickTime/ticks,
              1000*perfRenderTime/renders, 1000*perfRenderMax, 1000*perfParseTime/renders, 1000*perfPlatformTime/ticks)
        perfStart = now; perfTicks = 0; perfRenders = 0
        perfTickTime = 0; perfRenderTime = 0; perfRenderMax = 0; perfParseTime = 0; perfPlatformTime = 0
    }
    private var platform: DragonPlatform!
    var plugins: [DragonPlugin] { platform.plugins }

    func start(media: [String: Any]) {
        if started { return }
        started = true
        mediaJson = DragonHost.json(media)
        let docs = DragonFolders.documents.appendingPathComponent("dragon_docs")
        try? FileManager.default.createDirectory(at: docs, withIntermediateDirectories: true)
        platform = DragonPlatform(docsDir: docs) { [weak self] id, value in
            DispatchQueue.main.async {
                guard let self = self else { return }
                let js: String
                if value == nil { js = "" }
                else if let b = value as? Bool { js = b ? "true" : "false" }
                else if let s = value as? String { js = DragonHost.json(s) }
                else { js = DragonHost.json(value!) }
                // Gyroscope and other fast callbacks update runtime state
                // immediately; the scheduled display tick paints once.
                let changed = DragonNative.platformResult(id, js)
                if changed && !self.rapidTick { self.refresh() }
                self.drainPlatform()
            }
        }
        let err = DragonNative.start(docsDir: docs.path, media: mediaJson)
        if !err.isEmpty { fatalError = err; return }
        NotificationCenter.default.addObserver(forName: UIApplication.didBecomeActiveNotification, object: nil, queue: .main) { [weak self] _ in
            DragonNative.lifecycle("resumed"); self?.refresh()
        }
        NotificationCenter.default.addObserver(forName: UIApplication.willResignActiveNotification, object: nil, queue: .main) { _ in
            DragonNative.lifecycle("inactive")
        }
        NotificationCenter.default.addObserver(forName: UIApplication.didEnterBackgroundNotification, object: nil, queue: .main) { _ in
            DragonNative.lifecycle("paused")
        }
        refresh()
        drainPlatform()
        scheduleTick(after: 0.016)
    }

    // Animation frames are paced by the display (CADisplayLink), so they land on vsync; slow or idle work uses a plain timer.
    private var link: CADisplayLink?
    private var nextDue: CFTimeInterval = 0

    private func scheduleTick(after seconds: TimeInterval, from start: CFTimeInterval = CACurrentMediaTime()) {
        timer?.invalidate()
        timer = nil
        if seconds <= 0.034 {
            // Count native tick, frame generation and parsing against the same deadline.
            nextDue = start + max(seconds, 0.008) - 0.004
            if link == nil {
                let l = CADisplayLink(target: DisplayTickProxy(self), selector: #selector(DisplayTickProxy.fire))
                l.preferredFramesPerSecond = 60
                l.add(to: .main, forMode: .common)
                link = l
            }
            link?.isPaused = false
            return
        }
        link?.isPaused = true
        timer = Timer.scheduledTimer(withTimeInterval: max(0.001, start + seconds - CACurrentMediaTime()), repeats: false) { [weak self] _ in
            self?.runTick()
        }
    }

    fileprivate func linkFired() {
        if CACurrentMediaTime() < nextDue { return }
        link?.isPaused = true
        runTick()
    }

    private func runTick() {
        guard fatalError == nil else { return }
        let tickStart = CACurrentMediaTime()
        let next = DragonNative.tick(Int64(Date().timeIntervalSince1970 * 1000))
        perfTickTime += CACurrentMediaTime() - tickStart
        perfTicks += 1
        rapidTick = next >= 0 && next <= 16
        if DragonNative.isDirty() { refresh() }
        let platformStart = CACurrentMediaTime()
        drainPlatform()
        perfPlatformTime += CACurrentMediaTime() - platformStart
        reportPerf()
        let ms: Double = (next >= 0 && next < 100) ? Double(max(next, 8)) : 100
        scheduleTick(after: ms / 1000.0, from: tickStart)
    }

    func updateMedia(_ media: [String: Any]) {
        let s = DragonHost.json(media)
        if s == mediaJson || !started || fatalError != nil { return }
        mediaJson = s
        DragonNative.setMedia(s)
        refresh()
    }

    // for high-rate input (touch moves): hands the event to the runtime without rendering; the running game ticker draws the next frame
    func dispatchQuiet(_ evt: String?) {
        guard let evt = evt, !evt.isEmpty else { return }
        DragonNative.event(evt)
    }

    func dispatch(_ evt: String?) {
        guard let evt = evt, !evt.isEmpty else { return }
        DragonNative.event(evt)
        refresh()
        drainPlatform()
    }

    func back() -> Bool {
        let open = drawers.filter { $0.value }.keys
        if !open.isEmpty { for k in open { drawers[k] = false }; return true }
        let handled = DragonNative.back()
        refresh()
        return handled
    }

    var canHandleBack: Bool {
        guard let f = frame else { return false }
        let ov = f["overlays"] as? [Any] ?? []
        return drawers.values.contains(true) || (f["canPop"] as? Bool ?? false) || (f["hasBack"] as? Bool ?? false) || !ov.isEmpty
    }

    // a deep link arrived; before the runtime has started it stays pending until the app asks
    func linkOpened(_ url: URL) {
        DragonDevice.link = url.absoluteString
        DispatchQueue.main.async {
            guard self.frame != nil else { return }
            DragonNative.lifecycle("link")
            self.refresh()
            self.drainPlatform()
        }
    }

    private func refresh() {
        let start = CACurrentMediaTime()
        let data = DragonNative.renderData()
        let parseStart = CACurrentMediaTime()
        guard let data = data,
              let f = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
            fatalError = "Bad frame from the Dragon runtime"
            return
        }
        let renderTime = parseStart - start
        perfRenderTime += renderTime; perfRenderMax = max(perfRenderMax, renderTime)
        perfParseTime += CACurrentMediaTime() - parseStart; perfRenders += 1
        frame = f
        for c in (f["commands"] as? [[String: Any]]) ?? [] { handleCommand(c) }
    }

    private func handleCommand(_ c: [String: Any]) {
        switch c["cmd"] as? String ?? "" {
        case "drawer": drawers[c["side"] as? String ?? "start"] = (c["op"] as? String) == "open"
        case "scroll": scrollCommands[c["id"] as? Int ?? -1] = c
        default: break
        }
    }

    private func drainPlatform() {
        let txt = DragonNative.platformCalls()
        if txt.count <= 2 { return }
        guard let data = txt.data(using: .utf8),
              let arr = (try? JSONSerialization.jsonObject(with: data)) as? [[String: Any]] else { return }
        for call in arr { platform.handle(call) }
    }

    static func json(_ v: Any) -> String {
        if let s = v as? String {
            if let d = try? JSONSerialization.data(withJSONObject: [s]), let t = String(data: d, encoding: .utf8) {
                return String(t.dropFirst().dropLast())
            }
            return "\"\""
        }
        // sorted: the order of a Swift dictionary differs between equal copies, and DragonRoot compares this text
        if JSONSerialization.isValidJSONObject(v), let d = try? JSONSerialization.data(withJSONObject: v, options: [.sortedKeys]), let t = String(data: d, encoding: .utf8) { return t }
        return "null"
    }
}

final class DisplayTickProxy: NSObject {
    weak var host: DragonHost?
    init(_ h: DragonHost) { host = h }
    @objc func fire() { host?.linkFired() }
}
