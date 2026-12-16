import AutoresearchKit
import Foundation
import Observation
import os

private let log = Logger(subsystem: "dev.autoresearch.app", category: "model")

enum Selection: Hashable {
    case node(String)
    case finding(String)
}

/// All app state. Talks to the engine; views read from here and call its commands.
@MainActor @Observable
final class AppModel {
    enum Connection: Equatable {
        case connecting
        case connected
        case failed(String)
    }

    var connection: Connection = .connecting
    var projects: [ProjectSummary] = []
    var selectedProjectID: Int? {
        didSet {
            guard selectedProjectID != oldValue else { return }
            state = nil
            selection = nil
            nodeDetail = nil
            Task { await refreshState() }
        }
    }
    var state: ProjectState?
    var selection: Selection? {
        didSet {
            guard selection != oldValue else { return }
            nodeDetail = nil
            if case .node(let label) = selection { Task { await loadNode(label) } }
        }
    }
    var nodeDetail: NodeDetail?
    var hideClosed = false
    var showNewProject = false
    var showAsk = false
    var showInspector = true
    var errorMessage: String?

    private(set) var client: EngineClient?
    private var eventsTask: Task<Void, Never>?
    private var refreshTask: Task<Void, Never>?
    private var started = false

    var selectedProject: ProjectSummary? {
        state?.project ?? projects.first { $0.id == selectedProjectID }
    }

    // MARK: - Connection

    func start() async {
        guard !started else { return }
        started = true
        runSnapshotsIfRequested()
        await connect()
    }

    func connect() async {
        connection = .connecting
        do {
            let client = try await EngineLauncher.connect()
            self.client = client
            connection = .connected
            await refreshProjects()
            if selectedProjectID == nil { selectedProjectID = projects.first?.id }
            listen(client)
        } catch {
            connection = .failed(error.localizedDescription)
        }
    }

    private func listen(_ client: EngineClient) {
        eventsTask?.cancel()
        eventsTask = Task { [weak self] in
            var failures = 0
            while !Task.isCancelled {
                do {
                    for try await message in client.events() {
                        failures = 0
                        self?.handle(message)
                    }
                } catch {
                    failures += 1
                }
                if Task.isCancelled { return }
                // The socket dropped. If the engine is gone, reconnect (restarting it) from the top.
                if (try? await client.health()) == nil {
                    await self?.connect()
                    return
                }
                try? await Task.sleep(for: .seconds(min(Double(failures), 5)))
            }
        }
    }

    private func handle(_ message: EngineMessage) {
        switch message.type {
        case "event", "status":
            scheduleRefresh(project: message.project)
        default:
            break
        }
    }

    /// Coalesce bursts of engine events into one refresh.
    private func scheduleRefresh(project: Int?) {
        refreshTask?.cancel()
        refreshTask = Task { [weak self] in
            try? await Task.sleep(for: .milliseconds(250))
            guard !Task.isCancelled, let self else { return }
            await self.refreshProjects()
            if project == nil || project == self.selectedProjectID {
                await self.refreshState()
                if case .node(let label) = self.selection { await self.loadNode(label) }
            }
        }
    }

    // MARK: - Reads

    func refreshProjects() async {
        guard let client else { return }
        do {
            projects = try await client.projects()
            if selectedProjectID == nil || !projects.contains(where: { $0.id == selectedProjectID }) {
                selectedProjectID = projects.first?.id
            }
        } catch {
            quiet(error)
        }
    }

    func refreshState() async {
        guard let client, let pid = selectedProjectID else { return }
        do {
            let fresh = try await client.state(pid)
            if pid == selectedProjectID { state = fresh }
        } catch {
            quiet(error)
        }
    }

    func loadNode(_ label: String) async {
        guard let client, let pid = selectedProjectID else { return }
        do {
            let detail = try await client.node(pid, label)
            if selection == .node(label) { nodeDetail = detail }
        } catch {
            quiet(error)
        }
    }

    func transcript(label: String, phase: String) async -> [TranscriptItem] {
        guard let client, let pid = selectedProjectID else { return [] }
        do {
            return try await client.transcript(pid, label, phase: phase)
        } catch {
            report(error)
            return []
        }
    }

    // MARK: - Commands

    func run() { command { client, pid in try await client.run(pid) } }
    func pause() { command { client, pid in try await client.pause(pid) } }
    func setBudget(_ budget: Int) { command { client, pid in try await client.setBudget(pid, budget) } }
    func doubt(_ finding: String) { command { client, pid in try await client.doubt(pid, finding: finding) } }

    /// Move a queued node to the front (the design's Reorder control). Lower ranks run sooner.
    func runNext(_ label: String) {
        let rank = min((state?.queue.compactMap(\.rank).min() ?? 1) - 1, 0)
        command { client, pid in try await client.setRank(pid, label: label, rank: rank) }
    }

    func clearRank(_ label: String) {
        command { client, pid in try await client.setRank(pid, label: label, rank: nil) }
    }

    func ask(_ question: String, parent: String?) {
        command { client, pid in
            let label = try await client.ask(pid, question: question, parent: parent)
            await MainActor.run { self.selection = .node(label) }
        }
    }

    func createProject(_ request: CreateProjectRequest) async -> Bool {
        guard let client else { return false }
        do {
            let project = try await client.createProject(request)
            await refreshProjects()
            selectedProjectID = project.id
            return true
        } catch {
            report(error)
            return false
        }
    }

    func stopEngine() {
        guard let client else { return }
        Task {
            try? await client.shutdown()
            eventsTask?.cancel()
            self.client = nil
            connection = .failed("The engine is stopped. Research is paused until it starts again.")
        }
    }

    private func command(_ body: @escaping @Sendable (EngineClient, Int) async throws -> Void) {
        guard let client, let pid = selectedProjectID else { return }
        Task {
            do {
                try await body(client, pid)
                await refreshProjects()
                await refreshState()
            } catch {
                report(error)
            }
        }
    }

    /// Failures of something the user asked for get an alert.
    private func report(_ error: Error) {
        if Self.isCancellation(error) { return }
        errorMessage = error.localizedDescription
    }

    /// Background refreshes fail quietly and keep the last good state: a burst of events cancels
    /// the one in flight, and a dropped engine is handled by the event loop's reconnect.
    private func quiet(_ error: Error) {
        if Self.isCancellation(error) { return }
        log.notice("refresh failed: \(error.localizedDescription, privacy: .public)")
    }

    private static func isCancellation(_ error: Error) -> Bool {
        if error is CancellationError { return true }
        if let error = error as? URLError, error.code == .cancelled { return true }
        return false
    }

    // MARK: - Derived

    /// Lanes to fold when "Hide closed branches" is on: refuted, failed or parked hypotheses.
    var hiddenLanes: Set<String> {
        guard hideClosed, let state else { return [] }
        return Set(state.nodes.filter { ["closed", "parked", "duplicate"].contains($0.status) }.map(\.label))
    }
}
