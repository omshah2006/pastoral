import AutoresearchKit
import SwiftUI

struct ContentView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        @Bindable var model = model
        NavigationSplitView {
            Sidebar()
                .navigationSplitViewColumnWidth(min: 200, ideal: 230, max: 320)
        } detail: {
            // The window's toolbar draws no band of its own. The detail column paints one, from the sidebar's right
            // edge across, in its own color: the sidebar's tint runs to the top of the window, and the toolbar
            // reads as part of the header below it with no separator.
            detail
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(Color(nsColor: .windowBackgroundColor).ignoresSafeArea())
                .toolbarBackgroundVisibility(.hidden, for: .windowToolbar)
        }
        .monospacedDigit()  // numbers that change (costs, counts, metrics, times) keep their width
        .sheet(isPresented: $model.showNewProject) { NewProjectSheet() }
        .sheet(isPresented: $model.showAsk) { AskSheet() }
        .sheet(isPresented: $model.showFindings) {
            if let state = model.state { FindingsBrowser(state: state) }
        }
        .alert("Something went wrong", isPresented: Binding(get: { model.errorMessage != nil },
                                                           set: { if !$0 { model.errorMessage = nil } })) {
            Button("OK", role: .cancel) { model.errorMessage = nil }
        } message: {
            Text(model.errorMessage ?? "")
        }
    }

    @ViewBuilder private var detail: some View {
        switch model.connection {
        case .connecting:
            ProgressView("Starting the engine…")
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        case .stopping:
            ProgressView("Stopping the engine. Agents at work are stopped; their ideas go back in the queue…")
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        case .failed(let message):
            ContentUnavailableView {
                Label("Engine not connected", systemImage: "bolt.horizontal.circle")
            } description: {
                Text(message).textSelection(.enabled)
            } actions: {
                Button("Start Engine") { Task { await model.connect() } }
                    .buttonStyle(.borderedProminent)
            }
        case .connected:
            if let id = model.selectedDraftID {
                if let draft = model.draft, draft.id == id {
                    DraftView(draft: draft)
                } else {
                    ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
                }
            } else if let state = model.state, state.project.id == model.selectedProjectID {
                ProjectView(state: state)
            } else if model.projects.isEmpty {
                ContentUnavailableView {
                    Label("No projects yet", systemImage: "point.3.connected.trianglepath.dotted")
                } description: {
                    Text("Start with a conversation: tell the lead what you want to find out, and it writes the brief a team of research agents works from. Or set up a project around code you want to improve.")
                } actions: {
                    Button("New Research") { model.newResearch() }
                        .buttonStyle(.borderedProminent)
                    Button("Improve Code…") { model.showNewProject = true }
                }
            } else if model.selectedProjectID == nil {
                ContentUnavailableView("Select a project", systemImage: "sidebar.left")
            } else {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
    }
}

struct Sidebar: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        @Bindable var model = model
        List(selection: $model.sidebarSelection) {
            if !model.drafts.isEmpty {
                Section("Being planned") {
                    ForEach(model.drafts) { d in
                        DraftRow(draft: d, activity: model.leadActivity[d.id]).tag(SidebarItem.draft(d.id))
                    }
                }
            }
            Section("Projects") {
                ForEach(model.projects) { p in
                    ProjectRow(project: p).tag(SidebarItem.project(p.id))
                }
            }
        }
        .safeAreaInset(edge: .bottom) {
            VStack(spacing: 8) {
                Button {
                    model.newResearch()
                } label: {
                    Label("New Research", systemImage: "plus.bubble")
                        .frame(maxWidth: .infinity)
                }
                .disabled(model.client == nil)
                .help("Plan a project in conversation with a lead agent")
                Button {
                    model.showNewProject = true
                } label: {
                    Label("Improve Code…", systemImage: "chart.line.downtrend.xyaxis")
                        .frame(maxWidth: .infinity)
                }
                .disabled(model.client == nil)
                .help("Set up a project that improves a metric your code reports")
                EngineStatus()
            }
            .padding(10)
        }
    }
}

struct DraftRow: View {
    let draft: DraftSummary
    let activity: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 6) {
                Image(systemName: draft.busy ? "ellipsis.bubble.fill" : "bubble.left")
                    .font(.caption)
                    .foregroundStyle(draft.busy ? Color.accentColor : Color.secondary)
                Text(draft.title).fontWeight(.medium).lineLimit(1)
            }
            Text(draft.busy ? (activity ?? "The lead is working…") : (draft.question.isEmpty ? "Not started" : draft.question))
                .font(.caption)
                .foregroundStyle(.secondary)
                .lineLimit(1)
        }
        .padding(.vertical, 2)
    }
}

struct ProjectRow: View {
    let project: ProjectSummary

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 6) {
                Circle()
                    .fill(project.running ? (project.held ? Color.orange : Color.green) : Color.secondary.opacity(0.4))
                    .frame(width: 7, height: 7)
                Text(project.name).fontWeight(.medium).lineLimit(1)
            }
            Text("v\(project.version) · \(project.findings) findings · \(project.working)/\(project.budget) agents")
                .font(.caption)
                .foregroundStyle(.secondary)
        }
        .padding(.vertical, 2)
    }
}

struct EngineStatus: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        HStack(spacing: 6) {
            Circle().fill(color).frame(width: 6, height: 6)
            Text(text).font(.caption).foregroundStyle(.secondary)
            Spacer()
        }
    }

    private var color: Color {
        switch model.connection {
        case .connected: return .green
        case .connecting, .stopping: return .orange
        case .failed: return .red
        }
    }

    private var text: String {
        switch model.connection {
        case .connected: return model.client.map { "Engine on port \($0.info.port)" } ?? "Engine connected"
        case .connecting: return "Connecting…"
        case .stopping: return "Stopping…"
        case .failed: return "Engine stopped"
        }
    }
}
