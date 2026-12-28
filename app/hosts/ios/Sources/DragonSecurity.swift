import Foundation
import LocalAuthentication
import Network
import Security

// Secure storage (Keychain), connectivity and Face ID or Touch ID.
final class DragonSecurity {
    private let monitor = NWPathMonitor()
    private var path: NWPath?
    private var waiting: [(Any?) -> Void] = []

    init() {
        monitor.pathUpdateHandler = { [weak self] found in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.path = found
                let callers = self.waiting
                self.waiting = []
                for reply in callers { reply(self.status(found)) }
            }
        }
        monitor.start(queue: DispatchQueue(label: "dragon.network"))
    }

    private func status(_ path: NWPath) -> [String: Any] {
        let online = path.status == .satisfied
        var type = "none"
        if online {
            if path.usesInterfaceType(.wifi) { type = "wifi" }
            else if path.usesInterfaceType(.cellular) { type = "mobile" }
            else if path.usesInterfaceType(.wiredEthernet) { type = "ethernet" }
            else { type = "other" }
        }
        return ["online": online, "type": type]
    }

    private func query(_ key: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: Bundle.main.bundleIdentifier ?? "dragon",
         kSecAttrAccount as String: key]
    }

    private func set(_ key: String, _ value: String) -> Bool {
        SecItemDelete(query(key) as CFDictionary)
        var item = query(key)
        item[kSecValueData as String] = Data(value.utf8)
        item[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        return SecItemAdd(item as CFDictionary, nil) == errSecSuccess
    }

    private func get(_ key: String) -> String? {
        var item = query(key)
        item[kSecReturnData as String] = true
        item[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: CFTypeRef?
        guard SecItemCopyMatching(item as CFDictionary, &out) == errSecSuccess, let data = out as? Data else { return nil }
        return String(data: data, encoding: .utf8)
    }

    func handle(_ method: String, _ args: [String: Any], _ reply: @escaping (Any?) -> Void) {
        let key = args["key"] as? String ?? ""
        switch method {
        case "secure.set": reply(["ok": set(key, args["value"] as? String ?? "")])
        case "secure.get":
            if let value = get(key) { reply(["value": value]) } else { reply(["value": NSNull()]) }
        case "secure.remove":
            let result = SecItemDelete(query(key) as CFDictionary)
            reply(["ok": result == errSecSuccess || result == errSecItemNotFound])
        case "network.status":
            if let found = path { reply(status(found)) } else { waiting.append(reply) }
        case "biometric.available":
            var error: NSError?
            reply(["available": LAContext().canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: &error)])
        case "biometric.auth":
            let reason = args["reason"] as? String ?? ""
            let context = LAContext()
            context.evaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, localizedReason: reason.isEmpty ? "Unlock" : reason) { ok, error in
                DispatchQueue.main.async {
                    context.invalidate()    // also keeps the context alive until the answer arrives
                    var out: [String: Any] = ["ok": ok]
                    if let error = error { out["error"] = error.localizedDescription }
                    reply(out)
                }
            }
        default: reply(nil)
        }
    }
}
