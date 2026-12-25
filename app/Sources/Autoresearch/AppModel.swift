import AutoresearchKit
import Foundation
import Observation
import os

private let log = Logger(subsystem: "dev.autoresearch.app", category: "model")

enum Selection: Hashable {
    case node(String)
    case finding(String)
}

/// A row in the sidebar: a project, or a conversation with the lead that hasn't started its project yet.
enum SidebarItem: Hashable {
    case project(Int)
    case draft(Int)
}

enum InspectorTab: Hashable {
    case details
    case lead
}

/// All app state. Talks to the engine; views read from here and call its commands.
@MainActor @Observable
final class AppModel {
    enum Connection: Equatable {
        case connecting
        case stopping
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
            projectChat = nil
            expandedLanes = []
            searchText = ""
            Task {
                await refreshState()
                if inspectorTab == .lead { await loadProjectChat() }
            }
        }
    }
    var drafts: [DraftSummary] = []
    /// The open draft. While one is open no project is selected.
    var selectedDraftID: Int? {
        didSet {
            guard selectedDraftID != oldValue else { return }
            draft = nil
            if let id = selectedDraftID { Task { await loadDraft(id) } }
        }
    }
    var draft: Draft?
    var projectChat: Draft?  // the selected project's conversation with its lead
    var leadActivity: [Int: String] = [:]  // what each draft's lead is doing right now
    var cloud: CloudView?  // where runs go, and what the cloud is doing
    var cloudSetupLines: [String] = []  // the current setup's progress
    var cloudError: String?  // why the last settings change or setup was refused
    var usage: UsageView?  // AI agent usage today, and the cap across projects
    var providers: [String: ProviderStatus] = [:]  // Claude, ChatGPT, Gemini: installed and signed in?
    var providerNote: [String: String] = [:]  // what to do next after Connect, or why it failed
    var inspectorTab: InspectorTab = .details {
        didSet { if inspectorTab == .lead && inspectorTab != oldValue { Task { await loadProjectChat() } } }
    }

    var sidebarSelection: SidebarItem? {
        get {
            if let id = selectedDraftID { return .draft(id) }
            return selectedProjectID.map { .project($0) }
        }
        set {
            switch newValue {
            case .draft(let id):
                selectedDraftID = id
                selectedProjectID = nil
            case .project(let id):
                selectedDraftID = nil
                selectedProjectID = id
            case nil:
                selectedDraftID = nil
                selectedProjectID = nil
            }
        }
    }
    var state: ProjectState?
    var selection: Selection? {
        didSet {
            guard selection != oldValue else { return }
            nodeDetail = nil
            if case .node(let label) = selection { Task { await loadNode(label) } }
            if selection != nil { inspectorTab = .details }  // picking a node shows it
        }
    }
    var nodeDetail: NodeDetail?
    var hideClosed = false
    /// Hypothesis lanes shown row by row in the history; the rest collapse to one row each.
    var expandedLanes: Set<String> = []
    /// Filters the queue and the history's hypotheses by label or text.
    var searchText = ""
    var showNewProject = false
    var showAsk = false
    var showFindings = false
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
        runDriverIfRequested()
        await connect()
    }

    func connect() async {
        connection = .connecting
        do {
            let client = try await EngineLauncher.connect()
            self.client = client
            connection = .connected
            await refreshProjects()
            await refreshDrafts()
            if selectedProjectID == nil && selectedDraftID == nil { selectedProjectID = projects.first?.id }
            if let id = selectedDraftID { await loadDraft(id) }
            // The open project changed while the app wasn't listening (the engine stopped or
            // restarted), and no event will say so: reload it now.
            await refreshState()
            if case .node(let label) = selection { await loadNode(label) }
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
        case "cloud":
            Task { await loadCloud() }
        case "usage":
            Task { await loadUsage() }
        case "cloud_setup":
            if let line = message.line { cloudSetupLines.append(line) }
        case "lead_activity":
            if let id = message.draft { leadActivity[id] = message.text }
        case "draft", "chat":
            guard let id = message.draft else { return }
            Task {
                if message.type == "draft" { await refreshDrafts() }
                if id == selectedDraftID {
                    if message.deleted == true { selectedDraftID = nil } else { await loadDraft(id) }
                }
                if id == projectChat?.id || (message.project != nil && message.project == selectedProjectID) {
                    await loadProjectChat()
                }
            }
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
            if selectedDraftID == nil,
               selectedProjectID == nil || !projects.contains(where: { $0.id == selectedProjectID }) {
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

    // MARK: - AI providers

    func loadProviders() async {
        guard let client else { return }
        do { providers = try await client.agents() } catch { quiet(error) }
    }

    /// Start the provider's sign-in, then check every few seconds for a while until it's done.
    func connect(_ provider: String) async {
        guard let client else { return }
        do {
            providerNote[provider] = try await client.agentSignIn(provider)
        } catch {
            providerNote[provider] = Self.sentence(error)
            return
        }
        for _ in 0..<60 {
            try? await Task.sleep(for: .seconds(5))
            await loadProviders()
            if providers[provider]?.signedIn == true {
                providerNote[provider] = nil
                return
            }
        }
    }

    func saveProviderSettings(_ provider: String, _ values: [String: String]) async {
        guard let client else { return }
        do {
            providers = try await client.saveAgentSettings(provider, values)
            providerNote[provider] = nil
        } catch {
            providerNote[provider] = Self.sentence(error)
        }
    }

    func setProjectAgent(_ pid: Int, _ agent: String) async {
        guard let client else { return }
        do {
            _ = try await client.setProjectAgent(pid, agent: agent)
            await refreshProjects()
        } catch { quiet(error) }
    }

    // MARK: - Cloud compute

    func loadCloud() async {
        guard let client else { return }
        do { cloud = try await client.cloud() } catch { quiet(error) }
    }

    func updateCloud(_ edit: CloudSettingsEdit) async {
        guard let client else { return }
        do {
            cloud = try await client.updateCloud(edit)
            cloudError = nil
        } catch {
            cloudError = error.localizedDescription
            await loadCloud()
        }
    }

    func loadUsage() async {
        guard let client else { return }
        do { usage = try await client.usage() } catch { quiet(error) }
    }

    func setMaxAgents(_ n: Int) async {
        guard let client else { return }
        do { usage = try await client.setMaxAgents(n); cloudError = nil } catch { cloudError = error.localizedDescription }
    }

    func setUpCloud(createProject: Bool = false, billingAccount: String? = nil) async {
        guard let client else { return }
        cloudSetupLines = []
        cloudError = nil
        do {
            cloud = try await client.setUpCloud(createProject: createProject, billingAccount: billingAccount)
        } catch { cloudError = error.localizedDescription }
    }

    func refreshDrafts() async {
        guard let client else { return }
        do {
            drafts = try await client.drafts()
        } catch {
            quiet(error)
        }
    }

    func loadDraft(_ id: Int) async {
        guard let client else { return }
        do {
            let fresh = try await client.draft(id)
            if !fresh.busy { leadActivity[id] = nil }
            if id == selectedDraftID { draft = fresh }
        } catch let error as EngineFailure where error.status == 404 {
            if id == selectedDraftID { selectedDraftID = nil }
        } catch {
            quiet(error)
        }
    }

    func loadProjectChat() async {
        guard let client, let pid = selectedProjectID else { return }
        do {
            let fresh = try await client.projectChat(pid)
            if !fresh.busy { leadActivity[fresh.id] = nil }
            if pid == selectedProjectID { projectChat = fresh }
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

    /// Drag-to-reorder: put `label` just before `target` in the queue. Ranks pin the order, so the
    /// ideas ahead of it get ranks too (they show a pin and can be cleared).
    func moveQueued(_ label: String, before target: String) {
        guard let queue = state?.queue.map(\.label), label != target,
              queue.contains(label), let to = queue.firstIndex(of: target) else { return }
        var order = queue.filter { $0 != label }
        order.insert(label, at: min(to, order.count))
        let pinned = Array(order.prefix(through: order.firstIndex(of: label)!))
        // Below every rank already set, so ideas pinned further down stay behind these.
        let base = min(state?.queue.compactMap(\.rank).min() ?? 1, 1) - pinned.count
        command { client, pid in
            for (i, item) in pinned.enumerated() { try await client.setRank(pid, label: item, rank: base + i) }
        }
    }

    func drop(_ label: String) {
        if selection == .node(label) { selection = nil }
        command { client, pid in try await client.drop(pid, label: label) }
    }

    func toggleLane(_ lane: String) {
        if expandedLanes.contains(lane) { expandedLanes.remove(lane) } else { expandedLanes.insert(lane) }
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

    /// nil when the project was created; otherwise why not, for the sheet to show (an alert
    /// can't appear over the sheet).
    func createProject(_ request: CreateProjectRequest) async -> String? {
        guard let client else { return "The engine isn't running. Start it from the sidebar, then try again." }
        do {
            let project = try await client.createProject(request)
            await refreshProjects()
            selectedProjectID = project.id
            return nil
        } catch {
            let message = error.localizedDescription  // the engine's messages start in lower case
            return message.prefix(1).uppercased() + message.dropFirst()
        }
    }

    // MARK: - The lead

    /// Open a new conversation with a lead; its brief becomes a project at Start.
    func newResearch() {
        guard let client else { return }
        Task {
            do {
                let created = try await client.createDraft(text: nil)
                await refreshDrafts()
                sidebarSelection = .draft(created.id)
                draft = created
            } catch {
                report(error)
            }
        }
    }

    func sendToLead(_ text: String) {
        guard let client, let id = selectedDraftID else { return }
        Task {
            do {
                _ = try await client.sendToLead(draft: id, text: text)
                await loadDraft(id)
            } catch {
                report(error)
            }
        }
    }

    func sendToProjectLead(_ text: String) {
        guard let client, let pid = selectedProjectID else { return }
        Task {
            do {
                _ = try await client.sendToProjectLead(pid, text: text)
                await loadProjectChat()
            } catch {
                report(error)
            }
        }
    }

    /// nil when the brief took the change; otherwise why not, to show beside the field.
    func editBrief(_ edit: BriefEdit) async -> String? {
        guard let client, let id = selectedDraftID else { return "The engine isn't running." }
        do {
            let fresh = try await client.editBrief(draft: id, edit)
            if id == selectedDraftID { draft = fresh }
            return nil
        } catch {
            return Self.sentence(error)
        }
    }

    /// Start: the brief becomes a project and the conversation moves beside its graph.
    func startDraft(run: Bool = true, agent: String = "claude") async -> String? {
        guard let client, let id = selectedDraftID else { return "The engine isn't running." }
        do {
            let project = try await client.startDraft(id, run: run, agent: agent)
            await refreshProjects()
            await refreshDrafts()
            sidebarSelection = .project(project.id)
            showInspector = true
            inspectorTab = .lead
            return nil
        } catch {
            return Self.sentence(error)
        }
    }

    func deleteDraft(_ id: Int) {
        guard let client else { return }
        Task {
            do {
                try await client.deleteDraft(id)
                if selectedDraftID == id { sidebarSelection = projects.first.map { .project($0.id) } }
                await refreshDrafts()
            } catch {
                report(error)
            }
        }
    }

    func addDirection(name: String, description: String) {
        command { client, pid in _ = try await client.addDirection(pid, name: name, description: description) }
    }

    func retireDirection(_ label: String, reason: String) {
        command { client, pid in try await client.retireDirection(pid, label: label, reason: reason) }
    }

    private static func sentence(_ error: Error) -> String {
        let message = error.localizedDescription  // the engine's messages start in lower case
        return message.prefix(1).uppercased() + message.dropFirst()
    }

    /// Stop the engine and start it again, to pick up changes to the engine's code. Agents at work
    /// are stopped and their hypotheses go back in the queue, as with Stop Engine; projects that
    /// were running start again.
    func restartEngine() { stopEngine(restart: true) }

    func stopEngine(restart: Bool = false) {
        guard let client else { return }
        // Stop listening first: otherwise the event loop sees the socket drop, finds the engine
        // gone and starts a new one, undoing the stop.
        eventsTask?.cancel()
        eventsTask = nil
        self.client = nil
        connection = .stopping
        let wasRunning = Set(projects.filter { $0.running && !$0.held }.map(\.id))  // resumed after a restart
        Task {
            try? await client.shutdown()
            // The engine finishes its work before exiting. Say it's stopped only once it no longer
            // answers, so Start Engine doesn't reconnect to an engine on its way out.
            for _ in 0..<60 {
                guard (try? await client.health()) != nil else { break }
                try? await Task.sleep(for: .milliseconds(250))
            }
            if restart {
                await connect()
                for p in projects where p.running == false && wasRunning.contains(p.id) {
                    _ = try? await self.client?.run(p.id)
                }
                await refreshProjects()
            } else {
                connection = .failed("The engine is stopped. Research is paused until it starts again.")
            }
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

    /// Lanes to fold when "Hide closed branches" is on: refuted, failed or parked hypotheses, but not
    /// ones only waiting for an agent, which start over on the next run.
    var hiddenLanes: Set<String> {
        guard hideClosed, let state else { return [] }
        return Set(state.nodes.filter { Status.isClosed($0.status, $0.reason) }.map(\.label))
    }
}
