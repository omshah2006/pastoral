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

    public func delete<T: Decodable>(_ path: String, as type: T.Type = T.self) async throws -> T {
        try await send(request("DELETE", path), as: type)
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

    /// Park a queued idea (the queue's Drop). It stays visible, set aside, not deleted.
    public func drop(_ pid: Int, label: String) async throws {
        struct Body: Encodable { let label: String }
        _ = try await post("api/projects/\(pid)/drop", Body(label: label), as: Ok.self)
    }

    // MARK: - The research map

    public func addDirection(_ pid: Int, name: String, description: String) async throws -> String {
        struct Body: Encodable { let name: String; let description: String }
        return try await post("api/projects/\(pid)/directions", Body(name: name, description: description),
                              as: Label.self).label
    }

    public func retireDirection(_ pid: Int, label: String, reason: String) async throws {
        struct Body: Encodable { let reason: String }
        _ = try await post("api/projects/\(pid)/directions/\(label)/retire", Body(reason: reason), as: Label.self)
    }

    // MARK: - The lead

    struct Text: Encodable { let text: String }

    public func drafts() async throws -> [DraftSummary] { try await get("api/drafts") }
    public func draft(_ id: Int) async throws -> Draft { try await get("api/drafts/\(id)") }

    public func createDraft(text: String?) async throws -> Draft {
        struct Body: Encodable { let text: String? }
        return try await post("api/drafts", Body(text: text))
    }

    public func sendToLead(draft id: Int, text: String) async throws -> ChatMessage {
        try await post("api/drafts/\(id)/messages", Text(text: text))
    }

    public func editBrief(draft id: Int, _ edit: BriefEdit) async throws -> Draft {
        try await post("api/drafts/\(id)/brief", edit)
    }

    public func startDraft(_ id: Int, run: Bool = true, agent: String = "claude") async throws -> ProjectSummary {
        struct Body: Encodable { let run: Bool; let agent: String }
        return try await post("api/drafts/\(id)/start", Body(run: run, agent: agent))
    }

    public func deleteDraft(_ id: Int) async throws {
        struct Deleted: Decodable { let deleted: Bool }
        _ = try await delete("api/drafts/\(id)", as: Deleted.self)
    }

    public func projectChat(_ pid: Int) async throws -> Draft { try await get("api/projects/\(pid)/chat") }

    public func sendToProjectLead(_ pid: Int, text: String) async throws -> ChatMessage {
        try await post("api/projects/\(pid)/chat", Text(text: text))
    }

    // MARK: - Cloud compute

    public func cloud() async throws -> CloudView { try await get("api/cloud") }

    public func updateCloud(_ edit: CloudSettingsEdit) async throws -> CloudView {
        try await post("api/cloud", edit)
    }

    public func usage() async throws -> UsageView { try await get("api/usage") }

    public func setMaxAgents(_ n: Int) async throws -> UsageView {
        struct Body: Encodable { let maxAgents: Int }
        return try await post("api/usage", Body(maxAgents: n))
    }

    /// Set up cloud runs: in a new project made for Pastoral, or the one in the settings; linking billing when
    /// the project has none.
    public func setUpCloud(createProject: Bool = false, billingAccount: String? = nil) async throws -> CloudView {
        struct Body: Encodable { let createProject: Bool; let billingAccount: String? }
        return try await post("api/cloud/setup", Body(createProject: createProject, billingAccount: billingAccount))
    }

    public func cloudAccount() async throws -> CloudAccount { try await get("api/cloud/account") }

    /// Starts `gcloud auth login`, which finishes in the browser.
    public func cloudSignIn() async throws {
        struct Started: Decodable { let started: Bool }
        _ = try await post("api/cloud/signin", Empty(), as: Started.self)
    }

    // MARK: - AI providers

    public func agents() async throws -> [String: ProviderStatus] { try await get("api/agents") }

    /// Starts the provider's own sign-in (the browser for ChatGPT, a Terminal window for Gemini).
    public func agentSignIn(_ provider: String) async throws -> String {
        struct Started: Decodable { let started: Bool; let how: String? }
        return try await post("api/agents/\(provider)/signin", Empty(), as: Started.self).how ?? ""
    }

    public func saveAgentSettings(_ provider: String, _ values: [String: String]) async throws -> [String: ProviderStatus] {
        try await post("api/agents/\(provider)", values)
    }

    public func setProjectAgent(_ pid: Int, agent: String) async throws -> ProjectSummary {
        struct Body: Encodable { let agent: String }
        return try await post("api/projects/\(pid)/agent", Body(agent: agent))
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
