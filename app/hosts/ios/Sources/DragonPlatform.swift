import SwiftUI
import AVFoundation
import UIKit
import UserNotifications
import CoreMotion
import PhotosUI
import UniformTypeIdentifiers
import MessageUI

final class DragonPlatform: NSObject {
    fileprivate let reply: (String, Any?) -> Void
    let plugins: [DragonPlugin]
    private lazy var security = DragonSecurity()
    fileprivate var picking: DragonPick?
    fileprivate var viewing: UIDocumentInteractionController?
    private lazy var auth = DragonAuth()
    private lazy var device: DragonDevice = DragonDevice(motion: self.motion)

    init(docsDir: URL, reply: @escaping (String, Any?) -> Void) {
        self.reply = reply
        self.plugins = DragonPlugins.create(PluginContext(docsDir: docsDir))
        super.init()
        UNUserNotificationCenter.current().delegate = self
    }

    func handle(_ call: [String: Any]) {
        let id = call["id"] as? String ?? ""
        let method = call["method"] as? String ?? ""
        let args = call["args"] as? [String: Any] ?? [:]
        switch method {
        case "http": http(id, args)
        case "clipboard.set": UIPasteboard.general.string = args["text"] as? String ?? ""
        case "clipboard.get": reply(id, ["text": UIPasteboard.general.string ?? ""])
        case "openUrl":
            if let u = URL(string: args["url"] as? String ?? "") {
                UIApplication.shared.open(u) { ok in self.reply(id, ok) }
            } else { reply(id, false) }
        case "share":
            let items: [Any] = [args["text"] as? String ?? ""]
            let vc = UIActivityViewController(activityItems: items, applicationActivities: nil)
            DragonPlatform.topController()?.present(vc, animated: true)
        case "sound.preload": for f in (args["files"] as? [String]) ?? [] { _ = sfxPlayers(f) }
        case "sound.play": playSfx(args["file"] as? String ?? "", Float((args["volume"] as? Double) ?? 1.0))
        case "sound.music": playMusic(args["file"] as? String ?? "", Float((args["volume"] as? Double) ?? 0.5))
        case "sound.musicVolume": musicVol = Float((args["volume"] as? Double) ?? 0.5); music?.volume = musicVol
        case "sound.stopMusic": music?.stop(); music = nil; musicFile = ""
        case "haptic": UIImpactFeedbackGenerator(style: .medium).impactOccurred()
        case "vibrate": UINotificationFeedbackGenerator().notificationOccurred(.success)
        case "deviceInfo":
            let d = UIDevice.current
            reply(id, ["platform": "ios", "model": d.model, "manufacturer": "Apple", "release": d.systemVersion, "name": d.name])
        case "toast": toast(args["message"] as? String ?? "")
        case "notify": notify(args)
        case "notify.cancel":
            let name = "dragon_\(args["id"] ?? 1)"
            UNUserNotificationCenter.current().removePendingNotificationRequests(withIdentifiers: [name])
            UNUserNotificationCenter.current().removeDeliveredNotifications(withIdentifiers: [name])
        case "link.take", "notify.schedule", "motion.start", "motion.stop", "motion.read":
            device.handle(method, args) { r in self.reply(id, r) }
        case "permission.check": permissionCheck(id, args["name"] as? String ?? "")
        case "permission.request": permissionRequest(id, args["name"] as? String ?? "")
        case "gyro.start": reply(id, gyroStart() ? ["ok": true] : ["error": "nogyro"])
        case "gyro.stop": gyroStop()
        case "gyro.read": gyroRead(id)
        case "statusBar", "orientation": break
        case "secure.set", "secure.get", "secure.remove", "network.status", "biometric.available", "biometric.auth":
            security.handle(method, args) { r in self.reply(id, r) }
        case "background.watch", "background.cancel", "background.run":
            DragonBackground.handle(method, args) { r in self.reply(id, r) }
        case "auth.pkce", "auth.web":
            auth.handle(method, args) { r in self.reply(id, r) }
        case "exit": break
        case "datePicker", "timePicker", "pickFile", "takePhoto", "file.base64", "file.write", "file.open", "share.file":
            media(method, id, args)
        case "location":
            reply(id, ["error": "\(method) is not implemented in the iOS skeleton yet"])
        default:
            let handled = plugins.contains { $0.handles(method) && $0.handle(method, args: args, reply: { r in self.reply(id, r) }) }
            if !handled { reply(id, nil) }
        }
    }


    // ---- gyro aiming: gyro.start / gyro.read / gyro.stop. read returns {yaw, pitch} in radians since the last read, already in game directions
    // (yaw: + turns right, pitch: + looks up). CoreMotion's gravity gives "up", so turning about the real vertical always turns the view; the sign of
    // the screen-right axis comes from which landscape side is up (both landscape directions work).
    private let motion = CMMotionManager()
    private var gyroYaw = 0.0
    private var gyroPitch = 0.0
    private var gyroLastT = 0.0
    private var gyroLastRead = Date.distantPast
    private let gyroLock = NSLock()

    private func gyroStart() -> Bool {
        if motion.isDeviceMotionActive { return true }
        if !motion.isDeviceMotionAvailable { return false }
        motion.deviceMotionUpdateInterval = 1.0 / 100.0
        gyroLastT = 0
        gyroLock.lock(); gyroYaw = 0; gyroPitch = 0; gyroLock.unlock()
        motion.startDeviceMotionUpdates(to: OperationQueue()) { [weak self] m, _ in
            guard let self = self, let m = m else { return }
            let dt = self.gyroLastT == 0 ? 0.0 : min(0.05, m.timestamp - self.gyroLastT)
            self.gyroLastT = m.timestamp
            let up = (x: -m.gravity.x, y: -m.gravity.y, z: -m.gravity.z)
            let w = m.rotationRate
            let wUp = w.x * up.x + w.y * up.y + w.z * up.z
            let wRight = up.x < 0 ? w.y : -w.y
            self.gyroLock.lock()
            self.gyroYaw += -wUp * dt
            self.gyroPitch += wRight * dt
            self.gyroLock.unlock()
        }
        return true
    }

    private func gyroStop() { if motion.isDeviceMotionActive { motion.stopDeviceMotionUpdates() } }

    private func gyroRead(_ id: String) {
        if !gyroStart() { reply(id, ["error": "nogyro"]); return }
        gyroLock.lock()
        var y = gyroYaw, p = gyroPitch
        gyroYaw = 0; gyroPitch = 0
        gyroLock.unlock()
        if Date().timeIntervalSince(gyroLastRead) > 0.25 { y = 0; p = 0 }      // stale (paused): drop it
        gyroLastRead = Date()
        reply(id, ["yaw": y, "pitch": p])
    }

    // ---- sound: a few AVAudioPlayers per effect (so it can overlap itself) and one looping music player; files are in <bundle>/assets/
    private var sfx: [String: [AVAudioPlayer]] = [:]
    private var music: AVAudioPlayer?
    private var musicFile = ""
    private var musicVol: Float = 0.5
    private var sessionReady = false

    private func soundSession() {
        if sessionReady { return }
        sessionReady = true
        try? AVAudioSession.sharedInstance().setCategory(.ambient, mode: .default, options: [.mixWithOthers])
        try? AVAudioSession.sharedInstance().setActive(true)
        NotificationCenter.default.addObserver(forName: UIApplication.didEnterBackgroundNotification, object: nil, queue: .main) { [weak self] _ in self?.music?.pause() }
        NotificationCenter.default.addObserver(forName: UIApplication.willEnterForegroundNotification, object: nil, queue: .main) { [weak self] _ in
            try? AVAudioSession.sharedInstance().setActive(true)
            self?.music?.play()
        }
    }

    private func soundURL(_ file: String) -> URL {
        URL(fileURLWithPath: Bundle.main.bundlePath + "/" + (file.hasPrefix("assets/") ? file : "assets/" + file))
    }

    private func sfxPlayers(_ file: String) -> [AVAudioPlayer] {
        soundSession()
        if let p = sfx[file] { return p }
        var list: [AVAudioPlayer] = []
        for _ in 0..<3 {
            if let p = try? AVAudioPlayer(contentsOf: soundURL(file)) { p.prepareToPlay(); list.append(p) }
        }
        sfx[file] = list
        return list
    }

    private func playSfx(_ file: String, _ vol: Float) {
        let list = sfxPlayers(file)
        guard let p = list.first(where: { !$0.isPlaying }) ?? list.first else { return }
        p.volume = max(0, min(1, vol))
        p.currentTime = 0
        p.play()
    }

    private func playMusic(_ file: String, _ vol: Float) {
        soundSession()
        musicVol = vol
        if file == musicFile, let m = music { m.volume = vol; if !m.isPlaying { m.play() }; return }
        music?.stop()
        music = nil
        musicFile = ""
        guard let m = try? AVAudioPlayer(contentsOf: soundURL(file)) else { return }
        m.numberOfLoops = -1
        m.volume = vol
        m.prepareToPlay()
        m.play()
        music = m
        musicFile = file
    }

    private func http(_ id: String, _ a: [String: Any]) {
        guard let s = a["url"] as? String,
              let url = URL(string: s) ?? URL(string: s.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed.union(.urlPathAllowed).union(CharacterSet(charactersIn: "%:/?#[]@!$&'()*+,;=-._~"))) ?? s)
        else { reply(id, ["status": 0, "error": "bad url"]); return }
        var req = URLRequest(url: url)
        req.httpMethod = a["method"] as? String ?? "GET"
        req.timeoutInterval = Double(a["timeout"] as? Int ?? 30000) / 1000.0
        if let hs = a["headers"] as? [String: Any] { for (k, v) in hs { req.setValue("\(v)", forHTTPHeaderField: k) } }
        if let parts = a["bodyParts"] as? [[String: Any]] {
            var d = Data()
            for p in parts {
                if let t = p["text"] as? String { d.append(t.data(using: .utf8) ?? Data()) }
                else if let b = p["base64"] as? String { d.append(Data(base64Encoded: b, options: .ignoreUnknownCharacters) ?? Data()) }
            }
            req.httpBody = d
        } else if let body = a["body"] as? String { req.httpBody = body.data(using: .utf8) }
        let insecure = a["insecure"] as? Bool ?? false
        let session = insecure ? URLSession(configuration: .default, delegate: InsecureSessionDelegate(), delegateQueue: nil) : URLSession.shared
        session.dataTask(with: req) { data, resp, err in
            var out: [String: Any] = [:]
            if let r = resp as? HTTPURLResponse {
                out["status"] = r.statusCode
                if (a["binary"] as? Bool) == true {
                    out["body"] = (data ?? Data()).base64EncodedString()
                    out["base64"] = true
                } else {
                    out["body"] = String(data: data ?? Data(), encoding: .utf8) ?? ""
                }
                var h: [String: String] = [:]
                for (k, v) in r.allHeaderFields { h["\(k)"] = "\(v)" }
                out["headers"] = h
            } else {
                out["status"] = 0
                out["error"] = err?.localizedDescription ?? "request failed"
            }
            DispatchQueue.main.async { self.reply(id, out) }
        }.resume()
    }

    private func toast(_ message: String) {
        guard let win = DragonPlatform.keyWindow() else { return }
        let l = UILabel()
        l.text = "  \(message)  "
        l.textColor = .white
        l.backgroundColor = UIColor.black.withAlphaComponent(0.8)
        l.layer.cornerRadius = 16; l.clipsToBounds = true
        l.numberOfLines = 0; l.textAlignment = .center
        l.frame = CGRect(x: 24, y: win.bounds.height - win.safeAreaInsets.bottom - 110, width: win.bounds.width - 48, height: 40)
        win.addSubview(l)
        UIView.animate(withDuration: 0.3, delay: 2.0, options: [], animations: { l.alpha = 0 }) { _ in l.removeFromSuperview() }
    }

    private func notify(_ a: [String: Any]) {
        let c = UNMutableNotificationContent()
        c.title = a["title"] as? String ?? ""
        c.body = a["body"] as? String ?? ""
        let req = UNNotificationRequest(identifier: "dragon_\(a["id"] ?? 1)", content: c, trigger: nil)
        UNUserNotificationCenter.current().add(req)
    }

    private func permissionCheck(_ id: String, _ name: String) {
        if name == "camera" {
            reply(id, ["granted": AVCaptureDevice.authorizationStatus(for: .video) == .authorized])
        } else if name == "notifications" {
            UNUserNotificationCenter.current().getNotificationSettings { s in
                DispatchQueue.main.async { self.reply(id, ["granted": s.authorizationStatus == .authorized]) }
            }
        } else { reply(id, ["granted": false]) }
    }

    private func permissionRequest(_ id: String, _ name: String) {
        if name == "camera" {
            AVCaptureDevice.requestAccess(for: .video) { ok in
                DispatchQueue.main.async { self.reply(id, ["granted": ok]) }
            }
        } else if name == "notifications" {
            UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge]) { ok, _ in
                DispatchQueue.main.async { self.reply(id, ["granted": ok]) }
            }
        } else { reply(id, ["granted": false]) }
    }

    static func keyWindow() -> UIWindow? {
        UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.flatMap { $0.windows }.first { $0.isKeyWindow }
    }
    static func topController() -> UIViewController? {
        var vc = keyWindow()?.rootViewController
        while let p = vc?.presentedViewController { vc = p }
        return vc
    }
}


final class InsecureSessionDelegate: NSObject, URLSessionDelegate {
    func urlSession(_ session: URLSession, didReceive challenge: URLAuthenticationChallenge,
                    completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void) {
        if challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust, let trust = challenge.protectionSpace.serverTrust {
            completionHandler(.useCredential, URLCredential(trust: trust))
        } else {
            completionHandler(.performDefaultHandling, nil)
        }
    }
}

// without this iOS hides notifications while the app is on screen
extension DragonPlatform: UNUserNotificationCenterDelegate {
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .sound])
    }
}


// ---------------------------------------------------------------- pickers, camera and files
extension DragonPlatform {
    fileprivate static var keepDirectory: URL {
        let dir = DragonFolders.support.appendingPathComponent("dragon_files", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    fileprivate static func safeName(_ name: String) -> String {
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "._ -"))
        let clean = String(name.unicodeScalars.map { allowed.contains($0) ? Character($0) : "_" }.suffix(80))
        return clean.isEmpty ? "file" : clean
    }

    // draws the picture upright, no larger than asked, and saves it as JPEG
    fileprivate static func keep(_ image: UIImage, _ args: [String: Any]) -> [String: Any]? {
        let maxW = CGFloat((args["maxWidth"] as? NSNumber)?.doubleValue ?? 1920)
        let maxH = CGFloat((args["maxHeight"] as? NSNumber)?.doubleValue ?? 1920)
        let quality = CGFloat((args["quality"] as? NSNumber)?.doubleValue ?? 85) / 100
        let width = image.size.width * image.scale
        let height = image.size.height * image.scale
        let k = min(1, min(maxW / max(width, 1), maxH / max(height, 1)))
        let size = CGSize(width: floor(width * k), height: floor(height * k))
        let format = UIGraphicsImageRendererFormat.default()
        format.scale = 1
        let drawn = UIGraphicsImageRenderer(size: size, format: format).image { _ in image.draw(in: CGRect(origin: .zero, size: size)) }
        guard let data = drawn.jpegData(compressionQuality: quality) else { return nil }
        let url = keepDirectory.appendingPathComponent("photo_\(UUID().uuidString).jpg")
        guard (try? data.write(to: url)) != nil else { return nil }
        return ["name": url.lastPathComponent, "path": url.path]
    }

    fileprivate func answer(_ id: String, _ value: Any?) {
        DispatchQueue.main.async { self.reply(id, value) }
    }

    func media(_ method: String, _ id: String, _ args: [String: Any]) {
        switch method {
        case "datePicker", "timePicker": pickDate(method == "timePicker", id, args)
        case "takePhoto": takePhoto(id, args)
        case "pickFile": pickFile(id, args)
        case "file.base64": fileBase64(id, args["path"] as? String ?? "")
        case "file.write": fileWrite(id, args)
        case "file.open": fileOpen(id, args["path"] as? String ?? "")
        case "share.file": shareFiles(id, args)
        default: answer(id, nil)
        }
    }

    private func present(_ controller: UIViewController, _ id: String) {
        guard let top = DragonPlatform.topController() else { answer(id, nil); return }
        if let pop = controller.popoverPresentationController {
            pop.sourceView = top.view
            pop.sourceRect = CGRect(x: top.view.bounds.midX, y: top.view.bounds.midY, width: 1, height: 1)
        }
        top.present(controller, animated: true)
    }

    private func pickDate(_ time: Bool, _ id: String, _ args: [String: Any]) {
        let format = DateFormatter()
        format.locale = Locale(identifier: "en_US_POSIX")
        format.dateFormat = time ? "HH:mm" : "yyyy-MM-dd"
        let sheet = DragonDateSheet()
        sheet.picker.datePickerMode = time ? .time : .date
        sheet.picker.preferredDatePickerStyle = time ? .wheels : .inline
        if let initial = args["initial"] as? String, let date = format.date(from: initial) { sheet.picker.date = date }
        let field = time ? "time" : "date"
        sheet.done = { [weak self] date in
            var value: [String: Any]? = nil
            if let date = date { value = [field: format.string(from: date)] }
            self?.answer(id, value)
        }
        present(UINavigationController(rootViewController: sheet), id)
    }

    private func takePhoto(_ id: String, _ args: [String: Any]) {
        guard UIImagePickerController.isSourceTypeAvailable(.camera) else { answer(id, ["error": "this device has no camera"]); return }
        // iOS ends an app that opens the camera without saying why it needs it
        guard Bundle.main.object(forInfoDictionaryKey: "NSCameraUsageDescription") != nil else {
            answer(id, ["error": "NSCameraUsageDescription is missing from Info.plist"]); return
        }
        let helper = DragonPick(args: args) { [weak self] value in self?.answer(id, value); self?.picking = nil }
        picking = helper
        let camera = UIImagePickerController()
        camera.sourceType = .camera
        camera.delegate = helper
        present(camera, id)
    }

    private func pickFile(_ id: String, _ args: [String: Any]) {
        let helper = DragonPick(args: args) { [weak self] value in self?.answer(id, value); self?.picking = nil }
        picking = helper
        let mime = args["mime"] as? String ?? "*/*"
        if mime.hasPrefix("image/") {
            var config = PHPickerConfiguration()
            config.filter = .images
            config.selectionLimit = (args["multi"] as? Bool) == true ? 0 : 1
            let photos = PHPickerViewController(configuration: config)
            photos.delegate = helper
            present(photos, id)
        } else {
            let type = UTType(mimeType: mime) ?? .item
            let documents = UIDocumentPickerViewController(forOpeningContentTypes: [type], asCopy: true)
            documents.delegate = helper
            documents.allowsMultipleSelection = (args["multi"] as? Bool) == true
            present(documents, id)
        }
    }

    private func fileBase64(_ id: String, _ path: String) {
        DispatchQueue.global(qos: .userInitiated).async {
            guard let data = FileManager.default.contents(atPath: path) else { self.answer(id, nil); return }
            // one typed step at a time: as a single expression Swift gives up type-checking it
            let image = UIImage(data: data)
            let scale: CGFloat = image?.scale ?? 1
            let points: CGSize = image?.size ?? .zero
            let width = Int(points.width * scale)
            let height = Int(points.height * scale)
            let encoded: String = data.base64EncodedString()
            let result: [String: Any] = ["data": encoded, "size": data.count, "width": width, "height": height]
            self.answer(id, result)
        }
    }

    private func fileWrite(_ id: String, _ args: [String: Any]) {
        var data = Data()
        for part in args["parts"] as? [[String: Any]] ?? [] {
            if let text = part["text"] as? String {
                data.append(text.data(using: .isoLatin1, allowLossyConversion: true) ?? Data())
            } else if let coded = part["base64"] as? String {
                data.append(Data(base64Encoded: coded, options: .ignoreUnknownCharacters) ?? Data())
            }
        }
        let url = DragonPlatform.keepDirectory.appendingPathComponent(DragonPlatform.safeName(args["name"] as? String ?? ""))
        guard (try? data.write(to: url)) != nil else { answer(id, nil); return }
        answer(id, ["name": url.lastPathComponent, "path": url.path])
    }

    private func fileOpen(_ id: String, _ path: String) {
        let viewer = UIDocumentInteractionController(url: URL(fileURLWithPath: path))
        viewer.delegate = self
        viewing = viewer
        answer(id, ["ok": viewer.presentPreview(animated: true)])
    }

    private func shareFiles(_ id: String, _ args: [String: Any]) {
        let urls = (args["paths"] as? [String] ?? []).map { URL(fileURLWithPath: $0) }
        let to = args["to"] as? String ?? ""
        let subject = args["subject"] as? String ?? ""
        let text = args["text"] as? String ?? ""
        if !to.isEmpty && MFMailComposeViewController.canSendMail() {
            let mail = MFMailComposeViewController()
            mail.mailComposeDelegate = self
            mail.setToRecipients([to])
            mail.setSubject(subject)
            mail.setMessageBody(text, isHTML: false)
            let mime = args["mime"] as? String ?? "application/pdf"
            for url in urls {
                if let data = try? Data(contentsOf: url) { mail.addAttachmentData(data, mimeType: mime, fileName: url.lastPathComponent) }
            }
            present(mail, id)
        } else {
            var items: [Any] = []
            if !text.isEmpty { items.append(text) }
            items.append(contentsOf: urls)
            let share = UIActivityViewController(activityItems: items, applicationActivities: nil)
            share.setValue(subject, forKey: "subject")
            present(share, id)
        }
        answer(id, ["ok": true])
    }
}

extension DragonPlatform: UIDocumentInteractionControllerDelegate, MFMailComposeViewControllerDelegate {
    func documentInteractionControllerViewControllerForPreview(_ controller: UIDocumentInteractionController) -> UIViewController {
        DragonPlatform.topController() ?? UIViewController()
    }
    func mailComposeController(_ controller: MFMailComposeViewController, didFinishWith result: MFMailComposeResult, error: Error?) {
        controller.dismiss(animated: true)
    }
}

// receives what the camera, photo picker or file picker returns; answers once
final class DragonPick: NSObject, UIImagePickerControllerDelegate, UINavigationControllerDelegate,
                        PHPickerViewControllerDelegate, UIDocumentPickerDelegate {
    private let args: [String: Any]
    private let done: (Any?) -> Void
    private var multi: Bool { (args["multi"] as? Bool) == true }

    init(args: [String: Any], done: @escaping (Any?) -> Void) {
        self.args = args
        self.done = done
    }

    private func finish(_ files: [[String: Any]]) {
        let result: Any?
        if multi { result = ["files": files] } else { result = files.first }
        DispatchQueue.main.async { self.done(result) }
    }

    func imagePickerController(_ picker: UIImagePickerController, didFinishPickingMediaWithInfo info: [UIImagePickerController.InfoKey: Any]) {
        picker.dismiss(animated: true)
        let image = info[.originalImage] as? UIImage
        done(image.flatMap { DragonPlatform.keep($0, args) })
    }

    func imagePickerControllerDidCancel(_ picker: UIImagePickerController) {
        picker.dismiss(animated: true)
        done(nil)
    }

    func picker(_ picker: PHPickerViewController, didFinishPicking results: [PHPickerResult]) {
        picker.dismiss(animated: true)
        let group = DispatchGroup()
        let lock = NSLock()
        var files: [Int: [String: Any]] = [:]
        for (index, result) in results.enumerated() {
            group.enter()
            result.itemProvider.loadDataRepresentation(forTypeIdentifier: UTType.image.identifier) { data, _ in
                if let data = data, let image = UIImage(data: data), let file = DragonPlatform.keep(image, self.args) {
                    lock.lock(); files[index] = file; lock.unlock()
                }
                group.leave()
            }
        }
        group.notify(queue: .main) { self.finish(files.keys.sorted().compactMap { files[$0] }) }
    }

    func documentPicker(_ controller: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
        var files: [[String: Any]] = []
        for url in urls {
            let copy = DragonPlatform.keepDirectory.appendingPathComponent("picked_\(UUID().uuidString)_\(DragonPlatform.safeName(url.lastPathComponent))")
            if (try? FileManager.default.copyItem(at: url, to: copy)) != nil {
                files.append(["name": url.lastPathComponent, "path": copy.path])
            }
        }
        finish(files)
    }

    func documentPickerWasCancelled(_ controller: UIDocumentPickerViewController) {
        finish([])
    }
}

final class DragonDateSheet: UIViewController, UIAdaptivePresentationControllerDelegate {
    let picker = UIDatePicker()
    var done: ((Date?) -> Void)?

    override func viewDidLoad() {
        super.viewDidLoad()
        view.backgroundColor = .systemBackground
        picker.translatesAutoresizingMaskIntoConstraints = false
        view.addSubview(picker)
        NSLayoutConstraint.activate([
            picker.centerXAnchor.constraint(equalTo: view.centerXAnchor),
            picker.topAnchor.constraint(equalTo: view.safeAreaLayoutGuide.topAnchor, constant: 12)
        ])
        navigationItem.leftBarButtonItem = UIBarButtonItem(barButtonSystemItem: .cancel, target: self, action: #selector(cancel))
        navigationItem.rightBarButtonItem = UIBarButtonItem(barButtonSystemItem: .done, target: self, action: #selector(accept))
    }

    override func viewWillAppear(_ animated: Bool) {
        super.viewWillAppear(animated)
        navigationController?.presentationController?.delegate = self
    }

    private func finish(_ date: Date?) {
        done?(date)
        done = nil
    }

    @objc private func cancel() { finish(nil); dismiss(animated: true) }
    @objc private func accept() { finish(picker.date); dismiss(animated: true) }
    func presentationControllerDidDismiss(_ presentationController: UIPresentationController) { finish(nil) }
}
