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
            detail
        }
        .sheet(isPresented: $model.showNewProject) { NewProjectSheet() }
        .sheet(isPresented: $model.showAsk) { AskSheet() }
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
            if let state = model.state, state.project.id == model.selectedProjectID {
                ProjectView(state: state)
            } else if model.projects.isEmpty {
                ContentUnavailableView {
                    Label("No projects yet", systemImage: "point.3.connected.trianglepath.dotted")
                } description: {
                    Text("A project is a root question, a baseline repo, an evaluation contract and how many agents may work at once. Agents take it from there.")
                } actions: {
                    Button("New Project…") { model.showNewProject = true }
                        .buttonStyle(.borderedProminent)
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
        List(selection: $model.selectedProjectID) {
            Section("Projects") {
                ForEach(model.projects) { p in
                    ProjectRow(project: p).tag(p.id)
                }
            }
        }
        .safeAreaInset(edge: .bottom) {
            VStack(spacing: 8) {
                Button {
                    model.showNewProject = true
                } label: {
                    Label("New Project", systemImage: "plus")
                        .frame(maxWidth: .infinity)
                }
                .disabled(model.client == nil)
                EngineStatus()
            }
            .padding(10)
        }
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
            Text("v\(project.version) · \(project.findings) findings · \(project.active)/\(project.budget) agents")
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
        case .connecting: return .orange
        case .failed: return .red
        }
    }

    private var text: String {
        switch model.connection {
        case .connected: return model.client.map { "Engine on port \($0.info.port)" } ?? "Engine connected"
        case .connecting: return "Connecting…"
        case .failed: return "Engine stopped"
        }
    }
}
