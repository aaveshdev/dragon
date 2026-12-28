import AVFoundation
import AVKit
import Foundation
import MediaPlayer
import SwiftUI
import UIKit
import UniformTypeIdentifiers

/// dragon_audio on iOS: queue (shuffle, repeat, sleep timer, volume, speed) on VLC (MobileVLCKit) or AVPlayer, lock-screen controls,
/// a video surface with subtitle overlay, the iPod/Music library, and file / folder import.
final class DragonAudioPlugin: NSObject, DragonPlugin, UIDocumentPickerDelegate {
    let namespace = "audio"
    private let engine: PlaybackEngine = makePlaybackEngine()
    private var items: [[String: Any]] = []
    private var index = -1
    private var order: [Int] = []
    private var shuffle = false
    private var repeatMode = "off"
    private var speed: Float = 1.0
    private var volume: Float = 1.0
    private var muted = false
    private var wantsPlay = false
    private var ended = false
    private var failure = ""
    private var sleepAt: Date?
    private var sleepTimer: Timer?
    private var docsDir: URL

    // subtitles
    private struct Cue { let start: Double; let end: Double; let text: String }
    private var cues: [Cue] = []
    private var subtitleLabel = ""
    fileprivate weak var surface: PlayerLayerView?
    private var cueTimer: Timer?

    // importing
    private var pendingPick: (([String: Any]?) -> Void)?
    private var pickMode = ""
    private var uriById: [String: String] = [:]
    private var fullscreen = false

    init(context: PluginContext) {
        docsDir = context.docsDir
        super.init()
        engine.onEnded = { [weak self] in self?.advance() }
        engine.onError = { [weak self] m in self?.failure = m; self?.advance() }
        try? AVAudioSession.sharedInstance().setCategory(.playback)
        try? AVAudioSession.sharedInstance().setActive(true)
        setupRemoteCommands()
    }

    func handles(_ method: String) -> Bool {
        method.hasPrefix("audio.") || method.hasPrefix("subtitle.") ||
            ["media.query", "media.art", "media.pick", "media.scan", "media.enrich", "media.fullscreen", "media.screenshot"].contains(method)
    }

    // MARK: calls

    func handle(_ method: String, args a: [String: Any], reply: @escaping (Any?) -> Void) -> Bool {
        DispatchQueue.main.async {
            switch method {
            case "audio.setQueue":
                self.items = a["items"] as? [[String: Any]] ?? []
                self.rebuildOrder(keeping: a["index"] as? Int ?? 0)
                self.load(a["index"] as? Int ?? 0, play: a["play"] as? Bool ?? true)
                reply(true)
            case "audio.play": self.play(); reply(true)
            case "audio.pause": self.pause(); reply(true)
            case "audio.toggle":
                if self.engine.isPlaying { self.pause() } else {
                    if self.ended, !self.items.isEmpty { self.load(0, play: true) } else { self.play() }
                }
                reply(true)
            case "audio.next": self.advance(); reply(true)
            case "audio.previous": self.previous(); reply(true)
            case "audio.seek":
                self.engine.seek(ms: a["ms"] as? Int ?? 0); reply(true)
            case "audio.skipTo": self.load(a["index"] as? Int ?? 0, play: true); reply(true)
            case "audio.shuffle": self.shuffle = a["on"] as? Bool ?? false; self.rebuildOrder(keeping: self.index); reply(true)
            case "audio.repeat": self.repeatMode = a["mode"] as? String ?? "off"; reply(true)
            case "audio.speed":
                self.speed = Float(a["value"] as? Double ?? 1.0)
                self.engine.setRate(self.speed)
                reply(true)
            case "audio.volume":
                self.volume = Float(max(0, min(1, a["value"] as? Double ?? 1.0)))
                self.engine.setVolume(self.volume, muted: self.muted); reply(true)
            case "audio.mute": self.muted = a["on"] as? Bool ?? false; self.engine.setVolume(self.volume, muted: self.muted); reply(true)
            case "audio.stop":
                self.engine.stop()
                self.items = []; self.order = []; self.index = -1; self.wantsPlay = false; self.cues = []; self.subtitleLabel = ""
                reply(true)
            case "audio.sleep":
                self.setSleep(minutes: a["minutes"] as? Double ?? 0); reply(true)
            case "audio.queue.add":
                if let it = a["item"] as? [String: Any] {
                    if (a["next"] as? Bool ?? false), self.index >= 0, self.index < self.items.count { self.items.insert(it, at: self.index + 1) }
                    else { self.items.append(it) }
                    self.rebuildOrder(keeping: self.index)
                    if self.items.count == 1 { self.load(0, play: false) }
                }
                reply(true)
            case "audio.queue.remove":
                let i = a["index"] as? Int ?? -1
                if i >= 0 && i < self.items.count && i != self.index {
                    self.items.remove(at: i)
                    if i < self.index { self.index -= 1 }
                    self.rebuildOrder(keeping: self.index)
                }
                reply(true)
            case "audio.queue.move":
                let f = a["from"] as? Int ?? -1, t = a["to"] as? Int ?? -1
                if f >= 0 && f < self.items.count && t >= 0 && t < self.items.count && f != t {
                    let cur = self.index >= 0 && self.index < self.items.count ? self.items[self.index]["id"] as? String : nil
                    let it = self.items.remove(at: f)
                    self.items.insert(it, at: t)
                    if let cur = cur, let ni = self.items.firstIndex(where: { ($0["id"] as? String) == cur }) { self.index = ni }
                    self.rebuildOrder(keeping: self.index)
                }
                reply(true)
            case "audio.eq.get", "audio.eq.set": reply(nil)
            case "audio.state": reply(self.state())

            case "subtitle.load":
                let path = a["path"] as? String ?? ""
                if let text = a["text"] as? String { self.applySubtitle(text: text, file: nil); self.subtitleLabel = a["label"] as? String ?? "Subtitles"; reply(true) }
                else if let text = self.readText(path) { self.applySubtitle(text: text, file: URL(fileURLWithPath: path)); self.subtitleLabel = (path as NSString).lastPathComponent; reply(true) }
                else { reply(false) }
            case "subtitle.off": self.cues = []; self.subtitleLabel = ""; self.engine.selectSubtitle(-1); self.updateSubtitle(); reply(true)
            case "subtitle.track": self.engine.selectSubtitle(a["id"] as? Int ?? -1); self.subtitleLabel = a["name"] as? String ?? ""; reply(true)
            case "audio.track": self.engine.selectAudio(a["id"] as? Int ?? -1); reply(true)
            case "subtitle.pick":
                self.presentPicker(types: [UTType.plainText, UTType(filenameExtension: "srt"), UTType(filenameExtension: "vtt"), UTType(filenameExtension: "ass")].compactMap { $0 },
                                   multiple: false, copy: true, mode: "subtitle") { r in
                    if let urls = r?["urls"] as? [URL], let u = urls.first, let text = self.readText(u.path) {
                        self.applySubtitle(text: text, file: u); self.subtitleLabel = u.lastPathComponent
                        reply(["name": u.lastPathComponent])
                    } else { reply(nil) }
                }

            case "media.query": self.queryLibrary(reply)
            case "media.art": self.art(key: a["albumId"] as? String ?? "", reply: reply)
            case "media.pick":
                let folder = a["folder"] as? Bool ?? false
                self.presentPicker(types: folder ? [UTType.folder] : [UTType.audio, UTType.movie, UTType.mpeg4Movie, UTType.mp3, UTType.audiovisualContent],
                                   multiple: !folder, copy: !folder, mode: folder ? "folder" : "files") { r in
                    DispatchQueue.global(qos: .userInitiated).async {
                        let urls = r?["urls"] as? [URL] ?? []
                        reply(["items": self.importURLs(urls, folder: folder)])
                    }
                }
            case "media.scan": reply(["items": [[String: Any]]()])
            case "media.enrich": reply(nil)
            case "media.fullscreen": self.toggleFullscreen(); reply(true)
            case "media.screenshot": self.screenshot(title: a["title"] as? String ?? "Snapshot", reply: reply)
            default: reply(nil)
            }
        }
        return true
    }

    // MARK: video surface

    func makeView(kind: String, id: String, params: [String: Any]) -> AnyView? {
        guard kind == "video" else { return nil }
        return AnyView(VideoSurface(plugin: self).background(Color.black))
    }

    fileprivate func attach(_ view: PlayerLayerView) {
        engine.attach(view)
        surface = view
        cueTimer?.invalidate()
        cueTimer = Timer.scheduledTimer(withTimeInterval: 0.2, repeats: true) { [weak self] _ in self?.updateSubtitle() }
    }

    private func updateSubtitle() {
        if engine.drawsSubtitles { surface?.setSubtitle(""); return }
        let t = Double(engine.positionMs) / 1000
        let text = cues.first(where: { t >= $0.start && t <= $0.end })?.text ?? ""
        surface?.setSubtitle(text)
    }

    // MARK: queue

    private func rebuildOrder(keeping cur: Int) {
        order = Array(0..<items.count)
        if shuffle && items.count > 1 {
            order.shuffle()
            if let at = order.firstIndex(of: cur), at != 0 { order.swapAt(0, at) }
        }
    }

    private func nextIndex() -> Int {
        if items.isEmpty { return -1 }
        if repeatMode == "one" && index >= 0 { return index }
        let pos = order.firstIndex(of: index) ?? -1
        if pos + 1 < order.count { return order[pos + 1] }
        return repeatMode == "all" ? (order.first ?? -1) : -1
    }

    private func advance() {
        let n = nextIndex()
        if n >= 0 { load(n, play: true) } else { pause(); ended = true }
    }

    private func previous() {
        if engine.positionMs > 3000 || items.isEmpty { engine.seek(ms: 0); return }
        let pos = order.firstIndex(of: index) ?? 0
        if pos > 0 { load(order[pos - 1], play: true) }
        else if repeatMode == "all", let last = order.last { load(last, play: true) }
        else { engine.seek(ms: 0) }
    }

    private func play() { engine.play(rate: speed); wantsPlay = true; ended = false }
    private func pause() { engine.pause(); wantsPlay = false }

    private func resolve(_ s: String) -> URL? {
        if s.contains("://") { return URL(string: s) }
        if s.hasPrefix("/") { return URL(fileURLWithPath: s) }
        return docsDir.appendingPathComponent(s)
    }

    private func load(_ i: Int, play: Bool) {
        if items.isEmpty { return }
        let n = max(0, min(i, items.count - 1))
        index = n
        ended = false
        failure = ""
        cues = []; subtitleLabel = ""; surface?.setSubtitle("")
        guard let s = items[n]["uri"] as? String, let url = resolve(s) else { failure = "Missing file"; return }
        engine.load(url)
        engine.setVolume(volume, muted: muted)
        wantsPlay = play
        if play { engine.play(rate: speed) }
        updateNowPlaying()
    }

    private func setSleep(minutes: Double) {
        sleepTimer?.invalidate()
        if minutes <= 0 { sleepAt = nil; return }
        sleepAt = Date().addingTimeInterval(minutes * 60)
        sleepTimer = Timer.scheduledTimer(withTimeInterval: minutes * 60, repeats: false) { [weak self] _ in
            self?.pause(); self?.sleepAt = nil
        }
    }

    private func state() -> [String: Any] {
        let dur = Double(engine.durationMs) / 1000
        let pos = Double(engine.positionMs) / 1000
        let hasVideo = engine.hasVideo
        let left = sleepAt.map { max(0, Int($0.timeIntervalSinceNow * 1000)) } ?? 0
        return [
            "active": !items.isEmpty, "playing": engine.isPlaying, "buffering": engine.buffering, "ended": ended,
            "positionMs": pos.isFinite ? Int(pos * 1000) : 0, "durationMs": dur.isFinite ? Int(dur * 1000) : 0,
            "index": items.isEmpty ? -1 : index, "count": items.count,
            "mediaId": index >= 0 && index < items.count ? "\(items[index]["id"] ?? "")" : "",
            "nextIndex": nextIndex(),
            "shuffle": shuffle, "repeat": repeatMode, "speed": Double(speed), "sleepLeftMs": left,
            "volume": Double(volume), "muted": muted,
            "kind": index >= 0 && index < items.count ? (items[index]["kind"] as? String ?? "audio") : "audio",
            "hasVideo": hasVideo, "subtitle": engine.drawsSubtitles ? (engine.subtitleTrack > 0 ? (subtitleLabel.isEmpty ? "On" : subtitleLabel) : "") : subtitleLabel,
            "error": failure, "engine": engine.name,
            "audioTracks": engine.audioTracks().map { ["id": $0.id, "name": $0.name] },
            "subtitleTracks": engine.subtitleTracks().map { ["id": $0.id, "name": $0.name] },
            "audioTrack": engine.audioTrack, "subtitleTrack": engine.subtitleTrack,
        ]
    }

    // MARK: lock screen

    private func setupRemoteCommands() {
        let c = MPRemoteCommandCenter.shared()
        c.playCommand.addTarget { [weak self] _ in self?.play(); return .success }
        c.pauseCommand.addTarget { [weak self] _ in self?.pause(); return .success }
        c.togglePlayPauseCommand.addTarget { [weak self] _ in
            guard let self = self else { return .commandFailed }
            if self.engine.isPlaying { self.pause() } else { self.play() }
            return .success
        }
        c.nextTrackCommand.addTarget { [weak self] _ in self?.advance(); return .success }
        c.previousTrackCommand.addTarget { [weak self] _ in self?.previous(); return .success }
        c.changePlaybackPositionCommand.addTarget { [weak self] e in
            if let e = e as? MPChangePlaybackPositionCommandEvent { self?.engine.seek(ms: Int(e.positionTime * 1000)) }
            return .success
        }
    }

    private func updateNowPlaying() {
        guard index >= 0, index < items.count else { return }
        let it = items[index]
        var info: [String: Any] = [
            MPMediaItemPropertyTitle: it["title"] as? String ?? "",
            MPMediaItemPropertyArtist: it["artist"] as? String ?? "",
            MPMediaItemPropertyAlbumTitle: it["album"] as? String ?? "",
        ]
        if let d = it["durationMs"] as? Int, d > 0 { info[MPMediaItemPropertyPlaybackDuration] = Double(d) / 1000 }
        MPNowPlayingInfoCenter.default().nowPlayingInfo = info
    }

    // MARK: importing

    private func presentPicker(types: [UTType], multiple: Bool, copy: Bool, mode: String, done: @escaping ([String: Any]?) -> Void) {
        guard let vc = DragonPlatform.topController() else { done(nil); return }
        let picker = UIDocumentPickerViewController(forOpeningContentTypes: types, asCopy: copy)
        picker.allowsMultipleSelection = multiple
        picker.delegate = self
        pendingPick = done
        pickMode = mode
        vc.present(picker, animated: true)
    }

    func documentPicker(_ controller: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
        let cb = pendingPick; pendingPick = nil
        cb?(["urls": urls])
    }
    func documentPickerWasCancelled(_ controller: UIDocumentPickerViewController) {
        let cb = pendingPick; pendingPick = nil
        cb?(nil)
    }

    private static let audioExt: Set<String> = ["mp3", "m4a", "aac", "wav", "flac", "ogg", "opus", "aiff", "alac", "caf"]
    private static let videoExt: Set<String> = ["mp4", "m4v", "mov", "mkv", "webm", "avi", "mpg", "mpeg", "3gp", "ts"]

    private func stableId(_ s: String) -> String {
        var h: UInt64 = 5381
        for u in s.unicodeScalars { h = (h &* 33 &+ UInt64(u.value)) % 2147483647 }
        return String(h, radix: 36)
    }

    /// Files are copied into the app's own folder so they are still there after a restart.
    private func importURLs(_ urls: [URL], folder: Bool) -> [[String: Any]] {
        let fm = FileManager.default
        let lib = docsDir.appendingPathComponent("AsterMedia", isDirectory: true)
        try? fm.createDirectory(at: lib, withIntermediateDirectories: true)
        var out: [[String: Any]] = []
        var sources: [(URL, String)] = []
        for u in urls {
            if folder {
                let ok = u.startAccessingSecurityScopedResource()
                defer { if ok { u.stopAccessingSecurityScopedResource() } }
                let album = u.lastPathComponent
                if let en = fm.enumerator(at: u, includingPropertiesForKeys: [.isRegularFileKey], options: [.skipsHiddenFiles]) {
                    for case let f as URL in en {
                        if sources.count >= 5000 { break }
                        let ext = f.pathExtension.lowercased()
                        guard Self.audioExt.contains(ext) || Self.videoExt.contains(ext) else { continue }
                        let dest = lib.appendingPathComponent(stableId(f.path) + "_" + f.lastPathComponent)
                        if !fm.fileExists(atPath: dest.path) { try? fm.copyItem(at: f, to: dest) }
                        sources.append((dest, f.deletingLastPathComponent().lastPathComponent.isEmpty ? album : f.deletingLastPathComponent().lastPathComponent))
                    }
                }
            } else {
                let ext = u.pathExtension.lowercased()
                guard Self.audioExt.contains(ext) || Self.videoExt.contains(ext) else { continue }
                let dest = lib.appendingPathComponent(stableId(u.path) + "_" + u.lastPathComponent)
                if !fm.fileExists(atPath: dest.path) { try? fm.copyItem(at: u, to: dest) }
                sources.append((dest, "Imported"))
            }
        }
        for (url, album0) in sources {
            let asset = AVURLAsset(url: url)
            let video = !asset.tracks(withMediaType: .video).isEmpty
            let dur = CMTimeGetSeconds(asset.duration)
            var title = url.deletingPathExtension().lastPathComponent
            if let r = title.range(of: "_") { title = String(title[r.upperBound...]).replacingOccurrences(of: "_", with: " ") }
            var artist = "", album = album0
            for md in asset.commonMetadata {
                guard let key = md.commonKey?.rawValue, let v = md.stringValue, !v.isEmpty else { continue }
                if !video && key == "title" { title = v }
                if !video && key == "artist" { artist = v }
                if !video && key == "albumName" { album = v }
            }
            let id = "u" + stableId(url.lastPathComponent)
            uriById[id] = url.path
            // the uri is relative to the app's documents folder so it survives app updates
            let rel = "AsterMedia/" + url.lastPathComponent
            out.append([
                "id": id, "uri": rel, "title": title, "artist": artist.isEmpty && !video ? "Unknown artist" : artist, "album": album,
                "albumId": video ? id : stableId(album + "|" + artist), "kind": video ? "video" : "audio",
                "durationMs": dur.isFinite ? Int(dur * 1000) : 0, "track": 0, "year": 0, "added": Int(Date().timeIntervalSince1970),
                "size": (try? fm.attributesOfItem(atPath: url.path)[.size] as? Int) ?? 0, "name": url.lastPathComponent,
            ])
        }
        return out
    }

    /// the user's Music library (songs that are on the device and not DRM-protected)
    private func queryLibrary(_ reply: @escaping (Any?) -> Void) {
        MPMediaLibrary.requestAuthorization { status in
            guard status == .authorized else { reply(["tracks": [], "error": "permission"]); return }
            DispatchQueue.global(qos: .userInitiated).async {
                var tracks: [[String: Any]] = []
                for m in MPMediaQuery.songs().items ?? [] {
                    guard let url = m.assetURL, !m.hasProtectedAsset else { continue }
                    let aid = "m\(m.albumPersistentID)"
                    self.uriById[aid] = "m:\(m.persistentID)"
                    tracks.append([
                        "id": "m\(m.persistentID)", "uri": url.absoluteString, "title": m.title ?? "Unknown", "artist": m.artist ?? "Unknown artist",
                        "album": m.albumTitle ?? "Unknown album", "albumId": aid, "kind": "audio",
                        "durationMs": Int(m.playbackDuration * 1000), "track": m.albumTrackNumber, "year": 0,
                        "added": Int(m.dateAdded.timeIntervalSince1970), "size": 0,
                    ])
                }
                reply(["tracks": tracks])
            }
        }
    }

    private func art(key: String, reply: @escaping (Any?) -> Void) {
        DispatchQueue.global(qos: .utility).async {
            let fm = FileManager.default
            let dir = fm.urls(for: .cachesDirectory, in: .userDomainMask)[0].appendingPathComponent("dragon_art", isDirectory: true)
            try? fm.createDirectory(at: dir, withIntermediateDirectories: true)
            let dest = dir.appendingPathComponent(key + ".jpg")
            if fm.fileExists(atPath: dest.path) { reply(["path": dest.path]); return }
            var image: UIImage?
            if key.hasPrefix("m") {
                let q = MPMediaQuery.albums()
                if let pid = UInt64(key.dropFirst()) {
                    q.addFilterPredicate(MPMediaPropertyPredicate(value: NSNumber(value: pid), forProperty: MPMediaItemPropertyAlbumPersistentID))
                    image = q.items?.first?.artwork?.image(at: CGSize(width: 480, height: 480))
                }
            } else if let path = self.uriById[key] {
                let asset = AVURLAsset(url: URL(fileURLWithPath: path))
                if !asset.tracks(withMediaType: .video).isEmpty {
                    let gen = AVAssetImageGenerator(asset: asset)
                    gen.appliesPreferredTrackTransform = true
                    gen.maximumSize = CGSize(width: 640, height: 640)
                    if let cg = try? gen.copyCGImage(at: CMTime(seconds: 1, preferredTimescale: 600), actualTime: nil) { image = UIImage(cgImage: cg) }
                } else {
                    for md in asset.commonMetadata where md.commonKey?.rawValue == "artwork" {
                        if let d = md.dataValue { image = UIImage(data: d) }
                    }
                }
            }
            guard let img = image, let data = img.jpegData(compressionQuality: 0.85) else { reply(nil); return }
            try? data.write(to: dest)
            reply(["path": dest.path])
        }
    }

    // MARK: subtitles

    private func readText(_ path: String) -> String? {
        guard !path.isEmpty else { return nil }
        if let u = resolve(path), let s = try? String(contentsOf: u, encoding: .utf8) { return s }
        return try? String(contentsOfFile: path, encoding: .isoLatin1)
    }

    /// VLC draws subtitles itself from a file; AVPlayer gets the parsed cues as an overlay
    private func applySubtitle(text: String, file: URL?) {
        if engine.drawsSubtitles {
            var url = file
            if url == nil || url!.isFileURL == false {
                let tmp = FileManager.default.temporaryDirectory.appendingPathComponent("sub-\(Int(Date().timeIntervalSince1970)).srt")
                try? text.write(to: tmp, atomically: true, encoding: .utf8)
                url = tmp
            }
            if let u = url { _ = engine.addSubtitle(u) }
        } else { loadCues(text) }
    }

    private func parseTime(_ t: String) -> Double {
        let parts = t.trimmingCharacters(in: .whitespaces).replacingOccurrences(of: ",", with: ".").split(separator: ":").map { Double($0) ?? 0 }
        switch parts.count {
        case 3: return parts[0] * 3600 + parts[1] * 60 + parts[2]
        case 2: return parts[0] * 60 + parts[1]
        default: return 0
        }
    }

    private func loadCues(_ raw: String) {
        let text = raw.replacingOccurrences(of: "\r\n", with: "\n")
        var out: [Cue] = []
        if text.contains("Dialogue:") {
            for line in text.split(separator: "\n") where line.hasPrefix("Dialogue:") {
                let f = line.dropFirst(9).split(separator: ",", maxSplits: 9, omittingEmptySubsequences: false)
                if f.count < 10 { continue }
                var body = String(f[9])
                body = body.replacingOccurrences(of: "\\{[^}]*\\}", with: "", options: .regularExpression)
                body = body.replacingOccurrences(of: "\\N", with: "\n")
                out.append(Cue(start: parseTime(String(f[1])), end: parseTime(String(f[2])), text: body))
            }
        } else {
            for block in text.components(separatedBy: "\n\n") {
                let lines = block.split(separator: "\n").map { String($0) }.filter { !$0.isEmpty }
                guard let ai = lines.firstIndex(where: { $0.contains("-->") }) else { continue }
                let tt = lines[ai].components(separatedBy: "-->")
                if tt.count < 2 { continue }
                var body = lines[(ai + 1)...].joined(separator: "\n")
                body = body.replacingOccurrences(of: "<[^>]+>", with: "", options: .regularExpression)
                out.append(Cue(start: parseTime(tt[0]), end: parseTime(String(tt[1].trimmingCharacters(in: .whitespaces).split(separator: " ").first ?? "")), text: body))
            }
        }
        cues = out
    }

    // MARK: window

    private func toggleFullscreen() {
        guard let scene = UIApplication.shared.connectedScenes.compactMap({ $0 as? UIWindowScene }).first else { return }
        fullscreen.toggle()
        if #available(iOS 16.0, *) {
            scene.requestGeometryUpdate(.iOS(interfaceOrientations: fullscreen ? .landscape : .allButUpsideDown))
        }
    }

    private func screenshot(title: String, reply: @escaping (Any?) -> Void) {
        let dir = docsDir.appendingPathComponent("Snapshots", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let safe = title.filter { $0.isLetter || $0.isNumber || $0 == " " || $0 == "-" || $0 == "_" }
        let dest = dir.appendingPathComponent((safe.isEmpty ? "Snapshot" : safe) + "-\(Int(Date().timeIntervalSince1970)).png")
        engine.snapshot(path: dest.path) { ok in reply(ok ? ["path": dest.path] : nil) }
    }
}

// MARK: - video view

final class PlayerLayerView: UIView {
    /// VLC draws into this; AVPlayer gets a layer inside it
    let videoHost = UIView()
    private var avLayer: AVPlayerLayer?
    private let label = UILabel()
    /// re-binds the engine to this view whenever it (re)enters a window, so the picture comes back after a rebuild
    var reattach: (() -> Void)?

    override func didMoveToWindow() {
        super.didMoveToWindow()
        if window != nil { reattach?() }
    }

    override init(frame: CGRect) {
        super.init(frame: frame)
        backgroundColor = .black
        videoHost.backgroundColor = .black
        addSubview(videoHost)
        label.numberOfLines = 0
        label.textAlignment = .center
        label.textColor = .white
        label.font = .systemFont(ofSize: 17, weight: .semibold)
        label.backgroundColor = UIColor.black.withAlphaComponent(0.6)
        label.isHidden = true
        addSubview(label)
    }
    required init?(coder: NSCoder) { fatalError() }

    func useAVPlayer(_ player: AVPlayer) {
        avLayer?.removeFromSuperlayer()
        let l = AVPlayerLayer(player: player)
        l.videoGravity = .resizeAspect
        l.frame = videoHost.bounds
        videoHost.layer.addSublayer(l)
        avLayer = l
    }

    func setSubtitle(_ text: String) {
        label.text = text
        label.isHidden = text.isEmpty
        setNeedsLayout()
    }

    override func layoutSubviews() {
        super.layoutSubviews()
        videoHost.frame = bounds
        avLayer?.frame = bounds
        let w = bounds.width - 32
        let size = label.sizeThatFits(CGSize(width: w, height: bounds.height))
        label.frame = CGRect(x: (bounds.width - min(size.width, w)) / 2, y: bounds.height - size.height - 16, width: min(size.width, w), height: size.height)
    }
}

struct VideoSurface: UIViewRepresentable {
    let plugin: DragonAudioPlugin
    func makeUIView(context: Context) -> PlayerLayerView {
        let v = PlayerLayerView()
        v.reattach = { [weak v, plugin] in if let v = v { plugin.attach(v) } }
        plugin.attach(v)
        return v
    }
    func updateUIView(_ uiView: PlayerLayerView, context: Context) {}
}
