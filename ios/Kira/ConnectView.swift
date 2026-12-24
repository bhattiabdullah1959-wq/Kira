import SwiftUI

struct ConnectView: View {
    @EnvironmentObject var model: AppModel
    @State private var server = ""
    @State private var token = ""
    @State private var busy = false

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    Spacer(minLength: 48)
                    Text("KIRA")
                        .font(.system(size: 44, weight: .bold, design: .rounded))
                        .foregroundStyle(.white)
                    Text("Your house assistant, in your pocket. Ask by voice or text from anywhere.")
                        .font(.body)
                        .foregroundStyle(.secondary)

                    VStack(alignment: .leading, spacing: 8) {
                        Text("Server address")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                        TextField("https://kira.example.com", text: $server)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .keyboardType(.URL)
                            .textContentType(.URL)
                            .padding(12)
                            .background(Color.white.opacity(0.08), in: RoundedRectangle(cornerRadius: 12))
                            .foregroundStyle(.white)
                    }

                    VStack(alignment: .leading, spacing: 8) {
                        Text("Your token")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                        SecureField("Paste your personal token", text: $token)
                            .textInputAutocapitalization(.never)
                            .autocorrectionDisabled()
                            .padding(12)
                            .background(Color.white.opacity(0.08), in: RoundedRectangle(cornerRadius: 12))
                            .foregroundStyle(.white)
                    }

                    if let error = model.errorText {
                        Text(error)
                            .font(.footnote)
                            .foregroundStyle(.red)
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
                                ProgressView().tint(.black)
                            }
                            Text(busy ? "Connecting…" : "Connect")
                                .fontWeight(.semibold)
                        }
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 14)
                        .background(Color.white, in: RoundedRectangle(cornerRadius: 14))
                        .foregroundStyle(.black)
                    }
                    .disabled(busy || server.isEmpty || token.isEmpty)

                    Text("Ask the owner of the KIRA box for the server address and a token, or tap their invite link. Your token is stored in the iPhone Keychain.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                .padding(24)
            }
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
}
