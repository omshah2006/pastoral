import AutoresearchKit
import Charts
import SwiftUI

struct InspectorView: View {
    @Environment(AppModel.self) private var model
    let state: ProjectState

    var body: some View {
        @Bindable var model = model
        VStack(spacing: 0) {
            Picker("", selection: $model.inspectorTab) {
                Text("Details").tag(InspectorTab.details)
                Text("Lead").tag(InspectorTab.lead)
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            Divider()
            switch model.inspectorTab {
            case .details: details
            case .lead: ProjectChatView()
            }
        }
    }

    @ViewBuilder private var details: some View {
        switch model.selection {
        case .node(let label):
            if let detail = model.nodeDetail, detail.label == label {
                NodeDetailView(detail: detail, project: state.project)
            } else {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        case .finding(let label):
            FindingsPanel(state: state, focus: label)
        case nil:
            FindingsPanel(state: state, focus: nil)
        }
    }
}

/// The project's conversation with its lead, beside the graph.
struct ProjectChatView: View {
    @Environment(AppModel.self) private var model

    var body: some View {
        if let chat = model.projectChat, chat.projectId == model.selectedProjectID {
            ChatPanel(messages: chat.messages, busy: chat.busy, activity: model.leadActivity[chat.id] ?? chat.activity,
                      prompt: "Message the lead",
                      empty: AnyView(LeadIntro()),
                      suggestions: ["How is it going?", "What do the findings so far mean?",
                                    "What should the loop try next?"],
                      send: model.sendToProjectLead)
        } else {
            ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
                .task { await model.loadProjectChat() }
        }
    }
}

private struct LeadIntro: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Image(systemName: "bubble.left.and.text.bubble.right")
                .font(.system(size: 26, weight: .light))
                .foregroundStyle(.secondary)
            Text("Talk to the lead").font(.title3.weight(.semibold))
            Text("It knows every finding and hypothesis. Ask what the results mean, or ask it to open or retire a direction, or put a question to the research loop.")
                .foregroundStyle(.secondary)
                .lineSpacing(2)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.top, 24)
    }
}

// MARK: - Findings

/// Top to bottom: the progress chart, then one card per finding.
struct FindingsPanel: View {
    @Environment(AppModel.self) private var model
    let state: ProjectState
    let focus: String?

    var body: some View {
        ScrollViewReader { proxy in
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    HStack {
                        Text("Findings").font(.title3.weight(.semibold))
                        Spacer()
                        if focus != nil {
                            Button("Show all") { model.selection = nil }.buttonStyle(.link)
                        }
                        if !state.findings.isEmpty {
                            Button("Open browser") { model.showFindings = true }.buttonStyle(.link)
                        }
                    }
                    if let metric = state.project.primaryMetric, !state.versions.isEmpty {
                        ProgressChart(versions: state.versions, metric: metric)
                    }
                    if state.findings.isEmpty {
                        Text("No findings yet. A hypothesis becomes a finding once its pre-registered test supports it. A result picked from a sweep or refined over several trials must also hold up on fresh data.")
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    ForEach(state.findings.reversed()) { finding in
                        FindingCard(finding: finding, project: state.project, highlighted: finding.label == focus)
                            .id(finding.label)
                    }
                }
                .padding(16)
            }
            .onAppear { if let focus { proxy.scrollTo(focus, anchor: .top) } }
            .onChange(of: focus) { _, new in
                if let new { withAnimation { proxy.scrollTo(new, anchor: .top) } }
            }
        }
    }
}

/// Main's primary metric across versions: validation as a filled line with each finding marked on it,
/// test dashed. Hover for a version's numbers.
struct ProgressChart: View {
    let allVersions: [BaselineVersion]
    let metric: MetricView
    @State private var hovered: Int?

    init(versions: [BaselineVersion], metric: MetricView) {
        allVersions = versions
        self.metric = metric
    }

    /// A version appears once main has been measured on it (just after a merge it hasn't yet).
    private var versions: [BaselineVersion] { allVersions.filter { $0.val?[metric.name] != nil } }

    /// The y range, padded, so the fill under the validation line has a floor.
    private var domain: ClosedRange<Double> {
        let values = versions.flatMap { [$0.val?[metric.name], $0.test?[metric.name]].compactMap { $0 } }
        guard let lo = values.min(), let hi = values.max() else { return 0...1 }
        let pad = max((hi - lo) * 0.15, abs(hi) * 0.01, 1e-6)
        return (lo - pad)...(hi + pad)
    }

    var body: some View {
        let floor = domain.lowerBound
        VStack(alignment: .leading, spacing: 6) {
            Text("\(metric.name) on main (\(metric.lowerIsBetter ? "lower" : "higher") is better)")
                .font(.caption)
                .foregroundStyle(.secondary)
            Chart {
                ForEach(versions) { v in
                    if let val = v.val?[metric.name] {
                        AreaMark(x: .value("Version", v.version), yStart: .value("Floor", floor),
                                 yEnd: .value(metric.name, val))
                            .foregroundStyle(LinearGradient(colors: [.blue.opacity(0.22), .blue.opacity(0.02)],
                                                            startPoint: .top, endPoint: .bottom))
                        LineMark(x: .value("Version", v.version), y: .value(metric.name, val),
                                 series: .value("Split", "Validation"))
                            .foregroundStyle(by: .value("Split", "Validation"))
                        PointMark(x: .value("Version", v.version), y: .value(metric.name, val))
                            .foregroundStyle(v.note?.hasPrefix("revert") == true ? Color.red : Color.blue)
                            .symbolSize(v.finding != nil ? 64 : 18)
                            .annotation(position: .top, spacing: 5,
                                        overflowResolution: .init(x: .fit(to: .chart), y: .fit(to: .chart))) {
                                if let finding = v.finding {
                                    Text(finding).font(.caption2.weight(.semibold)).foregroundStyle(.blue).fixedSize()
                                } else if v.note?.hasPrefix("revert") == true {
                                    Text("revert").font(.caption2).foregroundStyle(.red).fixedSize()
                                }
                            }
                    }
                    if let test = v.test?[metric.name] {
                        LineMark(x: .value("Version", v.version), y: .value(metric.name, test),
                                 series: .value("Split", "Test"))
                            .foregroundStyle(by: .value("Split", "Test"))
                            .lineStyle(StrokeStyle(lineWidth: 1.5, dash: [4, 3]))
                    }
                }
                if let hovered, let v = versions.first(where: { $0.version == hovered }) {
                    RuleMark(x: .value("Version", v.version))
                        .foregroundStyle(Color.secondary.opacity(0.35))
                        .annotation(position: .top, spacing: 0,
                                    overflowResolution: .init(x: .fit(to: .chart), y: .disabled)) {
                            tooltip(v)
                        }
                }
            }
            .chartForegroundStyleScale(["Validation": Color.blue, "Test": Color.purple])
            .chartXSelection(value: $hovered)
            .chartXAxis {
                AxisMarks(values: versions.map(\.version)) { value in
                    AxisGridLine()
                    AxisValueLabel { if let v = value.as(Int.self) { Text("v\(v)") } }
                }
            }
            .chartYScale(domain: domain)
            .chartXScale(domain: -0.3...(Double(versions.last?.version ?? 0) + 0.3))
            .chartLegend(position: .bottom, alignment: .leading)
            .frame(height: 180)
        }
    }

    private func tooltip(_ v: BaselineVersion) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(v.finding.map { "v\(v.version) · \($0)" } ?? "v\(v.version)").font(.caption.weight(.semibold))
            if let val = v.val?[metric.name] { Text("val \(Format.number(val, digits: 4))") }
            if let test = v.test?[metric.name] { Text("test \(Format.number(test, digits: 4))").foregroundStyle(.purple) }
            if let note = v.note, v.finding == nil { Text(note).foregroundStyle(.secondary).lineLimit(2) }
        }
        .font(.caption)
        .padding(.horizontal, 8)
        .padding(.vertical, 5)
        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 6, style: .continuous))
        .frame(maxWidth: 200)
    }
}

struct FindingCard: View {
    /// How a finding earned its place: one deterministic run, or a statistical test (repeated on fresh data
    /// when it came from exploration). Findings from before the choice existed were all statistical and replicated.
    static func evidence(_ provenance: JSONValue?) -> String {
        let n = provenance?["discovery"]?["primary"]?["n_treatment"]?.description ?? "?"
        switch provenance?["evidence"]?.string {
        case "deterministic": return "Deterministic: one run"
        case "statistical": return provenance?["confirmation"]?.string == nil
            ? "Statistical: \(n) seeds, first pre-registered trial" : "Statistical: \(n) seeds, then confirmed"
        default: return "Statistical: \(n) seeds, then replicated"
        }
    }

    @Environment(AppModel.self) private var model
    let finding: Finding
    let project: ProjectSummary
    let highlighted: Bool
    @State private var confirmDoubt = false

    private var minEffect: Double {
        if case .number(let n)? = finding.provenance?["discovery"]?["min_effect"] { return n }
        return project.contract.metrics.first { $0.name == finding.metric }?.minEffect ?? 0
    }

    private var evidence: String {
        let runs = finding.checkKind == "computation" ? "runs" : "per arm"
        let tail = "n=\(finding.nSeeds) \(runs) · measured on v\(finding.measuredOnVersion)"
        switch finding.checkKind {
        case "proof":
            return "Proved in Lean with Mathlib · checked on v\(finding.measuredOnVersion)"
        case "computation":
            return "Passed on every run (measure: \(finding.metric)) · \(tail)"
        case "comparison":
            return "\(finding.metric), treatment minus control · p\u{00A0}\(Format.pValue(finding.pValue)) · \(tail)"
        default:
            return "Improvement in \(finding.metric) · p\u{00A0}\(Format.pValue(finding.pValue)) · \(tail)"
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                Text(finding.label).font(.system(.headline, design: .monospaced))
                Chip(text: finding.isEstablished ? "Established" : finding.status == "withdrawn" ? "Withdrawn" : "Reverted",
                     color: finding.isEstablished ? .green : .red)
                Chip(text: finding.isImprovement ? "Merged into main" : (finding.checkKind?.capitalized ?? "Explanation"))
                if finding.stale { Chip(text: "Stale", color: .orange) }
                Spacer()
                Button {
                    confirmDoubt = true
                } label: {
                    Label("Doubt", systemImage: "questionmark.diamond")
                }
                .disabled(!finding.isEstablished)
                .help("Retest this finding on the current main")
            }
            Text(finding.claim)
                .font(.body.weight(.medium))
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
            if let novelty = finding.novelty { NoveltyLine(label: novelty, note: finding.noveltyNote, sources: finding.noveltySources ?? []) }
            if finding.checkKind != "computation" && finding.checkKind != "proof" {
                EffectFigure(effect: finding.effect, low: finding.ciLow, high: finding.ciHigh, minEffect: minEffect,
                             metric: finding.metric)
            }
            Text(evidence)
                .font(.caption)
                .foregroundStyle(.secondary)
            if !finding.doubts.isEmpty {
                VStack(alignment: .leading, spacing: 3) {
                    ForEach(Array(finding.doubts.enumerated()), id: \.offset) { _, doubt in
                        let version = doubt.result?["version"]?.description ?? "?"
                        Label("Doubt on v\(version): \(doubt.verdict == "supported" ? "held up" : doubt.verdict)",
                              systemImage: doubt.verdict == "supported" ? "checkmark.seal" : "xmark.seal")
                            .font(.caption)
                            .foregroundStyle(doubt.verdict == "supported" ? Color.green : Color.red)
                    }
                }
            }
            DisclosureGroup("Provenance") {
                VStack(alignment: .leading, spacing: 4) {
                    FactRow(label: "Hypothesis", value: finding.node)
                    FactRow(label: "Pre-registration", value: Format.shortSHA(finding.provenance?["preregistration_sha256"]?.description), monospaced: true)
                    FactRow(label: "Treatment", value: Format.shortSHA(finding.provenance?["treatment_commit"]?.description), monospaced: true)
                    if let merge = finding.mergeCommit { FactRow(label: "Merge", value: Format.shortSHA(merge), monospaced: true) }
                    FactRow(label: "Evidence", value: Self.evidence(finding.provenance))
                    if let why = finding.provenance?["confirmation"]?.string {
                        FactRow(label: "Confirmed because", value: why)
                    }
                    if let split = finding.provenance?["replication_split"]?.string, split != "val" {
                        FactRow(label: "Confirmed on", value: "held-back data (\(split))")
                    }
                    FactRow(label: "Discovery runs", value: finding.provenance?["discovery_seeds"]?.description ?? "—")
                    if let seeds = finding.provenance?["replication_seeds"], seeds != .null {
                        FactRow(label: finding.provenance?["confirmation"]?.string == nil ? "Recheck seeds" : "Confirmation seeds",
                                value: seeds.description)
                    }
                    FactRow(label: "Recorded", value: Format.timestamp(finding.createdAt))
                }
                .padding(.top, 4)
            }
            .font(.callout)
        }
        .padding(12)
        .background(RoundedRectangle(cornerRadius: 10, style: .continuous).fill(Color(nsColor: .controlBackgroundColor)))
        .overlay(RoundedRectangle(cornerRadius: 10, style: .continuous)
            .strokeBorder(highlighted ? Color.accentColor : Color.secondary.opacity(0.15), lineWidth: highlighted ? 2 : 1))
        .confirmationDialog("Retest \(finding.label) on the current main?", isPresented: $confirmDoubt) {
            Button("Doubt \(finding.label)") { model.doubt(finding.label) }
        } message: {
            Text("This reruns the experiment on the current main (fresh seeds, unless it is deterministic); no agent is needed. If the finding doesn't hold up, main reverts it and later findings are rechecked.")
        }
    }
}

/// What a search of prior work found: new, an extension of prior work, already known, or contradicted.
struct NoveltyLine: View {
    let label: String
    let note: String?
    let sources: [SourceRef]

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 6) {
                Chip(text: title, color: color)
                if let first = sources.first {
                    if let url = first.url.flatMap(URL.init(string:)), !(first.url ?? "").isEmpty {
                        Link(first.title, destination: url).font(.caption).lineLimit(1)
                    } else {
                        Text(first.title).font(.caption).lineLimit(1)
                    }
                }
            }
            if let note, !note.isEmpty {
                Text(note).font(.caption).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)
            }
        }
        .help("From an agent's search of prior work after the finding was established")
    }

    private var title: String {
        switch label {
        case "new": return "Looks new"
        case "extends": return "Extends prior work"
        case "known": return "Already known"
        case "contradicts": return "Contradicts prior work"
        default: return label.capitalized
        }
    }

    private var color: Color {
        switch label {
        case "new": return .purple
        case "extends": return .blue
        case "known": return .secondary
        case "contradicts": return .orange
        default: return .secondary
        }
    }
}

/// The result at a glance: the effect against what was needed, then an interval plot with the point
/// estimate, its confidence interval, a line at zero and a dashed line at the pre-registered minimum.
struct EffectFigure: View {
    let effect: Double
    let low: Double
    let high: Double
    let minEffect: Double
    let metric: String

    private var color: Color { low >= minEffect ? .green : (high < minEffect ? .red : .orange) }

    private var domain: ClosedRange<Double> {
        let lo = min(0, low, minEffect), hi = max(0, high, minEffect)
        let pad = max((hi - lo) * 0.12, 1e-9)
        return (lo - pad)...(hi + pad)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline, spacing: 6) {
                Text(Format.signed(effect)).font(.title3.weight(.semibold)).foregroundStyle(color)
                Text("vs \(Format.signed(minEffect)) needed").foregroundStyle(.secondary)
                Spacer()
                if minEffect > 0, effect > 0 {
                    Text(multiple).font(.caption).foregroundStyle(.secondary)
                }
            }
            Chart {
                RuleMark(xStart: .value("From", domain.lowerBound), xEnd: .value("To", domain.upperBound),
                         y: .value("Result", "effect"))
                    .foregroundStyle(Color.secondary.opacity(0.15))
                    .lineStyle(StrokeStyle(lineWidth: 1))
                // Labels sit at the bottom, "0" left of its line and "needed" right of its own, so they
                // never collide even when the two lines nearly coincide.
                RuleMark(x: .value("Zero", 0))
                    .foregroundStyle(Color.secondary.opacity(0.5))
                    .annotation(position: .bottomLeading, spacing: 2) { Text("0").font(.caption2).foregroundStyle(.secondary) }
                RuleMark(x: .value("Needed", minEffect))
                    .foregroundStyle(Color.green.opacity(0.85))
                    .lineStyle(StrokeStyle(lineWidth: 1.5, dash: [4, 3]))
                    .annotation(position: .bottomTrailing, spacing: 2) {
                        Text("needed").font(.caption2).foregroundStyle(.green).fixedSize()
                    }
                RuleMark(xStart: .value("Low", low), xEnd: .value("High", high), y: .value("Result", "effect"))
                    .foregroundStyle(color.opacity(0.45))
                    .lineStyle(StrokeStyle(lineWidth: 7, lineCap: .round))
                PointMark(x: .value("Effect", effect), y: .value("Result", "effect"))
                    .foregroundStyle(color)
                    .symbolSize(110)
            }
            .chartXScale(domain: domain)
            .chartYAxis(.hidden)
            .chartXAxis(.hidden)
            .padding(.bottom, 12)  // room for the line labels
            .frame(height: 52)
            Text("\(Format.interval(low, high)) confidence interval").font(.caption).foregroundStyle(.secondary)
        }
        .help("Effect on \(metric) (positive is better) with its confidence interval. The dashed line is the pre-registered minimum effect; the result counts only if the whole interval clears it.")
    }

    private var multiple: String {
        let m = effect / minEffect
        return m >= 10 ? "\(Int(m.rounded()))× the minimum" : String(format: "%.1f× the minimum", m)
    }
}

// MARK: - Node detail

struct NodeDetailView: View {
    @Environment(AppModel.self) private var model
    let detail: NodeDetail
    let project: ProjectSummary
    @State private var transcriptPhase: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                header
                if detail.isQuestion { question } else { hypothesis }
                if !detail.events.isEmpty {
                    DisclosureGroup("Event log (\(detail.events.count))") {
                        VStack(alignment: .leading, spacing: 4) {
                            ForEach(detail.events) { e in
                                HStack(alignment: .firstTextBaseline) {
                                    Text(Format.relative(e.ts)).font(.caption).foregroundStyle(.tertiary).frame(width: 56, alignment: .leading)
                                    Text(e.message).font(.caption).textSelection(.enabled)
                                }
                            }
                        }
                        .padding(.top, 4)
                    }
                }
            }
            .padding(16)
        }
        .sheet(item: Binding(get: { transcriptPhase.map { TranscriptRef(label: detail.label, phase: $0) } },
                             set: { transcriptPhase = $0?.phase })) { ref in
            TranscriptSheet(ref: ref)
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 6) {
                Text(detail.label).font(.system(.title2, design: .monospaced).weight(.bold))
                StatusChip(status: detail.status, reason: detail.reason)
                if let type = detail.type { Chip(text: type.capitalized) }
                if let direction = detail.direction { Chip(text: direction, color: .blue) }
                if detail.surprise == "confirmed" { Chip(text: "Confirmed surprise", color: .purple) }
                if let trial = detail.trial, trial > 1 { Chip(text: "Trial \(trial)", color: .indigo) }
                if let elo = detail.elo, let n = detail.matches {
                    Chip(text: "Elo \(Int(elo.rounded())) · \(n) match\(n == 1 ? "" : "es")", color: .orange)
                        .help("Its rating in the hypothesis tournament: waiting hypotheses are compared in pairs, and the best-rated is tested next.")
                }
                if detail.status == "active" { Chip(text: Format.phase(detail.phase), color: .blue) }
                Spacer()
                Button {
                    model.selection = nil
                } label: {
                    Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
                }
                .buttonStyle(.plain)
                .help("Back to findings")
            }
            Text(detail.text)
                .font(.title3)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
            if detail.isWaitingForAgent {
                Label("Waiting for an agent: \(Status.reason(detail.reason) ?? "")\nIt starts over from the beginning when you press Run.",
                      systemImage: "hourglass")
                    .font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            } else if let reason = Status.reason(detail.reason), !detail.isQuestion || ["done", "parked"].contains(detail.status) {
                Text(reason).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            HStack(spacing: 10) {
                if let parent = detail.parent {
                    Button(detail.isFork ? "Sub-hypothesis of \(parent)" : "From \(parent)") {
                        model.selection = .node(parent)
                    }
                    .buttonStyle(.link)
                }
                if let finding = detail.finding {
                    Button("Finding \(finding)") { model.selection = .finding(finding) }.buttonStyle(.link)
                }
                if let v = detail.baselineVersion { Text("tested against v\(v)").foregroundStyle(.secondary) }
            }
            .font(.callout)
        }
    }

    @ViewBuilder private var question: some View {
        SectionHeader(title: "Hypotheses", trailing: "\(detail.children.count)")
        children
        Button {
            model.showAsk = true
        } label: {
            Label("Ask a follow-up question", systemImage: "questionmark.bubble")
        }
        sessions
    }

    @ViewBuilder private var hypothesis: some View {
        if let matches = detail.tournament, !matches.isEmpty {
            SectionHeader(title: "Tournament", trailing: "\(matches.filter { $0.outcome == "won" }.count)–\(matches.filter { $0.outcome == "lost" }.count)")
            VStack(alignment: .leading, spacing: 8) {
                ForEach(matches) { m in
                    VStack(alignment: .leading, spacing: 2) {
                        HStack(spacing: 6) {
                            Chip(text: m.outcome.capitalized,
                                 color: m.outcome == "won" ? .green : m.outcome == "lost" ? .red : .secondary)
                            Button("vs \(m.opponent)") { model.selection = .node(m.opponent) }.buttonStyle(.link)
                        }
                        Text(m.rationale).font(.callout).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
                    }
                }
            }
        }
        if let trials = detail.trials, !trials.isEmpty {
            SectionHeader(title: "Earlier trials", trailing: "\(trials.count)")
            VStack(alignment: .leading, spacing: 8) {
                ForEach(trials) { t in
                    VStack(alignment: .leading, spacing: 2) {
                        HStack(alignment: .firstTextBaseline, spacing: 6) {
                            Text("Trial \(t.trial)").font(.callout.weight(.semibold))
                            if let verdict = t.verdict {
                                Chip(text: verdict.capitalized, color: Style.verdict(verdict))
                            } else {
                                Chip(text: "No verdict", color: .secondary)
                            }
                        }
                        if let claim = t.claim { Text(claim).font(.callout).fixedSize(horizontal: false, vertical: true) }
                        if let then = t.then {
                            Text("Then: \(then)").font(.callout).foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
            }
        }
        if let prereg = detail.preregistration {
            SectionHeader(title: (detail.trial ?? 1) > 1 ? "Pre-registration, trial \(detail.trial!)" : "Pre-registration",
                          trailing: "locked \(Format.relative(prereg.lockedAt))")
            VStack(alignment: .leading, spacing: 4) {
                if let check = detail.check, check.isProof {
                    FactRow(label: "Check", value: "Lean proof of \(check.theorem ?? "—") in \(check.file ?? "—")")
                    FactRow(label: "Statement", value: check.statement ?? "—")
                } else if let check = detail.check {
                    FactRow(label: "Check", value: check.isComparison
                            ? "Compare \(check.measure) (\(check.better ?? "higher") predicted)" : "\(check.measure) passes on every run")
                    if check.isComparison {
                        FactRow(label: "Treatment", value: CheckSpec.describe(check.treatment))
                        FactRow(label: "Control", value: CheckSpec.describe(check.control))
                    } else {
                        FactRow(label: "Condition", value: CheckSpec.describe(check.condition))
                    }
                } else {
                    FactRow(label: "Metric", value: prereg.body["metric"]?.description ?? "—")
                }
                FactRow(label: "Minimum effect", value: prereg.body["min_effect"]?.description ?? "—")
                FactRow(label: "Evidence", value: prereg.body["evidence"]?.string == "deterministic"
                        ? "Deterministic: one run"
                        : "Statistical: up to \(prereg.body["seeds"]?.description ?? "—") seeds per arm, stopping early")
                if let lever = detail.lever { FactRow(label: "Lever", value: lever) }
                FactRow(label: "Prediction", value: prereg.body["prediction"]?.description.nonEmpty ?? "—")
                FactRow(label: "SHA-256", value: Format.shortSHA(prereg.sha256), monospaced: true)
                FactRow(label: "Commit", value: Format.shortSHA(prereg.commit), monospaced: true)
            }
        } else if detail.status == "queued" {
            Text("Waiting for an agent. It will lock a pre-registration before changing any code.")
                .foregroundStyle(.secondary)
        }

        if let result = detail.result {
            SectionHeader(title: "Result", trailing: detail.check?.isProof == true ? "checked by Lean"
                          : detail.check?.kind == "computation"
                          ? "validation, \(result.n) seeds" : "validation, \(result.n) seeds per arm")
            ResultBlock(result: result, check: detail.check)
            if let seeds = detail.results, let metric = chartMetric(for: result) {
                SeedChart(results: seeds, metric: metric, minEffect: result.minEffect)
            }
        }
        if let sweep = detail.sweep {
            SectionHeader(title: "Sweep", trailing: "\(sweep.conditions.count) settings in \(sweep.file)")
            SweepTable(sweep: sweep, metric: detail.result?.metric)
        }
        if let prediction = detail.prediction {
            SectionHeader(title: "Prediction", trailing: prediction.surprising ? "surprise" : "as predicted")
            PredictionTable(prediction: prediction)
        }
        if let replication = detail.replication {
            if detail.replicationPurpose == "recheck" {
                SectionHeader(title: "Recheck", trailing: "main moved since the test")
            } else {
                SectionHeader(title: "Confirmation", trailing: project.isOpenEnded ? "fresh seeds, held-back data" : "fresh seeds on main")
            }
            ResultBlock(result: replication, check: detail.check)
        }
        if let analysis = detail.analysis, !analysis.isEmpty {
            SectionHeader(title: "Analysis", trailing: detail.prediction?.surprising == false ? "by the platform" : "by the agent")
            Text(analysis)
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
        }
        if let diff = detail.diff, !diff.isEmpty {
            SectionHeader(title: "Change", trailing: detail.branch)
            DiffView(diff: diff)
        }
        sessions
        if !detail.children.isEmpty {
            SectionHeader(title: (detail.forks ?? []).isEmpty ? "Follow-ups" : "Sub-hypotheses and follow-ups",
                          trailing: "\(detail.children.count)")
            children
        }
    }

    /// The metric a seed chart plots: a contract metric, or a comparison's measure (computations have no chart).
    private func chartMetric(for result: ResultSummary) -> MetricView? {
        if let check = detail.check {
            guard check.isComparison else { return nil }
            return MetricView(name: check.measure, direction: check.better == "lower" ? "min" : "max",
                              minEffect: result.minEffect)
        }
        return project.contract.metrics.first { $0.name == result.metric }
    }

    private var children: some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(detail.children) { child in
                Button {
                    model.selection = .node(child.label)
                } label: {
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text(child.label).font(.system(.callout, design: .monospaced).weight(.semibold))
                        Text(child.text).lineLimit(2).multilineTextAlignment(.leading)
                        Spacer(minLength: 4)
                        StatusChip(status: child.status, reason: child.reason)
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }
        }
    }

    @ViewBuilder private var sessions: some View {
        if !detail.sessions.isEmpty {
            SectionHeader(title: "Agent", trailing: costSummary)
            VStack(alignment: .leading, spacing: 8) {
                ForEach(Array(detail.sessions.enumerated()), id: \.offset) { _, s in
                    VStack(alignment: .leading, spacing: 3) {
                        HStack {
                            Text(Format.phase(s.phase ?? "?")).fontWeight(.semibold)
                            Text(Format.session(turns: s.turns, durationMs: s.durationMs, costUsd: s.costUsd))
                                .font(.caption).foregroundStyle(.secondary)
                            Spacer()
                            if let phase = s.phase, detail.transcripts.contains(phase) {
                                Button("Transcript") { transcriptPhase = phase }.buttonStyle(.link).font(.caption)
                            }
                        }
                        Text(s.summary).font(.callout).foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                            .textSelection(.enabled)
                    }
                }
            }
        }
    }

    private var costSummary: String {
        let costs = detail.sessions.compactMap(\.costUsd)
        return costs.isEmpty ? "\(detail.sessions.count) calls" : "\(detail.sessions.count) calls · \(Format.cost(costs.reduce(0, +)))"
    }
}

struct ResultBlock: View {
    let result: ResultSummary
    var check: CheckSpec?

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Chip(text: result.verdict.capitalized, color: Style.verdict(result.verdict), filled: true)
                Text(headline).font(.callout.monospacedDigit())
            }
            if check?.kind != "computation" && check?.kind != "proof" {
                EffectFigure(effect: result.effect, low: result.ciLow, high: result.ciHigh, minEffect: result.minEffect,
                             metric: result.metric)
            }
            Text(result.reason).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            ForEach(result.guardrails, id: \.metric) { g in
                Label("Guardrail \(g.metric): \(Format.guardrailChange(g.regression)) (may worsen by \(Format.percent(g.maxRegression)))",
                      systemImage: g.ok ? "checkmark.shield" : "exclamationmark.shield")
                    .font(.caption)
                    .foregroundStyle(g.ok ? Color.secondary : Color.red)
            }
        }
    }
}

extension ResultBlock {
    fileprivate var headline: String {
        let figures = "\(Format.signed(result.effect)) \(Format.interval(result.ciLow, result.ciHigh)) · p\u{00A0}\(Format.pValue(result.pValue))"
        switch check?.kind {
        case "proof": return result.meanTreatment >= 1 ? "Lean accepted the proof" : "Lean didn't accept the proof"
        case "computation": return "Passed \(Format.percent(result.meanTreatment)) of \(result.n) runs (measure: \(result.metric))"
        case "comparison": return "\(result.metric), treatment minus control \(figures)"
        default: return "Improvement in \(result.metric) \(figures)"
        }
    }
}

/// Per-seed validation values for the baseline and the change, with the line the change had to
/// reach (the pre-registered minimum effect from the baseline mean).
struct SeedChart: View {
    let results: SeedResults
    let metric: MetricView
    let minEffect: Double

    var body: some View {
        let base = results.baseline[metric.name] ?? []
        let treat = results.treatment[metric.name] ?? []
        let (baseName, treatName) = results.againstControl ? ("Control", "Treatment") : ("Baseline", "Change")
        let baseMean = base.isEmpty ? 0 : base.reduce(0, +) / Double(base.count)
        let target = metric.lowerIsBetter ? baseMean - minEffect : baseMean + minEffect
        Chart {
            ForEach(Array(base.enumerated()), id: \.offset) { i, v in
                PointMark(x: .value("Seed", results.seeds[safe: i] ?? i), y: .value(metric.name, v))
                    .foregroundStyle(by: .value("Arm", baseName))
            }
            ForEach(Array(treat.enumerated()), id: \.offset) { i, v in
                PointMark(x: .value("Seed", results.seeds[safe: i] ?? i), y: .value(metric.name, v))
                    .foregroundStyle(by: .value("Arm", treatName))
            }
            RuleMark(y: .value("\(baseName) mean", baseMean))
                .foregroundStyle(.gray.opacity(0.6))
                .lineStyle(StrokeStyle(lineWidth: 1))
            RuleMark(y: .value("Needed", target))
                .foregroundStyle(.green)
                .lineStyle(StrokeStyle(lineWidth: 1.5, dash: [4, 3]))
                .annotation(position: metric.lowerIsBetter ? .bottom : .top, alignment: .leading) {
                    Text("needed").font(.caption2).foregroundStyle(.green)
                }
        }
        .chartForegroundStyleScale([baseName: Color.gray, treatName: Color.accentColor])
        .chartYScale(domain: .automatic(includesZero: false))
        .chartXAxis {
            if results.seeds.count <= 12 { AxisMarks(values: results.seeds) } else { AxisMarks() }
        }
        .chartXScale(domain: Double(results.seeds.min() ?? 0) - 0.5 ... Double(results.seeds.max() ?? 0) + 0.5)
        .chartXAxisLabel("seed")
        .chartLegend(position: .bottom, alignment: .leading)
        .frame(height: 160)
    }
}

struct DiffView: View {
    let diff: String

    var body: some View {
        // Both directions: a diff is often taller than the box, and a sideways-only scroll view lets the overflow
        // spill out over the sections above it.
        ScrollView([.horizontal, .vertical]) {
            VStack(alignment: .leading, spacing: 0) {
                ForEach(Array(diff.split(separator: "\n", omittingEmptySubsequences: false).prefix(400).enumerated()),
                        id: \.offset) { _, line in
                    Text(line.isEmpty ? " " : String(line))
                        .font(.system(.caption, design: .monospaced))
                        .foregroundStyle(color(line))
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(background(line))
                }
            }
            .textSelection(.enabled)
            .padding(8)
        }
        .background(RoundedRectangle(cornerRadius: 6).fill(Color(nsColor: .textBackgroundColor)))
        .clipShape(RoundedRectangle(cornerRadius: 6))
        .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color.secondary.opacity(0.2)))
        .frame(height: min(260, CGFloat(lineCount) * 15 + 16))
    }

    private var lineCount: Int { min(400, diff.split(separator: "\n", omittingEmptySubsequences: false).count) }

    private func color(_ line: Substring) -> Color {
        if line.hasPrefix("@@") { return .purple }
        if line.hasPrefix("diff ") || line.hasPrefix("index ") || line.hasPrefix("---") || line.hasPrefix("+++") { return .secondary }
        return .primary
    }

    private func background(_ line: Substring) -> Color {
        if line.hasPrefix("+") && !line.hasPrefix("+++") { return .green.opacity(0.12) }
        if line.hasPrefix("-") && !line.hasPrefix("---") { return .red.opacity(0.12) }
        return .clear
    }
}

// MARK: - Transcripts

struct TranscriptRef: Identifiable, Hashable {
    let label: String
    let phase: String
    var id: String { "\(label)/\(phase)" }
}

struct TranscriptSheet: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    let ref: TranscriptRef
    @State private var items: [TranscriptItem]?

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text("\(ref.label) · \(Format.phase(ref.phase)) transcript").font(.headline)
                Spacer()
                Button("Done") { dismiss() }.keyboardShortcut(.defaultAction)
            }
            .padding(12)
            .background {  // Escape closes it too; Done keeps Return
                Button("Close") { dismiss() }.keyboardShortcut(.cancelAction).opacity(0).accessibilityHidden(true)
            }
            Divider()
            if let items {
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 10) {
                        ForEach(Array(items.enumerated()), id: \.offset) { _, item in TranscriptItemView(item: item) }
                    }
                    .padding(14)
                }
            } else {
                ProgressView().frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .frame(minWidth: 640, idealWidth: 760, minHeight: 520, idealHeight: 680)
        .task { items = await model.transcript(label: ref.label, phase: ref.phase) }
    }
}

struct TranscriptItemView: View {
    let item: TranscriptItem

    var body: some View {
        switch item.kind {
        case "init":
            Text(item.text).font(.caption).foregroundStyle(.tertiary)
        case "prompt":
            Text(item.text)
                .font(.callout)
                .padding(8)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 6).fill(Color.accentColor.opacity(0.08)))
        case "tool":
            VStack(alignment: .leading, spacing: 2) {
                Label(item.name ?? "tool", systemImage: "wrench.and.screwdriver").font(.caption.weight(.semibold))
                Text(item.text).font(.system(.caption, design: .monospaced)).foregroundStyle(.secondary)
            }
        case "result":
            Text(item.text)
                .font(.system(.caption, design: .monospaced))
                .foregroundStyle(item.error == true ? Color.red : Color.secondary)
                .lineLimit(12)
                .padding(.leading, 18)
        case "done":
            VStack(alignment: .leading, spacing: 3) {
                Text(Format.session(turns: item.turns, durationMs: item.durationMs, costUsd: item.costUsd))
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(item.error == true ? Color.red : Color.secondary)
                Text(item.text).font(.callout)
            }
            .padding(8)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 6).fill(Color.secondary.opacity(0.08)))
        default:
            Text(item.text).textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
        }
    }
}

extension Array {
    subscript(safe index: Int) -> Element? { indices.contains(index) ? self[index] : nil }
}

/// Each setting a sweep ran, with its improvement on the pre-registered metric. The chosen one was judged.
struct SweepTable: View {
    let sweep: SweepRecord
    let metric: String?

    var body: some View {
        Grid(alignment: .leading, horizontalSpacing: 12, verticalSpacing: 4) {
            GridRow {
                Text("Setting")
                Text("Improvement").gridColumnAlignment(.trailing)
                Text("p").gridColumnAlignment(.trailing)
            }
            .font(.caption).foregroundStyle(.secondary)
            ForEach(Array(sweep.conditions.enumerated()), id: \.offset) { i, c in
                GridRow {
                    HStack(spacing: 4) {
                        Text(c.label).font(.system(.callout, design: .monospaced))
                        if i == sweep.chosen { Chip(text: "judged", color: .blue) }
                    }
                    if c.ok {
                        Text(c.effect.map { Format.number($0, digits: 4) } ?? "—").monospacedDigit()
                        Text(c.pValue.map { Format.number($0, digits: 2) } ?? "—").monospacedDigit()
                    } else {
                        Text(c.problem ?? "failed").foregroundStyle(.red).gridCellColumns(2)
                    }
                }
                .font(.callout)
                .fontWeight(i == sweep.chosen ? .semibold : .regular)
            }
        }
        .textSelection(.enabled)
    }
}

/// Each metric's observed change against the range the agent pre-registered.
struct PredictionTable: View {
    let prediction: PredictionCheck

    var body: some View {
        Grid(alignment: .leading, horizontalSpacing: 12, verticalSpacing: 4) {
            GridRow {
                Text("Metric")
                Text("Expected change")
                Text("Observed").gridColumnAlignment(.trailing)
                Text("")
            }
            .font(.caption).foregroundStyle(.secondary)
            ForEach(prediction.metrics, id: \.metric) { m in
                GridRow {
                    Text(m.metric)
                    Text("\(signed(m.expected.first)) to \(signed(m.expected.last))").monospacedDigit()
                    Text(m.observed.map { signed($0) } ?? (m.note ?? "—")).monospacedDigit()
                    if m.outside {
                        Chip(text: "outside", color: .orange)
                    } else {
                        Chip(text: "inside", color: .green)
                    }
                }
                .font(.callout)
            }
        }
        .textSelection(.enabled)
    }

    private func signed(_ value: Double?) -> String {
        guard let value else { return "—" }
        return (value >= 0 ? "+" : "") + Format.number(value, digits: 4)
    }
}
