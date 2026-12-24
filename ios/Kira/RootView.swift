import SwiftUI

struct RootView: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        Group {
            if model.identity != nil {
                ChatView()
            } else {
                ConnectView()
            }
        }
        .preferredColorScheme(.dark)
    }
}
