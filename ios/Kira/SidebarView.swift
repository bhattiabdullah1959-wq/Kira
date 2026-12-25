import SwiftUI

/// The side drawer: New chat at the top, the chat list in the middle, and the
/// signed-in person with the Settings button at the bottom.
struct SidebarView: View {
    @EnvironmentObject var model: AppModel
    let onSelect: (UUID) -> Void
    let onNewChat: () -> Void
    let onSettings: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            HStack {
                KiraWordmark(size: 17)
                Spacer(minLength: 8)
                Button(action: onNewChat) {
                    HStack(spacing: 6) {
                        Image(systemName: "square.and.pencil")
                            .font(.system(size: 13, weight: .semibold))
                        Text("New chat")
                            .font(.system(size: 13, weight: .semibold))
                    }
                    .foregroundStyle(KiraTheme.void)
                    .padding(.horizontal, 12)
                    .padding(.vertical, 8)
                    .background(KiraTheme.core, in: Capsule())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("New chat")
            }
            .padding(.horizontal, 16)
            .padding(.top, 14)
            .padding(.bottom, 16)

            Text("CHATS")
                .font(.system(size: 10, weight: .semibold, design: .monospaced))
                .kerning(1.6)
                .foregroundStyle(KiraTheme.ghost)
                .padding(.horizontal, 18)
                .padding(.bottom, 6)

            if model.conversations.isEmpty {
                VStack(alignment: .leading, spacing: 5) {
                    Text("No chats yet")
                        .font(.system(size: 14, weight: .semibold))
                        .foregroundStyle(KiraTheme.ink)
                    Text("Start one and it shows up here.")
                        .font(.system(size: 13))
                        .foregroundStyle(KiraTheme.dim)
                }
                .padding(.horizontal, 18)
                .padding(.top, 10)
                Spacer(minLength: 0)
            } else {
                ScrollView(.vertical, showsIndicators: false) {
                    LazyVStack(spacing: 4) {
                        ForEach(model.sortedConversations) { chat in
                            chatRow(chat)
                        }
                    }
                    .padding(.horizontal, 10)
                    .padding(.bottom, 12)
                }
            }

            Rectangle()
                .fill(KiraTheme.hairline)
                .frame(height: 1)

            accountRow
                .padding(.horizontal, 16)
                .padding(.top, 12)
                .padding(.bottom, 10)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    private func chatRow(_ chat: Conversation) -> some View {
        let active = chat.id == model.activeID
        return Button {
            onSelect(chat.id)
        } label: {
            HStack(alignment: .center, spacing: 10) {
                Image(systemName: "bubble.left.fill")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundStyle(active ? KiraTheme.core : KiraTheme.ghost)
                VStack(alignment: .leading, spacing: 2) {
                    Text(chat.title.isEmpty ? "New chat" : chat.title)
                        .font(.system(size: 14, weight: active ? .semibold : .regular))
                        .foregroundStyle(active ? KiraTheme.ink : KiraTheme.ink.opacity(0.82))
                        .lineLimit(1)
                    Text(Self.relative(chat.updatedAt))
                        .font(.system(size: 11))
                        .foregroundStyle(KiraTheme.dim)
                }
                Spacer(minLength: 0)
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 10)
            .background(
                active ? KiraTheme.core.opacity(0.12) : Color.clear,
                in: RoundedRectangle(cornerRadius: 12, style: .continuous)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 12, style: .continuous)
                    .stroke(active ? KiraTheme.core.opacity(0.35) : Color.clear, lineWidth: 1)
            )
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .contextMenu {
            Button(role: .destructive) {
                model.deleteChat(chat.id)
            } label: {
                Label("Delete chat", systemImage: "trash")
            }
        }
    }

    private var accountRow: some View {
        HStack(spacing: 10) {
            ZStack {
                Circle()
                    .fill(KiraTheme.chip)
                Circle()
                    .stroke(KiraTheme.hairlineStrong, lineWidth: 1)
                Text(initial)
                    .font(.system(size: 13, weight: .bold))
                    .foregroundStyle(KiraTheme.core)
            }
            .frame(width: 34, height: 34)

            VStack(alignment: .leading, spacing: 1) {
                Text(model.identity?.name ?? "KIRA")
                    .font(.system(size: 13, weight: .semibold))
                    .foregroundStyle(KiraTheme.ink)
                    .lineLimit(1)
                Text(roleLabel)
                    .font(.system(size: 10, weight: .semibold, design: .monospaced))
                    .kerning(0.8)
                    .foregroundStyle(KiraTheme.dim)
            }
            Spacer(minLength: 0)

            Button(action: onSettings) {
                Image(systemName: "gearshape.fill")
                    .font(.system(size: 15, weight: .medium))
                    .foregroundStyle(KiraTheme.dim)
                    .frame(width: 36, height: 36)
                    .background(KiraTheme.chip.opacity(0.8), in: Circle())
                    .overlay(Circle().stroke(KiraTheme.hairline, lineWidth: 1))
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Settings")
        }
    }

    private var initial: String {
        let name = model.identity?.name ?? "K"
        return String(name.prefix(1)).uppercased()
    }

    private var roleLabel: String {
        guard let identity = model.identity else { return "NOT CONNECTED" }
        return identity.isOwner ? "OWNER" : "GUEST"
    }

    private static func relative(_ date: Date) -> String {
        let seconds = max(0, Date().timeIntervalSince(date))
        if seconds < 60 { return "Just now" }
        if seconds < 3600 { return "\(Int(seconds / 60))m ago" }
        if seconds < 86_400 { return "\(Int(seconds / 3600))h ago" }
        if seconds < 172_800 { return "Yesterday" }
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_GB")
        formatter.dateFormat = "d MMM"
        return formatter.string(from: date)
    }
}
