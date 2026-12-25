import AutoresearchKit
import SwiftUI

/// Settings (⌘,): Usage (what the cloud is spending, and the limits) and GPU Allocation (where runs go, the
/// Google Cloud project, and which machines agents may ask for).
struct SettingsView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        TabView {
            Tab("Agents", systemImage: "person.2.badge.gearshape") { AgentSettingsView() }
            Tab("Usage", systemImage: "gauge.with.dots.needle.33percent") { UsageSettingsView() }
            Tab("GPU Allocation", systemImage: "cpu") { AllocationSettingsView() }
        }
        .frame(width: 580)
        .task { await model.loadCloud() }
    }
}

/// Shared by both tabs: the engine's settings once loaded, and a way to change them.
private struct CloudForm<Content: View>: View {
    @Environment(AppModel.self) private var model
    @ViewBuilder let content: (CloudView) -> Content

    var body: some View {
        Form {
            if let view = model.cloud {
                content(view)
                if let error = model.cloudError {
                    Text(error).font(.callout).foregroundStyle(.red)
                }
            } else {
                Text(model.client == nil ? "The engine isn't connected." : "Loading…").foregroundStyle(.secondary)
            }
        }
        .formStyle(.grouped)
        .frame(minHeight: 480)
    }
}

private extension AppModel {
    func apply(_ edit: CloudSettingsEdit) { Task { await updateCloud(edit) } }
}

// MARK: - Usage

struct UsageSettingsView: View {
    @Environment(AppModel.self) private var model
    @State private var cap = ""

    var body: some View {
        CloudForm { view in
            let s = view.settings
            agents
            gpus(view)

            Section("Cloud spend today") {
                LabeledContent("Estimated spend", value: Self.usd(view.status.spentTodayUsd) + " of " + Self.usd(s.dailyCapUsd))
                ProgressView(value: min(view.status.spentTodayUsd, max(s.dailyCapUsd, 0.01)), total: max(s.dailyCapUsd, 0.01))
                LabeledContent("Machines running", value: "\(view.status.machinesInUse) of \(s.maxMachines)")
                ForEach(view.status.byProject, id: \.project) { row in
                    LabeledContent(row.project == "setup" ? "Setup and checks" : row.project, value: Self.usd(row.usd))
                }
                if let waiting = view.status.waiting {
                    Text("Runs are waiting: \(waiting).").font(.callout).foregroundStyle(.orange)
                }
                TextField("Daily cap (USD)", text: $cap)
                    .onSubmit { if let v = Double(cap) { model.apply(CloudSettingsEdit(dailyCapUsd: v)) } }
                Stepper("Machines at once: \(s.maxMachines)", value: Binding(
                    get: { s.maxMachines }, set: { model.apply(CloudSettingsEdit(maxMachines: $0)) }), in: 1...500)
                Text(s.active
                     ? "No new cloud runs start once today's estimate reaches the cap; they wait for tomorrow or a higher cap. Estimates use on-demand list prices plus boot time, so with Spot machines actual spend is lower."
                     : "Runs are on this Mac, so nothing is being spent. Turn on cloud runs under GPU Allocation.")
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
        .onAppear { cap = model.cloud.map { String(format: "%.2f", $0.settings.dailyCapUsd) } ?? "" }
        .onChange(of: model.cloud?.settings.dailyCapUsd) { _, v in if let v { cap = String(format: "%.2f", v) } }
        .task {  // agent usage changes with every call: keep it current while the tab is open
            while !Task.isCancelled {
                await model.loadUsage()
                await model.loadCloud()
                try? await Task.sleep(for: .seconds(10))
            }
        }
    }

    @ViewBuilder private var agents: some View {
        Section("AI agents") {
            if let u = model.usage {
                LabeledContent("Working now", value: u.maxAgents > 0 ? "\(u.agentsWorking) of \(u.maxAgents)" : "\(u.agentsWorking)")
                if u.maxAgents > 0 {
                    ProgressView(value: Double(min(u.agentsWorking, u.maxAgents)), total: Double(u.maxAgents))
                }
                LabeledContent("Claude calls today", value: "\(u.callsToday)")
                LabeledContent("Agent time today", value: String(format: "%.1f hours", u.agentHoursToday))
                LabeledContent("Value at API rates", value: Self.usd(u.apiUsdToday))
                ForEach(u.callsByProject, id: \.project) { row in
                    LabeledContent(row.project, value: "\(row.calls) call\(row.calls == 1 ? "" : "s")")
                }
                if let last = u.lastUnavailable {
                    Text("Claude was unavailable today: \(last.message)").font(.callout).foregroundStyle(.orange)
                }
                Stepper(u.maxAgents > 0 ? "Agents at once, all projects: \(u.maxAgents)" : "Agents at once, all projects: no cap",
                        value: Binding(get: { u.maxAgents }, set: { n in Task { await model.setMaxAgents(n) } }), in: 0...100)
                Text("Agents run on your Claude plan's usage. This caps how many work at once across every project, on top of each project's own number, so usage is spent no faster than you want. A project held back waits for an agent to free up. The dollar figure is Claude Code's estimate at API rates, a measure of usage, not a bill.")
                    .font(.caption).foregroundStyle(.secondary)
            } else {
                Text("Loading…").foregroundStyle(.secondary)
            }
        }
    }

    @ViewBuilder private func gpus(_ view: CloudView) -> some View {
        let s = view.settings
        Section("GPUs") {
            LabeledContent("Running now", value: "\(view.status.gpusInUse) of \(s.maxGpusTotal)")
            if s.maxGpusTotal > 0 {
                ProgressView(value: Double(min(view.status.gpusInUse, s.maxGpusTotal)), total: Double(s.maxGpusTotal))
            }
            LabeledContent("GPU time today", value: String(format: "%.1f hours", view.status.gpuHoursToday))
            Stepper(s.maxGpusTotal > 0 ? "GPUs at once, all projects: \(s.maxGpusTotal)" : "GPUs at once: none (GPUs off)",
                    value: Binding(get: { s.maxGpusTotal }, set: { model.apply(CloudSettingsEdit(maxGpusTotal: $0)) }),
                    in: 0...64)
            Text("Runs that need a GPU wait while this many are in use. Which GPU types agents may ask for, and how many per run, is under GPU Allocation.")
                .font(.caption).foregroundStyle(.secondary)
        }
    }

    static func usd(_ v: Double) -> String { String(format: "$%.2f", v) }
}

// MARK: - GPU allocation

struct AllocationSettingsView: View {
    @Environment(AppModel.self) private var model

    private static let gpuTypes: [(id: String, name: String, note: String)] = [
        ("l4", "NVIDIA L4", "24 GB, about $0.71/hour"),
        ("a100", "NVIDIA A100", "40 GB, about $3.67/hour"),
        ("h100", "NVIDIA H100", "80 GB, about $11/hour"),
    ]

    var body: some View {
        CloudForm { view in
            let s = view.settings
            Section {
                Picker("Run experiments on", selection: Binding(
                    get: { s.enabled }, set: { model.apply(CloudSettingsEdit(enabled: $0)) })) {
                    Text("This Mac").tag(false)
                    Text("Google Cloud").tag(true)
                }
                .pickerStyle(.segmented)
                .disabled(!s.ready && !s.enabled)
                Text(s.active ? "Each seed runs on its own cloud machine."
                     : s.ready ? "Runs use this Mac's cores. Switch to Google Cloud to run them there."
                     : "Runs use this Mac's cores. Set up a Google Cloud project below to run them in the cloud.")
                    .font(.callout).foregroundStyle(.secondary)
            }

            Section("GPUs agents may ask for") {
                ForEach(Self.gpuTypes, id: \.id) { gpu in
                    Toggle(isOn: Binding(
                        get: { s.allowedGpus.contains(gpu.id) },
                        set: { on in
                            let next = Self.gpuTypes.map(\.id).filter { $0 == gpu.id ? on : s.allowedGpus.contains($0) }
                            model.apply(CloudSettingsEdit(allowedGpus: next))
                        })) {
                        Text(gpu.name)
                        Text(gpu.note)
                    }
                }
                Stepper("At most \(s.maxGpus) GPU\(s.maxGpus == 1 ? "" : "s") per run", value: Binding(
                    get: { s.maxGpus }, set: { model.apply(CloudSettingsEdit(maxGpus: $0)) }), in: 1...8)
                Text("An agent asks for a machine when it locks a trial, and gets one only within these limits. GPUs need Spot GPU quota for your region, requested in the Google Cloud console.")
                    .font(.caption).foregroundStyle(.secondary)
            }

            Section("Default machine (no GPU)") {
                Stepper("CPUs: \(s.cpus)", value: Binding(get: { s.cpus }, set: { model.apply(CloudSettingsEdit(cpus: $0)) }),
                        in: 1...80)
                Stepper("Memory: \(s.memoryGb) GB", value: Binding(
                    get: { s.memoryGb }, set: { model.apply(CloudSettingsEdit(memoryGb: $0)) }), in: 1...640, step: 4)
                Stepper("Time limit per seed: \(s.timeoutMin) min", value: Binding(
                    get: { s.timeoutMin }, set: { model.apply(CloudSettingsEdit(timeoutMin: $0)) }), in: 5...1440, step: 15)
                Toggle("Spot machines", isOn: Binding(get: { s.spot }, set: { model.apply(CloudSettingsEdit(spot: $0)) }))
                Text("Spot machines cost about 60–90% less. Google can take one back mid-run; that seed is then retried.")
                    .font(.caption).foregroundStyle(.secondary)
            }

            GoogleCloudSection(view: view)
        }
    }
}

/// Connecting Google Cloud: sign in once with the gcloud CLI, pick (or make) a project and a billing account,
/// and press Set Up.
private struct GoogleCloudSection: View {
    @Environment(AppModel.self) private var model
    let view: CloudView
    @State private var account: CloudAccount?
    @State private var loading = false
    @State private var signingIn = false
    @State private var project = Self.new  // a project ID, or `new`
    @State private var billing = ""  // a billing account ID; "" keeps the project's own
    @State private var region = ""

    private static let new = "\u{0}new"

    var body: some View {
        let s = view.settings
        Section("Google Cloud") {
            accountRow
            if let account, account.account != nil {
                Picker("Project", selection: $project) {
                    Text("New project for Pastoral").tag(Self.new)
                    ForEach(projects(account, current: s.project), id: \.self) { Text($0).tag($0) }
                }
                Picker("Billing account", selection: $billing) {
                    if project != Self.new { Text("Keep the project's billing").tag("") }
                    ForEach(account.billingAccounts, id: \.id) { Text("\($0.name) (\($0.id))").tag($0.id) }
                }
                if account.billingAccounts.isEmpty {
                    Text("This Google account has no open billing account. Add one at console.cloud.google.com/billing.")
                        .font(.caption).foregroundStyle(.orange)
                }
                TextField("Region", text: $region)
                    .onSubmit { model.apply(CloudSettingsEdit(region: region)) }
            }
            statusRow(s)
            log(s)
            Text("""
                Setup turns on the APIs, links billing, creates two buckets, three service accounts with storage-only \
                access and the run images (about 15 minutes the first time), then runs an isolation check on a cloud \
                machine. A new project keeps Pastoral's spending and permissions apart from everything else.
                """)
                .font(.caption).foregroundStyle(.secondary)
        }
        .task { await refresh() }
        .onAppear { sync(s) }
        .onChange(of: s.project) { sync(s) }
        .onChange(of: project) {
            if project == Self.new && billing.isEmpty { billing = account?.billingAccounts.first?.id ?? "" }
        }
    }

    @ViewBuilder private var accountRow: some View {
        HStack {
            if let account {
                if !account.gcloud {
                    Text("The gcloud CLI isn't installed.").foregroundStyle(.secondary)
                    Spacer()
                    Link("Install…", destination: URL(string: "https://cloud.google.com/sdk/docs/install")!)
                } else if let email = account.account {
                    Label(email, systemImage: "person.crop.circle.badge.checkmark")
                    Spacer()
                    Button("Switch Account…") { signIn() }.disabled(signingIn)
                } else {
                    Text(signingIn ? "Finish signing in in your browser…" : "Not signed in to Google Cloud")
                        .foregroundStyle(.secondary)
                    Spacer()
                    if signingIn { ProgressView().controlSize(.small) }
                    Button("Sign In…") { signIn() }.disabled(signingIn)
                }
            } else {
                ProgressView().controlSize(.small)
                Text("Checking your Google sign-in…").foregroundStyle(.secondary)
            }
        }
        if let error = account?.error {
            Text(error).font(.caption).foregroundStyle(.orange)
        }
    }

    @ViewBuilder private func statusRow(_ s: CloudSettings) -> some View {
        HStack {
            if view.settingUp {
                ProgressView().controlSize(.small)
                Text("Setting up…").foregroundStyle(.secondary)
            } else if s.ready {
                Label("Ready", systemImage: "checkmark.circle.fill").foregroundStyle(.green)
                if !s.project.isEmpty { Text(s.project).foregroundStyle(.secondary) }
            } else {
                Text("Not set up").foregroundStyle(.secondary)
            }
            Spacer()
            Button(s.ready && project == s.project ? "Set Up Again" : "Set Up") { setUp(s) }
                .keyboardShortcut(.defaultAction)
                .disabled(!canSetUp)
        }
    }

    @ViewBuilder private func log(_ s: CloudSettings) -> some View {
        let lines = view.settingUp || !model.cloudSetupLines.isEmpty ? model.cloudSetupLines : s.setupLog
        if !lines.isEmpty {
            ScrollView {
                VStack(alignment: .leading, spacing: 2) {
                    ForEach(Array(lines.enumerated()), id: \.offset) { _, line in
                        Text(line).font(.system(.caption, design: .monospaced)).textSelection(.enabled)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
            }
            .frame(maxHeight: 140)
            .defaultScrollAnchor(.bottom)
        }
    }

    private var canSetUp: Bool {
        guard !view.settingUp, account?.account != nil else { return false }
        return project != Self.new || !billing.isEmpty
    }

    private func projects(_ account: CloudAccount, current: String) -> [String] {
        current.isEmpty || account.projects.contains(current) ? account.projects : [current] + account.projects
    }

    private func sync(_ s: CloudSettings) {
        if !s.project.isEmpty { project = s.project }
        region = s.region
    }

    private func setUp(_ s: CloudSettings) {
        let create = project == Self.new
        Task {
            var edit = CloudSettingsEdit()
            if !create && project != s.project { edit.project = project }
            if region != s.region { edit.region = region }
            if edit.project != nil || edit.region != nil { await model.updateCloud(edit) }
            await model.setUpCloud(createProject: create, billingAccount: billing.isEmpty ? nil : billing)
        }
    }

    private func refresh() async {
        guard let client = model.client, !loading else { return }
        loading = true
        defer { loading = false }
        do {
            let next = try await client.cloudAccount()
            account = next
            if project == Self.new && billing.isEmpty { billing = next.billingAccounts.first?.id ?? "" }
        } catch {
            account = CloudAccount(gcloud: true, account: nil, billingAccounts: [], projects: [],
                                   error: error.localizedDescription)
        }
    }

    /// `gcloud auth login` finishes in the browser; check back until it has.
    private func signIn() {
        guard let client = model.client else { return }
        let before = account?.account
        signingIn = true
        Task {
            defer { signingIn = false }
            do { try await client.cloudSignIn() } catch {
                model.cloudError = error.localizedDescription
                return
            }
            for _ in 0..<90 {
                try? await Task.sleep(for: .seconds(2))
                await refresh()
                if let now = account?.account, now != before { return }
            }
        }
    }
}


// MARK: - Agents

/// Which AI providers this Mac can run agents on. Each project picks one at Start; Connect opens the provider's
/// own sign-in, so Pastoral never sees a password.
struct AgentSettingsView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        Form {
            Section {
                ForEach(ProviderStatus.order, id: \.self) { key in
                    if let status = model.providers[key] { ProviderRow(key: key, status: status) }
                }
                if model.providers.isEmpty {
                    Text(model.client == nil ? "The engine isn't connected." : "Loading…").foregroundStyle(.secondary)
                }
            } footer: {
                Text("Each project runs all its agents on one provider, chosen when you press Start. Agents use "
                     + "your own subscription with that provider.")
                    .font(.callout).foregroundStyle(.secondary)
            }
        }
        .formStyle(.grouped)
        .frame(minHeight: 480)
        .task { await model.loadProviders() }
    }
}

private struct ProviderRow: View {
    @Environment(AppModel.self) private var model
    let key: String
    let status: ProviderStatus
    @State private var connecting = false
    @State private var modelName = ""
    @State private var project = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(status.name).font(.headline)
                if status.ready {
                    Chip(text: "Connected", color: .green)
                } else if status.installed {
                    Chip(text: "Not signed in", color: .orange)
                } else {
                    Chip(text: "Not installed", color: .red)
                }
                Spacer()
                if connecting { ProgressView().controlSize(.small) }
                if key != "claude" && status.installed {
                    Button(status.signedIn ? "Sign in again" : "Connect") {
                        connecting = true
                        Task {
                            await model.connect(key)
                            connecting = false
                        }
                    }
                    .disabled(connecting)
                }
            }
            if let detail = status.detail, !detail.isEmpty {
                Text(detail).font(.callout).foregroundStyle(.secondary).textSelection(.enabled)
            }
            if let note = model.providerNote[key] {
                Text(note).font(.callout).foregroundStyle(.orange).fixedSize(horizontal: false, vertical: true)
            }
            if key != "claude" && status.installed {
                HStack {
                    TextField("Model", text: $modelName, prompt: Text("Default"))
                    if key == "gemini" {
                        TextField("Google Cloud project", text: $project, prompt: Text("For Workspace accounts"))
                    }
                    Button("Save") {
                        var values = ["model": modelName.trimmingCharacters(in: .whitespaces)]
                        if key == "gemini" { values["project"] = project.trimmingCharacters(in: .whitespaces) }
                        Task { await model.saveProviderSettings(key, values) }
                    }
                    .disabled(modelName == (status.settings["model"] ?? "")
                              && project == (status.settings["project"] ?? ""))
                }
            }
        }
        .padding(.vertical, 4)
        .onAppear {
            modelName = status.settings["model"] ?? ""
            project = status.settings["project"] ?? ""
        }
    }
}
