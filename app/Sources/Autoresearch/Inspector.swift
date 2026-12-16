import AutoresearchKit
import Charts
import SwiftUI

struct InspectorView: View {
    @Environment(AppModel.self) private var model
    let state: ProjectState

    var body: some View {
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
                    }
                    if let metric = state.project.primaryMetric, !state.versions.isEmpty {
                        ProgressChart(versions: state.versions, metric: metric)
                    }
                    if state.findings.isEmpty {
                        Text("No findings yet. A hypothesis becomes a finding once it is supported and then replicated on fresh seeds.")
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

/// Main's primary metric across versions, validation and test, each step labeled with its finding.
struct ProgressChart: View {
    let allVersions: [BaselineVersion]
    let metric: MetricView

    init(versions: [BaselineVersion], metric: MetricView) {
        allVersions = versions
        self.metric = metric
    }

    /// A version appears once main has been measured on it (just after a merge it hasn't yet).
    private var versions: [BaselineVersion] { allVersions.filter { $0.val?[metric.name] != nil } }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("\(metric.name) on main (\(metric.lowerIsBetter ? "lower" : "higher") is better)")
                .font(.caption)
                .foregroundStyle(.secondary)
            Chart {
                ForEach(versions) { v in
                    if let val = v.val?[metric.name] {
                        LineMark(x: .value("Version", v.version), y: .value(metric.name, val),
                                 series: .value("Split", "Validation"))
                            .foregroundStyle(by: .value("Split", "Validation"))
                            .symbol(by: .value("Split", "Validation"))
                        PointMark(x: .value("Version", v.version), y: .value(metric.name, val))
                            .foregroundStyle(.clear)
                            .annotation(position: .top, spacing: 6) {
                                if let finding = v.finding {
                                    Text(finding).font(.caption2.weight(.semibold)).foregroundStyle(.secondary)
                                } else if v.note?.hasPrefix("revert") == true {
                                    Text("revert").font(.caption2).foregroundStyle(.red)
                                }
                            }
                    }
                    if let test = v.test?[metric.name] {
                        LineMark(x: .value("Version", v.version), y: .value(metric.name, test),
                                 series: .value("Split", "Test"))
                            .foregroundStyle(by: .value("Split", "Test"))
                            .symbol(by: .value("Split", "Test"))
                            .lineStyle(StrokeStyle(lineWidth: 1.5, dash: [4, 3]))
                    }
                }
            }
            .chartForegroundStyleScale(["Validation": Color.blue, "Test": Color.purple])
            .chartXAxis {
                AxisMarks(values: versions.map(\.version)) { value in
                    AxisGridLine()
                    AxisValueLabel { if let v = value.as(Int.self) { Text("v\(v)") } }
                }
            }
            .chartYScale(domain: .automatic(includesZero: false))
            .chartXScale(domain: -0.3...(Double(versions.last?.version ?? 0) + 0.3))
            .chartLegend(position: .bottom, alignment: .leading)
            .frame(height: 170)
        }
    }
}

struct FindingCard: View {
    @Environment(AppModel.self) private var model
    let finding: Finding
    let project: ProjectSummary
    let highlighted: Bool
    @State private var confirmDoubt = false

    private var minEffect: Double {
        if case .number(let n)? = finding.provenance?["discovery"]?["min_effect"] { return n }
        return project.contract.metrics.first { $0.name == finding.metric }?.minEffect ?? 0
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                Text(finding.label).font(.system(.headline, design: .monospaced))
                Chip(text: finding.isEstablished ? "Established" : "Reverted",
                     color: finding.isEstablished ? .green : .red)
                Chip(text: finding.type == "improvement" ? "Merged into main" : "Explanation")
                if finding.stale { Chip(text: "Stale", color: .orange) }
                Spacer()
                Button {
                    confirmDoubt = true
                } label: {
                    Label("Doubt", systemImage: "questionmark.diamond")
                }
                .disabled(!finding.isEstablished)
                .help("Retest this finding on the current main with fresh seeds")
            }
            Text(finding.claim)
                .font(.body.weight(.medium))
                .fixedSize(horizontal: false, vertical: true)
                .textSelection(.enabled)
            EffectFigure(effect: finding.effect, low: finding.ciLow, high: finding.ciHigh, minEffect: minEffect,
                         metric: finding.metric)
            Text("Δ\(finding.metric) \(Format.signed(finding.effect)) \(Format.interval(finding.ciLow, finding.ciHigh)) · p \(Format.pValue(finding.pValue)) · n=\(finding.nSeeds) per arm · measured on v\(finding.measuredOnVersion)")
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
                    FactRow(label: "Discovery seeds", value: finding.provenance?["discovery_seeds"]?.description ?? "—")
                    FactRow(label: "Replication seeds", value: finding.provenance?["replication_seeds"]?.description ?? "—")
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
            Text("This reruns the experiment on fresh seeds; no agent is needed. If the finding doesn't hold up, main reverts it and later findings are rechecked.")
        }
    }
}

/// The effect with its confidence interval, against zero and the pre-registered minimum effect.
struct EffectFigure: View {
    let effect: Double
    let low: Double
    let high: Double
    let minEffect: Double
    let metric: String

    var body: some View {
        let lo = min(low, 0, -minEffect * 0.5)
        let hi = max(high, minEffect) * 1.1 + (max(high, minEffect) == 0 ? 0.01 : 0)
        Canvas { ctx, size in
            func x(_ v: Double) -> CGFloat { CGFloat((v - lo) / (hi - lo)) * (size.width - 8) + 4 }
            let mid = (size.height - 12) / 2
            var zero = Path()
            zero.move(to: CGPoint(x: x(0), y: 2))
            zero.addLine(to: CGPoint(x: x(0), y: mid * 2 - 2))
            ctx.stroke(zero, with: .color(.secondary.opacity(0.5)), lineWidth: 1)
            var needed = Path()
            needed.move(to: CGPoint(x: x(minEffect), y: 2))
            needed.addLine(to: CGPoint(x: x(minEffect), y: mid * 2 - 2))
            ctx.stroke(needed, with: .color(.green.opacity(0.8)), style: StrokeStyle(lineWidth: 1.5, dash: [3, 2]))
            var bar = Path()
            bar.move(to: CGPoint(x: x(low), y: mid))
            bar.addLine(to: CGPoint(x: x(high), y: mid))
            let color: Color = low >= minEffect ? .green : (high < minEffect ? .red : .orange)
            ctx.stroke(bar, with: .color(color), style: StrokeStyle(lineWidth: 4, lineCap: .round))
            let r: CGFloat = 4.5
            ctx.fill(Path(ellipseIn: CGRect(x: x(effect) - r, y: mid - r, width: 2 * r, height: 2 * r)), with: .color(color))
            // Labels: "0" centred on its line; "needed" beside its line, on whichever side has room
            // and clear of the "0" label (the two lines nearly coincide when the interval is far away).
            let labelY = size.height - 6
            let zeroLabel = ctx.resolve(Text("0").font(.caption2).foregroundStyle(.secondary))
            let neededLabel = ctx.resolve(Text("needed \(Format.signed(minEffect))").font(.caption2).foregroundStyle(.green))
            let zw = zeroLabel.measure(in: size).width, nw = neededLabel.measure(in: size).width
            let zeroX = min(max(x(0), zw / 2), size.width - zw / 2)
            let zeroSpan = (zeroX - zw / 2 - 4)...(zeroX + zw / 2 + 4)
            var start = x(minEffect) + 3                                   // label to the right of its line
            if start + nw > size.width || zeroSpan.overlaps(start...(start + nw)) {
                start = min(x(minEffect) - 3, zeroSpan.lowerBound) - nw    // to the left, past the "0"
            }
            if start < 0 { start = max(zeroSpan.upperBound, x(minEffect) + 3) }
            ctx.draw(zeroLabel, at: CGPoint(x: zeroX, y: labelY))
            ctx.draw(neededLabel, at: CGPoint(x: start, y: labelY), anchor: .leading)
        }
        .frame(height: 34)
        .help("Improvement in \(metric) (positive is better) with its confidence interval. The dashed line is the pre-registered minimum effect.")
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
                StatusChip(status: detail.status)
                if let type = detail.type { Chip(text: type.capitalized) }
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
            if let reason = detail.reason, !detail.isQuestion || detail.status == "done" {
                Text(reason).font(.callout).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            }
            HStack(spacing: 10) {
                if let parent = detail.parent {
                    Button("From \(parent)") { model.selection = .node(parent) }.buttonStyle(.link)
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
        if let prereg = detail.preregistration {
            SectionHeader(title: "Pre-registration", trailing: "locked \(Format.relative(prereg.lockedAt))")
            VStack(alignment: .leading, spacing: 4) {
                FactRow(label: "Metric", value: prereg.body["metric"]?.description ?? "—")
                FactRow(label: "Minimum effect", value: prereg.body["min_effect"]?.description ?? "—")
                FactRow(label: "Seeds", value: prereg.body["seeds"]?.description ?? "—")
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
            SectionHeader(title: "Result", trailing: "validation, \(result.n) seeds per arm")
            ResultBlock(result: result)
            if let seeds = detail.results, let metric = project.contract.metrics.first(where: { $0.name == result.metric }) {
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
            SectionHeader(title: "Replication", trailing: "fresh seeds on main")
            ResultBlock(result: replication)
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
            SectionHeader(title: "Follow-ups", trailing: "\(detail.children.count)")
            children
        }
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
                        StatusChip(status: child.status)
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
                            Text("\(s.turns.map(String.init) ?? "?") turns · \(Format.duration(ms: s.durationMs)) · \(Format.cost(s.costUsd))")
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

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 8) {
                Chip(text: result.verdict.capitalized, color: Style.verdict(result.verdict), filled: true)
                Text("Δ\(result.metric) \(Format.signed(result.effect)) \(Format.interval(result.ciLow, result.ciHigh)) · p \(Format.pValue(result.pValue))")
                    .font(.callout.monospacedDigit())
            }
            EffectFigure(effect: result.effect, low: result.ciLow, high: result.ciHigh, minEffect: result.minEffect,
                         metric: result.metric)
            Text(result.reason).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
            ForEach(result.guardrails, id: \.metric) { g in
                Label("Guardrail \(g.metric): \(g.regression.map { $0 <= 0 ? "\(Format.percent(-$0, digits: 1)) better" : "\(Format.percent($0, digits: 1)) worse" } ?? "not reported") (may worsen by \(Format.percent(g.maxRegression)))",
                      systemImage: g.ok ? "checkmark.shield" : "exclamationmark.shield")
                    .font(.caption)
                    .foregroundStyle(g.ok ? Color.secondary : Color.red)
            }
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
        let baseMean = base.isEmpty ? 0 : base.reduce(0, +) / Double(base.count)
        let target = metric.lowerIsBetter ? baseMean - minEffect : baseMean + minEffect
        Chart {
            ForEach(Array(base.enumerated()), id: \.offset) { i, v in
                PointMark(x: .value("Seed", results.seeds[safe: i] ?? i), y: .value(metric.name, v))
                    .foregroundStyle(by: .value("Arm", "Baseline"))
            }
            ForEach(Array(treat.enumerated()), id: \.offset) { i, v in
                PointMark(x: .value("Seed", results.seeds[safe: i] ?? i), y: .value(metric.name, v))
                    .foregroundStyle(by: .value("Arm", "Change"))
            }
            RuleMark(y: .value("Baseline mean", baseMean))
                .foregroundStyle(.gray.opacity(0.6))
                .lineStyle(StrokeStyle(lineWidth: 1))
            RuleMark(y: .value("Needed", target))
                .foregroundStyle(.green)
                .lineStyle(StrokeStyle(lineWidth: 1.5, dash: [4, 3]))
                .annotation(position: metric.lowerIsBetter ? .bottom : .top, alignment: .leading) {
                    Text("needed").font(.caption2).foregroundStyle(.green)
                }
        }
        .chartForegroundStyleScale(["Baseline": Color.gray, "Change": Color.accentColor])
        .chartYScale(domain: .automatic(includesZero: false))
        .chartXAxisLabel("seed")
        .chartLegend(position: .bottom, alignment: .leading)
        .frame(height: 160)
    }
}

struct DiffView: View {
    let diff: String

    var body: some View {
        ScrollView(.horizontal) {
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
        .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color.secondary.opacity(0.2)))
        .frame(maxHeight: 260)
    }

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
                Text("\(item.turns.map(String.init) ?? "?") turns · \(Format.duration(ms: item.durationMs)) · \(Format.cost(item.costUsd))")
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
                Text("Δ\(metric ?? "metric")").gridColumnAlignment(.trailing)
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
