import AVFoundation
import SwiftUI
import UIKit

// Camera preview with codes read by AVFoundation.
final class DragonScannerPlugin: NSObject, DragonPlugin {
    let namespace = "scanner"
    private var found: [[String: Any]] = []
    private var lastValue = ""
    private var lastTime = Date.distantPast

    init(context: PluginContext) { super.init() }

    func handle(_ method: String, args: [String: Any], reply: @escaping (Any?) -> Void) -> Bool {
        switch method {
        case "scanner.available": reply(["ok": true])
        case "scanner.take":
            reply(["codes": found])
            found = []
        default: return false
        }
        return true
    }

    func makeView(kind: String, id: String, params: [String: Any]) -> AnyView? {
        if kind != "scanner" { return nil }
        return AnyView(ScannerPreview { [weak self] value, format in self?.add(value, format) })
    }

    private func add(_ value: String, _ format: String) {
        if value == lastValue && Date().timeIntervalSince(lastTime) < 2 { return }
        lastValue = value
        lastTime = Date()
        found.append(["value": value, "format": format])
    }
}

private final class ScannerView: UIView {
    override class var layerClass: AnyClass { AVCaptureVideoPreviewLayer.self }
    var preview: AVCaptureVideoPreviewLayer { layer as! AVCaptureVideoPreviewLayer }
}

private struct ScannerPreview: UIViewRepresentable {
    let onCode: (String, String) -> Void

    final class Coordinator: NSObject, AVCaptureMetadataOutputObjectsDelegate {
        let session = AVCaptureSession()
        let queue = DispatchQueue(label: "dragon.scanner")
        var onCode: ((String, String) -> Void)?

        func start() {
            guard let camera = AVCaptureDevice.default(for: .video),
                  let input = try? AVCaptureDeviceInput(device: camera),
                  session.canAddInput(input) else { return }
            session.addInput(input)
            let output = AVCaptureMetadataOutput()
            guard session.canAddOutput(output) else { return }
            session.addOutput(output)
            output.setMetadataObjectsDelegate(self, queue: .main)
            let wanted: [AVMetadataObject.ObjectType] = [.qr, .ean13, .ean8, .upce, .code128, .code39, .code93, .itf14, .pdf417, .dataMatrix, .aztec]
            output.metadataObjectTypes = wanted.filter { output.availableMetadataObjectTypes.contains($0) }
            queue.async { [session] in session.startRunning() }
        }

        func metadataOutput(_ output: AVCaptureMetadataOutput, didOutput objects: [AVMetadataObject], from connection: AVCaptureConnection) {
            for object in objects {
                if let code = object as? AVMetadataMachineReadableCodeObject, let value = code.stringValue {
                    onCode?(value, code.type.rawValue)
                }
            }
        }
    }

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> ScannerView {
        let view = ScannerView()
        view.preview.session = context.coordinator.session
        view.preview.videoGravity = .resizeAspectFill
        context.coordinator.onCode = onCode
        context.coordinator.start()
        return view
    }

    func updateUIView(_ view: ScannerView, context: Context) {}

    static func dismantleUIView(_ view: ScannerView, coordinator: Coordinator) {
        coordinator.queue.async { coordinator.session.stopRunning() }
    }
}
