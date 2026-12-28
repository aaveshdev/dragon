import CoreMotion
import Foundation
import UserNotifications

// Deep links, scheduled notifications and motion sensors.
final class DragonDevice {
    static var link: String?
    private let motion: CMMotionManager

    init(motion: CMMotionManager) { self.motion = motion }

    private func xyz(_ x: Double, _ y: Double, _ z: Double) -> [String: Any] { ["x": x, "y": y, "z": z] }

    func handle(_ method: String, _ args: [String: Any], _ reply: @escaping (Any?) -> Void) {
        switch method {
        case "link.take":
            if let url = DragonDevice.link { reply(["url": url]) } else { reply(["url": NSNull()]) }
            DragonDevice.link = nil
        case "notify.schedule":
            let content = UNMutableNotificationContent()
            content.title = args["title"] as? String ?? ""
            content.body = args["body"] as? String ?? ""
            content.sound = .default
            let seconds = max(1, (args["seconds"] as? NSNumber)?.doubleValue ?? 1)
            let request = UNNotificationRequest(identifier: "dragon_\(args["id"] ?? 1)", content: content,
                                                trigger: UNTimeIntervalNotificationTrigger(timeInterval: seconds, repeats: false))
            let center = UNUserNotificationCenter.current()
            center.getNotificationSettings { settings in
                let allowed = settings.authorizationStatus == .authorized
                if allowed { center.add(request) }
                DispatchQueue.main.async { reply(["ok": allowed]) }
            }
        case "motion.start":
            if motion.isAccelerometerAvailable { motion.startAccelerometerUpdates() }
            if motion.isGyroAvailable { motion.startGyroUpdates() }
            reply(["ok": motion.isAccelerometerAvailable || motion.isGyroAvailable])
        case "motion.stop":
            motion.stopAccelerometerUpdates()
            motion.stopGyroUpdates()
        case "motion.read":
            // CoreMotion reports g with the opposite sign to Android
            let a = motion.accelerometerData?.acceleration
            let r = motion.gyroData?.rotationRate
            reply(["accel": xyz((a?.x ?? 0) * -9.81, (a?.y ?? 0) * -9.81, (a?.z ?? 0) * -9.81),
                   "gyro": xyz(r?.x ?? 0, r?.y ?? 0, r?.z ?? 0)])
        default: reply(nil)
        }
    }
}
