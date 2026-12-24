import SwiftUI

struct ChatView: View {
    @EnvironmentObject var model: AppModel
    @State private var draft = ""
    @State private var showSettings = false

    var body: some View {
        ZStack {
            Color.black.ignoresSafeArea()
            VStack(spacing: 0) {
                header
                conversation
                composer
            }
        }
        .sheet(isPresented: $showSettings) {
            SettingsView()
        }
    }

    private var header: some View {
        HStack(spacing: 10) {
            Circle()
                .fill(statusColor)
                .frame(width: 9, height: 9)
            VStack(alignment: .leading, spacing: 1) {
                Text("KIRA")
                    .font(.system(.headline, design: .rounded))
                    .foregroundStyle(.white)
                Text(statusText)
                    .font(.caption2)
                    .foregroundStyle(.secondary)
            }
            Spacer()
            if let identity = model.identity {
                Text(identity.isOwner ? "OWNER" : "GUEST")
                    .font(.system(size: 10, weight: .semibold))
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(Color.white.opacity(0.1), in: Capsule())
                    .foregroundStyle(.secondary)
            }
            Button {
                showSettings = true
            } label: {
                Image(systemName: "gearshape")
                    .font(.system(size: 20))
                    .foregroundStyle(.white)
                    .frame(width: 40, height: 40)
            }
            .accessibilityLabel("Settings")
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
    }

    private var conversation: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 10) {
                    ForEach(model.messages) { message in
                        MessageBubble(message: message)
                            .id(message.id)
                    }
                    if model.isSending {
                        HStack(spacing: 8) {
                            ProgressView().tint(.secondary)
                            Text("Thinking…")
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                        }
                        .padding(.leading, 4)
                        .id("pending")
                    }
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 12)
            }
            .scrollDismissesKeyboard(.interactively)
            .onChange(of: model.messages.count) { _ in
                DispatchQueue.main.async {
                    withAnimation {
                        proxy.scrollTo(model.messages.last?.id, anchor: .bottom)
                    }
                }
            }
        }
    }

    private var composer: some View {
        VStack(spacing: 6) {
            if model.isRecording {
                Text("Listening… tap the red button to send.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            HStack(spacing: 10) {
                Button {
                    model.speakReplies.toggle()
                } label: {
                    Image(systemName: model.speakReplies ? "speaker.wave.2.fill" : "speaker.slash.fill")
                        .font(.system(size: 17))
                        .frame(width: 40, height: 40)
                        .foregroundStyle(.white)
                        .background(Color.white.opacity(0.1), in: Circle())
                }
                .accessibilityLabel(model.speakReplies ? "Mute spoken replies" : "Speak replies")

                TextField("Ask KIRA…", text: $draft, axis: .vertical)
                    .lineLimit(1...4)
                    .padding(.horizontal, 14)
                    .padding(.vertical, 10)
                    .background(Color.white.opacity(0.08), in: RoundedRectangle(cornerRadius: 18))
                    .foregroundStyle(.white)
                    .disabled(model.isSending)
                    .onSubmit(sendDraft)

                Button(action: sendDraft) {
                    Image(systemName: "arrow.up")
                        .font(.system(size: 18, weight: .bold))
                        .frame(width: 40, height: 40)
                        .foregroundStyle(.black)
                        .background(Color.white, in: Circle())
                }
                .disabled(draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || model.isSending)
                .accessibilityLabel("Send")

                Button {
                    Task { await model.toggleRecording() }
                } label: {
                    Image(systemName: model.isRecording ? "stop.fill" : "mic.fill")
                        .font(.system(size: 20))
                        .frame(width: 46, height: 46)
                        .foregroundStyle(.white)
                        .background(model.isRecording ? Color.red : Color.blue, in: Circle())
                }
                .disabled(model.isSending && !model.isRecording)
                .accessibilityLabel(model.isRecording ? "Stop and send" : "Ask by voice")
            }
            .padding(.horizontal, 12)
            .padding(.top, 4)
            .padding(.bottom, 8)
        }
        .background(Color.black.opacity(0.9))
    }

    private var statusColor: Color {
        switch model.status {
        case .connected: return .green
        case .connecting: return .orange
        case .offline: return .gray
        }
    }

    private var statusText: String {
        let name = model.identity?.name ?? ""
        switch model.status {
        case .connected:
            return name.isEmpty ? "Connected" : "Connected as \(name)"
        case .connecting:
            return "Connecting…"
        case .offline:
            return "Offline — KIRA will reconnect when the network is back"
        }
    }

    private func sendDraft() {
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !model.isSending else { return }
        draft = ""
        Task { await model.send(text: text) }
    }
}

struct MessageBubble: View {
    let message: ChatMessage

    var body: some View {
        HStack {
            if message.role == .user { Spacer(minLength: 40) }
            VStack(alignment: .leading, spacing: 4) {
                Text(message.text)
                    .font(.body)
                    .foregroundStyle(message.isError ? Color.red.opacity(0.9) : Color.white)
                    .textSelection(.enabled)
                if let engine = message.engine, !engine.isEmpty, message.role == .kira {
                    Text(engine.uppercased())
                        .font(.system(size: 9, weight: .semibold))
                        .foregroundStyle(.secondary)
                }
            }
            .padding(.horizontal, 14)
            .padding(.vertical, 10)
            .background(
                message.role == .user ? Color.blue.opacity(0.35) : Color.white.opacity(message.isError ? 0.04 : 0.09),
                in: RoundedRectangle(cornerRadius: 18)
            )
            if message.role == .kira { Spacer(minLength: 40) }
        }
    }
}
