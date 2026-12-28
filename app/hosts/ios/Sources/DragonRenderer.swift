import SwiftUI
import UIKit

typealias J = [String: Any]
private let INF: CGFloat = 1.0e9

extension Dictionary where Key == String, Value == Any {
    func str(_ k: String) -> String? { self[k] as? String }
    func num(_ k: String) -> CGFloat? {
        if let d = self[k] as? Double { return CGFloat(d) }
        if let i = self[k] as? Int { return CGFloat(i) }
        if let n = self[k] as? NSNumber { return CGFloat(truncating: n) }
        return nil
    }
    func int(_ k: String) -> Int? { num(k).map { Int($0) } }
    func bool(_ k: String) -> Bool? { self[k] as? Bool }
    func obj(_ k: String) -> J? { self[k] as? J }
    func arr(_ k: String) -> [J]? { self[k] as? [J] }
}

private func isFill(_ v: CGFloat?) -> Bool { (v ?? 0) >= INF }

enum Theme {
    static func color(_ s: String?) -> Color? {
        guard var h = s, h.hasPrefix("#") else { return nil }
        h.removeFirst()
        guard let v = UInt64(h, radix: 16) else { return nil }
        if h.count == 8 {
            return Color(.sRGB, red: Double((v >> 16) & 0xFF) / 255, green: Double((v >> 8) & 0xFF) / 255, blue: Double(v & 0xFF) / 255, opacity: Double((v >> 24) & 0xFF) / 255)
        }
        if h.count == 6 {
            return Color(.sRGB, red: Double((v >> 16) & 0xFF) / 255, green: Double((v >> 8) & 0xFF) / 255, blue: Double(v & 0xFF) / 255, opacity: 1)
        }
        return nil
    }
    static func scheme(_ theme: J?) -> J? { theme?.obj("scheme") }
    static func background(_ theme: J?, _ system: ColorScheme) -> Color {
        color(theme?.str("background")) ?? color(scheme(theme)?.str("background")) ?? color(scheme(theme)?.str("surface"))
            ?? (system == .dark ? Color(red: 0.08, green: 0.08, blue: 0.09) : Color(red: 1, green: 0.98, blue: 0.98))
    }
    static func forcedScheme(_ theme: J?) -> ColorScheme? {
        guard let d = theme?.bool("dark") else { return nil }
        return d ? .dark : .light
    }
    static func primary(_ theme: J?) -> Color { color(scheme(theme)?.str("primary")) ?? .accentColor }
}

private struct ThemeKey: EnvironmentKey { static let defaultValue: J? = nil }
private struct TextSizeKey: EnvironmentKey { static let defaultValue: CGFloat = 14 }
extension EnvironmentValues {
    var dragonTheme: J? { get { self[ThemeKey.self] } set { self[ThemeKey.self] = newValue } }
    // size of text that sets none itself
    var dragonTextSize: CGFloat { get { self[TextSizeKey.self] } set { self[TextSizeKey.self] = newValue } }
}

struct Ctx {
    var host: DragonHost
    var topInset: CGFloat
    var bottomInset: CGFloat
    var inColumn = false
    var inRow = false
    var stretched = false       // a column child that gets the full width
    var closeSide: String? = nil
    func fire(_ id: String?) {
        guard let id = id else { return }
        if let s = closeSide { host.drawers[s] = false }
        host.dispatch(id)
    }
    func fire(_ id: String?, _ payload: Any) {
        guard let id = id else { return }
        host.dispatch("\(id):\(payload)")
    }
    func col() -> Ctx { var c = self; c.inColumn = true; c.inRow = false; c.stretched = false; return c }
    func row() -> Ctx { var c = self; c.inRow = true; c.inColumn = false; c.stretched = false; return c }
    func other() -> Ctx { var c = self; c.inRow = false; c.inColumn = false; c.stretched = false; return c }
}

struct DragonFrameView: View {
    @ObservedObject var host: DragonHost
    let frame: J
    let topInset: Double
    let bottomInset: Double
    var body: some View {
        let ctx = Ctx(host: host, topInset: CGFloat(topInset), bottomInset: CGFloat(bottomInset))
        ZStack {
            if let root = frame.obj("root") {
                let content = root.obj("content") ?? root
                Node(n: content, c: ctx)
                    .id(root.str("key") ?? "root")
                    .transition(.move(edge: .trailing))
            }
            ForEach(Array((frame.arr("overlays") ?? []).enumerated()), id: \.offset) { _, o in
                OverlayView(o: o, c: ctx)
            }
            if let err = frame.str("error") {
                VStack { Spacer(); Text(err).font(.system(size: 11)).foregroundColor(.white).padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading).background(Color(red: 0.72, green: 0.11, blue: 0.11).opacity(0.9)) }
            }
        }
        .environment(\.dragonTheme, frame.obj("theme"))
        .accentColor(Theme.color(Theme.scheme(frame.obj("theme"))?.str("primary")))
        .tint(Theme.color(Theme.scheme(frame.obj("theme"))?.str("primary")))
        .modifier(DragonDirection(dir: frame.str("dir")))
        .animation(.easeInOut(duration: 0.25), value: frame.obj("root")?.str("key"))
    }
}

// an app that chose its language sets the layout direction; otherwise the device decides
struct DragonDirection: ViewModifier {
    let dir: String?
    @Environment(\.layoutDirection) private var system
    func body(content: Content) -> some View {
        content.environment(\.layoutDirection, dir == "rtl" ? .rightToLeft : (dir == "ltr" ? .leftToRight : system))
    }
}

struct OverlayView: View {
    let o: J
    let c: Ctx
    var body: some View {
        let kind = o.str("kind") ?? "dialog"
        let content = o.obj("content")
        let dismissible = o.bool("dismissible") ?? true
        let scrim = Theme.color(o.str("barrierColor")) ?? Color.black.opacity(0.4)
        if kind == "snackbar" {
            VStack { Spacer(); Node(n: content, c: c.other()).padding(.bottom, 80 + c.bottomInset) }
        } else {
            ZStack(alignment: kind == "dialog" ? .center : .bottom) {
                scrim.contentShape(Rectangle()).onTapGesture { if dismissible { c.fire(o.str("onDismiss")) } }
                if kind == "dialog" {
                    Node(n: content, c: c.other()).padding(24).onTapGesture {}
                } else {
                    VStack(spacing: 0) {
                        if o.bool("dragHandle") == true {
                            Capsule().fill(Color.secondary.opacity(0.4)).frame(width: 32, height: 4).padding(.vertical, 12)
                        }
                        Node(n: content, c: c.col())
                    }
                    .frame(maxWidth: .infinity)
                    .background(Theme.color(o.str("bg")) ?? Color(UIColor.systemBackground))
                    .clipShape(RoundedCorners(tl: 28, tr: 28, bl: 0, br: 0))
                    .padding(.bottom, c.bottomInset)
                    .onTapGesture {}
                }
            }
        }
    }
}

struct RoundedCorners: Shape {
    var tl: CGFloat, tr: CGFloat, bl: CGFloat, br: CGFloat
    func path(in r: CGRect) -> Path {
        var p = Path()
        let tl = min(self.tl, min(r.width, r.height) / 2), tr = min(self.tr, min(r.width, r.height) / 2)
        let bl = min(self.bl, min(r.width, r.height) / 2), br = min(self.br, min(r.width, r.height) / 2)
        p.move(to: CGPoint(x: r.minX + tl, y: r.minY))
        p.addLine(to: CGPoint(x: r.maxX - tr, y: r.minY))
        p.addArc(center: CGPoint(x: r.maxX - tr, y: r.minY + tr), radius: tr, startAngle: .degrees(-90), endAngle: .degrees(0), clockwise: false)
        p.addLine(to: CGPoint(x: r.maxX, y: r.maxY - br))
        p.addArc(center: CGPoint(x: r.maxX - br, y: r.maxY - br), radius: br, startAngle: .degrees(0), endAngle: .degrees(90), clockwise: false)
        p.addLine(to: CGPoint(x: r.minX + bl, y: r.maxY))
        p.addArc(center: CGPoint(x: r.minX + bl, y: r.maxY - bl), radius: bl, startAngle: .degrees(90), endAngle: .degrees(180), clockwise: false)
        p.addLine(to: CGPoint(x: r.minX, y: r.minY + tl))
        p.addArc(center: CGPoint(x: r.minX + tl, y: r.minY + tl), radius: tl, startAngle: .degrees(180), endAngle: .degrees(270), clockwise: false)
        p.closeSubpath()
        return p
    }
}

private func cornerShape(_ n: J) -> RoundedCorners? {
    if n.str("shape") == "circle" { return RoundedCorners(tl: 10000, tr: 10000, bl: 10000, br: 10000) }
    guard let r = n.obj("radius") else { return nil }
    return RoundedCorners(tl: r.num("tl") ?? 0, tr: r.num("tr") ?? 0, bl: r.num("bl") ?? 0, br: r.num("br") ?? 0)
}

private func edgeInsets(_ o: J?) -> EdgeInsets? {
    guard let o = o else { return nil }
    return EdgeInsets(top: o.num("t") ?? 0, leading: o.num("l") ?? 0, bottom: o.num("b") ?? 0, trailing: o.num("r") ?? 0)
}

private func align(_ a: J?, _ def: Alignment = .topLeading) -> Alignment {
    guard let a = a else { return def }
    let x = a.num("x") ?? 0, y = a.num("y") ?? 0
    let h: HorizontalAlignment = x < -0.33 ? .leading : (x > 0.33 ? .trailing : .center)
    let v: VerticalAlignment = y < -0.33 ? .top : (y > 0.33 ? .bottom : .center)
    return Alignment(horizontal: h, vertical: v)
}

private func textAlign(_ s: String?) -> TextAlignment {
    switch s { case "center": return .center; case "right", "end": return .trailing; default: return .leading }
}

private func gradient(_ g: J?) -> LinearGradient? {
    guard let g = g, let cs = g["colors"] as? [String], cs.count >= 2 else { return nil }
    let colors = cs.map { Theme.color($0) ?? .clear }
    let b = g.obj("begin"), e = g.obj("end")
    func pt(_ o: J?, _ dx: CGFloat) -> UnitPoint { UnitPoint(x: ((o?.num("x") ?? dx) + 1) / 2, y: ((o?.num("y") ?? 0) + 1) / 2) }
    return LinearGradient(colors: colors, startPoint: pt(b, -1), endPoint: pt(e, 1))
}

struct Node: View {
    let n: J?
    let c: Ctx
    @Environment(\.dragonTheme) private var theme
    // Nodes contain other nodes, and SwiftUI counts views by walking their types.
    // AnyView hides the type, or that walk never ends and the app runs out of stack.
    var body: some View { AnyView(content) }

    // no node still gives a view: SwiftUI drops the size and flex set on an empty one
    @ViewBuilder private var content: some View {
        if let n = n { build(n) } else { Color.clear.frame(width: 0, height: 0) }
    }

    @ViewBuilder private func build(_ n: J) -> some View {
        switch n.str("type") ?? "" {
        case "text": NText(n: n)
        case "richText": NRichText(n: n, c: c)
        case "icon": MIcon(name: n.str("name") ?? "help", size: n.num("size") ?? 24, tint: Theme.color(n.str("color")), label: n.str("label"))
        case "semantics": NSemantics(n: n, c: c)
        case "blur": Node(n: n.obj("child"), c: c.other()).blur(radius: n.num("radius") ?? 8)
        case "backdrop": Node(n: n.obj("child"), c: c.other()).background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: n.num("corner") ?? 0))
        case "image": NImage(n: n)
        case "nativeview": NNativeView(n: n, c: c)
        case "container": NContainer(n: n, c: c)
        case "padding": Node(n: n.obj("child"), c: c.other()).padding(edgeInsets(n.obj("padding")) ?? EdgeInsets())
        case "align":
            let a = align(n.obj("alignment"), .center)
            Node(n: n.obj("child"), c: c.other()).frame(maxWidth: .infinity, maxHeight: c.inColumn ? nil : .infinity, alignment: a)
        case "sizedBox": NSizedBox(n: n, c: c)
        case "constrained":
            Node(n: n.obj("child"), c: c.other())
                .frame(minWidth: n.num("minWidth"), maxWidth: n.num("maxWidth").map { $0 >= INF ? .infinity : $0 },
                       minHeight: n.num("minHeight"), maxHeight: n.num("maxHeight").map { $0 >= INF ? .infinity : $0 })
        case "fractional":
            GeometryReader { g in
                Node(n: n.obj("child"), c: c.other())
                    .frame(width: g.size.width * (n.num("widthFactor") ?? 1), height: n.num("heightFactor").map { g.size.height * $0 })
            }
        case "aspectRatio": Node(n: n.obj("child"), c: c.other()).aspectRatio(n.num("ratio") ?? 1, contentMode: .fit)
        case "opacity":
            if n.bool("pulse") == true {
                NPulse(low: Double(n.num("opacity") ?? 1), seconds: Double(n.int("duration") ?? 800) / 1000, content: Node(n: n.obj("child"), c: c.other()))
            } else {
                Node(n: n.obj("child"), c: c.other()).opacity(Double(n.num("opacity") ?? 1)).animation(.easeInOut(duration: Double(n.int("duration") ?? 0) / 1000), value: n.num("opacity"))
            }
        case "visibility": EmptyView()
        case "ignorePointer": Node(n: n.obj("child"), c: c.other()).allowsHitTesting(n.bool("ignoring") == false)
        case "clip": NClip(n: n, c: c)
        case "transform": NTransform(n: n, c: c)
        case "safeArea":
            Node(n: n.obj("child"), c: c.other())
                .padding(.top, n.bool("top") == false ? 0 : c.topInset)
                .padding(.bottom, n.bool("bottom") == false ? 0 : c.bottomInset)
        case "flex": NFlex(n: n, c: c)
        case "flexible": NFlexible(n: n, c: c)
        case "wrap": NWrap(n: n, c: c)
        case "stack": NStack(n: n, c: c)
        case "positioned": NPositioned(n: n, c: c)
        case "divider":
            if n.str("dir") == "vertical" { Rectangle().fill(Color.gray.opacity(0.3)).frame(width: n.num("thickness") ?? 1) }
            else { Rectangle().fill(Color.gray.opacity(0.3)).frame(height: n.num("thickness") ?? 1) }
        case "scroll": NScroll(n: n, c: c)
        case "list": NList(n: n, c: c)
        case "grid": NGrid(n: n, c: c)
        case "pageView": NPager(n: n, c: c)
        case "gesture": NGesture(n: n, c: c)
        case "dismissible": NDismissible(n: n, c: c)
        case "canvas": NCanvas(n: n)
        case "scene3d": NScene3D(n: n).sized
        case "animatedSwitcher": Node(n: n.obj("child"), c: c.other())
        case "button": NButton(n: n, c: c)
        case "checkbox": NCheckbox(n: n, c: c)
        case "switch":
            Toggle("", isOn: Binding(get: { n.bool("value") ?? false }, set: { c.fire(n.str("onChanged"), $0 ? "true" : "false") }))
                .labelsHidden().disabled(!(n.bool("enabled") ?? true))
        case "radio":
            Button { c.fire(n.str("onChanged")) } label: {
                Image(systemName: (n.bool("selected") ?? false) ? "largecircle.fill.circle" : "circle")
            }.disabled(!(n.bool("enabled") ?? true))
        case "slider": NSlider(n: n, c: c)
        case "progress": NProgress(n: n)
        case "refresh": NRefresh(n: n, c: c)
        case "dropdown": NDropdown(n: n, c: c)
        case "popupMenu": NPopupMenu(n: n, c: c)
        case "textField": NTextField(n: n, c: c)
        case "codeEditor": NCodeEditor(n: n, c: c)
        case "scaffold": NScaffold(n: n, c: c)
        case "appBar": NAppBar(n: n, c: c)
        case "drawer": Node(n: n.obj("child"), c: c.col())
        case "navBar": NNavBar(n: n, c: c)
        case "tabBar": NTabBar(n: n, c: c)
        case "page": Node(n: n.obj("content"), c: c)
        case "errorBox":
            Text(n.str("message") ?? "error").font(.system(size: 12)).foregroundColor(.white).padding(8).background(Color.red.opacity(0.8))
        default:
            if let kids = n.arr("children") {
                VStack(spacing: 0) { ForEach(Array(kids.enumerated()), id: \.offset) { _, k in Node(n: k, c: c.col()) } }
            } else if let k = n.obj("child") { Node(n: k, c: c.other()) }
        }
    }
}

struct NText: View {
    let n: J
    @Environment(\.dragonTextSize) private var standard
    var body: some View {
        let st = n.obj("style")
        let scale = n.num("scale") ?? 1
        let size = (st?.num("size") ?? standard) * scale
        var t = Text(n.str("text") ?? "").font(.system(size: size, weight: weight(st?.int("weight"))))
        if st?.bool("italic") == true { t = t.italic() }
        if let sp = st?.num("spacing") { t = t.kerning(sp) }
        let deco = st?.str("decoration") ?? ""
        if deco.contains("underline") { t = t.underline() }
        if deco.contains("lineThrough") || deco.contains("line-through") { t = t.strikethrough() }
        // without a color of its own, text takes the color of the button or bar around it
        if let ink = Theme.color(st?.str("color")) { t = t.foregroundColor(ink) }
        return t
            .multilineTextAlignment(textAlign(n.str("align")))
            .lineLimit(n.int("maxLines") ?? (n.bool("softWrap") == false ? 1 : nil))
            .truncationMode(n.str("overflow") == "ellipsis" ? .tail : .head)
            .lineSpacing(st?.num("lh").map { (size * ($0 - 1)) } ?? 0)
            .background(Theme.color(st?.str("bg")))
            .frame(maxWidth: n.str("align") == nil ? nil : .infinity, alignment: n.str("align") == "center" ? .center : (n.str("align") == "right" ? .trailing : .leading))
    }
    private func weight(_ w: Int?) -> Font.Weight {
        guard let w = w else { return .regular }
        switch w { case ..<150: return .ultraLight; case ..<250: return .thin; case ..<350: return .light
        case ..<450: return .regular; case ..<550: return .medium; case ..<650: return .semibold
        case ..<750: return .bold; case ..<850: return .heavy; default: return .black }
    }
}

struct NRichText: View {
    let n: J
    let c: Ctx
    var body: some View {
        var t = Text("")
        for s in n.arr("spans") ?? [] {
            let st = s.obj("style")
            var part = Text(s.str("text") ?? "").font(.system(size: st?.num("size") ?? n.obj("style")?.num("size") ?? 14, weight: (st?.int("weight") ?? 400) >= 600 ? .bold : .regular))
            if st?.bool("italic") == true { part = part.italic() }
            if let col = Theme.color(st?.str("color")) { part = part.foregroundColor(col) }
            if (st?.str("decoration") ?? "").contains("underline") { part = part.underline() }
            t = t + part
        }
        let firstTap = (n.arr("spans") ?? []).compactMap { $0.str("onTap") }.first
        return t.multilineTextAlignment(textAlign(n.str("align"))).lineLimit(n.int("maxLines"))
            .onTapGesture { c.fire(firstTap) }
    }
}

struct MIcon: View {
    let name: String
    let size: CGFloat
    let tint: Color?
    var label: String? = nil
    var body: some View {
        Text(name)
            .font(.custom("Material Icons", size: size))
            .foregroundColor(tint)
            .lineLimit(1)
            .fixedSize()
            .frame(width: size, height: size)
            // the text of an icon is its ligature name: read the label, or nothing
            .accessibilityHidden(label == nil)
            .accessibilityLabel(Text(label ?? ""))
    }
}

struct NSemantics: View {
    let n: J
    let c: Ctx
    var body: some View {
        let child = Node(n: n.obj("child"), c: c.other())
        let kind = n.str("role")
        if n.bool("hidden") == true {
            child.accessibilityHidden(true)
        } else if let text = n.str("label") {
            child.accessibilityElement(children: kind == nil ? .contain : .combine)
                .accessibilityLabel(Text(text))
                .accessibilityHint(Text(n.str("hint") ?? ""))
                .accessibilityAddTraits(traits(kind))
        } else {
            child.accessibilityHint(Text(n.str("hint") ?? ""))
                .accessibilityAddTraits(traits(kind))
        }
    }
    func traits(_ kind: String?) -> AccessibilityTraits {
        switch kind ?? "" {
        case "header": return .isHeader
        case "button": return .isButton
        case "image": return .isImage
        case "link": return .isLink
        default: return n.bool("live") == true ? .updatesFrequently : []
        }
    }
}

// position and size on screen as "x,y,w,h", sent when they differ from what the app already has
struct RectReport: View {
    let n: J
    let c: Ctx
    var body: some View {
        GeometryReader { g in
            let r = g.frame(in: .global)
            let now = "\(Int(r.minX.rounded())),\(Int(r.minY.rounded())),\(Int(r.width.rounded())),\(Int(r.height.rounded()))"
            Color.clear
                .onAppear { send(now) }
                .onChange(of: now) { value in send(value) }
        }
    }
    func send(_ value: String) {
        if value == n.str("rect") { return }
        DispatchQueue.main.async { c.fire(n.str("onRect"), value) }
    }
}

// icon-only buttons carry the words a screen reader should say
struct SpokenLabel: ViewModifier {
    let text: String?
    @ViewBuilder func body(content: Content) -> some View {
        if let t = text { content.accessibilityLabel(Text(t)) } else { content }
    }
}

struct ScrollOffsetKey: PreferenceKey {
    static var defaultValue: CGFloat = 0
    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) { value = nextValue() }
}

enum DragonFonts {
    static func register() {
        if let url = Bundle.main.url(forResource: "MaterialIcons-Regular", withExtension: "ttf") {
            CTFontManagerRegisterFontsForURL(url as CFURL, .process, nil)
        }
    }
}

// Bundle assets are immutable. Reuse decoded sprites instead of reading
// the gun, minimap and vignette PNGs during every SwiftUI body evaluation.
private enum DragonAssetImages {
    static let cache: NSCache<NSString, UIImage> = {
        let c = NSCache<NSString, UIImage>()
        c.totalCostLimit = 96 * 1024 * 1024
        return c
    }()
    static func image(_ src: String) -> UIImage? {
        let key = src as NSString
        if let hit = cache.object(forKey: key) { return hit }
        let root = Bundle.main.bundlePath + "/"
        guard let loaded = UIImage(contentsOfFile: root + (src.hasPrefix("assets/") ? src : "assets/" + src))
                ?? UIImage(contentsOfFile: root + src) else { return nil }
        let image = loaded.preparingForDisplay() ?? loaded
        let cost = image.cgImage.map { $0.bytesPerRow * $0.height } ?? 0
        cache.setObject(image, forKey: key, cost: cost)
        return image
    }
}

struct NImage: View {
    let n: J
    var body: some View {
        let src = n.str("src") ?? ""
        let w = n.num("width"), h = n.num("height")
        let mode: ContentMode = (n.str("fit") == "cover" || n.str("fit") == "fitWidth") ? .fill : .fit
        let stretch = n.str("fit") == "fill"      // exact box, no aspect ratio kept (game sprites)
        Group {
            switch n.str("kind") {
            case "asset":
                if let ui = DragonAssetImages.image(src) { if stretch { Image(uiImage: ui).resizable() } else { Image(uiImage: ui).resizable().aspectRatio(contentMode: mode) } } else { Color.gray.opacity(0.2) }
            case "file":
                if let ui = UIImage(contentsOfFile: src) { if stretch { Image(uiImage: ui).resizable() } else { Image(uiImage: ui).resizable().aspectRatio(contentMode: mode) } } else { Color.gray.opacity(0.2) }
            default:
                if let agent = n.str("userAgent") {
                    NAgentImage(src: src, agent: agent, mode: mode)
                } else {
                    AsyncImage(url: URL(string: src)) { ph in
                        if let img = ph.image { img.resizable().aspectRatio(contentMode: mode) } else { Color.gray.opacity(0.15) }
                    }
                }
            }
        }
        .frame(width: isFill(w) ? nil : w, height: isFill(h) ? nil : h)
        .frame(maxWidth: isFill(w) ? .infinity : nil, maxHeight: isFill(h) ? .infinity : nil)
        .clipped()
    }
}

struct NNativeView: View {
    let n: J
    let c: Ctx
    var body: some View {
        let kind = n.str("kind") ?? "", id = n.str("id") ?? ""
        let params = n.obj("params") ?? [:]
        if let v = c.host.plugins.lazy.compactMap({ $0.makeView(kind: kind, id: id, params: params) }).first {
            v
        } else {
            Text("No plugin for native view “\(kind)”").font(.caption).padding(8).background(Color.gray.opacity(0.2))
        }
    }
}

struct NContainer: View {
    let n: J
    let c: Ctx
    var body: some View {
        let w = n.num("width"), h = n.num("height")
        let shape = cornerShape(n)
        let grad = gradient(n.obj("gradient"))
        let bg = Theme.color(n.str("color"))
        let pad = edgeInsets(n.obj("padding"))
        let margin = edgeInsets(n.obj("margin"))
        let dur = Double(n.int("duration") ?? 0) / 1000
        let elev = n.num("elevation") ?? 0
        let a = n.obj("alignment")
        var inner = AnyView(Node(n: n.obj("child"), c: c.other()))
        if n.obj("child") == nil && (bg != nil || grad != nil || n.obj("border") != nil) {
            // a painted box with nothing in it fills the space its parent gives it
            let fillW = w == nil && !c.inRow && (!c.inColumn || c.stretched)
            let fillH = h == nil && !c.inRow && !c.inColumn
            inner = AnyView(Color.clear.frame(maxWidth: fillW ? .infinity : 0, maxHeight: fillH ? .infinity : 0))
        }
        if let p = pad { inner = AnyView(inner.padding(p)) }
        if a != nil || isFill(w) || isFill(h) {
            inner = AnyView(inner.frame(maxWidth: (a != nil && w == nil) || isFill(w) ? .infinity : nil,
                                        maxHeight: (a != nil && h == nil && !c.inColumn) || isFill(h) ? .infinity : nil,
                                        alignment: align(a, .center)))
        }
        if let w = w, !isFill(w) { inner = AnyView(inner.frame(width: w)) }
        if let h = h, !isFill(h) { inner = AnyView(inner.frame(height: h)) }
        if n.num("minWidth") != nil || n.num("minHeight") != nil { inner = AnyView(inner.frame(minWidth: n.num("minWidth"), minHeight: n.num("minHeight"))) }
        if let mw = n.num("maxWidth") { inner = AnyView(inner.frame(maxWidth: mw)) }
        if let mh = n.num("maxHeight") { inner = AnyView(inner.frame(maxHeight: mh)) }
        if let g = grad { inner = AnyView(inner.background(g)) }
        else if let b = bg { inner = AnyView(inner.background(b)) }
        if let s = shape, n.bool("clip") == true || grad != nil || bg != nil || n.str("shape") == "circle" || n.obj("radius") != nil {
            inner = AnyView(inner.clipShape(s))
        }
        if let b = n.obj("border"), b.obj("sides") == nil {
            let col = Theme.color(b.str("color")) ?? .black
            let bw = b.num("width") ?? 1
            if let s = shape { inner = AnyView(inner.overlay(s.stroke(col, lineWidth: bw))) }
            else { inner = AnyView(inner.overlay(Rectangle().stroke(col, lineWidth: bw))) }
        }
        let shadowBlur = (n.arr("shadows")?.first?.num("blur")).map { $0 / 2 } ?? elev
        if shadowBlur > 0 { inner = AnyView(inner.shadow(color: .black.opacity(0.25), radius: shadowBlur, x: 0, y: shadowBlur / 2)) }
        if let m = margin { inner = AnyView(inner.padding(m)) }
        if n.obj("child") == nil && w == nil && h == nil && (c.inColumn || c.inRow) { return AnyView(Color.clear.frame(width: 0, height: 0)) }
        return AnyView(inner.animation(dur > 0 ? .easeInOut(duration: dur) : nil, value: n.str("color") ?? "" + "\(w ?? 0)\(h ?? 0)"))
    }
}

struct NSizedBox: View {
    let n: J
    let c: Ctx
    var body: some View {
        let w = n.num("width"), h = n.num("height")
        Node(n: n.obj("child"), c: c.other())
            .frame(width: isFill(w) ? nil : w, height: isFill(h) ? nil : h)
            .frame(maxWidth: isFill(w) ? .infinity : nil, maxHeight: isFill(h) ? .infinity : nil)
    }
}

struct NClip: View {
    let n: J
    let c: Ctx
    var body: some View {
        let child = Node(n: n.obj("child"), c: c.other())
        if n.str("shape") == "circle" || n.str("shape") == "oval" { child.clipShape(Circle()) }
        else if let s = cornerShape(n) { child.clipShape(s) }
        else { child.clipped() }
    }
}

struct NTransform: View {
    let n: J
    let c: Ctx
    var body: some View {
        let sx = n.num("scaleX") ?? n.num("scale") ?? 1, sy = n.num("scaleY") ?? n.num("scale") ?? 1
        Node(n: n.obj("child"), c: c.other())
            .scaleEffect(x: sx, y: sy)
            .rotationEffect(.radians(Double(n.num("rotate") ?? 0)))
            .offset(x: n.num("dx") ?? 0, y: n.num("dy") ?? 0)
    }
}

private func distribute(_ n: J, vertical: Bool, kids: [J], c: Ctx) -> some View {
    let main = n.str("main") ?? "start"
    let isMax = n.str("mainSize") == "max"
    let lead = main == "end" || main == "center" || main == "spaceEvenly" || main == "spaceAround"
    let between = main == "spaceBetween" || main == "spaceEvenly" || main == "spaceAround"
    let trail = (main == "start" && isMax) || main == "center" || main == "spaceEvenly" || main == "spaceAround"
    return Group {
        if lead { Spacer(minLength: 0) }
        ForEach(Array(kids.enumerated()), id: \.offset) { i, k in
            if i > 0 && between { Spacer(minLength: 0) }
            // text in a shrink-wrapped row keeps its natural width (otherwise SwiftUI squeezes it to nothing next to a greedy sibling)
            if vertical && n.str("cross") == "stretch" && k.str("type") != "flexible" && k.num("width") == nil {
                // cross: "stretch" gives each column child the full width
                Node(n: k, c: { var x = c.col(); x.stretched = true; return x }())
                    .frame(maxWidth: .infinity, alignment: k.str("align") == "center" ? .center : (k.str("align") == "right" ? .trailing : .leading))
            } else {
                Node(n: k, c: vertical ? c.col() : c.row())
                    .fixedSize(horizontal: !vertical && n.str("mainSize") == "min" && k.str("type") == "text", vertical: false)
            }
        }
        if trail { Spacer(minLength: 0) }
    }
}

struct NFlex: View {
    let n: J
    let c: Ctx
    var body: some View {
        let vertical = n.str("dir") == "vertical"
        let cross = n.str("cross") ?? "center"
        let spacing = n.num("spacing") ?? 0
        let kids = n.arr("children") ?? []
        let isMax = n.str("mainSize") == "max"
        if vertical {
            let h: HorizontalAlignment = cross == "start" ? .leading : (cross == "end" ? .trailing : .center)
            VStack(alignment: h, spacing: spacing) { distribute(n, vertical: true, kids: kids, c: c) }
                .frame(maxWidth: cross == "stretch" ? .infinity : nil, maxHeight: isMax && !c.inColumn ? .infinity : nil)
        } else {
            let v: VerticalAlignment = cross == "start" ? .top : (cross == "end" ? .bottom : .center)
            HStack(alignment: v, spacing: spacing) { distribute(n, vertical: false, kids: kids, c: c) }
                .frame(maxWidth: isMax ? .infinity : nil)
        }
    }
}

struct NFlexible: View {
    let n: J
    let c: Ctx
    var body: some View {
        let tight = n.str("fit") == "tight"
        let child = Node(n: n.obj("child"), c: c.other())
        if c.inColumn { child.frame(maxHeight: tight ? .infinity : nil, alignment: .top).layoutPriority(Double(n.num("flex") ?? 1)) }
        else { child.frame(maxWidth: tight ? .infinity : nil, alignment: .leading).layoutPriority(Double(n.num("flex") ?? 1)) }
    }
}

struct FlowLayout: Layout {
    var spacing: CGFloat = 0
    var runSpacing: CGFloat = 0
    func sizeThatFits(proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) -> CGSize {
        let maxW = proposal.width ?? .infinity
        var x: CGFloat = 0, y: CGFloat = 0, rowH: CGFloat = 0, width: CGFloat = 0
        for s in subviews {
            let sz = s.sizeThatFits(.unspecified)
            if x > 0 && x + sz.width > maxW { y += rowH + runSpacing; x = 0; rowH = 0 }
            x += sz.width + spacing; rowH = max(rowH, sz.height); width = max(width, x - spacing)
        }
        return CGSize(width: width, height: y + rowH)
    }
    func placeSubviews(in bounds: CGRect, proposal: ProposedViewSize, subviews: Subviews, cache: inout ()) {
        var x = bounds.minX, y = bounds.minY, rowH: CGFloat = 0
        for s in subviews {
            let sz = s.sizeThatFits(.unspecified)
            if x > bounds.minX && x + sz.width > bounds.maxX { y += rowH + runSpacing; x = bounds.minX; rowH = 0 }
            s.place(at: CGPoint(x: x, y: y), proposal: ProposedViewSize(sz))
            x += sz.width + spacing; rowH = max(rowH, sz.height)
        }
    }
}

struct NWrap: View {
    let n: J
    let c: Ctx
    var body: some View {
        FlowLayout(spacing: n.num("spacing") ?? 0, runSpacing: n.num("runSpacing") ?? 0) {
            ForEach(Array((n.arr("children") ?? []).enumerated()), id: \.offset) { _, k in Node(n: k, c: c.other()) }
        }
    }
}

struct NStack: View {
    let n: J
    let c: Ctx
    var body: some View {
        if n.str("fit") == "expand" {
            // fixed to the space it is given and clipped: children placed partly off-screen must not widen the stack
            // (SwiftUI would then centre the wider content and shift everything sideways)
            GeometryReader { g in
                ZStack(alignment: .topLeading) {
                    ForEach(Array((n.arr("children") ?? []).enumerated()), id: \.offset) { _, k in Node(n: k, c: c.other()) }
                }
                .frame(width: g.size.width, height: g.size.height, alignment: .topLeading)
                .clipped()
            }
        } else {
            ZStack(alignment: align(n.obj("alignment"), .topLeading)) {
                ForEach(Array((n.arr("children") ?? []).enumerated()), id: \.offset) { _, k in Node(n: k, c: c.other()) }
            }
        }
    }
}

struct NPositioned: View {
    let n: J
    let c: Ctx
    var body: some View {
        let l = n.num("left"), t = n.num("top"), r = n.num("right"), b = n.num("bottom")
        let a = Alignment(horizontal: l != nil ? .leading : (r != nil ? .trailing : .center), vertical: t != nil ? .top : (b != nil ? .bottom : .center))
        Node(n: n.obj("child"), c: c.other())
            .frame(width: n.num("width"), height: n.num("height"))
            .padding(EdgeInsets(top: t ?? 0, leading: l ?? 0, bottom: b ?? 0, trailing: r ?? 0))
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: a)
    }
}

struct NScroll: View {
    let n: J
    let c: Ctx
    var body: some View {
        let horizontal = n.str("dir") == "horizontal"
        let content = Node(n: n.obj("child"), c: horizontal ? c.row() : c.col()).padding(edgeInsets(n.obj("padding")) ?? EdgeInsets())
        if n.bool("noScroll") == true { content }
        else {
            ScrollViewReader { proxy in
                ScrollView(horizontal ? .horizontal : .vertical, showsIndicators: false) {
                    content.id("dragon-top")
                        .background(GeometryReader { g in
                            let frame = g.frame(in: .named("dragon-scroll"))
                            Color.clear.preference(key: ScrollOffsetKey.self, value: horizontal ? -frame.minX : -frame.minY)
                        })
                    Color.clear.frame(width: 1, height: 1).id("dragon-end")
                }
                .coordinateSpace(name: "dragon-scroll")
                .onPreferenceChange(ScrollOffsetKey.self) { offset in
                    guard n.str("onScroll") != nil else { return }
                    var v = max(offset, 0)
                    if let limit = n.num("scrollLimit") { v = min(v, limit) }
                    let now = Int(v.rounded())
                    if now != Int((n.num("scrolled") ?? 0).rounded()) {
                        DispatchQueue.main.async { c.fire(n.str("onScroll"), now) }
                    }
                }
                .onReceive(c.host.$scrollCommands) { cmds in
                    guard let id = n.int("controller"), let cmd = cmds[id] else { return }
                    withAnimation { proxy.scrollTo(cmd.bool("end") == true ? "dragon-end" : "dragon-top", anchor: cmd.bool("end") == true ? .bottom : .top) }
                }
            }
        }
    }
}

struct NList: View {
    let n: J
    let c: Ctx
    var body: some View {
        let horizontal = n.str("dir") == "horizontal"
        let kids = n.arr("children") ?? []
        let pad = edgeInsets(n.obj("padding")) ?? EdgeInsets()
        let extent = n.num("itemExtent")
        let item: (J) -> AnyView = { k in
            let v = Node(n: k, c: horizontal ? c.row() : c.col())
            if let e = extent { return AnyView(horizontal ? v.frame(width: e) : v.frame(height: e)) }
            return AnyView(v)
        }
        let rows = Array(kids.enumerated())
        if n.bool("noScroll") == true || n.bool("shrinkWrap") == true {
            if horizontal { HStack(spacing: 0) { ForEach(rows, id: \.offset) { _, k in item(k) } }.padding(pad) }
            else { VStack(spacing: 0) { ForEach(rows, id: \.offset) { _, k in item(k) } }.padding(pad) }
        } else if horizontal {
            ScrollView(.horizontal, showsIndicators: false) { LazyHStack(spacing: 0) { ForEach(rows, id: \.offset) { _, k in item(k) } }.padding(pad) }
        } else {
            ScrollView(.vertical, showsIndicators: false) { LazyVStack(spacing: 0) { ForEach(rows, id: \.offset) { _, k in item(k) } }.padding(pad) }
        }
    }
}

struct NGrid: View {
    let n: J
    let c: Ctx
    @State private var wide: CGFloat = 0
    var body: some View {
        let ms = n.num("mainSpacing") ?? 0, cs = n.num("crossSpacing") ?? 0
        let pad = edgeInsets(n.obj("padding")) ?? EdgeInsets()
        let room = max(0, wide - pad.leading - pad.trailing)
        let least = (n.num("maxExtent") ?? 120) * 0.75
        let count = max(1, n.int("columns") ?? Int((room + cs) / max(1, least + cs)))
        let cell = (room - cs * CGFloat(count - 1)) / CGFloat(count)
        let tall = cell / max(0.01, n.num("ratio") ?? 1)
        ScrollView(showsIndicators: false) {
            VStack(spacing: 0) {
                Color.clear.frame(maxWidth: .infinity).frame(height: 0).background(GeometryReader { g in
                    Color.clear.onAppear { wide = g.size.width }.onChange(of: g.size.width) { value in wide = value }
                })
                if cell > 0 {
                    LazyVGrid(columns: Array(repeating: GridItem(.fixed(cell), spacing: cs), count: count), spacing: ms) {
                        ForEach(Array((n.arr("children") ?? []).enumerated()), id: \.offset) { _, k in
                            Node(n: k, c: c.other()).frame(width: cell, height: tall, alignment: .topLeading)
                        }
                    }.padding(pad)
                }
            }
        }
    }
}

struct NPager: View {
    let n: J
    let c: Ctx
    var body: some View {
        let kids = n.arr("children") ?? []
        TabView(selection: Binding(get: { n.int("index") ?? 0 }, set: { p in if p != (n.int("index") ?? 0) { c.fire(n.str("onChanged"), p) } })) {
            ForEach(Array(kids.enumerated()), id: \.offset) { i, k in Node(n: k, c: c.other()).tag(i) }
        }.tabViewStyle(.page(indexDisplayMode: .never))
    }
}

struct NRefresh: View {
    let n: J
    let c: Ctx
    var body: some View {
        ScrollView { Node(n: n.obj("child"), c: c.other()) }
            .refreshable { c.fire(n.str("onRefresh")); try? await Task.sleep(nanoseconds: 600_000_000) }
    }
}

struct NGesture: View {
    let n: J
    let c: Ctx
    var body: some View {
        var v = AnyView(Node(n: n.obj("child"), c: c.other()).contentShape(Rectangle()))
        if n.str("onDoubleTap") != nil { v = AnyView(v.onTapGesture(count: 2) { c.fire(n.str("onDoubleTap")) }) }
        if n.str("onTap") != nil && !(n.str("onTapDown") != nil && n.str("onPanUpdate") != nil) { v = AnyView(v.onTapGesture { c.fire(n.str("onTap")) }) }
        if n.str("onLongPress") != nil { v = AnyView(v.onLongPressGesture { c.fire(n.str("onLongPress")) }) }
        if n.str("onMulti") != nil { v = AnyView(v.overlay(MultiTouch(n: n, c: c))) }
        let tracked = n.str("onTapDown") != nil && n.str("onPanUpdate") != nil
        if tracked {
            // a game stick / look area: UIKit touches report down, move and up (and several areas can be held at once),
            // without going through SwiftUI's gesture arbitration
            v = AnyView(v.overlay(TouchTrack(n: n, c: c)))
        } else if n.str("onTapDown") != nil {
            v = AnyView(TapDownWrapper(content: v, n: n, c: c))
        }
        if !tracked && (n.str("onPanStart") != nil || n.str("onPanUpdate") != nil || n.str("onPanEnd") != nil) {
            v = AnyView(v.gesture(DragGesture(minimumDistance: 1)
                .onChanged { g in
                    if g.translation == .zero || (abs(g.translation.width) < 2 && abs(g.translation.height) < 2) { c.fire(n.str("onPanStart"), "\(g.startLocation.x),\(g.startLocation.y)") }
                    c.fire(n.str("onPanUpdate"), "\(g.location.x),\(g.location.y)")
                }
                .onEnded { _ in c.fire(n.str("onPanEnd")) }))
        }
        if n.str("onHDrag") != nil || n.str("onHDragEnd") != nil || n.str("onVDrag") != nil || n.str("onVDragEnd") != nil {
            v = AnyView(HDragWrapper(content: v, n: n, c: c))
        }
        if n.str("onRect") != nil { v = AnyView(v.background(RectReport(n: n, c: c))) }
        return v
    }
}

// every finger on screen, reported as "id,down|move|up,x,y" (a game with a move stick and a look area)
final class MultiTouchView: UIView {
    var send: ((String) -> Void)?          // down / up: handled and drawn at once
    var sendQuiet: ((String) -> Void)?     // moves: handed over without drawing, at most once per screen refresh
    private var ids: [UITouch: Int] = [:]
    private var nextId = 1
    private var pending: [Int: String] = [:]
    private var link: CADisplayLink?
    override init(frame: CGRect) {
        super.init(frame: frame)
        backgroundColor = .clear
        isMultipleTouchEnabled = true
    }
    required init?(coder: NSCoder) { fatalError("not used") }
    override func didMoveToWindow() {
        super.didMoveToWindow()
        link?.invalidate()
        link = nil
        if window == nil {
            // removed while fingers are down: tell the game they are lifted so no control stays held
            flush()
            for (_, id) in ids { send?("\(id),up,0,0") }
            ids.removeAll()
        }
        if window != nil {
            let l = CADisplayLink(target: MultiTouchProxy(self), selector: #selector(MultiTouchProxy.tick))
            l.add(to: .main, forMode: .common)
            link = l
        }
    }
    deinit { link?.invalidate() }
    fileprivate func flush() {
        if pending.isEmpty { return }
        let items = pending.sorted { $0.key < $1.key }.map { $0.value }
        pending.removeAll()
        for s in items { (sendQuiet ?? send)?(s) }
    }
    private func text(_ id: Int, _ phase: String, _ t: UITouch) -> String {
        let p = t.location(in: self)
        return "\(id),\(phase),\(p.x),\(p.y)"
    }
    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        flush()
        for t in touches { ids[t] = nextId; send?(text(nextId, "down", t)); nextId += 1 }
    }
    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        for t in touches { if let id = ids[t] { pending[id] = text(id, "move", t) } }   // keep only the newest position per finger
    }
    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        flush()
        for t in touches { if let id = ids[t] { send?(text(id, "up", t)); ids[t] = nil } }
    }
    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        flush()
        for t in touches { if let id = ids[t] { send?(text(id, "up", t)); ids[t] = nil } }
    }
}

private final class MultiTouchProxy: NSObject {
    weak var view: MultiTouchView?
    init(_ v: MultiTouchView) { view = v }
    @objc func tick() { view?.flush() }
}

struct MultiTouch: UIViewRepresentable {
    let n: J
    let c: Ctx
    func makeUIView(context: Context) -> MultiTouchView { MultiTouchView() }
    func updateUIView(_ v: MultiTouchView, context: Context) {
        let n = self.n, c = self.c
        v.send = { s in c.fire(n.str("onMulti"), s) }
        v.sendQuiet = { s in if let id = n.str("onMulti") { c.host.dispatchQuiet("\(id):\(s)") } }
    }
}

final class TouchTrackView: UIView {
    var onDown: ((CGPoint) -> Void)?
    var onMove: ((CGPoint) -> Void)?
    var onUp: (() -> Void)?
    private var active: UITouch?
    override init(frame: CGRect) {
        super.init(frame: frame)
        backgroundColor = .clear
        isMultipleTouchEnabled = false
    }
    required init?(coder: NSCoder) { fatalError("not used") }
    override func touchesBegan(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard active == nil, let t = touches.first else { return }
        active = t
        onDown?(t.location(in: self))
    }
    override func touchesMoved(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let a = active, touches.contains(a) else { return }
        onMove?(a.location(in: self))
    }
    override func touchesEnded(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let a = active, touches.contains(a) else { return }
        active = nil
        onUp?()
    }
    override func touchesCancelled(_ touches: Set<UITouch>, with event: UIEvent?) {
        guard let a = active, touches.contains(a) else { return }
        active = nil
        onUp?()
    }
}

struct TouchTrack: UIViewRepresentable {
    let n: J
    let c: Ctx
    func makeUIView(context: Context) -> TouchTrackView { TouchTrackView() }
    func updateUIView(_ v: TouchTrackView, context: Context) {
        let n = self.n, c = self.c
        v.onDown = { p in c.fire(n.str("onTapDown"), "\(p.x),\(p.y)") }
        v.onMove = { p in c.fire(n.str("onPanUpdate"), "\(p.x),\(p.y)") }
        v.onUp = { if n.str("onPanEnd") != nil { c.fire(n.str("onPanEnd")) } else { c.fire(n.str("onTap")) } }
    }
}

struct TapDownWrapper: View {
    let content: AnyView
    let n: J
    let c: Ctx
    @State private var down = false
    var body: some View {
        content.simultaneousGesture(DragGesture(minimumDistance: 0)
            .onChanged { g in
                if !down { down = true; c.fire(n.str("onTapDown"), "\(g.startLocation.x),\(g.startLocation.y)") }
            }
            .onEnded { _ in down = false })
    }
}

struct HDragWrapper: View {
    let content: AnyView
    let n: J
    let c: Ctx
    @State private var last: CGSize = .zero
    var body: some View {
        content.gesture(DragGesture(minimumDistance: 4)
            .onChanged { g in
                let dx = g.translation.width - last.width, dy = g.translation.height - last.height
                last = g.translation
                if abs(g.translation.width) >= abs(g.translation.height) { if n.str("onHDrag") != nil { c.fire(n.str("onHDrag"), dx) } }
                else if n.str("onVDrag") != nil { c.fire(n.str("onVDrag"), dy) }
            }
            .onEnded { g in
                last = .zero
                if abs(g.translation.width) >= abs(g.translation.height) { c.fire(n.str("onHDragEnd")) } else { c.fire(n.str("onVDragEnd")) }
            })
    }
}

struct NDismissible: View {
    let n: J
    let c: Ctx
    @State private var dx: CGFloat = 0
    var body: some View {
        GeometryReader { g in
            ZStack {
                if let bg = n.obj("background") { Node(n: bg, c: c.other()) } else { Color.red }
                Node(n: n.obj("child"), c: c.other()).frame(width: g.size.width).background(Color(UIColor.systemBackground)).offset(x: dx)
                    .gesture(DragGesture().onChanged { dx = $0.translation.width }
                        .onEnded { v in
                            if abs(dx) > g.size.width * 0.4 { c.fire(n.str("onDismissed"), dx > 0 ? "startToEnd" : "endToStart") }
                            withAnimation { dx = 0 }
                        })
            }
        }.fixedSize(horizontal: false, vertical: true)
    }
}

struct NCanvas: View {
    let n: J
    var body: some View {
        let w = n.num("width") ?? 100, h = n.num("height") ?? 100
        Canvas { ctx, _ in
            for o in n.arr("ops") ?? [] { draw(o, &ctx) }
        }.frame(width: w, height: h)
    }
    private func draw(_ o: J, _ ctx: inout GraphicsContext) {
        let p = o.obj("paint")
        let col = Theme.color(p?.str("color")) ?? .black
        let stroke = p?.str("style") == "stroke"
        let sw = p?.num("width") ?? 1
        func v(_ k: String) -> CGFloat { o.num(k) ?? 0 }
        func paint(_ path: Path) {
            if stroke { ctx.stroke(path, with: .color(col), style: StrokeStyle(lineWidth: sw, lineCap: p?.str("cap") == "round" ? .round : .butt)) }
            else { ctx.fill(path, with: .color(col)) }
        }
        switch o.str("op") ?? "" {
        case "line":
            var path = Path(); path.move(to: CGPoint(x: v("x1"), y: v("y1"))); path.addLine(to: CGPoint(x: v("x2"), y: v("y2")))
            ctx.stroke(path, with: .color(col), style: StrokeStyle(lineWidth: sw, lineCap: p?.str("cap") == "round" ? .round : .butt))
        case "rect": paint(Path(CGRect(x: v("x"), y: v("y"), width: v("w"), height: v("h"))))
        case "rrect":
            let r = o.obj("radius")?.num("tl") ?? 0
            paint(Path(roundedRect: CGRect(x: v("x"), y: v("y"), width: v("w"), height: v("h")), cornerRadius: r))
        case "circle": paint(Path(ellipseIn: CGRect(x: v("x") - v("r"), y: v("y") - v("r"), width: v("r") * 2, height: v("r") * 2)))
        case "oval": paint(Path(ellipseIn: CGRect(x: v("x"), y: v("y"), width: v("w"), height: v("h"))))
        case "path":
            var path = Path()
            func pt(_ a: [Any], _ i: Int) -> CGFloat {
                if i < a.count, let d = a[i] as? Double { return CGFloat(d) }
                if i < a.count, let n = a[i] as? NSNumber { return CGFloat(truncating: n) }
                return 0
            }
            for cmd in (o["cmds"] as? [[Any]]) ?? [] {
                switch cmd.first as? String ?? "" {
                case "M": path.move(to: CGPoint(x: pt(cmd, 1), y: pt(cmd, 2)))
                case "L": path.addLine(to: CGPoint(x: pt(cmd, 1), y: pt(cmd, 2)))
                case "Q": path.addQuadCurve(to: CGPoint(x: pt(cmd, 3), y: pt(cmd, 4)), control: CGPoint(x: pt(cmd, 1), y: pt(cmd, 2)))
                case "C": path.addCurve(to: CGPoint(x: pt(cmd, 5), y: pt(cmd, 6)), control1: CGPoint(x: pt(cmd, 1), y: pt(cmd, 2)), control2: CGPoint(x: pt(cmd, 3), y: pt(cmd, 4)))
                case "Z": path.closeSubpath()
                default: break
                }
            }
            paint(path)
        case "arc":
            var path = Path()
            let rect = CGRect(x: v("x"), y: v("y"), width: v("w"), height: v("h"))
            let cx = rect.midX, cy = rect.midY
            let start = Double(v("start")), sweep = Double(v("sweep"))
            if o.bool("center") == true { path.move(to: CGPoint(x: cx, y: cy)) }
            let steps = 48
            for i in 0...steps {
                let a = start + sweep * Double(i) / Double(steps)
                let pnt = CGPoint(x: cx + rect.width / 2 * CGFloat(cos(a)), y: cy + rect.height / 2 * CGFloat(sin(a)))
                if i == 0 && o.bool("center") != true { path.move(to: pnt) } else { path.addLine(to: pnt) }
            }
            if o.bool("center") == true { path.closeSubpath() }
            paint(path)
        case "text":
            let st = o.obj("style")
            let tcol = Theme.color(st?.str("color")) ?? col
            let wt = st?.num("weight") ?? 400
            let weight: Font.Weight = wt >= 800 ? .heavy : (wt >= 700 ? .bold : (wt >= 600 ? .semibold : (wt >= 500 ? .medium : .regular)))
            ctx.draw(Text(o.str("text") ?? "").font(.system(size: st?.num("size") ?? o.num("size") ?? 14, weight: weight)).foregroundColor(tcol), at: CGPoint(x: v("x"), y: v("y")), anchor: (o.str("align") == "center" ? UnitPoint(x: 0.5, y: 0) : (o.str("align") == "right" ? UnitPoint(x: 1, y: 0) : .topLeading)))
        default: break
        }
    }
}

struct NButton: View {
    let n: J
    let c: Ctx
    @Environment(\.dragonTheme) private var theme
    var body: some View {
        let variant = n.str("variant") ?? "text"
        let enabled = n.bool("enabled") ?? true
        let fg = Theme.color(n.str("fg")), bg = Theme.color(n.str("bg"))
        let action = { c.fire(n.str("onPressed")) }
        let label = HStack(spacing: 8) {
            Node(n: n.obj("child"), c: c.row())
            if n.obj("label") != nil { Node(n: n.obj("label"), c: c.row()) }
        }
        Group {
            switch variant {
            case "filled", "elevated", "fab", "fabSmall", "fabLarge", "fabExtended":
                let isFab = variant.hasPrefix("fab")
                Button(action: action) { label.padding(.horizontal, isFab ? 16 : 20).padding(.vertical, isFab ? 16 : 10) }
                    .foregroundColor(fg ?? Theme.color(Theme.scheme(theme)?.str("onPrimary")) ?? .white)
                    .background(bg ?? Theme.primary(theme))
                    .clipShape(isFab ? AnyShape(RoundedRectangle(cornerRadius: 16)) : AnyShape(Capsule()))
                    .shadow(radius: isFab || variant == "elevated" ? 4 : 0, y: 2)
            case "tonal":
                Button(action: action) { label.padding(.horizontal, 20).padding(.vertical, 10) }
                    .foregroundColor(fg ?? .primary).background(bg ?? Color.accentColor.opacity(0.18)).clipShape(Capsule())
            case "outlined":
                Button(action: action) { label.padding(.horizontal, 20).padding(.vertical, 10) }
                    .foregroundColor(fg ?? .accentColor)
                    .overlay(Capsule().stroke(Theme.color(n.str("borderColor")) ?? Color.gray.opacity(0.6), lineWidth: n.num("borderWidth") ?? 1))
            case "icon", "iconFilled", "iconTonal", "iconOutlined":
                Button(action: action) { label.padding(8) }.foregroundColor(fg ?? .primary)
            default:
                Button(action: action) { label.padding(.horizontal, 12).padding(.vertical, 8) }.foregroundColor(fg ?? .accentColor)
            }
        }
        .buttonStyle(.plain)
        .modifier(SpokenLabel(text: n.str("spoken")))
        .frame(width: isFill(n.num("width")) ? nil : n.num("width"), height: n.num("height"))
        .frame(maxWidth: isFill(n.num("width")) ? .infinity : nil)
        .disabled(!enabled).opacity(enabled ? 1 : 0.4)
    }
}

struct AnyShape: Shape {
    private let make: (CGRect) -> Path
    init<S: Shape>(_ s: S) { make = { s.path(in: $0) } }
    func path(in rect: CGRect) -> Path { make(rect) }
}

struct NCheckbox: View {
    let n: J
    let c: Ctx
    var body: some View {
        let on = n.bool("value") ?? false
        Button { c.fire(n.str("onChanged"), on ? "false" : "true") } label: {
            Image(systemName: on ? "checkmark.square.fill" : "square").foregroundColor(Theme.color(n.str("color")) ?? .accentColor).font(.system(size: 22))
        }.buttonStyle(.plain).disabled(!(n.bool("enabled") ?? true))
    }
}

struct NSlider: View {
    let n: J
    let c: Ctx
    @State private var local: Double? = nil
    var body: some View {
        let lo = Double(n.num("min") ?? 0), hi = Double(n.num("max") ?? 1)
        let value = local ?? Double(n.num("value") ?? CGFloat(lo))
        Slider(value: Binding(get: { value }, set: { local = $0; c.fire(n.str("onChanged"), $0) }), in: lo...hi,
               step: (n.int("divisions") ?? 0) > 1 ? (hi - lo) / Double(n.int("divisions")!) : 0.0001,
               onEditingChanged: { editing in if !editing { c.fire(n.str("onChangeEnd")); local = nil } })
            .disabled(!(n.bool("enabled") ?? true))
    }
}

struct NProgress: View {
    let n: J
    var body: some View {
        let tint = Theme.color(n.str("color"))
        if let v = n.num("value") {
            if n.str("kind") == "linear" { ProgressView(value: Double(min(max(v, 0), 1))).tint(tint) }
            else { ProgressView(value: Double(min(max(v, 0), 1))).progressViewStyle(.circular).tint(tint) }
        } else {
            if n.str("kind") == "linear" { ProgressView().progressViewStyle(.linear).tint(tint) } else { ProgressView().tint(tint) }
        }
    }
}

struct NDropdown: View {
    let n: J
    let c: Ctx
    var body: some View {
        let items = n.arr("items") ?? []
        let sel = n.int("selected") ?? -1
        Menu {
            ForEach(Array(items.enumerated()), id: \.offset) { i, it in
                Button { c.fire(n.str("onChanged"), i) } label: { Node(n: it.obj("label"), c: c.row()) }.disabled(!(it.bool("enabled") ?? true))
            }
        } label: {
            HStack { if sel >= 0 && sel < items.count { Node(n: items[sel].obj("label"), c: c.row()) } else { Node(n: n.obj("hint"), c: c.row()) }
                Spacer(minLength: 0); Image(systemName: "chevron.down").font(.system(size: 12)) }
                .padding(.horizontal, 12).padding(.vertical, 10)
                .overlay(RoundedRectangle(cornerRadius: 4).stroke(Color.gray.opacity(0.6)))
                .frame(maxWidth: n.bool("expanded") == true ? .infinity : nil)
        }.disabled(!(n.bool("enabled") ?? true))
    }
}

struct NPopupMenu: View {
    let n: J
    let c: Ctx
    var body: some View {
        Menu {
            ForEach(Array((n.arr("items") ?? []).enumerated()), id: \.offset) { i, it in
                if it.bool("divider") == true { Divider() }
                else { Button { c.fire(n.str("onSelected"), i) } label: { Node(n: it.obj("label"), c: c.row()) }.disabled(!(it.bool("enabled") ?? true)) }
            }
        } label: { Node(n: n.obj("child"), c: c.row()) }
    }
}

struct NTextField: View {
    let n: J
    let c: Ctx
    @State private var text = ""
    @State private var synced = ""
    @FocusState private var focused: Bool
    var body: some View {
        let server = n.str("value") ?? ""
        let multi = (n.int("maxLines") ?? 1) != 1 || n.str("keyboard") == "multiline"
        let binding = Binding<String>(get: { text }, set: { nv in
            var v = nv
            if let ml = n.int("maxLength"), v.count > ml { v = String(v.prefix(ml)) }
            if v != text { text = v; c.fire(n.str("onChanged"), v) }
        })
        VStack(alignment: .leading, spacing: 4) {
            if let l = n.str("label") { Text(l).font(.caption).foregroundColor(.secondary) }
            HStack {
                if n.obj("prefix") != nil { Node(n: n.obj("prefix"), c: c.row()) }
                Group {
                    if n.bool("obscure") == true { SecureField(n.str("hint") ?? "", text: binding) }
                    else if multi { TextField(n.str("hint") ?? "", text: binding, axis: .vertical).lineLimit((n.int("minLines") ?? 1)...(n.int("maxLines") ?? 5)) }
                    else { TextField(n.str("hint") ?? "", text: binding) }
                }
                .focused($focused)
                .keyboardType(keyboard(n.str("keyboard")))
                .textInputAutocapitalization(cap(n.str("capitalization")))
                .submitLabel(submit(n.str("action")))
                .onSubmit { c.fire(n.str("onSubmitted")) }
                .disabled(!(n.bool("enabled") ?? true) || (n.bool("readOnly") ?? false))
                if n.obj("suffix") != nil { Node(n: n.obj("suffix"), c: c.row()) }
            }
            .padding(.horizontal, 12).padding(.vertical, 10)
            .overlay(RoundedRectangle(cornerRadius: 4).stroke(n.str("error") != nil ? Color.red : Color.gray.opacity(0.6)))
            if let e = n.str("error") { Text(e).font(.caption).foregroundColor(.red) }
            else if let h = n.str("helper") { Text(h).font(.caption).foregroundColor(.secondary) }
        }
        .onAppear { text = server; synced = server; if n.bool("autofocus") == true { focused = true } }
        .onChange(of: server) { s in if s != text { text = s } }
        .onTapGesture { c.fire(n.str("onTap")) }
    }
    private func keyboard(_ k: String?) -> UIKeyboardType {
        switch k { case "number": return .numberPad; case "email": return .emailAddress; case "phone": return .phonePad; case "url": return .URL; default: return .default }
    }
    private func cap(_ s: String?) -> TextInputAutocapitalization {
        switch s { case "words": return .words; case "sentences": return .sentences; case "characters": return .characters; default: return .never }
    }
    private func submit(_ s: String?) -> SubmitLabel {
        switch s { case "next": return .next; case "search": return .search; case "send": return .send; case "go": return .go; default: return .done }
    }
}

struct NScaffold: View {
    let n: J
    let c: Ctx
    @ObservedObject private var host: DragonHost
    init(n: J, c: Ctx) { self.n = n; self.c = c; self.host = c.host }
    var body: some View {
        let bg = Theme.color(n.str("bg")) ?? Color(UIColor.systemBackground)
        let hasBar = n.obj("appBar") != nil, hasNav = n.obj("bottomNav") != nil
        var inner = c.other()
        inner.topInset = hasBar ? 0 : c.topInset
        inner.bottomInset = hasNav ? 0 : c.bottomInset
        return ZStack {
            bg.ignoresSafeArea()
            VStack(spacing: 0) {
                if hasBar { Node(n: n.obj("appBar"), c: c) }
                ZStack {
                    Node(n: n.obj("body"), c: inner).frame(maxWidth: .infinity, maxHeight: .infinity)
                    if let fab = n.obj("fab") {
                        let a: Alignment = n.str("fabLocation") == "center" ? .bottom : (n.str("fabLocation") == "start" ? .bottomLeading : .bottomTrailing)
                        Node(n: fab, c: inner).padding(16).frame(maxWidth: .infinity, maxHeight: .infinity, alignment: a)
                    }
                    if let sheet = n.obj("bottomSheet") { VStack { Spacer(); Node(n: sheet, c: inner) } }
                }
                if hasNav { Node(n: n.obj("bottomNav"), c: c).padding(.bottom, c.bottomInset) }
            }
            ForEach(["start", "end"], id: \.self) { side in
                if let d = side == "start" ? n.obj("drawer") : n.obj("endDrawer") {
                    let open = host.drawers[side] == true
                    Color.black.opacity(open ? 0.4 : 0).ignoresSafeArea().allowsHitTesting(open)
                        .onTapGesture { c.host.drawers[side] = false }
                    HStack(spacing: 0) {
                        if side == "end" { Spacer(minLength: 0) }
                        ScrollView { Node(n: d, c: { var x = c.col(); x.closeSide = side; return x }()).padding(.top, c.topInset) }
                            .frame(width: min(304, UIScreen.main.bounds.width * 0.85))
                            .background(Color(UIColor.systemBackground))
                        if side == "start" { Spacer(minLength: 0) }
                    }
                    .offset(x: open ? 0 : (side == "start" ? -320 : 320))
                    .allowsHitTesting(open)
                }
            }
        }
        .animation(.easeInOut(duration: 0.22), value: host.drawers)
    }
}

struct NAppBar: View {
    let n: J
    let c: Ctx
    var body: some View {
        let bg = Theme.color(n.str("bg")) ?? Color(UIColor.secondarySystemBackground)
        let fg = Theme.color(n.str("fg")) ?? .primary
        VStack(spacing: 0) {
            Spacer().frame(height: c.topInset)
            HStack(spacing: 0) {
                if let l = n.obj("leading") { Node(n: l, c: c.row()).padding(.horizontal, 4) }
                else if n.str("autoLeading") == "menu" {
                    Button { c.host.drawers["start"] = true } label: { MIcon(name: "menu", size: 24, tint: fg, label: "Open menu").padding(12) }
                } else if n.str("autoLeading") == "back" {
                    Button { c.fire(n.str("onBack")) } label: { MIcon(name: "arrow_back", size: 24, tint: fg, label: "Back").padding(12) }
                } else { Spacer().frame(width: 16) }
                Node(n: n.obj("title"), c: c.row())
                    .environment(\.dragonTextSize, 22)
                    .frame(maxWidth: .infinity, alignment: n.bool("centerTitle") == true ? .center : .leading)
                ForEach(Array((n.arr("actions") ?? []).enumerated()), id: \.offset) { _, a in Node(n: a, c: c.row()) }
            }
            .frame(height: n.num("height") ?? 56).padding(.horizontal, 4)
            if let b = n.obj("bottom") { Node(n: b, c: c.col()) }
        }
        .foregroundColor(fg).background(bg.ignoresSafeArea(edges: .top))
        .shadow(color: .black.opacity((n.num("elevation") ?? 0) > 0 ? 0.2 : 0), radius: n.num("elevation") ?? 0, y: 1)
    }
}

struct NNavBar: View {
    let n: J
    let c: Ctx
    var body: some View {
        let items = n.arr("items") ?? []
        let selected = n.int("selected") ?? 0
        HStack {
            ForEach(Array(items.enumerated()), id: \.offset) { i, it in
                let sel = i == selected
                Button { c.fire(n.str("onChanged"), i) } label: {
                    VStack(spacing: 2) {
                        MIcon(name: (sel ? it.str("activeIcon") : nil) ?? it.str("icon") ?? "circle", size: 24, tint: sel ? .accentColor : .secondary)
                        Text(it.str("label") ?? "").font(.system(size: 11)).foregroundColor(sel ? .accentColor : .secondary)
                    }.frame(maxWidth: .infinity)
                }.buttonStyle(.plain)
            }
        }
        .padding(.vertical, 8)
        .background(Theme.color(n.str("bg")) ?? Color(UIColor.secondarySystemBackground))
    }
}

struct NTabBar: View {
    let n: J
    let c: Ctx
    var body: some View {
        let labels = n.arr("labels") ?? []
        let selected = n.int("selected") ?? 0
        let row = HStack(spacing: 0) {
            ForEach(Array(labels.enumerated()), id: \.offset) { i, t in
                Button { c.fire(n.str("onChanged"), i) } label: {
                    VStack(spacing: 4) {
                        HStack(spacing: 4) {
                            if let ic = t.str("icon") { MIcon(name: ic, size: 20, tint: nil) }
                            if let tx = t.str("text") { Text(tx).font(.system(size: 14, weight: .medium)) }
                        }
                        Rectangle().fill(i == selected ? Color.accentColor : Color.clear).frame(height: 2)
                    }
                    .padding(.horizontal, 16).padding(.top, 10)
                    .frame(maxWidth: n.bool("scrollable") == true ? nil : .infinity)
                    .foregroundColor(i == selected ? .accentColor : .secondary)
                }.buttonStyle(.plain)
            }
        }
        if n.bool("scrollable") == true { ScrollView(.horizontal, showsIndicators: false) { row } } else { row }
    }
}

// MARK: - codeEditor
// A UITextView (caret, selection, IME, clipboard are the system's) whose text is coloured in place from the app's spans
// (per line: [length, "#AARRGGBB", bold, italic]); a line-number gutter and an active-line band are drawn inside it.
// Offsets sent to the app ("start,end") are UTF-16 units, as in the other renderers.
struct NCodeEditor: View {
    let n: J
    let c: Ctx
    var body: some View {
        CodeTextView(n: n, c: c)
            .background(Theme.color(n.str("bg")) ?? Color.clear)
    }
}

private final class GutterView: UIView {
    var numberFont = UIFont.monospacedSystemFont(ofSize: 12, weight: .regular)
    var normal = UIColor.gray
    var active = UIColor.white
    weak var textView: UITextView?
    override init(frame: CGRect) { super.init(frame: frame); isOpaque = false; backgroundColor = .clear; isUserInteractionEnabled = false }
    required init?(coder: NSCoder) { fatalError("init(coder:)") }
    override func draw(_ rect: CGRect) {
        guard let tv = textView else { return }
        let lm = tv.layoutManager
        let text = tv.text as NSString
        let caret = tv.selectedRange.location
        let top = tv.textContainerInset.top
        var start = 0
        var number = 1
        while true {
            var end = text.length
            var hasNext = false
            let nl = text.range(of: "\n", options: [], range: NSRange(location: start, length: text.length - start))
            if nl.location != NSNotFound { end = nl.location; hasNext = true }
            var r = CGRect.zero
            if start >= text.length {
                r = text.length == 0 ? CGRect(x: 0, y: 0, width: 1, height: numberFont.lineHeight) : lm.extraLineFragmentRect
            } else {
                r = lm.lineFragmentRect(forGlyphAt: lm.glyphIndexForCharacter(at: start), effectiveRange: nil)
            }
            let y = r.origin.y + top
            if y + r.height >= rect.minY && y <= rect.maxY {
                let isActive = caret >= start && caret <= end
                let label = String(number) as NSString
                let attrs: [NSAttributedString.Key: Any] = [.font: numberFont, .foregroundColor: isActive ? active : normal]
                let sz = label.size(withAttributes: attrs)
                label.draw(at: CGPoint(x: bounds.width - sz.width - 10, y: y + (r.height - sz.height) / 2), withAttributes: attrs)
            }
            if y > rect.maxY { break }
            if !hasNext { break }
            start = end + 1
            number += 1
        }
    }
}

// Hardware keyboard: Cmd+S save, Cmd+Z undo, Cmd+Shift+Z / Cmd+Y redo, Cmd+Return run, Cmd+/ comment.
private final class CodeUITextView: UITextView {
    var shortcut: ((String) -> Void)?
    override var keyCommands: [UIKeyCommand]? {
        func cmd(_ input: String, _ mods: UIKeyModifierFlags, _ name: String) -> UIKeyCommand {
            let k = UIKeyCommand(input: input, modifierFlags: mods, action: #selector(fire(_:)))
            k.discoverabilityTitle = name
            return k
        }
        return [cmd("s", .command, "save"), cmd("z", .command, "undo"), cmd("z", [.command, .shift], "redo"), cmd("y", .command, "redo"),
                cmd("\r", .command, "run"), cmd("/", .command, "comment")]
    }
    @objc private func fire(_ k: UIKeyCommand) { shortcut?(k.discoverabilityTitle ?? "") }
}

private struct CodeTextView: UIViewRepresentable {
    let n: J
    let c: Ctx

    func makeCoordinator() -> Coord { Coord() }

    final class Coord: NSObject, UITextViewDelegate {
        var n: J = [:]
        var c: Ctx!
        var applying = false
        var lastSent = ""
        var lastValue = ""
        var tab = 4
        weak var gutter: GutterView?
        weak var band: UIView?
        var bandOn = false
        var baseFont = UIFont.monospacedSystemFont(ofSize: 14, weight: .regular)
        var baseColor = UIColor.white
        var spans: [Any] = []

        func textViewDidChange(_ tv: UITextView) {
            if applying { return }
            lastValue = tv.text
            recolour(tv)
            // one event carries the caret and the text: handler ids change after every frame, so a second event would be stale
            let r = tv.selectedRange
            let sel = "\(r.location),\(r.location + r.length)"
            lastSent = sel
            c.fire(n.str("onChanged"), sel + "\n" + tv.text)
            refreshDecor(tv)
        }
        func textViewDidChangeSelection(_ tv: UITextView) {
            if applying { return }
            if tv.text != lastValue { return }   // typing: the text event carries the caret
            report(tv)
            refreshDecor(tv)
        }
        func report(_ tv: UITextView) {
            guard let id = n.str("onCursor") else { return }
            let r = tv.selectedRange
            let v = "\(r.location),\(r.location + r.length)"
            if v == lastSent { return }
            lastSent = v
            c.fire(id, v)
        }
        func refreshDecor(_ tv: UITextView) {
            gutter?.setNeedsDisplay()
            guard let band = band else { return }
            if !bandOn { band.isHidden = true; return }
            let r = tv.selectedRange
            if r.length > 0 { band.isHidden = true; return }
            let text = tv.text as NSString
            let lm = tv.layoutManager
            var rect = CGRect.zero
            if r.location >= text.length {
                rect = text.length > 0 && text.character(at: text.length - 1) != 10
                    ? lm.lineFragmentRect(forGlyphAt: lm.glyphIndexForCharacter(at: text.length - 1), effectiveRange: nil)
                    : (text.length == 0 ? CGRect(x: 0, y: 0, width: 1, height: baseFont.lineHeight) : lm.extraLineFragmentRect)
            } else {
                rect = lm.lineFragmentRect(forGlyphAt: lm.glyphIndexForCharacter(at: r.location), effectiveRange: nil)
            }
            band.frame = CGRect(x: 0, y: rect.origin.y + tv.textContainerInset.top, width: max(tv.contentSize.width, tv.bounds.width), height: rect.height)
            band.isHidden = false
        }

        // Apply the app's colours to the text storage (no change to the text or the selection).
        func recolour(_ tv: UITextView) {
            let storage = tv.textStorage
            let full = NSRange(location: 0, length: storage.length)
            storage.beginEditing()
            storage.setAttributes([.font: baseFont, .foregroundColor: baseColor], range: full)
            let text = storage.string as NSString
            var lineStart = 0
            var i = 0
            while lineStart <= text.length {
                var lineEnd = text.length
                var next = text.length + 1
                let nl = text.range(of: "\n", options: [], range: NSRange(location: lineStart, length: text.length - lineStart))
                if nl.location != NSNotFound { lineEnd = nl.location; next = nl.location + 1 }
                if i < spans.count, let line = spans[i] as? [Any], !line.isEmpty {
                    let lineText = text.substring(with: NSRange(location: lineStart, length: lineEnd - lineStart))
                    let scalars = Array(lineText.unicodeScalars)
                    var total = 0
                    for q in line { if let a = q as? [Any], let l = (a.first as? NSNumber)?.intValue { total += l } }
                    if total == scalars.count {
                        var at = 0
                        var u16 = lineStart
                        for q in line {
                            guard let a = q as? [Any], let l = (a.first as? NSNumber)?.intValue else { continue }
                            var width = 0
                            for k in at..<(at + l) { width += String(scalars[k]).utf16.count }
                            at += l
                            let range = NSRange(location: u16, length: width)
                            u16 += width
                            if width == 0 { continue }
                            var attrs: [NSAttributedString.Key: Any] = [:]
                            if a.count > 1, let cs = a[1] as? String, let col = Theme.color(cs) { attrs[.foregroundColor] = UIColor(col) }
                            if a.count > 2, (a[2] as? NSNumber)?.boolValue == true { attrs[.font] = UIFont.monospacedSystemFont(ofSize: baseFont.pointSize, weight: .bold) }
                            if a.count > 3, (a[3] as? NSNumber)?.boolValue == true { attrs[.obliqueness] = 0.2 }
                            storage.addAttributes(attrs, range: range)
                        }
                    }
                }
                i += 1
                if next > text.length { break }
                lineStart = next
            }
            storage.endEditing()
        }

        // Enter keeps the indent; one level more after an opening bracket or colon.
        func textView(_ tv: UITextView, shouldChangeTextIn range: NSRange, replacementText t: String) -> Bool {
            if n.bool("readOnly") == true { return false }
            guard t == "\n" else { return true }
            let text = tv.text as NSString
            let ls = text.lineRange(for: NSRange(location: range.location, length: 0)).location
            let before = text.substring(with: NSRange(location: ls, length: range.location - ls))
            let lead = String(before.prefix(while: { $0 == " " || $0 == "\t" }))
            let trimmed = before.trimmingCharacters(in: .whitespaces)
            let prev = trimmed.last
            let nextCh: Character? = range.location + range.length < text.length ? Character(text.substring(with: NSRange(location: range.location + range.length, length: 1))) : nil
            let opens = prev == "{" || prev == "[" || prev == "(" || prev == ":"
            let closes = (prev == "{" && nextCh == "}") || (prev == "[" && nextCh == "]") || (prev == "(" && nextCh == ")")
            let pad = String(repeating: " ", count: tab)
            let ins = closes ? "\n" + lead + pad + "\n" + lead : "\n" + lead + (opens ? pad : "")
            let caret = closes ? range.location + 1 + lead.utf16.count + tab : range.location + ins.utf16.count
            tv.textStorage.replaceCharacters(in: range, with: ins)
            tv.selectedRange = NSRange(location: caret, length: 0)
            textViewDidChange(tv)
            return false
        }
    }

    func makeUIView(context: Context) -> UITextView {
        let tv = CodeUITextView()
        tv.shortcut = { [weak coordinator = context.coordinator] name in
            guard let co = coordinator else { return }
            co.c.fire(co.n.str("onShortcut"), name)
        }
        tv.delegate = context.coordinator
        tv.autocorrectionType = .no
        tv.autocapitalizationType = .none
        tv.smartDashesType = .no
        tv.smartQuotesType = .no
        tv.smartInsertDeleteType = .no
        tv.spellCheckingType = .no
        tv.keyboardType = .asciiCapable
        tv.backgroundColor = .clear
        tv.alwaysBounceVertical = true
        tv.alwaysBounceHorizontal = true
        tv.textContainer.widthTracksTextView = false
        tv.textContainer.size = CGSize(width: 100000, height: CGFloat.greatestFiniteMagnitude)
        tv.textContainer.lineBreakMode = .byClipping
        tv.textContainer.lineFragmentPadding = 0
        let band = UIView()
        band.isUserInteractionEnabled = false
        band.isHidden = true
        tv.insertSubview(band, at: 0)
        let g = GutterView(frame: .zero)
        g.textView = tv
        tv.addSubview(g)
        context.coordinator.band = band
        context.coordinator.gutter = g
        return tv
    }

    func updateUIView(_ tv: UITextView, context: Context) {
        let co = context.coordinator
        co.n = n
        co.c = c
        let st = n.obj("style")
        let size = st?.num("size") ?? 14
        co.tab = n.int("tabSize") ?? 4
        co.baseFont = UIFont.monospacedSystemFont(ofSize: size, weight: .regular)
        co.baseColor = Theme.color(n.str("textColor")).map { UIColor($0) } ?? UIColor.label
        co.spans = (n["spans"] as? [Any]) ?? []
        let caretCol = Theme.color(n.str("caretColor")).map { UIColor($0) } ?? co.baseColor
        tv.tintColor = caretCol
        tv.isEditable = !(n.bool("readOnly") ?? false)
        tv.typingAttributes = [.font: co.baseFont, .foregroundColor: co.baseColor]
        let showGutter = n.bool("gutter") ?? true
        let gw: CGFloat = showGutter ? CGFloat(String(max(1, (n.str("value") ?? "").split(separator: "\n", omittingEmptySubsequences: false).count)).count) * size * 0.62 + 24 : 0
        tv.textContainerInset = UIEdgeInsets(top: 8, left: gw + 8, bottom: 40, right: 40)
        if let g = co.gutter {
            g.numberFont = UIFont.monospacedSystemFont(ofSize: size, weight: .regular)
            g.normal = Theme.color(n.str("gutterColor")).map { UIColor($0) } ?? UIColor.gray
            g.active = caretCol
            g.isHidden = !showGutter
            g.frame = CGRect(x: 0, y: 0, width: gw, height: max(tv.contentSize.height, tv.bounds.height))
        }
        if let ac = Theme.color(n.str("activeColor")) { co.band?.backgroundColor = UIColor(ac); co.bandOn = true } else { co.bandOn = false }

        let server = (n.str("value") ?? "").replacingOccurrences(of: "\r\n", with: "\n")
        co.applying = true
        if tv.text != server && server != co.lastValue {
            let sel = tv.selectedRange
            tv.text = server
            let loc = min(sel.location, (server as NSString).length)
            tv.selectedRange = NSRange(location: loc, length: 0)
        }
        co.lastValue = server
        co.recolour(tv)
        if let caret = n.int("caret") {
            let at = min(max(caret, 0), (tv.text as NSString).length)
            tv.selectedRange = NSRange(location: at, length: 0)
            tv.becomeFirstResponder()
            tv.scrollRangeToVisible(NSRange(location: at, length: 0))
        } else if n.bool("autofocus") == true && !tv.isFirstResponder && co.lastSent.isEmpty {
            tv.becomeFirstResponder()
        }
        co.applying = false
        if let g = co.gutter { g.frame.size.height = max(tv.contentSize.height, tv.bounds.height); g.setNeedsDisplay() }
        co.refreshDecor(tv)
    }
}

// fades between fully visible and `low` for as long as it is on screen
struct NPulse<Content: View>: View {
    let low: Double
    let seconds: Double
    let content: Content
    @State private var faded = false

    var body: some View {
        content
            .opacity(faded ? low : 1)
            .onAppear {
                withAnimation(.easeInOut(duration: seconds).repeatForever(autoreverses: true)) { faded = true }
            }
    }
}

// an image fetched with its own User-Agent, which map tile servers ask for; URLSession does the caching
struct NAgentImage: View {
    let src: String
    let agent: String
    let mode: ContentMode
    @State private var image: UIImage?

    var body: some View {
        Group {
            if let image = image { Image(uiImage: image).resizable().aspectRatio(contentMode: mode) } else { Color.gray.opacity(0.15) }
        }
        .task(id: src) {
            guard let url = URL(string: src) else { return }
            var request = URLRequest(url: url)
            request.setValue(agent, forHTTPHeaderField: "User-Agent")
            if let (data, response) = try? await URLSession.shared.data(for: request),
               (response as? HTTPURLResponse)?.statusCode == 200 {
                image = UIImage(data: data)
            }
        }
    }
}
