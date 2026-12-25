import AutoresearchKit
import SwiftUI

struct ProjectView: View {
    @Environment(AppModel.self) private var model
    let state: ProjectState
    @State private var editingBudget = false
    @AppStorage("inspectorWidth") private var inspectorWidth = 420.0

    var body: some View {
        @Bindable var model = model
        // The inspector is laid out here rather than with .inspector, whose column divider runs up through the
        // toolbar. This one starts below it, so the toolbar reads as one band across the window.
        HStack(spacing: 0) {
            VStack(spacing: 0) {
                ProjectHeader(state: state)
                Divider()
                GraphView(state: state)
            }
            .frame(minWidth: 360)
            if model.showInspector {
                InspectorResizer(width: $inspectorWidth)
                InspectorView(state: state)
                    .frame(width: inspectorWidth)
            }
        }
        .navigationTitle(state.project.name)
        .searchable(text: $model.searchText, placement: .toolbar, prompt: "Filter ideas and hypotheses")
        .toolbar {
            ToolbarItemGroup(placement: .primaryAction) {
                if state.project.running && state.project.held {
                    Button {
                        model.run()  // the engine lifts the pause; agents start again right away
                    } label: {
                        Label("Resume", systemImage: "play.fill")
                    }
                    .help("Pausing: work in progress is finishing. Resume starts agents again now.")
                } else if state.project.running {
                    Button {
                        model.pause()
                    } label: {
                        Label("Pause", systemImage: "pause.fill")
                    }
                    .help("Start no new agents or merges. Work in progress finishes.")
                } else {
                    Button {
                        model.run()
                    } label: {
                        Label("Run", systemImage: "play.fill")
                    }
                    .help("Agents take ideas from the queue until it's empty or you pause.")
                }
                Button {
                    model.showFindings = true
                } label: {
                    Label("Findings", systemImage: "checkmark.seal")
                }
                .help("Browse every finding")
                .keyboardShortcut("f", modifiers: [.command, .shift])
                Button {
                    model.showAsk = true
                } label: {
                    Label("Ask", systemImage: "questionmark.bubble")
                }
                .help("Add a question anywhere in the graph")
                Button {
                    editingBudget = true
                } label: {
                    Label("Agents", systemImage: "person.2")
                }
                .help("How many agents work at once")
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
                if project.usesAI {
                    agentMenu
                    if project.usesClaude { usage }
                } else { Chip(text: "Scripted agents (free demo)") }
                Spacer()
            }
            .font(.callout)
            if let directions = state.directions, !directions.isEmpty || project.isOpenEnded {
                DirectionsBar(directions: directions)
            }
            if let notice = project.notice, ["paused", "error", "held", "saturated"].contains(notice.kind) {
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

    /// The provider this project's agents run on; switching applies to the next agent that starts.
    private var agentMenu: some View {
        Menu {
            ForEach(ProviderStatus.order, id: \.self) { key in
                let status = model.providers[key]
                Button {
                    Task { await model.setProjectAgent(project.id, key) }
                } label: {
                    if key == project.agent { Label(status?.name ?? key, systemImage: "checkmark") }
                    else { Text(status?.name ?? ProviderStatus.names[key] ?? key) }
                }
                .disabled(key != "claude" && status?.ready != true)
            }
        } label: {
            Label(project.agentName, systemImage: "person.2")
        }
        .menuStyle(.borderlessButton)
        .fixedSize()
        .help("Agents run on \(project.agentName). Agents already working finish on it; new ones use your choice.")
        .task { await model.loadProviders() }
    }

    private var status: some View {
        HStack(spacing: 6) {
            if project.running && !project.held {
                ProgressView().controlSize(.small)
                Text("Running").fixedSize()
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

    /// Agents working now against the most allowed at once.
    private var budget: some View {
        HStack(spacing: 6) {
            Gauge(value: Double(min(project.working, project.budget)), in: 0...Double(max(project.budget, 1))) {
                EmptyView()
            }
            .gaugeStyle(.accessoryLinearCapacity)
            .frame(width: 50)
            Text(project.running ? "\(project.working) of \(project.budget) agents working"
                                 : "\(project.budget) \(project.budget == 1 ? "agent" : "agents") at once")
                .fixedSize()
        }
        .help("Budget: how many agents work at once. Each takes the next idea when it finishes.")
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
            Text("Agents at once").font(.headline)
            Text("Each agent takes the next idea when it finishes. More agents means faster progress and faster use of your plan's usage. Replications and Doubt retests don't need an agent.")
                .font(.caption)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                TextField("Budget", value: $value, format: .number)
                    .frame(width: 80)
                    .onSubmit(save)
                Stepper("", value: $value, in: BudgetLimits.range).labelsHidden()
            }
            if !BudgetLimits.range.contains(value) {
                Text("Choose between \(BudgetLimits.range.lowerBound) and \(BudgetLimits.range.upperBound).")
                    .font(.caption).foregroundStyle(.red)
            }
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Button("Save", action: save)
                    .keyboardShortcut(.defaultAction)
                    .disabled(!BudgetLimits.range.contains(value) || value == project.budget)
            }
        }
        .padding(14)
        .frame(width: 260)
        .onAppear { value = project.budget }
    }

    private func save() {
        guard BudgetLimits.range.contains(value) else { return }
        model.setBudget(value)
        dismiss()
    }
}


/// The research map: each direction with its record. Results per test decide how many agents each one gets.
struct DirectionsBar: View {
    let directions: [DirectionView]
    @State private var adding = false

    var body: some View {
        HStack(spacing: 6) {
            Text("Map").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(directions.filter { !$0.isRetired }) { DirectionChip(direction: $0) }
                    let retired = directions.filter(\.isRetired)
                    if !retired.isEmpty {
                        Menu("\(retired.count) retired") {
                            ForEach(retired) { d in Text("\(d.label) \(d.name): \(d.reason ?? "retired")") }
                        }
                        .menuStyle(.borderlessButton)
                        .fixedSize()
                        .font(.caption)
                    }
                }
            }
            Button {
                adding = true
            } label: {
                Image(systemName: "plus.circle")
            }
            .buttonStyle(.plain)
            .foregroundStyle(.secondary)
            .help("Open a direction")
            .popover(isPresented: $adding) { AddDirectionPopover() }
        }
    }
}

struct DirectionChip: View {
    let direction: DirectionView
    @State private var showing = false

    var body: some View {
        Button {
            showing = true
        } label: {
            HStack(spacing: 4) {
                Circle().fill(color).frame(width: 6, height: 6)
                Text(direction.label).font(.caption.monospaced().weight(.semibold))
                    .foregroundStyle(Color(nsColor: .labelColor))
                Text(direction.name).font(.caption).lineLimit(1)
                    .foregroundStyle(Color(nsColor: .labelColor))
                if direction.findings > 0 {
                    Text("\(direction.findings)").font(.caption2.weight(.bold)).foregroundStyle(.green).monospacedDigit()
                }
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 4)
            .glassCapsule()
        }
        .buttonStyle(.plain)
        .help("\(direction.description)\n\(record)")
        .popover(isPresented: $showing) { DirectionPopover(direction: direction) }
    }

    private var color: Color { direction.state == "open" ? .green : .secondary.opacity(0.5) }
    private var record: String {
        "\(direction.tests) tests · \(direction.findings) findings · \(direction.surprises) confirmed surprises · \(direction.waiting) waiting"
    }
}

struct DirectionPopover: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    let direction: DirectionView
    @State private var reason = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("\(direction.label) · \(direction.name)").font(.headline)
                Spacer()
                Chip(text: direction.state == "quiet" ? "Quiet" : "Open", color: direction.state == "open" ? .green : .secondary)
            }
            if !direction.description.isEmpty {
                Text(direction.description).fixedSize(horizontal: false, vertical: true)
            }
            Grid(alignment: .leading, horizontalSpacing: 12, verticalSpacing: 3) {
                GridRow { Text("Tests").foregroundStyle(.secondary); Text("\(direction.tests)") }
                GridRow { Text("Findings").foregroundStyle(.secondary); Text("\(direction.findings)") }
                GridRow { Text("Confirmed surprises").foregroundStyle(.secondary); Text("\(direction.surprises)") }
                GridRow { Text("Ideas waiting").foregroundStyle(.secondary); Text("\(direction.waiting)") }
            }
            .font(.callout)
            Text(direction.state == "quiet"
                 ? "Quiet: nothing in its last tests earned a finding or a confirmed surprise, so agents work elsewhere. Run gives it more tests."
                 : "Agents go to directions in proportion to their findings (and half of their confirmed surprises) per test.")
                .font(.caption).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            if let reason = direction.reason, !reason.isEmpty {
                Text("Opened: \(reason)").font(.caption).foregroundStyle(.tertiary)
            }
            Divider()
            HStack {
                TextField("Why retire it?", text: $reason)
                Button("Retire") {
                    model.retireDirection(direction.label, reason: reason.isEmpty ? "retired by you" : reason)
                    dismiss()
                }
            }
            Text("Its waiting ideas are set aside, not deleted.").font(.caption).foregroundStyle(.secondary)
        }
        .padding(14)
        .frame(width: 320)
    }
}

struct AddDirectionPopover: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var name = ""
    @State private var description = ""

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Open a direction").font(.headline)
            TextField("Name (2-6 words)", text: $name)
            TextField("What belongs in it, and why it might pay off", text: $description, axis: .vertical)
                .lineLimit(2...4)
            Text("An agent proposes its first ideas next. How many agents it gets after that depends on its results.")
                .font(.caption).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Open") {
                    model.addDirection(name: name.trimmingCharacters(in: .whitespaces), description: description)
                    dismiss()
                }
                .keyboardShortcut(.defaultAction)
                .disabled(name.trimmingCharacters(in: .whitespaces).isEmpty)
            }
        }
        .padding(14)
        .frame(width: 320)
    }
}

/// The inspector's left edge: a hairline you can drag to resize it (340 to 640 points).
struct InspectorResizer: View {
    @Binding var width: Double
    @State private var start: Double?

    static let range = 340.0...640.0

    var body: some View {
        Divider()
            .overlay {
                Color.clear
                    .frame(width: 8)
                    .contentShape(Rectangle())
                    .onHover { inside in
                        if inside { NSCursor.resizeLeftRight.push() } else { NSCursor.pop() }
                    }
                    .gesture(DragGesture(minimumDistance: 1, coordinateSpace: .global)
                        .onChanged { drag in
                            let base = start ?? width
                            start = base
                            width = min(max(base - drag.translation.width, Self.range.lowerBound), Self.range.upperBound)
                        }
                        .onEnded { _ in start = nil })
            }
    }
}
