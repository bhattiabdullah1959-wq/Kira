import Foundation

struct PhoneIdentity: Codable, Equatable {
    let name: String
    let role: String
    let voice: Bool

    var isOwner: Bool { role == "owner" }
}

struct MeResponse: Codable {
    let name: String
    let role: String
    let voice: Bool
}

struct ReplyResponse: Codable {
    let transcript: String?
    let text: String?
    let reply: String
    let engine: String?
    let audio: String?
    let audioMime: String?

    enum CodingKeys: String, CodingKey {
        case transcript, text, reply, engine, audio
        case audioMime = "audio_mime"
    }
}

struct ErrorBody: Codable {
    let detail: String?
}

enum ChatRole: String, Codable {
    case user
    case kira
}

struct ChatMessage: Identifiable, Codable, Equatable {
    var id = UUID()
    let role: ChatRole
    var text: String
    var engine: String? = nil
    var isError: Bool = false
}

/// One chat thread. Chats are stored on the phone only, in Application Support.
struct Conversation: Identifiable, Codable, Equatable {
    var id = UUID()
    var title: String
    var messages: [ChatMessage]
    var updatedAt: Date

    init(id: UUID = UUID(), title: String = "", messages: [ChatMessage] = [], updatedAt: Date = Date()) {
        self.id = id
        self.title = title
        self.messages = messages
        self.updatedAt = updatedAt
    }
}

/// Which side of the app is showing: the typed chat or the voice orb.
enum AppMode: String {
    case chat
    case talk
}
