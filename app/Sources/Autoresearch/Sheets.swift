import AppKit
import AutoresearchKit
import SwiftUI

/// How many agents may work at once. The engine accepts any positive number, but each agent is a
/// Claude Code process using the plan's usage, so the app keeps typos like 400 out.
enum BudgetLimits {
    static let range = 1...64
}

/// Project setup: the only settings screen. After it, the loop runs on its own.
struct NewProjectSheet: View {
    enum Source: String, CaseIterable, Identifiable {
        case toy = "Toy example"
        case repo = "My repository"
        var id: String { rawValue }
    }

    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss

    @State private var source: Source = .toy
    @State private var name = ""
    @State private var budget = 2
    @State private var realAgents = false
    @State private var baseline: URL?
    @State private var question = ""
    @State private var metricIndex = 0
    @State private var minEffect = MetricSpec.presets[0].minEffect
    @State private var guardrail = false
    @State private var guardrailIndex = 1
    @State private var maxRegression = 0.02
    @State private var creating = false
    @State private var createError: String?  // shown in the sheet: an alert can't appear over it

    var body: some View {
        VStack(spacing: 0) {
            Form {
                Section {
                    Picker("Start from", selection: $source) {
                        ForEach(Source.allCases) { Text($0.rawValue).tag($0) }
                    }
                    .pickerStyle(.segmented)
                    TextField("Name", text: $name, prompt: Text(defaultName))
                    if let nameProblem {
                        Text(nameProblem).font(.caption).foregroundStyle(.red)
                    }
                }
                if source == .toy {
                    toySection
                } else {
                    repoSection
                }
                Section {
                    LabeledContent("Budget") {
                        HStack {
                            TextField("Budget", value: $budget, format: .number)
                                .labelsHidden()  // inside a grouped form the label would be squeezed in beside the field
                                .frame(width: 50)
                            Stepper("", value: $budget, in: BudgetLimits.range).labelsHidden()
                            Text(budget == 1 ? "agent at once" : "agents at once").foregroundStyle(.secondary)
                        }
                    }
                } footer: {
                    Text(BudgetLimits.range.contains(budget)
                         ? "Each agent takes the next idea when it finishes, so the project keeps going until its queue is empty or you pause it. More agents means faster progress and faster use of your plan's usage."
                         : "Choose between \(BudgetLimits.range.lowerBound) and \(BudgetLimits.range.upperBound) agents at once.")
                        .foregroundStyle(BudgetLimits.range.contains(budget) ? Color.secondary : Color.red)
                }
            }
            .formStyle(.grouped)
            Divider()
            HStack {
                if creating { ProgressView().controlSize(.small) }
                if let createError {
                    Label(createError, systemImage: "exclamationmark.triangle.fill")
                        .font(.callout).foregroundStyle(.red).lineLimit(3)
                        .textSelection(.enabled)
                }
                Spacer()
                Button("Cancel") { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Button("Create and Run") { create() }
                    .keyboardShortcut(.defaultAction)
                    .disabled(!valid || creating)
            }
            .padding(14)
        }
        .frame(width: 560, height: source == .toy ? 480 : 720)
    }

    private var toySection: some View {
        Section {
            Text("A logistic-regression baseline on synthetic data, with a cross-entropy loss target and an accuracy guardrail.")
                .foregroundStyle(.secondary)
            Toggle("Use real Claude agents", isOn: $realAgents)
        } footer: {
            Text(realAgents
                 ? "Agents run as Claude Code on your login, one session per node. This uses your plan's usage."
                 : "Scripted agents replay a fixed plan in seconds and cost nothing. Good for seeing the whole loop.")
                .foregroundStyle(.secondary)
        }
    }

    @ViewBuilder private var repoSection: some View {
        Section("Baseline") {
            LabeledContent("Folder") {
                HStack {
                    Text(baseline?.path ?? "None chosen")
                        .lineLimit(1)
                        .truncationMode(.middle)
                        .foregroundStyle(baseline == nil ? .secondary : .primary)
                    Button("Choose…", action: chooseFolder)
                }
            }
            if let baseline, !hasManifest(baseline) {
                Label("This folder has no .autoresearch/project.json with an entrypoint.", systemImage: "exclamationmark.triangle")
                    .foregroundStyle(.orange)
            }
            TextField("Root question", text: $question, prompt: Text("What do you want to find out?"), axis: .vertical)
                .lineLimit(2...4)
        }
        Section {
            Picker("Primary metric", selection: $metricIndex) {
                ForEach(MetricSpec.presets.indices, id: \.self) { i in
                    let m = MetricSpec.presets[i]
                    Text("\(m.name) (\(m.direction == "min" ? "lower" : "higher") is better)").tag(i)
                }
            }
            .onChange(of: metricIndex) { _, i in
                minEffect = MetricSpec.presets[i].minEffect
                if guardrailIndex == i { guardrailIndex = guardrailChoices.first ?? 0 }
            }
            LabeledContent("Minimum effect") {
                TextField("Minimum effect", value: $minEffect, format: .number).labelsHidden().frame(width: 90)
            }
            Toggle("Guardrail", isOn: $guardrail)
            if guardrail {
                // A guardrail protects a different metric from the one being improved.
                Picker("Guardrail metric", selection: $guardrailIndex) {
                    ForEach(guardrailChoices, id: \.self) { i in Text(MetricSpec.presets[i].name).tag(i) }
                }
                LabeledContent("May worsen by at most") {
                    TextField("Max regression", value: $maxRegression, format: .percent).labelsHidden().frame(width: 90)
                }
            }
        } header: {
            Text("Evaluation contract")
        } footer: {
            Text("Fixed for the project. Agents may pre-register a stricter minimum effect, never a looser one. Agents are Claude Code on your login.")
                .foregroundStyle(.secondary)
        }
    }

    /// A name the engine accepts: letters, digits, '.', '_' or '-', starting with a letter or digit,
    /// at most 64 characters, and not already taken.
    private var defaultName: String {
        let raw = source == .toy ? "toy-logreg" : (baseline?.lastPathComponent ?? "project")
        var base = String(raw.map { $0.isASCII && ($0.isLetter || $0.isNumber || "._-".contains($0)) ? $0 : "-" })
        base = base.trimmingCharacters(in: CharacterSet(charactersIn: "._-"))
        base = String((base.isEmpty ? "project" : base).prefix(56))
        let taken = Set(model.projects.map { $0.name.lowercased() })  // project folders: the disk ignores case
        var candidate = base
        var n = 2
        while taken.contains(candidate.lowercased()) {
            candidate = "\(base)-\(n)"
            n += 1
        }
        return candidate
    }

    private var typedName: String { name.trimmingCharacters(in: .whitespaces) }

    /// Why the typed name won't do, so the sheet can say so before the engine refuses it.
    private var nameProblem: String? {
        guard !typedName.isEmpty else { return nil }
        if typedName.wholeMatch(of: /[A-Za-z0-9][A-Za-z0-9._-]{0,63}/) == nil {
            return "Use up to 64 letters, digits, '.', '_' or '-', starting with a letter or digit."
        }
        if let other = model.projects.first(where: { $0.name.lowercased() == typedName.lowercased() }) {
            return other.name == typedName ? "A project with this name exists."
                : "\(other.name) already uses this name (names ignore upper and lower case)."
        }
        return nil
    }

    private var guardrailChoices: [Int] { MetricSpec.presets.indices.filter { $0 != metricIndex } }

    private var valid: Bool {
        guard BudgetLimits.range.contains(budget), nameProblem == nil else { return false }
        if source == .toy { return true }
        return baseline != nil && !question.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && minEffect >= 0
            && (!guardrail || (guardrailIndex != metricIndex && maxRegression >= 0))
    }

    private func hasManifest(_ url: URL) -> Bool {
        FileManager.default.fileExists(atPath: url.appendingPathComponent(".autoresearch/project.json").path)
    }

    private func chooseFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.prompt = "Use as Baseline"
        if panel.runModal() == .OK { baseline = panel.url }
    }

    private func create() {
        let projectName = typedName.isEmpty ? defaultName : typedName
        var request = CreateProjectRequest(name: projectName, budget: budget)
        if source == .toy {
            request.example = "toy"
            request.agent = realAgents ? "claude" : "scripted"
        } else {
            var metric = MetricSpec.presets[metricIndex]
            metric.minEffect = minEffect
            var metrics = [metric]
            var guardrails: [GuardrailSpec] = []
            if guardrail {
                let g = MetricSpec.presets[guardrailIndex]
                if g.name != metric.name { metrics.append(g) }
                guardrails.append(GuardrailSpec(metric: g.name, direction: g.direction, maxRegression: maxRegression))
            }
            request.baseline = baseline?.path
            request.question = question.trimmingCharacters(in: .whitespacesAndNewlines)
            request.contract = ContractSpec(metrics: metrics, guardrails: guardrails)
        }
        creating = true
        createError = nil
        Task {
            createError = await model.createProject(request)
            creating = false
            if createError == nil { dismiss() }
        }
    }
}

/// Ask adds a question anywhere in the graph: under the selected node, or as a new root.
struct AskSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    @State private var question = ""
    @State private var attach = true

    private var parent: String? {
        if case .node(let label) = model.selection { return label }
        return nil
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Ask a question").font(.headline)
            Text("An agent will survey it and propose hypotheses, which run like any others.")
                .font(.callout)
                .foregroundStyle(.secondary)
            TextField("What do you want to know?", text: $question, axis: .vertical)
                .lineLimit(3...6)
                .textFieldStyle(.roundedBorder)
            if let parent {
                Toggle("Attach to \(parent)", isOn: $attach)
            }
            HStack {
                Spacer()
                Button("Cancel") { dismiss() }.keyboardShortcut(.cancelAction)
                Button("Ask") {
                    model.ask(question.trimmingCharacters(in: .whitespacesAndNewlines), parent: attach ? parent : nil)
                    dismiss()
                }
                .keyboardShortcut(.defaultAction)
                .disabled(question.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }
        }
        .padding(18)
        .frame(width: 480)
    }
}
