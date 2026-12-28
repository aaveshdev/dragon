import SwiftUI

@main
struct DragonIOSApp: App {
    @StateObject private var host = DragonHost()
    init() {
        DragonFonts.register()
        DragonBackground.register()
    }
    var body: some Scene {
        WindowGroup { DragonRoot(host: host).onOpenURL { url in host.linkOpened(url) } }
    }
}

struct DragonRoot: View {
    @ObservedObject var host: DragonHost
    @Environment(\.colorScheme) private var scheme
    @Environment(\.dynamicTypeSize) private var typeSize

    var body: some View {
        GeometryReader { geo in
            let media = mediaDict(geo)
            ZStack {
                if let err = host.fatalError {
                    FatalErrorView(message: err)
                } else if let f = host.frame {
                    DragonFrameView(host: host, frame: f, topInset: Double(geo.safeAreaInsets.top), bottomInset: Double(geo.safeAreaInsets.bottom))
                } else {
                    Color.clear
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(Theme.background(host.frame?["theme"] as? [String: Any], scheme))
            .ignoresSafeArea(.container)
            .onAppear { host.start(media: media) }
            .onChange(of: DragonHost.json(media)) { _ in host.updateMedia(media) }
            .gesture(
                DragGesture(minimumDistance: 20).onEnded { v in
                    if v.startLocation.x < 24 && v.translation.width > 80 && host.canHandleBack { _ = host.back() }
                }
            )
        }
        // the insets are only reported to a view that respects them; the content above still covers the whole screen
        .ignoresSafeArea(.keyboard)
        .preferredColorScheme(Theme.forcedScheme(host.frame?["theme"] as? [String: Any]))
    }

    private func mediaDict(_ geo: GeometryProxy) -> [String: Any] {
        let edge = geo.safeAreaInsets
        return [
            "width": Double(geo.size.width + edge.leading + edge.trailing),
            "height": Double(geo.size.height),   // without the top and bottom insets, as on Android
            "pixelRatio": Double(UIScreen.main.scale),
            "fastFrameJson": true,
            "top": Double(geo.safeAreaInsets.top), "bottom": Double(geo.safeAreaInsets.bottom),
            "left": Double(geo.safeAreaInsets.leading), "right": Double(geo.safeAreaInsets.trailing),
            "keyboard": 0.0,
            "brightness": scheme == .dark ? "dark" : "light",
            "textScale": 1.0,
            "locale": Locale.current.identifier,
            "tzOffsetMinutes": TimeZone.current.secondsFromGMT() / 60,
        ]
    }
}

struct FatalErrorView: View {
    let message: String
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 12) {
                Text("Dragon error").font(.title2.bold()).foregroundColor(Color(red: 1, green: 0.54, blue: 0.5))
                Text(message).font(.system(size: 13)).foregroundColor(.white)
            }.padding(24).frame(maxWidth: .infinity, alignment: .leading)
        }.background(Color(red: 0.1, green: 0.1, blue: 0.12))
    }
}
