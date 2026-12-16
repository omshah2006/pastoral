import AppKit
import AutoresearchKit
import SwiftUI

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

    var body: some View {
        VStack(spacing: 0) {
            Form {
                Section {
                    Picker("Start from", selection: $source) {
                        ForEach(Source.allCases) { Text($0.rawValue).tag($0) }
                    }
                    .pickerStyle(.segmented)
                    TextField("Name", text: $name, prompt: Text(defaultName))
                }
                if source == .toy {
                    toySection
                } else {
                    repoSection
                }
                Section {
                    LabeledContent("Budget") {
                        HStack {
                            TextField("Budget", value: $budget, format: .number).frame(width: 50)
                            Stepper("", value: $budget, in: 1...64).labelsHidden()
                            Text(budget == 1 ? "agent at once" : "agents at once").foregroundStyle(.secondary)
                        }
                    }
                } footer: {
                    Text("Each agent takes the next idea when it finishes, so the project keeps going until its queue is empty or you pause it. More agents means faster progress and faster use of your plan's usage.")
                        .foregroundStyle(.secondary)
                }
            }
            .formStyle(.grouped)
            Divider()
            HStack {
                if creating { ProgressView().controlSize(.small) }
                Spacer()
                Button("Cancel") { dismiss() }
                    .keyboardShortcut(.cancelAction)
                Button("Create and Run") { create() }
                    .keyboardShortcut(.defaultAction)
                    .disabled(!valid || creating)
            }
            .padding(14)
        }
        .frame(width: 560, height: source == .toy ? 430 : 640)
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
            TextField("Root question", text: $question, axis: .vertical)
                .lineLimit(2...4)
        }
        Section {
            Picker("Primary metric", selection: $metricIndex) {
                ForEach(MetricSpec.presets.indices, id: \.self) { i in
                    let m = MetricSpec.presets[i]
                    Text("\(m.name) (\(m.direction == "min" ? "lower" : "higher") is better)").tag(i)
                }
            }
            .onChange(of: metricIndex) { _, i in minEffect = MetricSpec.presets[i].minEffect }
            LabeledContent("Minimum effect") {
                TextField("Minimum effect", value: $minEffect, format: .number).frame(width: 90)
            }
            Toggle("Guardrail", isOn: $guardrail)
            if guardrail {
                Picker("Guardrail metric", selection: $guardrailIndex) {
                    ForEach(MetricSpec.presets.indices, id: \.self) { i in Text(MetricSpec.presets[i].name).tag(i) }
                }
                LabeledContent("May worsen by at most") {
                    TextField("Max regression", value: $maxRegression, format: .percent).frame(width: 90)
                }
            }
        } header: {
            Text("Evaluation contract")
        } footer: {
            Text("Fixed for the project. Agents may pre-register a stricter minimum effect, never a looser one. Agents are Claude Code on your login.")
                .foregroundStyle(.secondary)
        }
    }

    private var defaultName: String {
        let base = source == .toy ? "toy-logreg" : (baseline?.lastPathComponent ?? "project")
        let taken = Set(model.projects.map(\.name))
        var candidate = base.replacingOccurrences(of: " ", with: "-")
        var n = 2
        while taken.contains(candidate) {
            candidate = "\(base)-\(n)"
            n += 1
        }
        return candidate
    }

    private var valid: Bool {
        guard budget >= 1 else { return false }
        if source == .toy { return true }
        return baseline != nil && !question.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty && minEffect >= 0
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
        let projectName = name.trimmingCharacters(in: .whitespaces).isEmpty ? defaultName : name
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
        Task {
            let ok = await model.createProject(request)
            creating = false
            if ok { dismiss() }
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
