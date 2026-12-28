// Scene3DView on iOS: draws a mesh exported by dragon_allegro (assets/<name>.mesh, format DGM1) with Metal.
import SwiftUI
import UIKit
import MetalKit

private let scene3dShaders = """
#include <metal_stdlib>
using namespace metal;
struct VIn { float3 p [[attribute(0)]]; float2 t [[attribute(1)]]; float3 c [[attribute(2)]]; };
struct VOut { float4 pos [[position]]; float2 t; float3 c; float w; float4 sc; };
vertex VOut s3_vs(VIn v [[stage_in]], constant float4x4 &m [[buffer(1)]], constant float4 &mo [[buffer(2)]], constant float4x4 &ls [[buffer(3)]]) {
    float cs = cos(mo.w), sn = sin(mo.w);
    float3 q = float3(cs * v.p.x + sn * v.p.z, v.p.y, -sn * v.p.x + cs * v.p.z) + mo.xyz;
    VOut o; o.pos = m * float4(q, 1.0); o.sc = ls * float4(q, 1.0); o.t = v.t; o.c = v.c; o.w = o.pos.w; return o;
}
vertex float4 s3_shadow_vs(VIn v [[stage_in]], constant float4x4 &m [[buffer(1)]], constant float4 &mo [[buffer(2)]]) {
    float cs = cos(mo.w), sn = sin(mo.w);
    float3 q = float3(cs * v.p.x + sn * v.p.z, v.p.y, -sn * v.p.x + cs * v.p.z) + mo.xyz;
    return m * float4(q, 1.0);
}
float s3_shadow(float4 sc, depth2d<float> sm, float4 sh) {
    constexpr sampler ss(filter::nearest, address::clamp_to_edge);
    float3 ndc = sc.xyz / sc.w; float2 uv = float2(ndc.x * 0.5 + 0.5, 0.5 - ndc.y * 0.5);
    if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0 || ndc.z > 1.0) return 1.0;
    float l = 0.0;
    for (int i = -1; i <= 1; i++) { for (int j = -1; j <= 1; j++) { l += step(ndc.z - sh.y, sm.sample(ss, uv + float2(float(i), float(j)) * sh.z)); } }
    float e = min(min(uv.x, 1.0 - uv.x), min(uv.y, 1.0 - uv.y));
    return mix(1.0, l / 9.0, smoothstep(0.0, 0.08, e));
}
float3 s3_aces(float3 x) { return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0); }
fragment float4 s3_fs(VOut in [[stage_in]], texture2d<float> tex [[texture(0)]], constant float4 &tint [[buffer(0)]], constant float4 &fg [[buffer(1)]], constant float4 &fc [[buffer(2)]], constant float4 &vp [[buffer(3)]], depth2d<float> sm [[texture(1)]], constant float4 &sh [[buffer(4)]]) {
    constexpr sampler s(filter::linear, mip_filter::linear, address::repeat);
    float4 tx = tex.sample(s, in.t); float3 col = tx.rgb * in.c * tint.rgb;
    float lu = dot(col, float3(0.299, 0.587, 0.114)); col = mix(float3(lu), col, 1.12); col = mix(col, col * col * (3.0 - 2.0 * col), 0.22); col = mix(col, s3_aces(col * 1.1), 0.5);
    if (sh.x > 0.5) { col *= mix(1.0 - sh.w, 1.0, s3_shadow(in.sc, sm, sh)); }
    float f = clamp((in.w - fg.x) / max(fg.y - fg.x, 0.001), 0.0, 1.0) * fg.z;
    col = mix(col, fc.rgb, f * f * (3.0 - 2.0 * f));
    float2 q = (in.pos.xy / vp.xy - 0.5) * float2(1.25, 1.0);
    col *= 1.0 - 0.32 * smoothstep(0.35, 0.85, length(q));
    return float4(col, mix(1.0, tx.a, fg.w));
}
"""

private struct S3Range {
    let first: Int
    let count: Int
    let bounds: [Float]
}
private struct S3Part {
    let buffer: MTLBuffer
    let count: Int
    let texture: MTLTexture?
    let indexBuffer: MTLBuffer?
    let bounds: [Float]
    let ranges: [S3Range]
}

// Metal clip volume: -w <= x,y <= w, 0 <= z <= w.
private func s3ClipPlanes(_ m: [Float]) -> [Float] {
    var planes = [Float](repeating: 0, count: 24)
    for col in 0..<4 {
        let i = col * 4
        planes[col] = m[i+3] + m[i]
        planes[4+col] = m[i+3] - m[i]
        planes[8+col] = m[i+3] + m[i+1]
        planes[12+col] = m[i+3] - m[i+1]
        planes[16+col] = m[i+2]
        planes[20+col] = m[i+3] - m[i+2]
    }
    return planes
}
private func s3LocalPlanes(_ planes: [Float], _ o: S3Obj) -> [Float] {
    if o.x == 0 && o.y == 0 && o.z == 0 && o.yaw == 0 { return planes }
    let cs = cos(o.yaw), sn = sin(o.yaw)
    var result = planes
    for i in stride(from: 0, to: 24, by: 4) {
        let a = planes[i], b = planes[i+1], c = planes[i+2]
        result[i] = a * cs - c * sn
        result[i+2] = a * sn + c * cs
        result[i+3] = a * o.x + b * o.y + c * o.z + planes[i+3]
    }
    return result
}
private func s3Outside(_ b: [Float], _ planes: [Float]) -> Bool {
    if !b.allSatisfy({ $0.isFinite }) { return false }
    for i in stride(from: 0, to: 24, by: 4) {
        let a = Double(planes[i]), c = Double(planes[i+1]), d = Double(planes[i+2]), e = Double(planes[i+3])
        let x = a * Double(b[a >= 0 ? 3 : 0])
        let y = c * Double(b[c >= 0 ? 4 : 1])
        let z = d * Double(b[d >= 0 ? 5 : 2])
        if x + y + z + e < -0.0001 * (abs(x) + abs(y) + abs(z) + abs(e) + 1) { return true }
    }
    return false
}
private func s3Bounds(_ bytes: UnsafeRawBufferPointer, _ first: Int, _ count: Int, _ indices: UnsafeRawBufferPointer? = nil) -> [Float] {
    var b: [Float] = [.infinity, .infinity, .infinity, -.infinity, -.infinity, -.infinity]
    for i in first..<(first + count) {
        let v = indices.map { Int($0.loadUnaligned(fromByteOffset: i * 2, as: UInt16.self)) } ?? i
        for axis in 0..<3 {
            let value = bytes.loadUnaligned(fromByteOffset: v * 32 + axis * 4, as: Float.self)
            if !value.isFinite { return [Float](repeating: .nan, count: 6) }
            b[axis] = min(b[axis], value)
            b[axis+3] = max(b[axis+3], value)
        }
    }
    return b
}

struct S3Obj { let mesh: String; let x: Float; let y: Float; let z: Float; let yaw: Float; let tint: [Float] }

final class Scene3DCoordinator: NSObject, MTKViewDelegate {
    let device: MTLDevice
    let queue: MTLCommandQueue
    var pipeline: MTLRenderPipelineState?
    var fxPipeline: MTLRenderPipelineState?
    var depthState: MTLDepthStencilState?
    var depthNoWrite: MTLDepthStencilState?
    var shadowPipeline: MTLRenderPipelineState?
    var shadowTex: MTLTexture?
    private let shadowSize = 1024
    private var submittedFrames = 0
    private var meshes: [String: [S3Part]] = [:]
    private var textureCache: [String: MTLTexture] = [:]
    var meshName: String
    var objects: [S3Obj] = []
    var cam: [Double] = [0, 1.6, 0, 0, 0, 72, 0, 0]     // x y z yaw pitch fov far fog
    var bg: UInt32 = 0xFF000000

    init?(meshName: String) {
        guard let d = MTLCreateSystemDefaultDevice(), let q = d.makeCommandQueue() else { return nil }
        device = d
        queue = q
        self.meshName = meshName
        super.init()
        guard let lib = try? d.makeLibrary(source: scene3dShaders, options: nil) else { return nil }
        let vd = MTLVertexDescriptor()
        vd.attributes[0].format = .float3; vd.attributes[0].offset = 0; vd.attributes[0].bufferIndex = 0
        vd.attributes[1].format = .float2; vd.attributes[1].offset = 12; vd.attributes[1].bufferIndex = 0
        vd.attributes[2].format = .float3; vd.attributes[2].offset = 20; vd.attributes[2].bufferIndex = 0
        vd.layouts[0].stride = 32
        let pd = MTLRenderPipelineDescriptor()
        pd.vertexFunction = lib.makeFunction(name: "s3_vs")
        pd.fragmentFunction = lib.makeFunction(name: "s3_fs")
        pd.vertexDescriptor = vd
        pd.colorAttachments[0].pixelFormat = .bgra8Unorm
        pd.depthAttachmentPixelFormat = .depth32Float
        // Opaque geometry does not need destination color reads or blending.
        // Keep the original blend equations for transparent fx.
        pd.colorAttachments[0].isBlendingEnabled = false
        pipeline = try? d.makeRenderPipelineState(descriptor: pd)
        pd.colorAttachments[0].isBlendingEnabled = true
        pd.colorAttachments[0].rgbBlendOperation = .add
        pd.colorAttachments[0].alphaBlendOperation = .add
        pd.colorAttachments[0].sourceRGBBlendFactor = .sourceAlpha
        pd.colorAttachments[0].destinationRGBBlendFactor = .oneMinusSourceAlpha
        pd.colorAttachments[0].sourceAlphaBlendFactor = .zero
        pd.colorAttachments[0].destinationAlphaBlendFactor = .one
        fxPipeline = try? d.makeRenderPipelineState(descriptor: pd)
        if pipeline == nil { pipeline = fxPipeline }
        if fxPipeline == nil { return nil }
        let dd = MTLDepthStencilDescriptor()
        dd.depthCompareFunction = .less
        dd.isDepthWriteEnabled = true
        depthState = d.makeDepthStencilState(descriptor: dd)
        let dn = MTLDepthStencilDescriptor()
        dn.depthCompareFunction = .less
        dn.isDepthWriteEnabled = false
        depthNoWrite = d.makeDepthStencilState(descriptor: dn)
        // sun shadow map (soldiers cast onto the map): a depth-only pass; if anything fails the shadows are simply off
        let sd = MTLRenderPipelineDescriptor()
        sd.vertexFunction = lib.makeFunction(name: "s3_shadow_vs")
        sd.fragmentFunction = nil
        sd.vertexDescriptor = vd
        sd.depthAttachmentPixelFormat = .depth32Float
        shadowPipeline = try? d.makeRenderPipelineState(descriptor: sd)
        let td = MTLTextureDescriptor.texture2DDescriptor(pixelFormat: .depth32Float, width: shadowSize, height: shadowSize, mipmapped: false)
        td.usage = [.renderTarget, .shaderRead]
        td.storageMode = .private
        shadowTex = d.makeTexture(descriptor: td)
    }

    func updateMesh(_ name: String) {
        if meshName != name {
            // Release the previous static room; keep reusable actor poses.
            meshes.removeValue(forKey: meshName)
            meshName = name
        }
    }
    private func parts(for name: String) -> [S3Part] {
        if let p = meshes[name] { return p }
        let p: [S3Part]
        if name == meshName && name.hasSuffix(".mesh") {
            p = loadIndexedMesh(String(name.dropLast(5)) + ".dgi") ?? loadMesh(name)
        } else { p = loadMesh(name) }
        meshes[name] = p
        return p
    }

    private func meshTexture(_ name: String, _ loader: MTKTextureLoader) -> MTLTexture? {
        if let cached = textureCache[name] { return cached }
        let root = Bundle.main.bundlePath + "/assets/"
        if let cg = UIImage(contentsOfFile: root + name)?.cgImage,
           let t = try? loader.newTexture(cgImage: cg, options: [.generateMipmaps: true, .SRGB: false]) {
            textureCache[name] = t
            return t
        }
        return nil
    }

    // DGI1 is a lossless optional sidecar with 16-bit indices. The fallback
    // remains DGM1 for other games, older assets or invalid sidecars.
    private func loadIndexedMesh(_ name: String) -> [S3Part]? {
        let root = Bundle.main.bundlePath + "/"
        guard let data = FileManager.default.contents(atPath: root + (name.hasPrefix("assets/") ? name : "assets/" + name)),
              data.count >= 8, data.prefix(4) == Data("DGI1".utf8) else { return nil }
        let loader = MTKTextureLoader(device: device)
        return data.withUnsafeBytes { (raw: UnsafeRawBufferPointer) -> [S3Part]? in
            func i32(_ o: Int) -> Int { Int(raw.loadUnaligned(fromByteOffset: o, as: Int32.self)) }
            var o = 8
            let count = i32(4)
            guard count > 0 && count <= (data.count - 8) / 12 else { return nil }
            var out: [S3Part] = []
            for _ in 0..<count {
                guard o <= data.count - 4 else { return nil }
                let nl = i32(o); o += 4
                guard nl >= 0 && nl <= data.count - o - 8 else { return nil }
                let tex = String(data: data.subdata(in: o..<(o+nl)), encoding: .utf8) ?? ""; o += nl
                let nv = i32(o), ni = i32(o+4); o += 8
                guard nv > 0 && nv <= 65535 && ni > 0 && ni % 3 == 0 &&
                      nv * 32 + ni * 2 <= data.count - o else { return nil }
                let verts = UnsafeRawBufferPointer(rebasing: raw[o..<(o+nv*32)])
                o += nv * 32
                let indices = UnsafeRawBufferPointer(rebasing: raw[o..<(o+ni*2)])
                o += ni * 2
                for j in 0..<ni {
                    if Int(indices.loadUnaligned(fromByteOffset: j*2, as: UInt16.self)) >= nv { return nil }
                }
                guard let vb = device.makeBuffer(bytes: verts.baseAddress!, length: nv*32, options: []),
                      let ib = device.makeBuffer(bytes: indices.baseAddress!, length: ni*2, options: []) else { return nil }
                var ranges: [S3Range] = []
                for first in stride(from: 0, to: ni, by: 768) {
                    let n = min(768, ni-first)
                    ranges.append(S3Range(first: first, count: n, bounds: s3Bounds(verts, first, n, indices)))
                }
                out.append(S3Part(buffer: vb, count: ni, texture: meshTexture(tex,loader), indexBuffer: ib,
                                  bounds: s3Bounds(verts,0,ni,indices), ranges: ranges))
            }
            return o == data.count ? out : nil
        }
    }

    private func drawPart(_ enc: MTLRenderCommandEncoder, _ p: S3Part, _ first: Int, _ count: Int) {
        if let ib = p.indexBuffer {
            enc.drawIndexedPrimitives(type: .triangle, indexCount: count, indexType: .uint16, indexBuffer: ib, indexBufferOffset: first * 2)
        } else {
            enc.drawPrimitives(type: .triangle, vertexStart: first, vertexCount: count)
        }
    }

    private func loadMesh(_ name: String) -> [S3Part] {
        var parts: [S3Part] = []
        let root = Bundle.main.bundlePath + "/"
        guard let data = FileManager.default.contents(atPath: root + (name.hasPrefix("assets/") ? name : "assets/" + name)) else { return parts }
        guard data.count >= 8, data.prefix(4) == Data("DGM1".utf8) else { return parts }
        func i32(_ o: Int) -> Int { Int(data.withUnsafeBytes { $0.loadUnaligned(fromByteOffset: o, as: Int32.self) }) }
        let loader = MTKTextureLoader(device: device)
        var o = 4
        let count = i32(o); o += 4
        guard count >= 0 && count <= (data.count - 8) / 8 else { return [] }
        for _ in 0..<count {
            guard o <= data.count - 4 else { return [] }
            let nl = i32(o); o += 4
            guard nl >= 0 && nl <= data.count - o - 4 else { return [] }
            let tex = String(data: data.subdata(in: o..<(o + nl)), encoding: .utf8) ?? ""; o += nl
            let vc = i32(o); o += 4
            guard vc >= 0 && vc <= (data.count - o) / 32 else { return [] }
            let offset = o; o += vc * 32
            if vc == 0 { continue }
            var bounds: [Float] = []
            var ranges: [S3Range] = []
            // No intermediate copy of the entire map's vertex bytes.
            let buffer: MTLBuffer? = data.withUnsafeBytes { raw in
                let ptr = UnsafeRawBufferPointer(rebasing: raw[offset..<o])
                bounds = s3Bounds(ptr, 0, vc)
                if name == meshName && vc >= 768 && vc % 3 == 0 {
                    for first in stride(from: 0, to: vc, by: 768) {
                        let n = min(768, vc - first)
                        ranges.append(S3Range(first: first, count: n, bounds: s3Bounds(ptr, first, n)))
                    }
                }
                return device.makeBuffer(bytes: ptr.baseAddress!, length: vc * 32, options: [])
            }
            guard let buf = buffer else { continue }
            parts.append(S3Part(buffer: buf, count: vc, texture: meshTexture(tex,loader), indexBuffer: nil, bounds: bounds, ranges: ranges))
        }
        return parts
    }

    // column-major view-projection (right handed, Metal depth range 0...1), same look as the WebGL and OpenGL ES renderers
    private func matrix(aspect: Double) -> [Float] {
        let yaw = cam[3], pitch = cam[4], cp = cos(pitch)
        let f = [-sin(yaw) * cp, sin(pitch), cos(yaw) * cp]
        var rx = -f[2], rz = f[0]
        var rl = (rx * rx + rz * rz).squareRoot()
        if rl == 0 { rl = 1 }
        rx /= rl; rz /= rl
        let r = [rx, 0.0, rz]
        let u = [r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0]]
        let e = [cam[0], cam[1], cam[2]]
        let v: [Double] = [
            r[0], u[0], -f[0], 0, r[1], u[1], -f[1], 0, r[2], u[2], -f[2], 0,
            -(r[0] * e[0] + r[1] * e[1] + r[2] * e[2]), -(u[0] * e[0] + u[1] * e[1] + u[2] * e[2]), f[0] * e[0] + f[1] * e[1] + f[2] * e[2], 1]
        let t = 1.0 / tan(cam[5] * Double.pi / 360.0), n = 0.1, fa = cam.count > 6 && cam[6] > 1 ? cam[6] : 150.0
        let p: [Double] = [t / aspect, 0, 0, 0, 0, t, 0, 0, 0, 0, fa / (n - fa), -1, 0, 0, n * fa / (n - fa), 0]
        var m = [Float](repeating: 0, count: 16)
        for col in 0..<4 { for row in 0..<4 {
            var s = 0.0
            for k in 0..<4 { s += p[k * 4 + row] * v[col * 4 + k] }
            m[col * 4 + row] = Float(s)
        } }
        return m
    }

    // orthographic sun matrix around the camera (column-major, Metal depth 0...1), snapped to the shadow texels so it does not shimmer
    private func lightMatrix(_ c: [Double], _ L: [Double], _ half: Double) -> [Float] {
        let d = 40.0
        let f = [-L[0], -L[1], -L[2]]
        let up: [Double] = abs(L[1]) > 0.98 ? [0, 0, 1] : [0, 1, 0]
        var r = [f[1] * up[2] - f[2] * up[1], f[2] * up[0] - f[0] * up[2], f[0] * up[1] - f[1] * up[0]]
        let rl = (r[0] * r[0] + r[1] * r[1] + r[2] * r[2]).squareRoot()
        r = [r[0] / rl, r[1] / rl, r[2] / rl]
        let u = [r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0]]
        let e = [c[0] + L[0] * d, c[1] + L[1] * d, c[2] + L[2] * d]
        var v: [Double] = [r[0], u[0], -f[0], 0, r[1], u[1], -f[1], 0, r[2], u[2], -f[2], 0,
                           -(r[0] * e[0] + r[1] * e[1] + r[2] * e[2]), -(u[0] * e[0] + u[1] * e[1] + u[2] * e[2]), f[0] * e[0] + f[1] * e[1] + f[2] * e[2], 1]
        let ts = 2 * half / Double(shadowSize)
        v[12] = (v[12] / ts).rounded() * ts
        v[13] = (v[13] / ts).rounded() * ts
        let fa = 2 * d
        let p: [Double] = [1 / half, 0, 0, 0, 0, 1 / half, 0, 0, 0, 0, -1 / fa, 0, 0, 0, 0, 1]
        var m = [Float](repeating: 0, count: 16)
        for col in 0..<4 { for row in 0..<4 {
            var s = 0.0
            for k in 0..<4 { s += p[k * 4 + row] * v[col * 4 + k] }
            m[col * 4 + row] = Float(s)
        } }
        return m
    }

    func mtkView(_ view: MTKView, drawableSizeWillChange size: CGSize) { }

    func draw(in view: MTKView) {
        guard let pipeline = pipeline, let rpd = view.currentRenderPassDescriptor, let drawable = view.currentDrawable,
              let cb = queue.makeCommandBuffer() else { return }
        let b = bg
        // ---- shadow pass: the soldiers ("bot_*" meshes) are drawn from the sun into a depth texture
        var lsm = [Float](repeating: 0, count: 16)
        var haveShadow = false
        if let sun = objects.first(where: { $0.mesh == "@sun" }), let sp = shadowPipeline, let st = shadowTex {
            let ll = max(Double(sun.x * sun.x + sun.y * sun.y + sun.z * sun.z).squareRoot(), 1e-6)
            lsm = lightMatrix(cam, [Double(sun.x) / ll, Double(sun.y) / ll, Double(sun.z) / ll], 26)
            let sd = MTLRenderPassDescriptor()
            sd.depthAttachment.texture = st
            sd.depthAttachment.loadAction = .clear
            sd.depthAttachment.storeAction = .store
            sd.depthAttachment.clearDepth = 1.0
            if let se = cb.makeRenderCommandEncoder(descriptor: sd) {
                se.setRenderPipelineState(sp)
                if let ds = depthState { se.setDepthStencilState(ds) }
                se.setVertexBytes(&lsm, length: 64, index: 1)
                let lightPlanes = s3ClipPlanes(lsm)
                for o in objects where o.mesh.hasPrefix("bot_") {
                    var mo: [Float] = [o.x, o.y, o.z, o.yaw]
                    se.setVertexBytes(&mo, length: 16, index: 2)
                    let local = s3LocalPlanes(lightPlanes, o)
                    for p in parts(for: o.mesh) {
                        if s3Outside(p.bounds, local) { continue }
                        se.setVertexBuffer(p.buffer, offset: 0, index: 0)
                        se.drawPrimitives(type: .triangle, vertexStart: 0, vertexCount: p.count)
                    }
                }
                se.endEncoding()
                haveShadow = true
            }
        }
        rpd.colorAttachments[0].clearColor = MTLClearColor(red: Double((b >> 16) & 255) / 255, green: Double((b >> 8) & 255) / 255, blue: Double(b & 255) / 255, alpha: 1)
        rpd.colorAttachments[0].loadAction = .clear
        guard let enc = cb.makeRenderCommandEncoder(descriptor: rpd) else { return }
        enc.setRenderPipelineState(pipeline)
        if let ds = depthState { enc.setDepthStencilState(ds) }
        let size = view.drawableSize
        var m = matrix(aspect: Double(size.width / max(size.height, 1)))
        let planes = s3ClipPlanes(m)
        enc.setVertexBytes(&m, length: 64, index: 1)
        enc.setVertexBytes(&lsm, length: 64, index: 3)
        if let st = shadowTex { enc.setFragmentTexture(st, index: 1) }
        let fe = cam.count > 7 ? Float(cam[7]) : 0
        var fgv: [Float] = [fe * 0.3, fe, fe > 0 ? 1 : 0, 0]
        var fcv: [Float] = [Float((b >> 16) & 255) / 255, Float((b >> 8) & 255) / 255, Float(b & 255) / 255, 1]
        enc.setFragmentBytes(&fgv, length: 16, index: 1)
        enc.setFragmentBytes(&fcv, length: 16, index: 2)
        var vpv: [Float] = [Float(size.width), Float(size.height), 0, 0]
        enc.setFragmentBytes(&vpv, length: 16, index: 3)
        var all = [S3Obj(mesh: meshName, x: 0, y: 0, z: 0, yaw: 0, tint: [1, 1, 1])]
        all.append(contentsOf: objects.filter { !$0.mesh.hasPrefix("fx_") && $0.mesh != "@sun" })
        all.append(contentsOf: objects.filter { $0.mesh.hasPrefix("fx_") })      // blob shadows and flashes: blended last, no depth write
        var blending = false
        for o in all {
            let isFx = o.mesh.hasPrefix("fx_")
            if isFx && !blending {
                if let fx = fxPipeline { enc.setRenderPipelineState(fx) }
                blending = true
            }
            let local = s3LocalPlanes(planes, o)
            var shv: [Float] = [(haveShadow && o.mesh == meshName) ? 1 : 0, 0.0009, 1 / Float(shadowSize), 0.5]      // only the map receives the soldiers' shadows
            enc.setFragmentBytes(&shv, length: 16, index: 4)
            if let ds = isFx ? depthNoWrite : depthState { enc.setDepthStencilState(ds) }
            var mo: [Float] = [o.x, o.y, o.z, o.yaw]
            var tint: [Float] = [o.tint[0], o.tint[1], o.tint[2], 1]
            enc.setVertexBytes(&mo, length: 16, index: 2)
            enc.setFragmentBytes(&tint, length: 16, index: 0)
            var fgo = fgv; if o.mesh.hasPrefix("sky") { fgo[2] = 0 }; if isFx { fgo[3] = 1 }     // the sky dome is drawn without fog
            enc.setFragmentBytes(&fgo, length: 16, index: 1)
            for p in parts(for: o.mesh) {
                if s3Outside(p.bounds, local) { continue }
                enc.setVertexBuffer(p.buffer, offset: 0, index: 0)
                if let t = p.texture { enc.setFragmentTexture(t, index: 0) }
                if p.ranges.isEmpty {
                    drawPart(enc, p, 0, p.count)
                } else {
                    var first = 0, run = 0
                    for r in p.ranges {
                        if s3Outside(r.bounds, local) {
                            if run > 0 { drawPart(enc, p, first, run) }
                            run = 0
                        } else {
                            if run == 0 { first = r.first }
                            run += r.count
                        }
                    }
                    if run > 0 { drawPart(enc, p, first, run) }
                }
            }
        }
        enc.endEncoding()
        cb.present(drawable)
        submittedFrames += 1
        if submittedFrames % 120 == 0 {
            let name = meshName
            cb.addCompletedHandler { buffer in
                let elapsed = (buffer.gpuEndTime - buffer.gpuStartTime) * 1000
                if elapsed > 0 { NSLog("DragonPerf metal map=%@ gpuMs=%.2f", name, elapsed) }
            }
        }
        cb.commit()
    }
}

struct NScene3D: UIViewRepresentable {
    let n: J
    func makeCoordinator() -> Scene3DCoordinator? { Scene3DCoordinator(meshName: n.str("mesh") ?? "") }
    func makeUIView(context: Context) -> MTKView {
        let v = MTKView()
        if let co = context.coordinator {
            v.device = co.device
            v.delegate = co
        }
        v.colorPixelFormat = .bgra8Unorm
        v.depthStencilPixelFormat = .depth32Float
        v.isPaused = true
        v.preferredFramesPerSecond = 60
        v.contentScaleFactor = min(UIScreen.main.scale, 2)    // 3x phones draw 2.25x fewer pixels: much smoother, still sharp
        v.enableSetNeedsDisplay = true
        v.isUserInteractionEnabled = false          // touches go to the controls drawn above the view
        return v
    }
    func updateUIView(_ v: MTKView, context: Context) {
        guard let co = context.coordinator else { return }
        co.updateMesh(n.str("mesh") ?? co.meshName)
        let c = n.obj("camera")
        co.cam = [Double(c?.num("x") ?? 0), Double(c?.num("y") ?? 1.6), Double(c?.num("z") ?? 0),
                  Double(c?.num("yaw") ?? 0), Double(c?.num("pitch") ?? 0), Double(c?.num("fov") ?? 72),
                  Double(c?.num("far") ?? 0), Double(c?.num("fog") ?? 0)]
        var objs: [S3Obj] = []
        for o in n.arr("objects") ?? [] {
            let t = (o["tint"] as? [Any])?.compactMap { ($0 as? NSNumber)?.floatValue } ?? [1, 1, 1]
            objs.append(S3Obj(mesh: o.str("mesh") ?? "", x: Float(o.num("x") ?? 0), y: Float(o.num("y") ?? 0), z: Float(o.num("z") ?? 0),
                              yaw: Float(o.num("yaw") ?? 0), tint: t.count >= 3 ? t : [1, 1, 1]))
        }
        co.objects = objs
        co.bg = UInt32(truncatingIfNeeded: Int64(n.num("background") ?? 0xFF000000))
        v.setNeedsDisplay()
    }
}

extension NScene3D {
    var sized: some View {
        self.frame(width: n.num("width") ?? 300, height: n.num("height") ?? 300)
    }
}
