import BackgroundTasks
import CryptoKit
import Foundation
import UserNotifications

// Background app refresh for the dragon_background package. Does nothing in apps that do not use it.
enum DragonBackground {
    static let task = "org.dragonlang.background"
    private static let key = "dragon.watches"

    private static var enabled: Bool {
        (Bundle.main.object(forInfoDictionaryKey: "BGTaskSchedulerPermittedIdentifiers") as? [String])?.contains(task) == true
    }

    private static var watches: [String: [String: String]] {
        get { UserDefaults.standard.dictionary(forKey: key) as? [String: [String: String]] ?? [:] }
        set { UserDefaults.standard.set(newValue, forKey: key) }
    }

    // must run while the app is launching
    static func register() {
        guard enabled else { return }
        BGTaskScheduler.shared.register(forTaskWithIdentifier: task, using: nil) { item in
            schedule()
            let work = Task {
                for id in watches.keys { _ = await check(id) }
                item.setTaskCompleted(success: !Task.isCancelled)
            }
            item.expirationHandler = { work.cancel() }
        }
    }

    @discardableResult private static func schedule() -> Bool {
        let minutes = watches.values.compactMap { Double($0["minutes"] ?? "") }.min()
        guard let wait = minutes else { return false }
        let request = BGAppRefreshTaskRequest(identifier: task)
        request.earliestBeginDate = Date(timeIntervalSinceNow: wait * 60)
        return (try? BGTaskScheduler.shared.submit(request)) != nil
    }

    private static func check(_ id: String) async -> String {
        guard let watch = watches[id], let url = URL(string: watch["url"] ?? "") else { return "unknown" }
        var request = URLRequest(url: url)
        request.cachePolicy = .reloadIgnoringLocalCacheData
        guard let (data, response) = try? await URLSession.shared.data(for: request),
              let status = (response as? HTTPURLResponse)?.statusCode, (200..<300).contains(status) else { return "failed" }
        let now = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        let before = watch["hash"]
        watches[id]?["hash"] = now
        if before == nil { return "first" }
        if before == now { return "same" }
        let content = UNMutableNotificationContent()
        content.title = watch["title"] ?? ""
        content.body = watch["body"] ?? ""
        content.sound = .default
        try? await UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: "dragon_\(id)", content: content, trigger: nil))
        return "changed"
    }

    static func handle(_ method: String, _ args: [String: Any], _ reply: @escaping (Any?) -> Void) {
        let id = "\(args["id"] ?? 1)"
        switch method {
        case "background.watch":
            guard enabled else { reply(["ok": false]); return }
            let url = args["url"] as? String ?? ""
            var entry = ["url": url,
                         "title": args["title"] as? String ?? "",
                         "body": args["body"] as? String ?? "",
                         "minutes": "\((args["minutes"] as? NSNumber)?.doubleValue ?? 60)"]
            if watches[id]?["url"] == url { entry["hash"] = watches[id]?["hash"] }
            watches[id] = entry
            let scheduled = schedule()
            Task { @MainActor in
                _ = await check(id)
                reply(["ok": scheduled])
            }
        case "background.cancel":
            watches[id] = nil
            if watches.isEmpty { BGTaskScheduler.shared.cancel(taskRequestWithIdentifier: task) }
        case "background.run":
            Task { @MainActor in reply(["result": await check(id)]) }
        default: reply(nil)
        }
    }
}
