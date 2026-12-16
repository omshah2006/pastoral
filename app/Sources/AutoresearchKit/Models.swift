import Foundation

// The engine's JSON, as served by `autoresearch serve` (engine/src/autoresearch/views.py).
// Keys arrive in snake_case; EngineClient decodes with .convertFromSnakeCase.

public struct ProjectSummary: Codable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let name: String
    public let agent: String
    public let budget: Int  // agents working at once
    public let version: Int
    public let running: Bool
    public let held: Bool
    public let question: String
    public let createdAt: String
    public let contract: ContractView
    public let counts: [String: Int]
    public let findings: Int
    public let active: Int
    public let notice: Notice?
    public let usage: Usage

    public var primaryMetric: MetricView? { contract.metrics.first }
    public var usesClaude: Bool { agent == "claude" }
}

public struct ContractView: Codable, Sendable, Hashable {
    public let metrics: [MetricView]
    public let guardrails: [GuardrailView]
    public let alpha: Double
    public let ciLevel: Double
    public let discoverySeeds: Int
    public let maxSeeds: Int
    public let replicationSeeds: Int
    public let staleAfter: Int
}

public struct MetricView: Codable, Sendable, Hashable {
    public let name: String
    public let direction: String  // "min" or "max"
    public let minEffect: Double
    public let description: String

    public var lowerIsBetter: Bool { direction == "min" }
}

public struct GuardrailView: Codable, Sendable, Hashable {
    public let metric: String
    public let direction: String
    public let maxRegression: Double
}

public struct Notice: Codable, Sendable, Hashable {
    public let kind: String
    public let message: String
    public let ts: String
}

public struct Usage: Codable, Sendable, Hashable {
    public let agentCalls: Int
    public let costUsd: Double?
    public let agentSeconds: Double
}

public struct GuardrailCheck: Codable, Sendable, Hashable {
    public let metric: String
    public let regression: Double?
    public let maxRegression: Double
    public let ok: Bool
    public let note: String
}

/// The headline of a verdict: what the platform computed for one comparison.
public struct ResultSummary: Codable, Sendable, Hashable {
    public let verdict: String
    public let reason: String
    public let metric: String
    public let effect: Double
    public let ciLow: Double
    public let ciHigh: Double
    public let ciLevel: Double
    public let pValue: Double?
    public let n: Int
    public let meanTreatment: Double
    public let meanBaseline: Double
    public let minEffect: Double
    public let guardrails: [GuardrailCheck]
}

public struct NodeSummary: Codable, Sendable, Identifiable, Hashable {
    public let label: String
    public let kind: String  // question | hypothesis
    public let status: String
    public let phase: String
    public let text: String
    public let origin: String
    public let type: String?
    public let parent: String?
    public let reason: String?
    public let score: Double
    public let rank: Int?
    public let result: ResultSummary?
    public let replication: ResultSummary?
    public let createdAt: String
    public let updatedAt: String
    public let lever: String?  // hypotheses: the setting or component it changes
    public let ready: Bool?  // queue entries only
    public let priority: Double?  // queue entries: score x the lever's track record
    public let leverRecord: LeverRecord?  // queue entries
    public let waitingForIdeas: Bool?  // queue entries: a question that waits until the queue runs low

    public var id: String { label }
    public var isQuestion: Bool { kind == "question" }
}

public struct LeverRecord: Codable, Sendable, Hashable {
    public let tested: Int
    public let supported: Int
}

/// How each metric's change compared with the range the agent pre-registered.
public struct PredictionCheck: Codable, Sendable, Hashable {
    public let metrics: [PredictedMetric]
    public let surprising: Bool
}

public struct PredictedMetric: Codable, Sendable, Hashable {
    public let metric: String
    public let expected: [Double]
    public let observed: Double?
    public let ci: [Double]?
    public let outside: Bool
    public let note: String?
}

/// Every setting a sweep ran on the discovery seeds; only the chosen one was judged.
public struct SweepRecord: Codable, Sendable, Hashable {
    public let file: String
    public let conditions: [SweepCondition]
    public let chosen: Int?
}

public struct SweepCondition: Codable, Sendable, Hashable {
    public let label: String
    public let ok: Bool
    public let effect: Double?
    public let pValue: Double?
    public let verdict: String?
    public let guardrailsOk: Bool?
    public let problem: String?
}

public struct VersionMetrics: Codable, Sendable, Hashable {
    public let val: [String: Double]?
    public let test: [String: Double]?
}

/// One row of the research graph, oldest first. See views.timeline in the engine.
public struct TimelineRow: Codable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let ts: String
    public let lane: String  // "main" or a hypothesis label
    public let kind: String
    public let node: String?
    public let title: String
    public let detail: String?
    public let tone: String  // neutral | good | bad | warn
    public let fork: Int?  // row this lane branches from (first row of a lane only)
    public let ends: Bool  // last row of a lane
    public let joins: [String]  // lanes merged into main at this row
    public let version: Int?
    public let finding: String?
    public let metrics: VersionMetrics?
    public let status: String?  // the lane's node status, for branch rows

    public var isMain: Bool { lane == "main" }
}

public struct Doubt: Codable, Sendable, Hashable {
    public let reason: String?
    public let verdict: String
    public let result: JSONValue?
    public let createdAt: String
}

public struct Finding: Codable, Sendable, Identifiable, Hashable {
    public let label: String
    public let node: String
    public let type: String
    public let claim: String
    public let metric: String
    public let effect: Double
    public let ciLow: Double
    public let ciHigh: Double
    public let pValue: Double?
    public let nSeeds: Int
    public let measuredOnVersion: Int
    public let status: String
    public let stale: Bool
    public let mergeCommit: String?
    public let provenance: JSONValue?
    public let createdAt: String
    public let doubts: [Doubt]

    public var id: String { label }
    public var isEstablished: Bool { status == "established" }
}

public struct BaselineVersion: Codable, Sendable, Identifiable, Hashable {
    public let version: Int
    public let commit: String
    public let finding: String?
    public let note: String?
    public let val: [String: Double]?
    public let test: [String: Double]?
    public let createdAt: String

    public var id: Int { version }
}

public struct ProjectState: Codable, Sendable, Hashable {
    public let project: ProjectSummary
    public let timeline: [TimelineRow]
    public let queue: [NodeSummary]
    public let nodes: [NodeSummary]
    public let findings: [Finding]
    public let versions: [BaselineVersion]
    public let lastEvent: Int

    public func node(_ label: String) -> NodeSummary? { nodes.first { $0.label == label } }
}

public struct Preregistration: Codable, Sendable, Hashable {
    public let body: [String: JSONValue]
    public let sha256: String
    public let commit: String
    public let lockedAt: String
}

public struct SeedResults: Codable, Sendable, Hashable {
    public let split: String
    public let seeds: [Int]
    public let treatment: [String: [Double]]
    public let baseline: [String: [Double]]
}

public struct NodeEvent: Codable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let kind: String
    public let message: String
    public let ts: String
}

public struct AgentSession: Codable, Sendable, Hashable {
    public let phase: String?
    public let turns: Int?
    public let durationMs: Int?
    public let costUsd: Double?
    public let summary: String
    public let ts: String
}

public struct NodeCommits: Codable, Sendable, Hashable {
    public let baseline: String?
    public let preregistration: String?
    public let treatment: String?
}

public struct NodeDetail: Codable, Sendable, Hashable {
    public let label: String
    public let kind: String
    public let status: String
    public let phase: String
    public let text: String
    public let origin: String
    public let type: String?
    public let parent: String?
    public let reason: String?
    public let score: Double
    public let result: ResultSummary?
    public let replication: ResultSummary?
    public let createdAt: String
    public let preregistration: Preregistration?
    public let analysis: String?
    public let lever: String?
    public let prediction: PredictionCheck?
    public let sweep: SweepRecord?
    public let branch: String?
    public let commits: NodeCommits
    public let baselineVersion: Int?
    public let results: SeedResults?
    public let diff: String?
    public let finding: String?
    public let children: [NodeSummary]
    public let events: [NodeEvent]
    public let sessions: [AgentSession]
    public let transcripts: [String]

    public var isQuestion: Bool { kind == "question" }
}

public struct TranscriptItem: Codable, Sendable, Hashable {
    public let kind: String  // init | prompt | text | tool | result | done
    public let text: String
    public let name: String?
    public let error: Bool?
    public let turns: Int?
    public let costUsd: Double?
    public let durationMs: Int?
}

public struct EngineEvent: Codable, Sendable, Hashable {
    public let id: Int
    public let projectId: Int
    public let nodeId: Int?
    public let kind: String
    public let message: String
    public let ts: String
}

/// A message on the /api/events WebSocket.
public struct EngineMessage: Codable, Sendable, Hashable {
    public let type: String  // hello | event | status | ping
    public let project: Int?
    public let running: Bool?
    public let held: Bool?
    public let event: EngineEvent?

    private enum CodingKeys: String, CodingKey { case type, project, running, held, event }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        type = try c.decode(String.self, forKey: .type)
        project = try c.decodeIfPresent(Int.self, forKey: .project)
        held = try c.decodeIfPresent(Bool.self, forKey: .held)
        event = try c.decodeIfPresent(EngineEvent.self, forKey: .event)
        // "hello" carries a list of running project ids under "running"; status messages carry a Bool.
        running = try? c.decodeIfPresent(Bool.self, forKey: .running)
    }
}

// MARK: - Requests

public struct MetricSpec: Codable, Sendable, Hashable {
    public var name: String
    public var direction: String
    public var minEffect: Double
    public var description: String

    public init(name: String, direction: String, minEffect: Double, description: String = "") {
        self.name = name
        self.direction = direction
        self.minEffect = minEffect
        self.description = description
    }

    /// The ML domain pack's presets (engine contract.ML_PRESETS).
    public static let presets: [MetricSpec] = [
        MetricSpec(name: "loss", direction: "min", minEffect: 0.01, description: "Cross-entropy loss"),
        MetricSpec(name: "accuracy", direction: "max", minEffect: 0.005, description: "Accuracy or benchmark score"),
        MetricSpec(name: "perplexity", direction: "min", minEffect: 0.5, description: "Perplexity"),
    ]
}

public struct GuardrailSpec: Codable, Sendable, Hashable {
    public var metric: String
    public var direction: String
    public var maxRegression: Double

    public init(metric: String, direction: String, maxRegression: Double) {
        self.metric = metric
        self.direction = direction
        self.maxRegression = maxRegression
    }
}

public struct ContractSpec: Codable, Sendable, Hashable {
    public var metrics: [MetricSpec]
    public var guardrails: [GuardrailSpec]

    public init(metrics: [MetricSpec], guardrails: [GuardrailSpec] = []) {
        self.metrics = metrics
        self.guardrails = guardrails
    }
}

public struct CreateProjectRequest: Codable, Sendable, Hashable {
    public var name: String
    public var budget: Int
    public var question: String?
    public var example: String?  // "toy" for the bundled example project
    public var agent: String?  // "claude" or "scripted"; only the toy example can be scripted
    public var baseline: String?
    public var contract: ContractSpec?

    public init(name: String, budget: Int, question: String? = nil, example: String? = nil, agent: String? = nil,
                baseline: String? = nil, contract: ContractSpec? = nil) {
        self.name = name
        self.budget = budget
        self.question = question
        self.example = example
        self.agent = agent
        self.baseline = baseline
        self.contract = contract
    }
}

// MARK: - Arbitrary JSON

public enum JSONValue: Codable, Sendable, Hashable, CustomStringConvertible {
    case string(String)
    case number(Double)
    case bool(Bool)
    case array([JSONValue])
    case object([String: JSONValue])
    case null

    public init(from decoder: Decoder) throws {
        let c = try decoder.singleValueContainer()
        if c.decodeNil() { self = .null }
        else if let b = try? c.decode(Bool.self) { self = .bool(b) }
        else if let n = try? c.decode(Double.self) { self = .number(n) }
        else if let s = try? c.decode(String.self) { self = .string(s) }
        else if let a = try? c.decode([JSONValue].self) { self = .array(a) }
        else { self = .object(try c.decode([String: JSONValue].self)) }
    }

    public func encode(to encoder: Encoder) throws {
        var c = encoder.singleValueContainer()
        switch self {
        case .string(let s): try c.encode(s)
        case .number(let n): try c.encode(n)
        case .bool(let b): try c.encode(b)
        case .array(let a): try c.encode(a)
        case .object(let o): try c.encode(o)
        case .null: try c.encodeNil()
        }
    }

    public var description: String {
        switch self {
        case .string(let s): return s
        case .number(let n): return n == n.rounded() && abs(n) < 1e15 ? String(Int(n)) : String(n)
        case .bool(let b): return b ? "yes" : "no"
        case .array(let a): return a.map(\.description).joined(separator: ", ")
        case .object(let o): return o.keys.sorted().map { "\($0): \(o[$0]!.description)" }.joined(separator: ", ")
        case .null: return "—"
        }
    }

    public subscript(key: String) -> JSONValue? {
        if case .object(let o) = self { return o[key] }
        return nil
    }
}
