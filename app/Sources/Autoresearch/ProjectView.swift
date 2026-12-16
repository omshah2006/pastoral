import AutoresearchKit
import SwiftUI

struct ProjectView: View {
    @Environment(AppModel.self) private var model
    let state: ProjectState
    @State private var editingBudget = false

    var body: some View {
        @Bindable var model = model
        VStack(spacing: 0) {
            ProjectHeader(state: state)
            Divider()
            GraphView(state: state)
        }
        .navigationTitle(state.project.name)
        .inspector(isPresented: $model.showInspector) {
            InspectorView(state: state)
                .inspectorColumnWidth(min: 340, ideal: 420, max: 640)
        }
        .toolbar {
            ToolbarItemGroup(placement: .primaryAction) {
                if state.project.running {
                    Button {
                        model.pause()
                    } label: {
                        Label(state.project.held ? "Pausing…" : "Pause", systemImage: "pause.fill")
                    }
                    .disabled(state.project.held)
                    .help("Start no new agents or merges. Work in progress finishes.")
                } else {
                    Button {
                        model.run()
                    } label: {
                        Label("Run", systemImage: "play.fill")
                    }
                    .disabled(state.project.spent >= state.project.budget && state.queue.isEmpty)
                    .help("Work the project until it is idle or the budget is spent.")
                }
                Button {
                    model.showAsk = true
                } label: {
                    Label("Ask", systemImage: "questionmark.bubble")
                }
                .help("Add a question anywhere in the graph")
                Button {
                    editingBudget = true
                } label: {
                    Label("Budget", systemImage: "gauge.with.dots.needle.33percent")
                }
                .help("Change the total number of agents")
                .popover(isPresented: $editingBudget) { BudgetPopover(project: state.project) }
                Toggle(isOn: $model.hideClosed) {
                    Label("Hide closed", systemImage: "line.3.horizontal.decrease")
                }
                .help("Fold refuted, failed and parked branches")
                Button {
                    model.showInspector.toggle()
                } label: {
                    Label("Inspector", systemImage: "sidebar.right")
                }
            }
        }
    }
}

struct ProjectHeader: View {
    @Environment(AppModel.self) private var model
    let state: ProjectState

    private var project: ProjectSummary { state.project }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(project.question)
                .font(.title3.weight(.semibold))
                .lineLimit(2)
                .textSelection(.enabled)
            HStack(spacing: 14) {
                status
                metricProgress
                budget
                if project.usesClaude { usage } else { Chip(text: "Scripted agents (free demo)") }
                Spacer()
            }
            .font(.callout)
            if let notice = project.notice, ["budget", "paused", "error", "held"].contains(notice.kind) {
                Label(notice.message, systemImage: notice.kind == "error" ? "exclamationmark.triangle.fill" : "info.circle")
                    .font(.callout)
                    .foregroundStyle(notice.kind == "error" ? Color.red : Color.orange)
                    .lineLimit(2)
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var status: some View {
        HStack(spacing: 6) {
            if project.running && !project.held {
                ProgressView().controlSize(.small)
                Text("Running · \(project.active) \(project.active == 1 ? "agent" : "agents")")
                    .fixedSize()
            } else if project.held {
                Image(systemName: "pause.circle.fill").foregroundStyle(.orange)
                Text("Pausing")
            } else {
                Image(systemName: "moon.zzz").foregroundStyle(.secondary)
                Text("Idle")
            }
        }
    }

    /// The primary metric on main: baseline v0 → current version, validation split.
    @ViewBuilder private var metricProgress: some View {
        if let metric = project.primaryMetric,
           let first = state.versions.first?.val?[metric.name],
           let measured = state.versions.last(where: { $0.val?[metric.name] != nil }),
           let last = measured.val?[metric.name] {
            HStack(spacing: 4) {
                Chip(text: "v\(project.version)", color: .primary)
                Text("\(metric.name) \(Format.number(first, digits: 4))")
                    .foregroundStyle(.secondary)
                if measured.version > 0 {
                    Image(systemName: "arrow.right").font(.caption).foregroundStyle(.secondary)
                    Text(Format.number(last, digits: 4)).fontWeight(.semibold)
                }
                Text("val").font(.caption).foregroundStyle(.tertiary)
            }
            .help("Primary metric on main's validation split, from the baseline to now. Test is scored only at merges.")
        }
    }

    private var budget: some View {
        HStack(spacing: 6) {
            Gauge(value: Double(min(project.spent, project.budget)), in: 0...Double(max(project.budget, 1))) {
                EmptyView()
            }
            .gaugeStyle(.accessoryLinearCapacity)
            .frame(width: 70)
            .tint(project.spent >= project.budget ? .orange : .accentColor)
            Text("\(project.spent)/\(project.budget) agents")
                .fixedSize()
        }
        .help("Budget: each staffed node, extra seed round, replication and Doubt uses one agent.")
    }

    private var usage: some View {
        HStack(spacing: 4) {
            Image(systemName: "sparkle").foregroundStyle(.secondary)
            Text("\(project.usage.agentCalls) Claude calls · \(Format.cost(project.usage.costUsd))")
        }
        .help("Claude Code's own estimate at API rates, summed over this project's agent calls.")
    }
}

struct BudgetPopover: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    let project: ProjectSummary
    @State private var value: Int = 0

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Total agents").font(.headline)
            Text("\(project.spent) used. Every staffed node, extra seed round, replication and Doubt uses one.")
                .font(.caption)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                TextField("Budget", value: $value, format: .number)
                    .frame(width: 80)
                    .onSubmit(save)
                Stepper("", value: $value, in: project.spent...10_000).labelsHidden()
            }
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }
                Button("Save", action: save)
                    .keyboardShortcut(.defaultAction)
                    .disabled(value < project.spent || value == project.budget)
            }
        }
        .padding(14)
        .frame(width: 260)
        .onAppear { value = project.budget }
    }

    private func save() {
        guard value >= project.spent else { return }
        model.setBudget(value)
        dismiss()
    }
}
