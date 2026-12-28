import AVFoundation
import Foundation
import UIKit
#if canImport(MobileVLCKit)
import MobileVLCKit
#endif

/// What DragonAudioPlugin needs from a decoder. VLC (MobileVLCKit) is used when the framework is linked,
/// otherwise AVPlayer, which plays the formats iOS knows (MP3, AAC, ALAC, FLAC, MP4/MOV/M4V, HLS).
protocol PlaybackEngine: AnyObject {
    var name: String { get }
    var onEnded: (() -> Void)? { get set }
    var onError: ((String) -> Void)? { get set }
    var isPlaying: Bool { get }
    var positionMs: Int { get }
    var durationMs: Int { get }
    var hasVideo: Bool { get }
    var buffering: Bool { get }
    /// true when the engine draws subtitles itself (VLC); otherwise the plugin overlays its own cues
    var drawsSubtitles: Bool { get }
    func load(_ url: URL)
    func play(rate: Float)
    func pause()
    func seek(ms: Int)
    func setVolume(_ v: Float, muted: Bool)
    func setRate(_ r: Float)
    func stop()
    func attach(_ view: PlayerLayerView)
    func addSubtitle(_ url: URL) -> Bool
    func audioTracks() -> [(id: Int, name: String)]
    func subtitleTracks() -> [(id: Int, name: String)]
    var audioTrack: Int { get }
    var subtitleTrack: Int { get }
    func selectAudio(_ id: Int)
    func selectSubtitle(_ id: Int)
    func snapshot(path: String, done: @escaping (Bool) -> Void)
}

func makePlaybackEngine() -> PlaybackEngine {
    #if canImport(MobileVLCKit)
    return VLCEngine()
    #else
    return AVEngine()
    #endif
}

// MARK: - AVPlayer

final class AVEngine: PlaybackEngine {
    let name = "AVPlayer"
    let player = AVPlayer()
    var onEnded: (() -> Void)?
    var onError: ((String) -> Void)?
    private var observers: [NSObjectProtocol] = []
    var drawsSubtitles: Bool { false }
    var isPlaying: Bool { player.rate > 0 }
    var positionMs: Int { let s = CMTimeGetSeconds(player.currentTime()); return s.isFinite ? Int(max(0, s) * 1000) : 0 }
    var durationMs: Int {
        guard let d = player.currentItem?.duration else { return 0 }
        let s = CMTimeGetSeconds(d); return s.isFinite ? Int(s * 1000) : 0
    }
    var hasVideo: Bool { (player.currentItem?.presentationSize.width ?? 0) > 0 }
    var buffering: Bool { player.currentItem?.isPlaybackBufferEmpty ?? false }
    var audioTrack: Int { -1 }
    var subtitleTrack: Int { -1 }

    func load(_ url: URL) {
        observers.forEach { NotificationCenter.default.removeObserver($0) }
        observers = []
        let item = AVPlayerItem(url: url)
        player.replaceCurrentItem(with: item)
        observers.append(NotificationCenter.default.addObserver(forName: .AVPlayerItemDidPlayToEndTime, object: item, queue: .main) { [weak self] _ in self?.onEnded?() })
        observers.append(NotificationCenter.default.addObserver(forName: .AVPlayerItemFailedToPlayToEndTime, object: item, queue: .main) { [weak self] _ in
            self?.onError?("Can't play this file")
        })
    }
    func play(rate: Float) { player.rate = rate }
    func pause() { player.pause() }
    func seek(ms: Int) { player.seek(to: CMTime(value: CMTimeValue(max(0, ms)), timescale: 1000)) }
    func setVolume(_ v: Float, muted: Bool) { player.volume = v; player.isMuted = muted }
    func setRate(_ r: Float) { if player.rate > 0 { player.rate = r } }
    func stop() { player.pause(); player.replaceCurrentItem(with: nil) }
    func attach(_ view: PlayerLayerView) { view.useAVPlayer(player) }
    func addSubtitle(_ url: URL) -> Bool { false }
    func audioTracks() -> [(id: Int, name: String)] { [] }
    func subtitleTracks() -> [(id: Int, name: String)] { [] }
    func selectAudio(_ id: Int) {}
    func selectSubtitle(_ id: Int) {}
    func snapshot(path: String, done: @escaping (Bool) -> Void) {
        guard let asset = player.currentItem?.asset else { done(false); return }
        let t = player.currentTime()
        DispatchQueue.global(qos: .userInitiated).async {
            let gen = AVAssetImageGenerator(asset: asset)
            gen.appliesPreferredTrackTransform = true
            gen.requestedTimeToleranceBefore = .zero
            gen.requestedTimeToleranceAfter = .zero
            guard let cg = try? gen.copyCGImage(at: t, actualTime: nil), let data = UIImage(cgImage: cg).pngData() else { done(false); return }
            done((try? data.write(to: URL(fileURLWithPath: path))) != nil)
        }
    }
}

// MARK: - VLC

#if canImport(MobileVLCKit)
final class VLCEngine: NSObject, PlaybackEngine, VLCMediaPlayerDelegate {
    let name = "VLC"
    private let mp = VLCMediaPlayer()
    var onEnded: (() -> Void)?
    var onError: ((String) -> Void)?
    var drawsSubtitles: Bool { true }
    var isPlaying: Bool { mp.isPlaying }
    var positionMs: Int { Int(max(0, mp.time.intValue)) }
    var durationMs: Int { Int(max(0, mp.media?.length.intValue ?? 0)) }
    var hasVideo: Bool { mp.hasVideoOut }
    var buffering: Bool { mp.state == .buffering }
    var audioTrack: Int { Int(mp.currentAudioTrackIndex) }
    var subtitleTrack: Int { Int(mp.currentVideoSubTitleIndex) }

    override init() {
        super.init()
        mp.delegate = self
    }

    func mediaPlayerStateChanged(_ aNotification: Notification) {
        DispatchQueue.main.async {
            switch self.mp.state {
            case .ended: self.onEnded?()
            case .error: self.onError?("Can't play this file")
            default: break
            }
        }
    }

    func load(_ url: URL) {
        mp.stop()
        let m = VLCMedia(url: url)
        m.addOptions(["network-caching": 850])
        mp.media = m
    }
    func play(rate: Float) { mp.play(); mp.rate = rate }
    func pause() { if mp.isPlaying { mp.pause() } }
    func seek(ms: Int) { mp.time = VLCTime(int: Int32(max(0, ms))) }
    func setVolume(_ v: Float, muted: Bool) { mp.audio.volume = muted ? 0 : Int32(max(0, min(1, v)) * 100) }
    func setRate(_ r: Float) { mp.rate = r }
    func stop() { mp.stop(); mp.media = nil }
    func attach(_ view: PlayerLayerView) {
        mp.drawable = nil
        mp.drawable = view.videoHost
        view.setNeedsLayout()
    }
    func addSubtitle(_ url: URL) -> Bool { mp.addPlaybackSlave(url, type: .subtitle, enforce: true) == 0 }

    private func pairs(_ names: [Any]?, _ ids: [Any]?) -> [(id: Int, name: String)] {
        guard let names = names as? [String], let ids = ids as? [NSNumber] else { return [] }
        var out: [(id: Int, name: String)] = []
        for i in 0..<min(names.count, ids.count) { out.append((id: ids[i].intValue, name: names[i])) }
        return out
    }
    func audioTracks() -> [(id: Int, name: String)] { pairs(mp.audioTrackNames, mp.audioTrackIndexes) }
    func subtitleTracks() -> [(id: Int, name: String)] { pairs(mp.videoSubTitlesNames, mp.videoSubTitlesIndexes) }
    func selectAudio(_ id: Int) { mp.currentAudioTrackIndex = Int32(id) }
    func selectSubtitle(_ id: Int) { mp.currentVideoSubTitleIndex = Int32(id) }
    func snapshot(path: String, done: @escaping (Bool) -> Void) {
        mp.saveVideoSnapshot(at: path, withWidth: 0, andHeight: 0)
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.4) { done(FileManager.default.fileExists(atPath: path)) }
    }
}
#endif
