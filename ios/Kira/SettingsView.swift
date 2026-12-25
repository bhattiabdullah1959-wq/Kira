import SwiftUI

struct SettingsView: View {
    @EnvironmentObject var model: AppModel
    @Environment(\.dismiss) private var dismiss
    @State private var server = ""
    @State private var token = ""
    @State private var busy = false

    var body: some View {
        NavigationStack {
            Form {
                Section("Connection") {
                    if let identity = model.identity {
                        HStack {
                            Text("Signed in as")
                            Spacer()
                            Text(identity.name).foregroundStyle(.secondary)
                        }
                        HStack {
                            Text("Role")
                            Spacer()
                            Text(identity.isOwner ? "owner (house control)" : "guest (questions only)")
                                .foregroundStyle(.secondary)
                        }
                    }
                    TextField("Server address", text: $server)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                        .keyboardType(.URL)
                    SecureField("Token", text: $token)
                        .textInputAutocapitalization(.never)
                        .autocorrectionDisabled()
                    Button {
                        busy = true
                        Task {
                            await model.connect(serverAddress: server, token: token)
                            busy = false
                            if model.identity != nil, model.errorText == nil {
                                dismiss()
                            }
                        }
                    } label: {
                        Text(busy ? "Connecting…" : "Reconnect")
                    }
                    .disabled(busy || server.isEmpty || token.isEmpty)
                    if let error = model.errorText {
                        Text(error)
                            .font(.footnote)
                            .foregroundStyle(.red)
                    }
                }

                Section("Voice") {
                    Toggle("Speak replies", isOn: $model.speakReplies)
                        .tint(KiraTheme.core)
                    Text("KIRA records 16 kHz mono audio, transcribes it on your house machine, and sends the spoken reply back.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section("Chats") {
                    Text("Chats are saved on this phone only. Signing out deletes them.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }

                Section {
                    Button("Sign out", role: .destructive) {
                        model.signOut()
                        dismiss()
                    }
                }
            }
            .scrollContentBackground(.hidden)
            .background(KiraBackdrop())
            .navigationTitle("Settings")
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button("Close") { dismiss() }
                }
            }
            .onAppear {
                server = model.server
                token = model.token
            }
        }
        .preferredColorScheme(.dark)
        .tint(KiraTheme.core)
    }
}
