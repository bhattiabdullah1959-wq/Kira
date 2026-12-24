import SwiftUI

@main
struct KiraApp: App {
    @StateObject private var model = AppModel()
    @Environment(\.scenePhase) private var scenePhase

    var body: some Scene {
        WindowGroup {
            RootView()
                .environmentObject(model)
                .task { @MainActor in model.bootstrap() }
                .onOpenURL { url in model.handle(url: url) }
                .onChange(of: scenePhase) { phase in
                    if phase == .active {
                        Task { await model.refresh(silent: true) }
                    }
                }
        }
    }
}
