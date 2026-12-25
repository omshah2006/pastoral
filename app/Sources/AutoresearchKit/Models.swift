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
    /// Open-ended projects look for findings, each one backed by a check, instead of a better number.
    public var isOpenEnded: Bool { !contract.targeted }
    public var usesClaude: Bool { agent == "claude" }
    /// A real AI provider (Claude, ChatGPT or Gemini), as opposed to the toy demo's script.
    public var usesAI: Bool { agent != "scripted" }
    public var agentName: String { ProviderStatus.names[agent] ?? agent }
    /// Agents working now. A run that was interrupted (the engine stopped mid-task) leaves nodes
    /// marked active until the next run re-queues them, so only a running project has any.
    public var working: Int { running ? active : 0 }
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
    public let hasTarget: Bool?  // missing from engines older than open-ended projects
    public let checks: [String]?  // the check kinds that count as evidence
    public let holdout: String?  // the split confirmations run on in open-ended projects

    public var targeted: Bool { hasTarget ?? !metrics.isEmpty }
}

public struct MetricView: Codable, Sendable, Hashable {
    public let name: String
    public let direction: String  // "min" or "max"
    public let minEffect: Double
    public let description: String

    public init(name: String, direction: String, minEffect: Double, description: String = "") {
        self.name = name
        self.direction = direction
        self.minEffect = minEffect
        self.description = description
    }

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
    public let direction: String?  // the research-map direction it belongs to, e.g. "D2"
    public let surprise: String?  // confirmed | unconfirmed: a surprising first result, re-measured on fresh seeds
    public let trial: Int?  // hypotheses: which trial its agent is on (each trial is one pre-registered experiment)
    public let elo: Double?  // the hypothesis tournament's rating, once it has played
    public let matches: Int?

    public var id: String { label }
    public var isQuestion: Bool { kind == "question" }
    public var isFork: Bool { origin == "fork" }
    public var isWaitingForAgent: Bool { Status.isWaiting(status, reason) }
}

/// Parked nodes come in two kinds: ones the engine stopped for good (inconclusive, an error) and
/// ones only waiting for an agent (Claude was unavailable, the run was interrupted). The engine
/// marks the second kind with a "waiting: " reason and starts them over on the next run.
public enum Status {
    static let waitingPrefix = "waiting: "

    public static func isWaiting(_ status: String, _ reason: String?) -> Bool {
        status == "parked" && (reason?.hasPrefix(waitingPrefix) ?? false)
    }

    /// The reason without the engine's internal prefix.
    public static func reason(_ reason: String?) -> String? {
        guard let reason else { return nil }
        return reason.hasPrefix(waitingPrefix) ? String(reason.dropFirst(waitingPrefix.count)) : reason
    }

    /// Statuses whose branches "Hide closed branches" folds and the graph dims.
    public static func isClosed(_ status: String, _ reason: String?) -> Bool {
        ["closed", "parked", "duplicate", "reverted"].contains(status) && !isWaiting(status, reason)
    }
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

    /// This row standing in for its whole lane when the lane is collapsed to one row.
    func standingIn(fork: Int?, ends: Bool) -> TimelineRow {
        TimelineRow(id: id, ts: ts, lane: lane, kind: kind, node: node, title: title, detail: detail, tone: tone,
                    fork: fork, ends: ends, joins: joins, version: version, finding: finding, metrics: metrics,
                    status: status)
    }
}

public struct Doubt: Codable, Sendable, Hashable {
    public let reason: String?
    public let verdict: String
    public let result: JSONValue?
    public let createdAt: String
}

/// A piece of prior work: from the lead's brief, or behind a finding's novelty label.
public struct SourceRef: Codable, Sendable, Hashable {
    public var title: String
    public var url: String?
    public var note: String?

    public init(title: String, url: String? = nil, note: String? = nil) {
        self.title = title
        self.url = url
        self.note = note
    }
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
    public let novelty: String?  // new | extends | known | contradicts, from a search of prior work
    public let noveltyNote: String?
    public let noveltySources: [SourceRef]?

    public var id: String { label }
    public var isEstablished: Bool { status == "established" }
    public var isImprovement: Bool { type == "improvement" }
    /// The check behind a finding that isn't an improvement over main (comparison or computation).
    public var checkKind: String? {
        if case .string(let kind)? = provenance?["check"]?["kind"] { return kind }
        return nil
    }
}

/// One direction of the research map: a broad line of attack under the root question. Results per
/// test decide how many agents each one gets.
public struct DirectionView: Codable, Sendable, Identifiable, Hashable {
    public let label: String
    public let name: String
    public let description: String
    public let state: String  // open | quiet | retired
    public let origin: String  // plan | redraw | brief | user
    public let reason: String?
    public let tests: Int
    public let findings: Int
    public let surprises: Int
    public let waiting: Int
    public let inProgress: Int?
    public let expectedPayoff: Double?

    public var id: String { label }
    public var isRetired: Bool { state == "retired" }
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
    public let directions: [DirectionView]?  // missing from engines older than the research map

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
    public let comparedWith: String?  // main (the baseline), control (a check's control condition) or none

    public var againstControl: Bool { comparedWith == "control" }
}

/// What a claim that isn't an improvement over main is checked by: a measure compared between a
/// treatment and a control condition, a computation that must pass on every run, or a Lean proof.
public struct CheckSpec: Codable, Sendable, Hashable {
    public let kind: String  // comparison | computation | proof
    private let measureName: String?  // proofs have none
    public var measure: String { measureName ?? "proved" }
    public let better: String?  // comparisons: "higher" or "lower"
    public let config: String?
    public let treatment: [String: JSONValue]?
    public let control: [String: JSONValue]?
    public let condition: [String: JSONValue]?
    public let file: String?  // proofs: the .lean file, the theorem and the statement it must prove
    public let theorem: String?
    public let statement: String?

    public var isComparison: Bool { kind == "comparison" }
    public var isProof: Bool { kind == "proof" }

    enum CodingKeys: String, CodingKey {
        case kind, better, config, treatment, control, condition, file, theorem, statement
        case measureName = "measure"
    }

    public static func describe(_ settings: [String: JSONValue]?) -> String {
        guard let settings, !settings.isEmpty else { return "as is" }
        return settings.keys.sorted().map { "\($0) = \(settings[$0]!.description)" }.joined(separator: ", ")
    }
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
    public let replicationPurpose: String?  // "confirmation" (fresh data) or "recheck" (main moved since the test)
    public let createdAt: String
    public let preregistration: Preregistration?
    public let analysis: String?
    public let lever: String?
    public let prediction: PredictionCheck?
    public let sweep: SweepRecord?
    public let branch: String?
    public let commits: NodeCommits
    public let baselineVersion: Int?
    public let check: CheckSpec?
    public let direction: String?
    public let surprise: String?
    public let results: SeedResults?
    public let diff: String?
    public let finding: String?
    public let children: [NodeSummary]
    public let events: [NodeEvent]
    public let sessions: [AgentSession]
    public let transcripts: [String]
    public let trial: Int?
    public let trials: [TrialRecord]?  // earlier trials, oldest first; the current one is the fields above
    public let forks: [String]?  // sub-hypotheses branched from this one
    public let elo: Double?
    public let matches: Int?
    public let tournament: [MatchRecord]?  // its matches in the hypothesis tournament, oldest first

    public var isQuestion: Bool { kind == "question" }
    public var isFork: Bool { origin == "fork" }
    public var isWaitingForAgent: Bool { Status.isWaiting(status, reason) }
}

/// One earlier trial of a hypothesis: its pre-registered claim, what the platform found, and what its agent
/// changed for the next trial.
/// One pairwise judgment in the hypothesis tournament, from one hypothesis's side.
public struct MatchRecord: Codable, Sendable, Hashable, Identifiable {
    public let opponent: String
    public let outcome: String  // won | lost | tie
    public let rationale: String
    public let ts: String

    public var id: String { ts + opponent }
}

public struct TrialRecord: Codable, Sendable, Hashable, Identifiable {
    public let trial: Int
    public let claim: String?
    public let verdict: String?
    public let result: ResultSummary?
    public let analysis: String?
    public let then: String?
    public let preregCommit: String?
    public let treatmentCommit: String?

    public var id: Int { trial }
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
    public let type: String  // hello | event | status | ping | draft | chat | lead_activity | cloud | cloud_setup
    public let project: Int?
    public let running: Bool?
    public let held: Bool?
    public let event: EngineEvent?
    public let draft: Int?  // draft, chat and lead_activity messages
    public let text: String?  // lead_activity: what the lead is doing
    public let message: ChatMessage?  // chat: the new message
    public let deleted: Bool?  // draft: it was discarded
    public let line: String?  // cloud_setup: a progress line

    private enum CodingKeys: String, CodingKey { case type, project, running, held, event, draft, text, message, deleted, line }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        type = try c.decode(String.self, forKey: .type)
        project = try c.decodeIfPresent(Int.self, forKey: .project)
        held = try c.decodeIfPresent(Bool.self, forKey: .held)
        event = try c.decodeIfPresent(EngineEvent.self, forKey: .event)
        draft = try c.decodeIfPresent(Int.self, forKey: .draft)
        text = try c.decodeIfPresent(String.self, forKey: .text)
        message = try c.decodeIfPresent(ChatMessage.self, forKey: .message)
        deleted = try c.decodeIfPresent(Bool.self, forKey: .deleted)
        line = try c.decodeIfPresent(String.self, forKey: .line)
        // "hello" carries a list of running project ids under "running"; status messages carry a Bool.
        running = try? c.decodeIfPresent(Bool.self, forKey: .running)
    }
}

// MARK: - The lead: drafts, their briefs and chat

public struct ChatMessage: Codable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let draftId: Int
    public let role: String  // user | lead | note
    public let text: String
    public let data: JSONValue?
    public let createdAt: String
}

public struct BriefDirection: Codable, Sendable, Hashable {
    public var name: String
    public var description: String

    public init(name: String, description: String) {
        self.name = name
        self.description = description
    }
}

/// What a project will start from: written by the lead in conversation, editable by the user.
public struct Brief: Codable, Sendable, Hashable {
    public var name: String
    public var question: String
    public var background: String
    public var sources: [SourceRef]
    public var directions: [BriefDirection]
    public var target: [MetricSpec]
    public var checks: [String]
    public var baseline: String?
    public var python: String?
    public var heldout: String?
    public var budget: Int
    public var discoverySeeds: Int?
    public var replicationSeeds: Int?
    public var openItems: [String]
}

public struct DraftSummary: Codable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let name: String
    public let question: String
    public let projectId: Int?
    public let busy: Bool
    public let activity: String?
    public let createdAt: String
    public let updatedAt: String

    public var title: String { name.isEmpty ? "New research" : name }
}

/// A conversation with the lead: its brief before Start, and the project's chat after.
public struct Draft: Codable, Sendable, Identifiable, Hashable {
    public let id: Int
    public let name: String
    public let question: String
    public let projectId: Int?
    public let busy: Bool
    public let activity: String?
    public let createdAt: String
    public let updatedAt: String
    public let brief: Brief
    public let missing: [String]  // what Start still needs; empty once ready (and after Start)
    public let messages: [ChatMessage]

    public var started: Bool { projectId != nil }
}

/// Changes to a brief. Fields left nil are unchanged; an empty path clears a folder or interpreter.
public struct BriefEdit: Codable, Sendable, Hashable {
    public var name: String?
    public var question: String?
    public var background: String?
    public var directions: [BriefDirection]?
    public var target: [MetricSpec]?
    public var baseline: String?
    public var python: String?
    public var heldout: String?
    public var budget: Int?
    public var openItems: [String]?

    public init(name: String? = nil, question: String? = nil, background: String? = nil,
                directions: [BriefDirection]? = nil, target: [MetricSpec]? = nil, baseline: String? = nil,
                python: String? = nil, heldout: String? = nil, budget: Int? = nil, openItems: [String]? = nil) {
        self.name = name
        self.question = question
        self.background = background
        self.directions = directions
        self.target = target
        self.baseline = baseline
        self.python = python
        self.heldout = heldout
        self.budget = budget
        self.openItems = openItems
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

    public var string: String? {
        if case .string(let s) = self { return s }
        return nil
    }
}

// MARK: - Cloud compute

/// Where experiment runs go: this Mac, or Google Cloud Batch once setup has passed its isolation check.
public struct CloudSettings: Codable, Sendable, Hashable {
    public var enabled: Bool
    public var project: String
    public var region: String
    public var dailyCapUsd: Double
    public var maxMachines: Int
    public var spot: Bool
    public var cpus: Int
    public var memoryGb: Int
    public var timeoutMin: Int
    public var allowedGpus: [String]
    public var maxGpus: Int
    public var maxGpusTotal: Int
    public let ready: Bool
    public let checkedAt: String?
    public let setupLog: [String]
    public let bucket: String?
    public let active: Bool
}

public struct CloudStatus: Codable, Sendable, Hashable {
    public let spentTodayUsd: Double
    public let machinesInUse: Int
    public let jobs: Int
    public let waiting: String?
    public let byProject: [ProjectSpend]
    public let gpusInUse: Int
    public let gpuHoursToday: Double
}

public struct ProjectSpend: Codable, Sendable, Hashable {
    public let project: String
    public let usd: Double
}

public struct CloudView: Codable, Sendable, Hashable {
    public let settings: CloudSettings
    public let status: CloudStatus
    public let settingUp: Bool
}

/// Who the gcloud CLI is signed in as, and what setup can use: open billing accounts and existing projects.
public struct CloudAccount: Codable, Sendable, Hashable {
    public struct Billing: Codable, Sendable, Hashable { public let id: String; public let name: String }

    public let gcloud: Bool  // the CLI is installed
    public let account: String?
    public let billingAccounts: [Billing]
    public let projects: [String]
    public let error: String?

    public init(gcloud: Bool, account: String?, billingAccounts: [Billing], projects: [String], error: String?) {
        self.gcloud = gcloud
        self.account = account
        self.billingAccounts = billingAccounts
        self.projects = projects
        self.error = error
    }
}

/// The settings the app may change (setup state stays the engine's).
public struct CloudSettingsEdit: Encodable, Sendable {
    public var enabled: Bool?
    public var project: String?
    public var region: String?
    public var dailyCapUsd: Double?
    public var maxMachines: Int?
    public var spot: Bool?
    public var cpus: Int?
    public var memoryGb: Int?
    public var timeoutMin: Int?
    public var allowedGpus: [String]?
    public var maxGpus: Int?
    public var maxGpusTotal: Int?

    public init(enabled: Bool? = nil, project: String? = nil, region: String? = nil, dailyCapUsd: Double? = nil,
                maxMachines: Int? = nil, spot: Bool? = nil, cpus: Int? = nil, memoryGb: Int? = nil,
                timeoutMin: Int? = nil, allowedGpus: [String]? = nil, maxGpus: Int? = nil, maxGpusTotal: Int? = nil) {
        self.enabled = enabled; self.project = project; self.region = region; self.dailyCapUsd = dailyCapUsd
        self.maxMachines = maxMachines; self.spot = spot; self.cpus = cpus; self.memoryGb = memoryGb
        self.timeoutMin = timeoutMin; self.allowedGpus = allowedGpus; self.maxGpus = maxGpus
        self.maxGpusTotal = maxGpusTotal
    }
}

/// AI agent usage across projects today, and the cap on agents at once.
public struct UsageView: Codable, Sendable, Hashable {
    public struct ProjectCalls: Codable, Sendable, Hashable { public let project: String; public let calls: Int }
    public struct Unavailable: Codable, Sendable, Hashable { public let message: String; public let ts: String }

    public let maxAgents: Int  // 0: no cap beyond each project's own
    public let agentsWorking: Int
    public let callsToday: Int
    public let agentHoursToday: Double
    public let apiUsdToday: Double
    public let callsByProject: [ProjectCalls]
    public let lastUnavailable: Unavailable?
}


/// One AI provider a project's agents can run on, and whether this Mac is signed in to it (`GET /api/agents`).
public struct ProviderStatus: Codable, Sendable, Hashable {
    public let name: String
    public let installed: Bool
    public let signedIn: Bool
    public let version: String?
    public let detail: String?
    public let account: String?
    public let settings: [String: String]

    public static let order = ["claude", "codex", "gemini"]
    public static let names = ["claude": "Claude", "codex": "ChatGPT", "gemini": "Gemini", "scripted": "Scripted"]
    public var ready: Bool { installed && signedIn }
}
