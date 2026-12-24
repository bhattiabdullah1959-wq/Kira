import Foundation

/// Talks to the bridge's `/api/phone/*` routes over the public HTTPS tunnel
/// address (or the LAN address during setup).
struct APIClient {
    let baseURL: URL
    let token: String

    enum APIError: LocalizedError {
        case badURL
        case network(String)
        case rejected(Int, String)

        var errorDescription: String? {
            switch self {
            case .badURL:
                return "Enter a server address like https://kira.example.com"
            case .network(let why):
                return "Cannot reach KIRA: \(why)"
            case .rejected(let code, let detail):
                switch code {
                case 401:
                    return "KIRA refused this token."
                case 403:
                    return "This token cannot use that action."
                case 404:
                    return "KIRA did not find that address. Check the server URL."
                case 429:
                    return "Too many requests. Wait a minute and try again."
                default:
                    return detail.isEmpty ? "KIRA answered with an error (\(code))." : detail
                }
            }
        }
    }

    init?(server: String, token: String) {
        var raw = server.trimmingCharacters(in: .whitespacesAndNewlines)
        if raw.isEmpty { return nil }
        if !raw.contains("://") { raw = "https://" + raw }
        while raw.hasSuffix("/") { raw.removeLast() }
        guard let url = URL(string: raw),
              let scheme = url.scheme?.lowercased(),
              scheme == "https" || scheme == "http",
              url.host != nil else {
            return nil
        }
        self.baseURL = url
        self.token = token.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    private func makeRequest(
        _ path: String,
        method: String = "GET",
        body: Data? = nil,
        contentType: String? = nil,
        timeout: TimeInterval
    ) -> URLRequest {
        var request = URLRequest(url: baseURL.appendingPathComponent(path))
        request.cachePolicy = .reloadIgnoringLocalCacheData
        request.httpMethod = method
        request.timeoutInterval = timeout
        request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        request.setValue("application/json", forHTTPHeaderField: "Accept")
        if let contentType {
            request.setValue(contentType, forHTTPHeaderField: "Content-Type")
        }
        request.httpBody = body
        return request
    }

    private func send(_ request: URLRequest) async throws -> Data {
        let data: Data
        let response: URLResponse
        do {
            (data, response) = try await URLSession.shared.data(for: request)
        } catch {
            throw APIError.network(error.localizedDescription)
        }
        guard let http = response as? HTTPURLResponse else {
            throw APIError.network("no HTTP response")
        }
        guard (200..<300).contains(http.statusCode) else {
            var detail = ""
            if let parsed = try? JSONDecoder().decode(ErrorBody.self, from: data),
               let text = parsed.detail {
                detail = text
            }
            throw APIError.rejected(http.statusCode, detail)
        }
        return data
    }

    private func decodeReply(_ data: Data) throws -> ReplyResponse {
        do {
            return try JSONDecoder().decode(ReplyResponse.self, from: data)
        } catch {
            throw APIError.network("unexpected answer from the server")
        }
    }

    func me() async throws -> MeResponse {
        let data = try await send(makeRequest("api/phone/me", timeout: 10))
        do {
            return try JSONDecoder().decode(MeResponse.self, from: data)
        } catch {
            throw APIError.network("unexpected answer from the server")
        }
    }

    func chat(text: String, speak: Bool) async throws -> ReplyResponse {
        let body = try JSONSerialization.data(withJSONObject: ["text": text, "speak": speak])
        let data = try await send(
            makeRequest(
                "api/phone/chat",
                method: "POST",
                body: body,
                contentType: "application/json",
                timeout: 90
            )
        )
        return try decodeReply(data)
    }

    func voice(audio: Data) async throws -> ReplyResponse {
        let data = try await send(
            makeRequest(
                "api/phone/voice",
                method: "POST",
                body: audio,
                contentType: "audio/wav",
                timeout: 120
            )
        )
        return try decodeReply(data)
    }
}
