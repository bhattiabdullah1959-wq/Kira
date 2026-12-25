import SwiftUI

/// The main shell: a Claude/ChatGPT-style layout with the chat list in a side
/// drawer, a top bar that switches between Chat and Talk, and the KIRA orb in
/// Talk mode.
struct ChatView: View {
    @EnvironmentObject var model: AppModel
    @State private var draft = ""
    @State private var sidebarOpen = false
    @State private var showSettings = false

    var body: some View {
        GeometryReader { geometry in
            ZStack(alignment: .leading) {
                KiraBackdrop()

                VStack(spacing: 0) {
                    topBar
                    Group {
                        if model.mode == .talk {
                            TalkView()
                        } else {
                            chatPane
                        }
                    }
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                }

                if sidebarOpen {
                    Color.black.opacity(0.58)
                        .ignoresSafeArea()
                        .onTapGesture { closeSidebar() }
                        .transition(.opacity)
                        .zIndex(1)

                    SidebarView(
                        onSelect: { id in
                            model.selectChat(id)
                            closeSidebar()
                        },
                        onNewChat: {
                            model.startNewChat()
                            closeSidebar()
                        },
                        onSettings: {
                            closeSidebar()
                            showSettings = true
                        }
                    )
                    .frame(width: min(318, geometry.size.width * 0.86))
                    .frame(maxHeight: .infinity)
                    .background(KiraTheme.panel.ignoresSafeArea())
                    .overlay(alignment: .trailing) {
                        Rectangle()
                            .fill(KiraTheme.hairline)
                            .frame(width: 1)
                            .ignoresSafeArea()
                    }
                    .shadow(color: Color.black.opacity(0.55), radius: 28, x: 10, y: 0)
                    .transition(.move(edge: .leading))
                    .zIndex(2)
                }
            }
        }
        .background(KiraTheme.void.ignoresSafeArea())
        .sheet(isPresented: $showSettings) {
            SettingsView()
        }
    }

    // ------------------------------------------------------------------ top bar
    private var topBar: some View {
        HStack(spacing: 10) {
            Button {
                withAnimation(.spring(response: 0.34, dampingFraction: 0.86)) {
                    sidebarOpen = true
                }
            } label: {
                Image(systemName: "sidebar.left")
                    .font(.system(size: 18, weight: .medium))
                    .foregroundStyle(KiraTheme.ink)
                    .frame(width: 40, height: 40)
                    .background(KiraTheme.chip.opacity(0.7), in: Circle())
                    .overlay(Circle().stroke(KiraTheme.hairline, lineWidth: 1))
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Chats")

            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 7) {
                    Text(model.mode == .talk ? "Talk" : model.activeTitle)
                        .font(.system(size: 16, weight: .semibold))
                        .foregroundStyle(KiraTheme.ink)
                        .lineLimit(1)
                    Circle()
                        .fill(statusColor)
                        .frame(width: 6, height: 6)
                }
                Text(statusText)
                    .font(.system(size: 10, weight: .medium, design: .monospaced))
                    .kerning(0.8)
                    .foregroundStyle(KiraTheme.dim)
                    .lineLimit(1)
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            modeSwitch
        }
        .padding(.horizontal, 14)
        .padding(.top, 4)
        .padding(.bottom, 10)
    }

    private var modeSwitch: some View {
        HStack(spacing: 2) {
            modeButton(.chat, title: "Chat", icon: "bubble.left.and.bubble.right.fill")
            modeButton(.talk, title: "Talk", icon: "waveform")
        }
        .padding(3)
        .background(KiraTheme.chip.opacity(0.9), in: Capsule())
        .overlay(Capsule().stroke(KiraTheme.hairline, lineWidth: 1))
    }

    private func modeButton(_ mode: AppMode, title: String, icon: String) -> some View {
        let selected = model.mode == mode
        return Button {
            guard model.mode != mode else { return }
            withAnimation(.easeInOut(duration: 0.2)) {
                model.mode = mode
            }
        } label: {
            HStack(spacing: 5) {
                Image(systemName: icon)
                    .font(.system(size: 11, weight: .semibold))
                Text(title)
                    .font(.system(size: 12, weight: .semibold))
            }
            .foregroundStyle(selected ? KiraTheme.void : KiraTheme.dim)
            .padding(.horizontal, 10)
            .padding(.vertical, 7)
            .background(selected ? KiraTheme.core : Color.clear, in: Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityLabel(mode == .talk ? "Talk mode" : "Chat mode")
        .accessibilityAddTraits(selected ? [.isSelected] : [])
    }

    // --------------------------------------------------------------- chat pane
    private var chatPane: some View {
        VStack(spacing: 0) {
            if model.messages.isEmpty && !model.isSending {
                emptyChat
            } else {
                conversation
            }
            if let error = model.errorText {
                errorBanner(error)
            }
            if model.isRecording {
                recordingNote
            }
            composer
        }
    }

    private var emptyChat: some View {
        ScrollView {
            VStack(spacing: 18) {
                KiraOrbView(state: model.orbState, level: model.orbLevel, particleCount: 700)
                    .frame(width: 148, height: 148)
                    .padding(.top, 16)
                VStack(spacing: 8) {
                    KiraWordmark(size: 22)
                    Text("Ask about your house, or anything else.")
                        .font(.system(size: 15))
                        .foregroundStyle(KiraTheme.dim)
                        .multilineTextAlignment(.center)
                }
                VStack(spacing: 8) {
                    ForEach(suggestions, id: \.self) { suggestion in
                        Button {
                            draft = ""
                            Task { await model.send(text: suggestion) }
                        } label: {
                            HStack(spacing: 10) {
                                Text(suggestion)
                                    .font(.system(size: 14, weight: .medium))
                                    .foregroundStyle(KiraTheme.ink)
                                    .multilineTextAlignment(.leading)
                                Spacer(minLength: 0)
                                Image(systemName: "arrow.up.right")
                                    .font(.system(size: 11, weight: .semibold))
                                    .foregroundStyle(KiraTheme.core)
                            }
                            .padding(.horizontal, 14)
                            .padding(.vertical, 12)
                            .background(KiraTheme.chip.opacity(0.8), in: RoundedRectangle(cornerRadius: 14, style: .continuous))
                            .overlay(
                                RoundedRectangle(cornerRadius: 14, style: .continuous)
                                    .stroke(KiraTheme.hairline, lineWidth: 1)
                            )
                        }
                        .buttonStyle(.plain)
                    }
                }
                .padding(.top, 4)
                .padding(.bottom, 24)
            }
            .padding(.horizontal, 22)
            .frame(maxWidth: 460)
            .frame(maxWidth: .infinity)
        }
        .scrollDismissesKeyboard(.interactively)
    }

    private var suggestions: [String] {
        if model.identity?.isOwner == true {
            return [
                "Turn off the kitchen lights",
                "Set a timer for 10 minutes",
                "What's the weather like?",
            ]
        }
        return [
            "What's the weather like?",
            "Tell me a joke",
            "Explain something interesting",
        ]
    }

    private var conversation: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 20) {
                    ForEach(model.messages) { message in
                        MessageRow(message: message)
                            .id(message.id)
                    }
                    if model.isSending {
                        HStack(spacing: 10) {
                            OrbMark(size: 22)
                            Text("Thinking…")
                                .font(.system(size: 14))
                                .foregroundStyle(KiraTheme.dim)
                        }
                        .id("pending")
                    }
                }
                .padding(.horizontal, 16)
                .padding(.top, 8)
                .padding(.bottom, 16)
            }
            .scrollDismissesKeyboard(.interactively)
            .onChange(of: model.messages.count) { _ in scrollToEnd(proxy) }
            .onChange(of: model.activeID) { _ in scrollToEnd(proxy) }
            .onChange(of: model.isSending) { sending in
                if sending { scrollToEnd(proxy) }
            }
        }
    }

    private func scrollToEnd(_ proxy: ScrollViewProxy) {
        DispatchQueue.main.async {
            withAnimation(.easeOut(duration: 0.22)) {
                if model.isSending {
                    proxy.scrollTo("pending", anchor: .bottom)
                } else if let last = model.messages.last?.id {
                    proxy.scrollTo(last, anchor: .bottom)
                }
            }
        }
    }

    // ------------------------------------------------------------------ footer
    private func errorBanner(_ text: String) -> some View {
        HStack(spacing: 8) {
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.system(size: 12, weight: .semibold))
                .foregroundStyle(KiraTheme.warn)
            Text(text)
                .font(.system(size: 12))
                .foregroundStyle(KiraTheme.ink.opacity(0.9))
                .lineLimit(3)
            Spacer(minLength: 0)
            Button {
                model.errorText = nil
            } label: {
                Image(systemName: "xmark")
                    .font(.system(size: 11, weight: .bold))
                    .foregroundStyle(KiraTheme.dim)
                    .frame(width: 28, height: 28)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Dismiss message")
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .background(KiraTheme.warn.opacity(0.10), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
        .overlay(
            RoundedRectangle(cornerRadius: 12, style: .continuous)
                .stroke(KiraTheme.warn.opacity(0.28), lineWidth: 1)
        )
        .padding(.horizontal, 14)
        .padding(.bottom, 8)
    }

    private var recordingNote: some View {
        HStack(spacing: 8) {
            Circle()
                .fill(KiraTheme.alert)
                .frame(width: 8, height: 8)
            Text("Listening — tap the red button to send")
                .font(.system(size: 12, weight: .medium))
                .foregroundStyle(KiraTheme.dim)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 20)
        .padding(.bottom, 8)
    }

    private var composer: some View {
        HStack(alignment: .bottom, spacing: 8) {
            Button {
                Task { await model.toggleRecording() }
            } label: {
                Image(systemName: model.isRecording ? "stop.fill" : "mic.fill")
                    .font(.system(size: 16, weight: .semibold))
                    .foregroundStyle(model.isRecording ? KiraTheme.void : KiraTheme.ink)
                    .frame(width: 42, height: 42)
                    .background(model.isRecording ? KiraTheme.alert : KiraTheme.chip, in: Circle())
                    .overlay(
                        Circle()
                            .stroke(model.isRecording ? KiraTheme.alert : KiraTheme.hairlineStrong, lineWidth: 1)
                    )
            }
            .buttonStyle(.plain)
            .disabled(model.isSending && !model.isRecording)
            .opacity(model.isSending && !model.isRecording ? 0.4 : 1)
            .accessibilityLabel(model.isRecording ? "Stop and send" : "Ask by voice")

            HStack(alignment: .bottom, spacing: 6) {
                TextField("Message KIRA", text: $draft, axis: .vertical)
                    .font(.system(size: 16))
                    .foregroundStyle(KiraTheme.ink)
                    .lineLimit(1...5)
                    .padding(.leading, 16)
                    .padding(.trailing, 4)
                    .padding(.vertical, 11)
                    .disabled(model.isSending)
                    .onSubmit(sendDraft)
                    .tint(KiraTheme.core)
                Button(action: sendDraft) {
                    Image(systemName: "arrow.up")
                        .font(.system(size: 16, weight: .bold))
                        .foregroundStyle(canSend ? KiraTheme.void : KiraTheme.ghost)
                        .frame(width: 34, height: 34)
                        .background(canSend ? KiraTheme.core : KiraTheme.void.opacity(0.5), in: Circle())
                }
                .buttonStyle(.plain)
                .disabled(!canSend)
                .accessibilityLabel("Send")
                .padding(.trailing, 5)
                .padding(.bottom, 5)
            }
            .background(KiraTheme.chip.opacity(0.92), in: RoundedRectangle(cornerRadius: 23, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: 23, style: .continuous)
                    .stroke(KiraTheme.hairlineStrong, lineWidth: 1)
            )
        }
        .padding(.horizontal, 12)
        .padding(.top, 4)
        .padding(.bottom, 8)
    }

    private var canSend: Bool {
        !draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && !model.isSending
    }

    private func sendDraft() {
        let text = draft.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !model.isSending else { return }
        draft = ""
        Task { await model.send(text: text) }
    }

    private func closeSidebar() {
        withAnimation(.spring(response: 0.32, dampingFraction: 0.9)) {
            sidebarOpen = false
        }
    }

    private var statusColor: Color {
        switch model.status {
        case .connected: return KiraTheme.good
        case .connecting: return KiraTheme.warn
        case .offline: return KiraTheme.alert
        }
    }

    private var statusText: String {
        let name = model.identity?.name ?? ""
        switch model.status {
        case .connected:
            return name.isEmpty ? "CONNECTED" : "CONNECTED · \(name.uppercased())"
        case .connecting:
            return "CONNECTING"
        case .offline:
            return "OFFLINE — RECONNECTING"
        }
    }
}

/// One message in the chat: the user's words sit in a small raised bubble on
/// the right; KIRA's answer is plain text on the left, like Claude or ChatGPT.
struct MessageRow: View {
    let message: ChatMessage

    var body: some View {
        if message.role == .user {
            HStack {
                Spacer(minLength: 44)
                Text(message.text)
                    .font(.system(size: 16))
                    .foregroundStyle(KiraTheme.ink)
                    .lineSpacing(2)
                    .textSelection(.enabled)
                    .padding(.horizontal, 15)
                    .padding(.vertical, 11)
                    .background(KiraTheme.chip, in: RoundedRectangle(cornerRadius: 20, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: 20, style: .continuous)
                            .stroke(KiraTheme.hairlineStrong, lineWidth: 1)
                    )
            }
        } else {
            HStack(alignment: .top, spacing: 10) {
                OrbMark(size: 24, color: message.isError ? KiraTheme.alert : KiraTheme.core)
                    .padding(.top, 1)
                VStack(alignment: .leading, spacing: 6) {
                    Text(message.text)
                        .font(.system(size: 16))
                        .foregroundStyle(message.isError ? KiraTheme.alert : KiraTheme.ink)
                        .lineSpacing(3)
                        .textSelection(.enabled)
                        .fixedSize(horizontal: false, vertical: true)
                    if let engine = message.engine, !engine.isEmpty, !message.isError {
                        Text(engine.uppercased())
                            .font(.system(size: 10, weight: .semibold, design: .monospaced))
                            .kerning(0.8)
                            .foregroundStyle(KiraTheme.ghost)
                    }
                }
                Spacer(minLength: 0)
            }
        }
    }
}
