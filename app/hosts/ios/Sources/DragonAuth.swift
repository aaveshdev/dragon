import AuthenticationServices
import CryptoKit
import Foundation
import Security
import UIKit

// PKCE values and the system sign-in sheet for OAuth.
final class DragonAuth: NSObject, ASWebAuthenticationPresentationContextProviding {
    private var session: ASWebAuthenticationSession?

    func presentationAnchor(for session: ASWebAuthenticationSession) -> ASPresentationAnchor {
        UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.flatMap { $0.windows }
            .first { $0.isKeyWindow } ?? ASPresentationAnchor()
    }

    private func urlSafe(_ data: Data) -> String {
        data.base64EncodedString().replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
    }

    private func random(_ size: Int) -> String? {
        var bytes = [UInt8](repeating: 0, count: size)
        guard SecRandomCopyBytes(kSecRandomDefault, size, &bytes) == errSecSuccess else { return nil }
        return urlSafe(Data(bytes))
    }

    func handle(_ method: String, _ args: [String: Any], _ reply: @escaping (Any?) -> Void) {
        switch method {
        case "auth.pkce":
            guard let verifier = random(32), let state = random(16) else { reply(nil); return }
            let challenge = urlSafe(Data(SHA256.hash(data: Data(verifier.utf8))))
            reply(["verifier": verifier, "challenge": challenge, "state": state])
        case "auth.web":
            guard let url = URL(string: args["url"] as? String ?? "") else { reply(["error": "bad address"]); return }
            session = ASWebAuthenticationSession(url: url, callbackURLScheme: args["scheme"] as? String) { back, error in
                DispatchQueue.main.async {
                    if let back = back { reply(["url": back.absoluteString]) }
                    else { reply(["error": error?.localizedDescription ?? "cancelled"]) }
                }
            }
            session?.presentationContextProvider = self
            if session?.start() != true { reply(["error": "could not open the sign-in page"]) }
        default: reply(nil)
        }
    }
}
