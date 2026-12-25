import SwiftUI

/// Talk mode: the KIRA orb fills the screen and one big microphone button
/// starts and stops a voice question. The last exchange sits under the orb so
/// a reply can still be read when spoken replies are off.
struct TalkView: View {
    @EnvironmentObject var model: AppModel

    var body: some View {
        VStack(spacing: 0) {
            KiraOrbView(state: model.orbState, level: model.orbLevel)
                .aspectRatio(1, contentMode: .fit)
                .frame(maxWidth: 420, maxHeight: .infinity)
                .padding(.horizontal, 16)
                .padding(.top, 4)

            VStack(spacing: 7) {
                Text(stateTitle)
                    .font(.system(size: 12, weight: .semibold, design: .monospaced))
                    .kerning(2.4)
                    .foregroundStyle(KiraTheme.ink)
                Text(stateHint)
                    .font(.system(size: 14))
                    .foregroundStyle(KiraTheme.dim)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 32)
            }
            .padding(.top, 4)

            latestExchange
                .padding(.top, 16)
                .padding(.horizontal, 22)

            if let error = model.errorText {
                Text(error)
                    .font(.system(size: 12))
                    .foregroundStyle(KiraTheme.warn)
                    .multilineTextAlignment(.center)
                    .padding(.horizontal, 28)
                    .padding(.top, 10)
            }

            Button {
                Task { await model.toggleRecording() }
            } label: {
                ZStack {
                    if model.isRecording {
                        Circle()
                            .stroke(KiraTheme.alert.opacity(0.32), lineWidth: 6)
                            .frame(width: 98, height: 98)
                    }
                    Circle()
                        .fill(model.isRecording ? KiraTheme.alert : KiraTheme.core)
                        .frame(width: 76, height: 76)
                        .shadow(
                            color: (model.isRecording ? KiraTheme.alert : KiraTheme.core).opacity(0.45),
                            radius: 22,
                            x: 0,
                            y: 0
                        )
                    Image(systemName: model.isRecording ? "stop.fill" : "mic.fill")
                        .font(.system(size: 28, weight: .semibold))
                        .foregroundStyle(KiraTheme.void)
                }
                .frame(width: 100, height: 100)
            }
            .buttonStyle(.plain)
            .disabled(model.isSending && !model.isRecording)
            .opacity(model.isSending && !model.isRecording ? 0.5 : 1)
            .accessibilityLabel(model.isRecording ? "Stop and send" : "Start talking")
            .padding(.top, 12)

            Text(model.isRecording ? "Tap to stop and send" : "Tap to talk")
                .font(.system(size: 12, weight: .medium))
                .foregroundStyle(KiraTheme.dim)

            Button {
                model.speakReplies.toggle()
            } label: {
                HStack(spacing: 7) {
                    Image(systemName: model.speakReplies ? "speaker.wave.2.fill" : "speaker.slash.fill")
                        .font(.system(size: 11, weight: .semibold))
                    Text(model.speakReplies ? "Spoken replies on" : "Spoken replies off")
                        .font(.system(size: 12, weight: .medium))
                }
                .foregroundStyle(model.speakReplies ? KiraTheme.core : KiraTheme.dim)
                .padding(.horizontal, 12)
                .padding(.vertical, 7)
                .background(KiraTheme.chip.opacity(0.9), in: Capsule())
                .overlay(Capsule().stroke(KiraTheme.hairline, lineWidth: 1))
            }
            .buttonStyle(.plain)
            .padding(.top, 12)
            .padding(.bottom, 10)
        }
    }

    private var stateTitle: String {
        switch model.orbState {
        case .speaking: return "SPEAKING"
        case .thinking: return "THINKING"
        case .listening: return "LISTENING"
        default: return "READY"
        }
    }

    private var stateHint: String {
        switch model.orbState {
        case .speaking: return "KIRA is answering."
        case .thinking: return "KIRA is thinking…"
        case .listening: return "Speak now. Tap stop when you are done."
        default: return "Tap the microphone and ask KIRA anything."
        }
    }

    private var lastUser: ChatMessage? {
        model.messages.last { $0.role == .user }
    }

    /// The reply to the latest question. A reply from an earlier turn is not
    /// shown next to a new question while KIRA is still thinking about it.
    private var lastReply: ChatMessage? {
        let messages = model.messages
        guard let userIndex = messages.lastIndex(where: { $0.role == .user }),
              let kiraIndex = messages.lastIndex(where: { $0.role == .kira }),
              kiraIndex > userIndex else { return nil }
        return messages[kiraIndex]
    }

    @ViewBuilder
    private var latestExchange: some View {
        if lastUser != nil || lastReply != nil {
            VStack(alignment: .leading, spacing: 7) {
                if let user = lastUser {
                    Text(user.text)
                        .font(.system(size: 12, weight: .medium))
                        .foregroundStyle(KiraTheme.dim)
                        .lineLimit(2)
                }
                if let kira = lastReply {
                    Text(kira.text)
                        .font(.system(size: 15))
                        .foregroundStyle(kira.isError ? KiraTheme.alert : KiraTheme.ink)
                        .lineLimit(3)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .frame(maxWidth: 420, alignment: .leading)
            .padding(.horizontal, 16)
            .padding(.vertical, 13)
            .background(KiraTheme.chip.opacity(0.65), in: RoundedRectangle(cornerRadius: 18, style: .continuous))
            .overlay(
                RoundedRectangle(cornerRadius: 18, style: .continuous)
                    .stroke(KiraTheme.hairline, lineWidth: 1)
            )
        }
    }
}
