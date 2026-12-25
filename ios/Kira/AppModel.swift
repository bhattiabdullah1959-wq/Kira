import Foundation
import Network

@MainActor
final class AppModel: ObservableObject {
    enum Status: Equatable {
        case offline
        case connecting
        case connected
    }

    @Published var server: String = ""
    @Published var token: String = ""
    @Published var identity: PhoneIdentity?
    @Published var conversations: [Conversation] = []
    @Published var activeID: UUID?
    @Published var status: Status = .offline
    @Published var errorText: String?
    @Published var isRecording: Bool = false
    @Published var isSending: Bool = false
    @Published var orbState: OrbState = .idle
    @Published var orbLevel: Double = 0
    @Published var mode: AppMode {
        didSet { UserDefaults.standard.set(mode.rawValue, forKey: "kira.mode") }
    }
    @Published var speakReplies: Bool {
        didSet { UserDefaults.standard.set(speakReplies, forKey: "kira.speakReplies") }
    }

    let recorder = AudioRecorder()
    let player = AudioPlayer()

    private var monitor: NWPathMonitor?
    private var levelTask: Task<Void, Never>?
    private var chatsLoaded = false

    private var client: APIClient? {
        APIClient(server: server, token: token)
    }

    private var hasConfig: Bool {
        !server.isEmpty && !token.isEmpty
    }

    // ---------------------------------------------------------------- previews
    var messages: [ChatMessage] {
        activeConversation?.messages ?? []
    }

    var activeConversation: Conversation? {
        guard let id = activeID else { return nil }
        return conversations.first { $0.id == id }
    }

    var sortedConversations: [Conversation] {
        conversations.sorted { $0.updatedAt > $1.updatedAt }
    }

    var activeTitle: String {
        let title = activeConversation?.title ?? ""
        return title.isEmpty ? "New chat" : title
    }

    init() {
        server = UserDefaults.standard.string(forKey: "kira.server") ?? ""
        token = KeychainStore.read() ?? ""
        speakReplies = UserDefaults.standard.object(forKey: "kira.speakReplies") as? Bool ?? true
        mode = AppMode(rawValue: UserDefaults.standard.string(forKey: "kira.mode") ?? "") ?? .chat
        if let name = UserDefaults.standard.string(forKey: "kira.name"),
           let role = UserDefaults.standard.string(forKey: "kira.role") {
            identity = PhoneIdentity(name: name, role: role, voice: true)
        }
        player.onFinish = { [weak self] in
            guard let self else { return }
            if !self.isSending && !self.isRecording {
                self.orbState = .idle
            }
        }
    }

    // ---------------------------------------------------------------- lifecycle
    /// Called once when the root view appears. Restores the saved connection and
    /// reconnects automatically whenever the network comes back.
    func bootstrap() {
        startMonitor()
        guard hasConfig else { return }
        if identity == nil {
            identity = PhoneIdentity(name: "Kira", role: "guest", voice: true)
        }
        ensureChatsLoaded()
        Task { await refresh(silent: true) }
    }

    private func startMonitor() {
        guard monitor == nil else { return }
        let monitor = NWPathMonitor()
        monitor.pathUpdateHandler = { [weak self] path in
            guard path.status == .satisfied else { return }
            Task { @MainActor in
                guard let self, self.hasConfig, self.identity != nil else { return }
                await self.refresh(silent: true)
            }
        }
        monitor.start(queue: DispatchQueue(label: "kira.network"))
        self.monitor = monitor
    }

    /// Re-checks the connection. Called on launch, on foreground and when the
    /// network path changes, so a phone coming back on Wi-Fi or cellular
    /// reconnects without the user doing anything.
    func refresh(silent: Bool = false) async {
        guard let client else {
            status = .offline
            return
        }
        if !silent {
            status = .connecting
        }
        do {
            let me = try await client.me()
            apply(identity: PhoneIdentity(name: me.name, role: me.role, voice: me.voice))
            status = .connected
            if !silent {
                errorText = nil
            }
        } catch {
            if case APIClient.APIError.rejected(401, _) = error {
                signOut(message: "KIRA refused this token. Ask the owner for a new invite.")
            } else if isNetworkError(error) {
                status = .offline
                if !silent { errorText = message(for: error) }
            } else {
                // The server answered with an error status (429, 5xx, …): we are
                // online, so do not tell the user the network is gone.
                status = .connected
                if !silent { errorText = message(for: error) }
            }
        }
    }

    // ---------------------------------------------------------------- connect
    func connect(serverAddress: String, token rawToken: String) async {
        let address = serverAddress.trimmingCharacters(in: .whitespacesAndNewlines)
        let secret = rawToken.trimmingCharacters(in: .whitespacesAndNewlines)
        guard APIClient(server: address, token: secret) != nil else {
            errorText = "Enter a server address like https://kira.example.com"
            return
        }
        guard !secret.isEmpty,
              secret.unicodeScalars.allSatisfy({ $0.value >= 0x20 && $0.value != 0x7f }) else {
            errorText = "Enter your KIRA token."
            return
        }
        errorText = nil
        status = .connecting
        guard let client = APIClient(server: address, token: secret) else { return }
        do {
            let me = try await client.me()
            server = address
            token = secret
            UserDefaults.standard.set(address, forKey: "kira.server")
            KeychainStore.save(secret)
            apply(identity: PhoneIdentity(name: me.name, role: me.role, voice: me.voice))
            status = .connected
            startMonitor()
        } catch {
            // Keep a session that already works: a typo in Settings must not
            // log the user out or claim the network is down.
            if !isNetworkError(error) && identity != nil {
                status = .connected
            } else {
                status = .offline
            }
            errorText = message(for: error)
        }
    }

    private func apply(identity: PhoneIdentity) {
        let owner = UserDefaults.standard.string(forKey: "kira.chatsOwner")
        if let owner, owner != identity.name {
            // A different person signed in on this phone: never show the
            // previous person's chats.
            clearChats()
        }
        self.identity = identity
        UserDefaults.standard.set(identity.name, forKey: "kira.name")
        UserDefaults.standard.set(identity.role, forKey: "kira.role")
        UserDefaults.standard.set(identity.name, forKey: "kira.chatsOwner")
        ensureChatsLoaded()
    }

    func signOut(message: String? = nil) {
        levelTask?.cancel()
        levelTask = nil
        recorder.cancel()
        player.stop()
        isRecording = false
        isSending = false
        orbState = .idle
        orbLevel = 0
        KeychainStore.delete()
        UserDefaults.standard.removeObject(forKey: "kira.server")
        UserDefaults.standard.removeObject(forKey: "kira.name")
        UserDefaults.standard.removeObject(forKey: "kira.role")
        UserDefaults.standard.removeObject(forKey: "kira.chatsOwner")
        server = ""
        token = ""
        identity = nil
        clearChats()
        status = .offline
        errorText = message
    }

    /// Handles `kira://connect?url=...&token=...&name=...` invite links and
    /// tries to connect at once; the form is filled in if the attempt fails.
    func handle(url: URL) {
        guard url.scheme?.lowercased() == "kira",
              url.host?.lowercased() == "connect" else { return }
        let items = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems ?? []
        let urlItem = items.first { $0.name == "url" || $0.name == "server" }?.value?
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let tokenItem = items.first { $0.name == "token" }?.value?
            .trimmingCharacters(in: .whitespacesAndNewlines)
        guard let rawServer = urlItem, let rawToken = tokenItem,
              !rawServer.isEmpty, !rawToken.isEmpty else { return }
        // An invite must use https; a plain-http link could leak the token in transit.
        guard let parsed = URL(string: rawServer), parsed.scheme?.lowercased() == "https" else {
            errorText = "This invite link is not secure. Ask the owner for a new HTTPS link."
            return
        }
        let previousServer = server
        let previousToken = token
        let hadSession = identity != nil
        Task {
            await connect(serverAddress: rawServer, token: rawToken)
            guard errorText != nil else { return }
            if hadSession {
                // A bad link must not break a connection that already works.
                server = previousServer
                token = previousToken
                await refresh(silent: true)
                if status == .connected { errorText = nil }
            } else {
                // Leave the form filled in so the user can fix it and retry.
                server = rawServer
                token = rawToken
            }
        }
    }

    // ------------------------------------------------------------------ chats
    private var chatsURL: URL? {
        guard let base = try? FileManager.default.url(
            for: .applicationSupportDirectory,
            in: .userDomainMask,
            appropriateFor: nil,
            create: true
        ) else { return nil }
        let folder = base.appendingPathComponent("Kira", isDirectory: true)
        try? FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        return folder.appendingPathComponent("chats.json")
    }

    private func ensureChatsLoaded() {
        guard !chatsLoaded else { return }
        chatsLoaded = true
        guard let url = chatsURL,
              let data = try? Data(contentsOf: url) else { return }
        let decoder = JSONDecoder()
        decoder.dateDecodingStrategy = .iso8601
        guard let saved = try? decoder.decode([Conversation].self, from: data) else { return }
        conversations = saved
        if activeID == nil || !saved.contains(where: { $0.id == activeID }) {
            activeID = sortedConversations.first?.id
        }
    }

    private func saveChats() {
        guard chatsLoaded, let url = chatsURL else { return }
        let encoder = JSONEncoder()
        encoder.dateEncodingStrategy = .iso8601
        guard let data = try? encoder.encode(conversations) else { return }
        // Chats stay on this phone only. A failed write must not stop a reply.
        try? data.write(to: url, options: [.atomic, .completeFileProtection])
    }

    private func clearChats() {
        levelTask?.cancel()
        levelTask = nil
        orbLevel = 0
        conversations = []
        activeID = nil
        if let url = chatsURL {
            try? FileManager.default.removeItem(at: url)
        }
        chatsLoaded = true
    }

    func startNewChat() {
        if let current = activeConversation, current.messages.isEmpty { return }
        let chat = Conversation()
        conversations.append(chat)
        activeID = chat.id
        saveChats()
    }

    func selectChat(_ id: UUID) {
        guard conversations.contains(where: { $0.id == id }) else { return }
        activeID = id
    }

    func deleteChat(_ id: UUID) {
        conversations.removeAll { $0.id == id }
        if activeID == id {
            activeID = sortedConversations.first?.id
        }
        saveChats()
    }

    private func append(_ message: ChatMessage) {
        let index: Int
        if let current = activeID, let found = conversations.firstIndex(where: { $0.id == current }) {
            index = found
        } else {
            let chat = Conversation()
            conversations.append(chat)
            activeID = chat.id
            index = conversations.count - 1
        }
        conversations[index].messages.append(message)
        conversations[index].updatedAt = Date()
        if conversations[index].title.isEmpty, message.role == .user {
            conversations[index].title = AppModel.title(from: message.text)
        }
        if conversations[index].messages.count > 300 {
            conversations[index].messages = Array(conversations[index].messages.suffix(300))
        }
        saveChats()
    }

    private static func title(from text: String) -> String {
        let firstLine = text.split(whereSeparator: { $0.isNewline }).first.map(String.init) ?? text
        let clean = firstLine.trimmingCharacters(in: .whitespacesAndNewlines)
        if clean.isEmpty { return "New chat" }
        if clean.count <= 44 { return clean }
        return String(clean.prefix(44)).trimmingCharacters(in: .whitespaces) + "…"
    }

    // ------------------------------------------------------------------- chat
    func send(text rawText: String) async {
        let text = rawText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !isSending, let client else { return }
        ensureChatsLoaded()
        append(ChatMessage(role: .user, text: text))
        isSending = true
        errorText = nil
        orbState = .thinking
        defer {
            isSending = false
            if orbState == .thinking { orbState = .idle }
        }
        do {
            let reply = try await client.chat(text: text, speak: speakReplies)
            status = .connected
            applyReply(reply)
        } catch {
            failed(error)
        }
    }

    func toggleRecording() async {
        ensureChatsLoaded()
        if recorder.isRecording {
            let audio = recorder.stop()
            isRecording = false
            stopLevelPump()
            orbState = .idle
            guard let audio, !audio.isEmpty else { return }
            await sendVoice(audio)
            return
        }
        guard !isSending, identity != nil else { return }
        guard await recorder.requestPermission() else {
            errorText = "Microphone access is off. Allow KIRA in iPhone Settings."
            return
        }
        do {
            player.stop()
            try recorder.start()
            isRecording = true
            errorText = nil
            orbState = .listening
            startLevelPump()
        } catch {
            isRecording = false
            stopLevelPump()
            orbState = .idle
            errorText = "Could not start recording: \(error.localizedDescription)"
        }
    }

    private func sendVoice(_ audio: Data) async {
        guard let client else { return }
        ensureChatsLoaded()
        isSending = true
        errorText = nil
        orbState = .thinking
        defer {
            isSending = false
            if orbState == .thinking { orbState = .idle }
        }
        do {
            let reply = try await client.voice(audio: audio)
            status = .connected
            let transcript = (reply.transcript ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            append(ChatMessage(role: .user, text: transcript.isEmpty ? "Voice message" : transcript))
            applyReply(reply)
        } catch {
            failed(error)
        }
    }

    private func applyReply(_ reply: ReplyResponse) {
        append(ChatMessage(role: .kira, text: reply.reply, engine: reply.engine))
        if speakReplies, let encoded = reply.audio, let data = Data(base64Encoded: encoded) {
            orbState = player.play(data: data) ? .speaking : .idle
        } else {
            orbState = .idle
        }
    }

    private func failed(_ error: Error) {
        orbState = .idle
        if case APIClient.APIError.rejected(401, _) = error {
            signOut(message: "KIRA refused this token. Ask the owner for a new invite.")
            return
        }
        status = isNetworkError(error) ? .offline : .connected
        let text = message(for: error)
        // The failure itself is shown in the chat as a KIRA line, so do not
        // also raise the banner above the composer.
        errorText = nil
        append(ChatMessage(role: .kira, text: text, isError: true))
    }

    private func startLevelPump() {
        levelTask?.cancel()
        orbLevel = 0
        levelTask = Task { [weak self] in
            while !Task.isCancelled {
                guard let self else { return }
                if !self.isRecording { return }
                self.orbLevel = self.recorder.level
                try? await Task.sleep(nanoseconds: 50_000_000)
            }
        }
    }

    private func stopLevelPump() {
        levelTask?.cancel()
        levelTask = nil
        orbLevel = 0
    }

    private func isNetworkError(_ error: Error) -> Bool {
        if let api = error as? APIClient.APIError {
            switch api {
            case .network, .badURL:
                return true
            case .rejected:
                return false
            }
        }
        return true
    }

    private func message(for error: Error) -> String {
        (error as? LocalizedError)?.errorDescription ?? error.localizedDescription
    }
}
