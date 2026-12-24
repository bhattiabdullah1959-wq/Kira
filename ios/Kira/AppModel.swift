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
    @Published var messages: [ChatMessage] = []
    @Published var status: Status = .offline
    @Published var errorText: String?
    @Published var isRecording: Bool = false
    @Published var isSending: Bool = false
    @Published var speakReplies: Bool {
        didSet { UserDefaults.standard.set(speakReplies, forKey: "kira.speakReplies") }
    }

    let recorder = AudioRecorder()
    let player = AudioPlayer()

    private var monitor: NWPathMonitor?

    private var client: APIClient? {
        APIClient(server: server, token: token)
    }

    private var hasConfig: Bool {
        !server.isEmpty && !token.isEmpty
    }

    init() {
        server = UserDefaults.standard.string(forKey: "kira.server") ?? ""
        token = KeychainStore.read() ?? ""
        speakReplies = UserDefaults.standard.object(forKey: "kira.speakReplies") as? Bool ?? true
        if let name = UserDefaults.standard.string(forKey: "kira.name"),
           let role = UserDefaults.standard.string(forKey: "kira.role") {
            identity = PhoneIdentity(name: name, role: role, voice: true)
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
        self.identity = identity
        UserDefaults.standard.set(identity.name, forKey: "kira.name")
        UserDefaults.standard.set(identity.role, forKey: "kira.role")
    }

    func signOut(message: String? = nil) {
        recorder.cancel()
        player.stop()
        isRecording = false
        KeychainStore.delete()
        UserDefaults.standard.removeObject(forKey: "kira.server")
        UserDefaults.standard.removeObject(forKey: "kira.name")
        UserDefaults.standard.removeObject(forKey: "kira.role")
        server = ""
        token = ""
        identity = nil
        messages = []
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

    // ---------------------------------------------------------------- chat
    func send(text rawText: String) async {
        let text = rawText.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty, !isSending, let client else { return }
        messages.append(ChatMessage(role: .user, text: text))
        isSending = true
        errorText = nil
        defer { isSending = false }
        do {
            let reply = try await client.chat(text: text, speak: speakReplies)
            status = .connected
            applyReply(reply)
        } catch {
            failed(error)
        }
    }

    func toggleRecording() async {
        if recorder.isRecording {
            let audio = recorder.stop()
            isRecording = false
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
        } catch {
            isRecording = false
            errorText = "Could not start recording: \(error.localizedDescription)"
        }
    }

    private func sendVoice(_ audio: Data) async {
        guard let client else { return }
        isSending = true
        errorText = nil
        defer { isSending = false }
        do {
            let reply = try await client.voice(audio: audio)
            status = .connected
            let transcript = (reply.transcript ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            messages.append(ChatMessage(role: .user, text: transcript.isEmpty ? "(voice)" : transcript))
            applyReply(reply)
        } catch {
            failed(error)
        }
    }

    private func applyReply(_ reply: ReplyResponse) {
        messages.append(ChatMessage(role: .kira, text: reply.reply, engine: reply.engine))
        if speakReplies, let encoded = reply.audio, let data = Data(base64Encoded: encoded) {
            player.play(data: data)
        }
    }

    private func failed(_ error: Error) {
        if case APIClient.APIError.rejected(401, _) = error {
            signOut(message: "KIRA refused this token. Ask the owner for a new invite.")
            return
        }
        status = isNetworkError(error) ? .offline : .connected
        let text = message(for: error)
        errorText = text
        messages.append(ChatMessage(role: .kira, text: text, isError: true))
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
