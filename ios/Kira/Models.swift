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

enum ChatRole {
    case user
    case kira
}

struct ChatMessage: Identifiable, Equatable {
    let id = UUID()
    let role: ChatRole
    var text: String
    var engine: String? = nil
    var isError: Bool = false
}
