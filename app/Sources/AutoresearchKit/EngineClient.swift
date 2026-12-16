import Foundation

/// What `autoresearch serve` writes to `<home>/engine.json` (mode 0600).
public struct EngineInfo: Codable, Sendable, Hashable {
    public let port: Int
    public let token: String
    public let pid: Int
    public let home: String?
}

public struct EngineFailure: LocalizedError, Sendable {
    public let message: String
    public let status: Int?

    public init(_ message: String, status: Int? = nil) {
        self.message = message
        self.status = status
    }

    public var errorDescription: String? { message }
}

/// Talks to the local engine: REST for snapshots and commands, a WebSocket for live events.
public final class EngineClient: Sendable {
    public let info: EngineInfo
    private let base: URL
    private let session: URLSession

    public init(info: EngineInfo) {
        self.info = info
        self.base = URL(string: "http://127.0.0.1:\(info.port)")!
        let config = URLSessionConfiguration.ephemeral
        config.timeoutIntervalForRequest = 30
        config.connectionProxyDictionary = [:]  // never route the local engine through a proxy
        self.session = URLSession(configuration: config)
    }

    static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        return d
    }()

    static let encoder: JSONEncoder = {
        let e = JSONEncoder()
        e.keyEncodingStrategy = .convertToSnakeCase
        return e
    }()

    private func request(_ method: String, _ path: String, body: Data? = nil) -> URLRequest {
        var r = URLRequest(url: base.appendingPathComponent(path))
        r.httpMethod = method
        r.setValue("Bearer \(info.token)", forHTTPHeaderField: "Authorization")
        if let body {
            r.httpBody = body
            r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        }
        return r
    }

    private func send<T: Decodable>(_ r: URLRequest, as: T.Type) async throws -> T {
        let (data, response) = try await session.data(for: r)
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard (200..<300).contains(status) else {
            let message = (try? JSONDecoder().decode([String: String].self, from: data))?["error"]
            throw EngineFailure(message ?? "The engine answered \(status).", status: status)
        }
        do {
            return try Self.decoder.decode(T.self, from: data)
        } catch {
            throw EngineFailure("Couldn't read the engine's reply to \(r.url?.path ?? "?"): \(error)")
        }
    }

    public func get<T: Decodable>(_ path: String, as type: T.Type = T.self) async throws -> T {
        try await send(request("GET", path), as: type)
    }

    public func post<T: Decodable, B: Encodable>(_ path: String, _ body: B, as type: T.Type = T.self) async throws -> T {
        try await send(request("POST", path, body: try Self.encoder.encode(body)), as: type)
    }

    // MARK: - Endpoints

    public struct Health: Decodable, Sendable { public let ok: Bool; public let pid: Int; public let home: String }
    struct Empty: Encodable {}
    struct Started: Decodable { let started: Bool }
    struct Held: Decodable { let held: Bool }
    struct Label: Decodable { let label: String }
    struct Ok: Decodable {}

    public func health() async throws -> Health { try await get("api/health") }
    public func projects() async throws -> [ProjectSummary] { try await get("api/projects") }
    public func state(_ pid: Int) async throws -> ProjectState { try await get("api/projects/\(pid)") }

    public func node(_ pid: Int, _ label: String) async throws -> NodeDetail {
        try await get("api/projects/\(pid)/nodes/\(label)")
    }

    public func transcript(_ pid: Int, _ label: String, phase: String) async throws -> [TranscriptItem] {
        try await get("api/projects/\(pid)/nodes/\(label)/transcripts/\(phase)")
    }

    public func createProject(_ request: CreateProjectRequest) async throws -> ProjectSummary {
        try await post("api/projects", request)
    }

    @discardableResult
    public func run(_ pid: Int) async throws -> Bool {
        try await post("api/projects/\(pid)/run", Empty(), as: Started.self).started
    }

    public func pause(_ pid: Int) async throws {
        _ = try await post("api/projects/\(pid)/pause", Empty(), as: Held.self)
    }

    public func setBudget(_ pid: Int, _ budget: Int) async throws {
        struct Body: Encodable { let budget: Int }
        _ = try await post("api/projects/\(pid)/budget", Body(budget: budget), as: Ok.self)
    }

    public func ask(_ pid: Int, question: String, parent: String?) async throws -> String {
        struct Body: Encodable { let question: String; let parent: String? }
        return try await post("api/projects/\(pid)/ask", Body(question: question, parent: parent), as: Label.self).label
    }

    public func doubt(_ pid: Int, finding: String, reason: String = "Doubt") async throws {
        struct Body: Encodable { let reason: String }
        _ = try await post("api/projects/\(pid)/findings/\(finding)/doubt", Body(reason: reason), as: Ok.self)
    }

    public func setRank(_ pid: Int, label: String, rank: Int?) async throws {
        struct Body: Encodable { let label: String; let rank: Int? }
        _ = try await post("api/projects/\(pid)/rank", Body(label: label, rank: rank), as: Ok.self)
    }

    public func shutdown() async throws {
        _ = try await post("api/shutdown", Empty(), as: Ok.self)
    }

    // MARK: - Live events

    /// Engine messages until the socket closes. The stream ends with an error if the connection drops.
    public func events() -> AsyncThrowingStream<EngineMessage, Error> {
        var r = URLRequest(url: URL(string: "ws://127.0.0.1:\(info.port)/api/events")!)
        r.setValue("Bearer \(info.token)", forHTTPHeaderField: "Authorization")
        let task = session.webSocketTask(with: r)
        task.maximumMessageSize = 16 * 1024 * 1024
        return AsyncThrowingStream { continuation in
            let reader = Task {
                task.resume()
                do {
                    while !Task.isCancelled {
                        let message = try await task.receive()
                        let data: Data
                        switch message {
                        case .string(let s): data = Data(s.utf8)
                        case .data(let d): data = d
                        @unknown default: continue
                        }
                        if let decoded = try? Self.decoder.decode(EngineMessage.self, from: data) {
                            continuation.yield(decoded)
                        }
                    }
                    continuation.finish()
                } catch {
                    continuation.finish(throwing: error)
                }
            }
            continuation.onTermination = { _ in
                reader.cancel()
                task.cancel(with: .goingAway, reason: nil)
            }
        }
    }
}
