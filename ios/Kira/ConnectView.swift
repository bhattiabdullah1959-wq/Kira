import SwiftUI

struct ConnectView: View {
    @EnvironmentObject var model: AppModel
    @State private var server = ""
    @State private var token = ""
    @State private var busy = false

    var body: some View {
        ZStack {
            KiraBackdrop()
            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    Spacer(minLength: 20)
                    KiraOrbView(state: .idle, particleCount: 700)
                        .frame(width: 132, height: 132)
                        .frame(maxWidth: .infinity)

                    VStack(alignment: .leading, spacing: 8) {
                        KiraWordmark(size: 34)
                        Text("Your house assistant, in your pocket. Ask by voice or text from anywhere.")
                            .font(.system(size: 15))
                            .foregroundStyle(KiraTheme.dim)
                            .fixedSize(horizontal: false, vertical: true)
                    }

                    field(title: "SERVER ADDRESS") {
                        TextField("https://kira.example.com", text: $server)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .keyboardType(.URL)
                            .textContentType(.URL)
                            .font(.system(size: 15))
                            .foregroundStyle(KiraTheme.ink)
                            .tint(KiraTheme.core)
                    }

                    field(title: "YOUR TOKEN") {
                        SecureField("Paste your personal token", text: $token)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .font(.system(size: 15))
                            .foregroundStyle(KiraTheme.ink)
                            .tint(KiraTheme.core)
                    }

                    if let error = model.errorText {
                        HStack(alignment: .top, spacing: 8) {
                            Image(systemName: "exclamationmark.triangle.fill")
                                .font(.system(size: 12, weight: .semibold))
                                .foregroundStyle(KiraTheme.warn)
                            Text(error)
                                .font(.system(size: 13))
                                .foregroundStyle(KiraTheme.ink)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .padding(12)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(KiraTheme.warn.opacity(0.10), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                        .overlay(
                            RoundedRectangle(cornerRadius: 12, style: .continuous)
                                .stroke(KiraTheme.warn.opacity(0.28), lineWidth: 1)
                        )
                    }

                    Button {
                        busy = true
                        Task {
                            await model.connect(serverAddress: server, token: token)
                            busy = false
                        }
                    } label: {
                        HStack(spacing: 8) {
                            if busy {
                                ProgressView().tint(KiraTheme.void)
                            }
                            Text(busy ? "Connecting…" : "Connect")
                                .font(.system(size: 16, weight: .semibold))
                        }
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 15)
                        .background(
                            canConnect ? KiraTheme.core : KiraTheme.chip,
                            in: RoundedRectangle(cornerRadius: 16, style: .continuous)
                        )
                        .foregroundStyle(canConnect ? KiraTheme.void : KiraTheme.ghost)
                    }
                    .buttonStyle(.plain)
                    .disabled(!canConnect)

                    Text("Ask the owner of the KIRA box for the server address and a token, or tap their invite link. Your token is stored in the iPhone Keychain.")
                        .font(.system(size: 12))
                        .foregroundStyle(KiraTheme.dim.opacity(0.9))
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(.horizontal, 24)
                .padding(.bottom, 28)
                .frame(maxWidth: 480)
                .frame(maxWidth: .infinity)
            }
            .scrollDismissesKeyboard(.interactively)
        }
        .onAppear {
            if !model.server.isEmpty { server = model.server }
            if !model.token.isEmpty { token = model.token }
        }
        .onChange(of: model.server) { value in
            if !value.isEmpty { server = value }
        }
        .onChange(of: model.token) { value in
            if !value.isEmpty { token = value }
        }
    }

    private var canConnect: Bool {
        !busy &&
            !server.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty &&
            !token.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    @ViewBuilder
    private func field<Content: View>(title: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 7) {
            Text(title)
                .font(.system(size: 10, weight: .semibold, design: .monospaced))
                .kerning(1.4)
                .foregroundStyle(KiraTheme.dim)
            content()
                .padding(.horizontal, 14)
                .padding(.vertical, 13)
                .background(KiraTheme.chip.opacity(0.92), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: 14, style: .continuous)
                        .stroke(KiraTheme.hairlineStrong, lineWidth: 1)
                )
        }
    }
}
