import AutoresearchKit
import SwiftUI

/// The research graph as a git graph: main is established knowledge, each hypothesis is a
/// branch, newest rows on top. Each hypothesis collapses to one row until you open it. Queued
/// ideas sit above as dashed stubs.
struct GraphView: View {
    @Environment(AppModel.self) private var model
    let state: ProjectState
    @State private var showQueue = true
    @State private var showWholeQueue = false

    /// Queued ideas pile up fast with real agents; show the next few so the history stays in view.
    private static let queuePreview = 4

    var body: some View {
        let nodes = Dictionary(state.nodes.map { ($0.label, $0) }, uniquingKeysWith: { a, _ in a })
        let query = model.searchText.trimmingCharacters(in: .whitespaces).lowercased()
        let matches = Self.matcher(query)
        // Searching keeps the hypotheses that match, opened so their rows show what matched.
        let lanes = Set(state.timeline.filter { !$0.isMain }.map(\.lane))
        let unmatched = query.isEmpty ? [] : lanes.filter { !matches($0, nodes[$0]?.text) }
        let visible = GraphLayout.filtering(state.timeline, hiding: model.hiddenLanes.union(unmatched))
        let (rows, counts) = GraphLayout.grouping(visible, expanded: model.expandedLanes)
        let layout = GraphLayout(rows: rows)
        let colors = LaneColors(state: state)
        let graphWidth = CGFloat(max(layout.columnCount, 2)) * Style.laneWidth + 8
        let items = Array(zip(layout.rows, layout.cells).reversed())
        let latestRowOfLane = Dictionary(layout.rows.map { ($0.lane, $0.id) }, uniquingKeysWith: { _, b in b })
        let dimmed = Set(state.nodes.filter { Status.isClosed($0.status, $0.reason) }.map(\.label))
        let queue = state.queue.filter { matches($0.label, $0.text) }
        let topPriority = queue.map { $0.priority ?? $0.score }.max() ?? 1
        let collapsible = lanes.subtracting(model.hiddenLanes).subtracting(unmatched)

        ScrollView {
            LazyVStack(alignment: .leading, spacing: 0, pinnedViews: [.sectionHeaders]) {
                if !state.queue.isEmpty {
                    Section {
                        if showQueue {
                            let all = showWholeQueue || !query.isEmpty
                            ForEach(Array(queue.enumerated()), id: \.element.id) { index, node in
                                if all || index < Self.queuePreview || model.selection == .node(node.label) {
                                    QueueRow(node: node, rank: state.queue.firstIndex(of: node).map { $0 + 1 } ?? index + 1,
                                             graphWidth: graphWidth, color: colors[node.isQuestion ? "main" : node.label],
                                             priority: node.priority ?? node.score, topPriority: topPriority,
                                             selected: model.selection == .node(node.label))
                                }
                            }
                            let hidden = queue.count - Self.queuePreview
                            if query.isEmpty && hidden > 0 {
                                Button(showWholeQueue ? "Show the next \(Self.queuePreview) only" : "Show \(hidden) more") {
                                    showWholeQueue.toggle()
                                }
                                .buttonStyle(.link)
                                .font(.caption)
                                .padding(.leading, graphWidth + 14)
                                .padding(.vertical, 6)
                            }
                            if !query.isEmpty && queue.isEmpty {
                                Text("No queued ideas match “\(model.searchText)”.")
                                    .font(.callout).foregroundStyle(.secondary)
                                    .padding(.leading, graphWidth + 14).padding(.vertical, 8)
                            }
                        }
                    } header: {
                        ListHeader(title: "Queue",
                                   detail: query.isEmpty ? "\(state.queue.count) waiting for an agent"
                                                         : "\(queue.count) of \(state.queue.count) match",
                                   expanded: $showQueue) {
                            Text("Drag to reorder").font(.caption).foregroundStyle(.tertiary)
                        }
                    }
                }
                Section {
                    ForEach(items, id: \.0.id) { row, cell in
                        let node = row.node.flatMap { nodes[$0] }
                        let isLane = !row.isMain
                        let expanded = isLane && model.expandedLanes.contains(row.lane)
                        let newest = latestRowOfLane[row.lane] == row.id
                        GraphRow(
                            row: row, cell: cell, graphWidth: graphWidth, colors: colors,
                            dimmed: dimmed,
                            // A hypothesis works on its newest row; a question (one row on main) on its own row.
                            working: state.project.running && node?.status == "active"
                                && (row.isMain ? row.kind == "question" : newest),
                            node: node,
                            group: isLane && !expanded ? GraphRow.Collapsed(count: counts[row.lane] ?? 1) : nil,
                            disclosure: isLane && newest ? (expanded ? .open : .closed) : nil,
                            showTag: !isLane || newest,
                            selected: isSelected(row),
                            primaryMetric: state.project.primaryMetric?.name,
                            toggle: { withAnimation(.snappy) { model.toggleLane(row.lane) } }
                        )
                        .onTapGesture { select(row) }
                        // One element per row that VoiceOver (and keyboard access) can select.
                        .accessibilityElement(children: .combine)
                        .accessibilityAddTraits(isSelected(row) ? [.isButton, .isSelected] : .isButton)
                        .accessibilityAction { select(row) }
                        .accessibilityAction(named: expanded ? "Collapse" : "Expand") { model.toggleLane(row.lane) }
                    }
                } header: {
                    ListHeader(title: "History",
                               detail: "main is v\(state.project.version) · \(state.findings.filter(\.isEstablished).count) findings",
                               expanded: nil) {
                        if !state.findings.isEmpty {
                            Button("Browse findings") { model.showFindings = true }
                                .buttonStyle(.link)
                                .font(.caption)
                        }
                        if !collapsible.isEmpty {
                            let allOpen = collapsible.isSubset(of: model.expandedLanes)
                            Button(allOpen ? "Collapse all" : "Expand all") {
                                withAnimation(.snappy) { model.expandedLanes = allOpen ? [] : collapsible }
                            }
                            .buttonStyle(.link)
                            .font(.caption)
                        }
                    }
                }
            }
            .padding(.bottom, 20)
        }
        .background(Color(nsColor: .textBackgroundColor))
    }

    /// Whether a node's label or text contains the search (always, with no search).
    private static func matcher(_ query: String) -> (String, String?) -> Bool {
        { label, text in
            query.isEmpty || label.lowercased().contains(query) || (text?.lowercased().contains(query) ?? false)
        }
    }

    private func isSelected(_ row: TimelineRow) -> Bool {
        if let finding = row.finding, row.isMain { return model.selection == .finding(finding) }
        if let node = row.node { return model.selection == .node(node) }
        return false
    }

    private func select(_ row: TimelineRow) {
        if row.isMain, let finding = row.finding {
            model.selection = .finding(finding)
        } else if let node = row.node {
            model.selection = .node(node)
        } else {
            model.selection = nil
        }
        model.showInspector = true
    }
}

struct ListHeader<Trailing: View>: View {
    let title: String
    let detail: String
    let expanded: Binding<Bool>?
    @ViewBuilder var trailing: () -> Trailing

    var body: some View {
        HStack(spacing: 6) {
            if let expanded {
                Button {
                    withAnimation(.snappy) { expanded.wrappedValue.toggle() }
                } label: {
                    DisclosureChevron(open: expanded.wrappedValue)
                }
                .buttonStyle(.plain)
            }
            Text(title).font(.subheadline.weight(.semibold))
            Text(detail).font(.caption).foregroundStyle(.secondary)
            Spacer()
            trailing()
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 6)
        .background(.bar)
    }
}

struct DisclosureChevron: View {
    let open: Bool
    var body: some View {
        Image(systemName: "chevron.right")
            .rotationEffect(.degrees(open ? 90 : 0))
            .font(.caption.weight(.semibold))
            .foregroundStyle(.secondary)
            .frame(width: 12, height: 12)
            .contentShape(Rectangle())
    }
}

struct GraphRow: View {
    /// A collapsed hypothesis: its newest row stands in for all of them.
    struct Collapsed { let count: Int }
    enum Disclosure { case open, closed }

    let row: TimelineRow
    let cell: GraphLayout.Cell
    let graphWidth: CGFloat
    let colors: LaneColors
    let dimmed: Set<String>
    let working: Bool
    let node: NodeSummary?
    let group: Collapsed?
    let disclosure: Disclosure?
    let showTag: Bool
    let selected: Bool
    let primaryMetric: String?
    let toggle: () -> Void

    var body: some View {
        HStack(spacing: 8) {
            LaneCell(row: row, cell: cell, colors: colors, dimmed: dimmed, working: working)
                .frame(width: graphWidth, height: Style.rowHeight)
            Group {
                if let disclosure {
                    Button(action: toggle) { DisclosureChevron(open: disclosure == .open) }
                        .buttonStyle(.plain)
                        .help(disclosure == .open ? "Collapse this hypothesis to one row" : "Show every step of this hypothesis")
                } else {
                    Color.clear
                }
            }
            .frame(width: 14)
            tag.frame(width: 46, alignment: .leading)
            VStack(alignment: .leading, spacing: 3) {
                Text(title)
                    .lineLimit(1)
                    .foregroundStyle(isDim ? .secondary : .primary)
                if let detail = detailText {
                    Text(detail)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                }
            }
            Spacer(minLength: 8)
            if working {
                HStack(spacing: 4) {
                    ProgressView().controlSize(.mini)
                    Text(Format.phase(node?.phase ?? "working")).font(.caption).foregroundStyle(.blue)
                }
            } else if group != nil, let node, !Status.isClosed(node.status, node.reason) {
                StatusChip(status: node.status, reason: node.reason)  // closed ones say why in the line below
            }
            Text(Format.relative(row.ts))
                .font(.caption)
                .foregroundStyle(.tertiary)
                .frame(width: 58, alignment: .trailing)
        }
        .padding(.trailing, 12)
        .frame(height: Style.rowHeight)
        .background(selected ? Color.accentColor.opacity(0.14) : Color.clear)
        .contentShape(Rectangle())
    }

    private var isDim: Bool { !row.isMain && dimmed.contains(row.lane) }

    /// A collapsed hypothesis shows its claim; its latest step goes in the line below.
    private var title: String {
        if group != nil, let node { return node.text }
        return row.title
    }

    @ViewBuilder private var tag: some View {
        if let version = row.version {
            Chip(text: "v\(version)", color: .primary, filled: false)
        } else if row.isMain, let finding = row.finding {
            Text(finding)
                .font(.system(.caption, design: .monospaced).weight(.semibold))
                .foregroundStyle(.secondary)
        } else if showTag, let label = row.node {
            if row.isMain {
                Text(label)
                    .font(.system(.caption, design: .monospaced).weight(.semibold))
                    .foregroundStyle(row.kind != "question" ? Color.secondary : colors["main"])
            } else {
                TypeChip(label: label, isQuestion: false, color: colors[row.lane])
            }
        }
    }

    private var detailText: String? {
        if let group {
            // The newest step, unless it only restates the claim (a hypothesis that has just started).
            var parts = row.title == node?.text ? [] : [row.title]
            if let trial = node?.trial, trial > 1, !row.title.contains("trial \(trial)") { parts.append("trial \(trial)") }
            parts.append(group.count == 1 ? "1 step" : "\(group.count) steps")
            return parts.joined(separator: " · ")
        }
        if let metric = primaryMetric, let v = row.metrics?.val?[metric], let t = row.metrics?.test?[metric] {
            let scores = "\(metric) val \(Format.number(v, digits: 4)) · test \(Format.number(t, digits: 4))"
            return row.detail.map { "\(scores) · \($0)" } ?? scores
        }
        return row.detail
    }
}

/// A node's label as a small tinted chip: a diamond for a question, a dot for a hypothesis,
/// matching their marks in the graph.
struct TypeChip: View {
    let label: String
    let isQuestion: Bool
    let color: Color

    var body: some View {
        HStack(spacing: 3) {
            Image(systemName: isQuestion ? "diamond.fill" : "circle.fill").font(.system(size: 5, weight: .bold))
            Text(label).font(.caption.weight(.semibold)).monospacedDigit()
        }
        .foregroundStyle(color)
        .padding(.horizontal, 6)
        .padding(.vertical, 2)
        .background(Capsule().fill(color.opacity(0.14)))
        .fixedSize()
    }
}

/// Draws one row's slice of the graph: lanes passing through, this row's dot, forks and merges.
struct LaneCell: View {
    let row: TimelineRow
    let cell: GraphLayout.Cell
    let colors: LaneColors
    let dimmed: Set<String>
    let working: Bool

    var body: some View {
        Canvas { ctx, size in
            let mid = size.height / 2
            func x(_ column: Int) -> CGFloat { CGFloat(column) * Style.laneWidth + Style.laneWidth / 2 + 4 }
            func color(_ lane: String) -> Color {
                let c = colors[lane]
                return lane != "main" && dimmed.contains(lane) ? c.opacity(0.3) : c.opacity(lane == "main" ? 0.75 : 1)
            }
            let line = StrokeStyle(lineWidth: 2, lineCap: .round)

            for link in cell.through {
                var p = Path()
                p.move(to: CGPoint(x: x(link.column), y: 0))
                p.addLine(to: CGPoint(x: x(link.column), y: size.height))
                ctx.stroke(p, with: .color(color(link.lane)), style: line)
            }
            let dot = CGPoint(x: x(cell.column), y: mid)
            if cell.up {
                var p = Path()
                p.move(to: dot)
                p.addLine(to: CGPoint(x: dot.x, y: 0))
                ctx.stroke(p, with: .color(color(cell.lane)), style: line)
            }
            if cell.down {
                var p = Path()
                p.move(to: dot)
                p.addLine(to: CGPoint(x: dot.x, y: size.height))
                ctx.stroke(p, with: .color(color(cell.lane)), style: line)
            }
            for link in cell.forks {
                var p = Path()
                p.move(to: dot)
                p.addQuadCurve(to: CGPoint(x: x(link.column), y: 0), control: CGPoint(x: x(link.column), y: mid))
                ctx.stroke(p, with: .color(color(link.lane)), style: line)
            }
            if let from = cell.branchesFrom {
                var p = Path()
                p.move(to: CGPoint(x: x(from.column), y: size.height))
                p.addQuadCurve(to: dot, control: CGPoint(x: x(from.column), y: mid))
                ctx.stroke(p, with: .color(color(cell.lane)), style: line)
            }
            for link in cell.joins {
                var p = Path()
                p.move(to: CGPoint(x: x(link.column), y: size.height))
                p.addQuadCurve(to: dot, control: CGPoint(x: x(link.column), y: mid))
                ctx.stroke(p, with: .color(color(link.lane)), style: line)
            }
            drawDot(ctx, at: dot, lane: cell.lane, base: color(cell.lane))
        }
    }

    private func drawDot(_ ctx: GraphicsContext, at p: CGPoint, lane: String, base: Color) {
        let fill = Style.tone(row.tone).map { dimmed.contains(lane) && lane != "main" ? $0.opacity(0.4) : $0 } ?? base
        let background = Color(nsColor: .textBackgroundColor)
        func circle(_ r: CGFloat) -> Path { Path(ellipseIn: CGRect(x: p.x - r, y: p.y - r, width: 2 * r, height: 2 * r)) }

        if working {
            ctx.fill(circle(9), with: .color(Color.blue.opacity(0.18)))
        }
        switch row.kind {
        case "version", "merge", "revert":
            ctx.fill(circle(7), with: .color(background))
            ctx.fill(circle(5.5), with: .color(fill))
            ctx.stroke(circle(5.5), with: .color(background), lineWidth: 1.5)
        case "question":
            var d = Path()
            d.move(to: CGPoint(x: p.x, y: p.y - 6))
            d.addLine(to: CGPoint(x: p.x + 6, y: p.y))
            d.addLine(to: CGPoint(x: p.x, y: p.y + 6))
            d.addLine(to: CGPoint(x: p.x - 6, y: p.y))
            d.closeSubpath()
            ctx.fill(d, with: .color(background))
            ctx.stroke(d, with: .color(base), lineWidth: 2)
        case "start", "prereg":
            // The first commit of a branch: the locked pre-registration.
            ctx.fill(circle(5), with: .color(background))
            ctx.stroke(circle(4.5), with: .color(base), lineWidth: 2)
            if row.kind == "prereg" { ctx.fill(circle(1.8), with: .color(base)) }
        case "surprise":
            var t = Path()
            t.move(to: CGPoint(x: p.x, y: p.y - 5.5))
            t.addLine(to: CGPoint(x: p.x + 5.5, y: p.y + 4))
            t.addLine(to: CGPoint(x: p.x - 5.5, y: p.y + 4))
            t.closeSubpath()
            ctx.fill(t, with: .color(fill))
        case "closed":
            let r: CGFloat = 4.5
            ctx.fill(Path(CGRect(x: p.x - r, y: p.y - r, width: 2 * r, height: 2 * r)), with: .color(fill))
        case "verdict", "finding":
            ctx.fill(circle(5), with: .color(fill))
        case "doubt":
            ctx.fill(circle(5), with: .color(background))
            ctx.stroke(circle(4.5), with: .color(fill), style: StrokeStyle(lineWidth: 2, dash: [2, 1.5]))
        default:
            ctx.fill(circle(3.5), with: .color(fill))
        }
    }
}

/// A queued idea: a dashed stub with no agent yet. Hover for actions; drag to reorder.
struct QueueRow: View {
    @Environment(AppModel.self) private var model
    let node: NodeSummary
    let rank: Int
    let graphWidth: CGFloat
    let color: Color
    let priority: Double
    let topPriority: Double
    let selected: Bool
    @State private var hovering = false
    @State private var targeted = false

    var body: some View {
        HStack(spacing: 8) {
            Canvas { ctx, size in
                let x = Style.laneWidth * 1.5 + 4
                var stub = Path()
                stub.move(to: CGPoint(x: x, y: size.height))
                stub.addLine(to: CGPoint(x: x, y: size.height / 2 + 5))
                ctx.stroke(stub, with: .color(color.opacity(0.6)), style: StrokeStyle(lineWidth: 1.5, dash: [3, 3]))
                let r: CGFloat = 4.5
                let circle = Path(ellipseIn: CGRect(x: x - r, y: size.height / 2 - r, width: 2 * r, height: 2 * r))
                ctx.stroke(circle, with: .color(color.opacity(0.8)), style: StrokeStyle(lineWidth: 1.5, dash: [2, 2]))
            }
            .frame(width: graphWidth, height: Style.rowHeight)
            Color.clear.frame(width: 14)
            TypeChip(label: node.label, isQuestion: node.isQuestion, color: node.isQuestion ? .secondary : color)
                .frame(width: 46, alignment: .leading)
            VStack(alignment: .leading, spacing: 3) {
                Text(node.text).lineLimit(1)
                if let meta { Text(meta).font(.caption).foregroundStyle(.secondary).lineLimit(1) }
            }
            Spacer(minLength: 8)
            stateIcons
            if hovering {
                actions
            } else {
                PriorityBar(value: priority, top: topPriority)
                Text("#\(rank)").font(.caption).foregroundStyle(.tertiary)
                    .frame(width: 34, alignment: .trailing)
            }
        }
        .padding(.trailing, 12)
        .frame(height: Style.rowHeight)
        .background(selected ? Color.accentColor.opacity(0.14) : hovering ? Color.primary.opacity(0.04) : Color.clear)
        .overlay(alignment: .top) {
            if targeted { Rectangle().fill(Color.accentColor).frame(height: 2) }  // where a dragged idea lands
        }
        .contentShape(Rectangle())
        .onHover { hovering = $0 }
        .onTapGesture { open() }
        .draggable(node.label)
        .dropDestination(for: String.self) { labels, _ in
            guard let label = labels.first, label != node.label else { return false }
            model.moveQueued(label, before: node.label)
            return true
        } isTargeted: { targeted = $0 }
        .contextMenu {
            Button("Run Next") { model.runNext(node.label) }
            if node.rank != nil { Button("Clear Priority") { model.clearRank(node.label) } }
            Divider()
            Button("Drop", role: .destructive) { model.drop(node.label) }
        }
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton)
        .accessibilityAction { open() }
        .accessibilityAction(named: "Run Next") { model.runNext(node.label) }
        .accessibilityAction(named: "Drop") { model.drop(node.label) }
    }

    private var actions: some View {
        HStack(spacing: 4) {
            Button { model.runNext(node.label) } label: { Image(systemName: "arrow.up.to.line") }
                .help("Run next: move to the front of the queue")
            Button { model.drop(node.label) } label: { Image(systemName: "xmark") }
                .help("Drop: set this idea aside (it stays in the graph, parked)")
        }
        .font(.caption.weight(.semibold))
        .glassButtons()
        .frame(width: 34 + 44 + 8 + 50, alignment: .trailing)
    }

    /// Why it isn't next, and whether you pinned it: icons with the reason on hover.
    @ViewBuilder private var stateIcons: some View {
        HStack(spacing: 6) {
            if node.ready == false {
                Image(systemName: "arrow.triangle.branch").help("Waits for its parent's result")
            }
            if node.waitingForIdeas == true {
                Image(systemName: "hourglass").help("Waits until the queue runs low: questions open more ideas, so they go after the ideas already waiting")
            }
            if node.rank != nil {
                Image(systemName: "pin.fill").help("Pinned to this place by you. Right-click to clear.")
            }
        }
        .font(.caption)
        .foregroundStyle(.secondary)
    }

    private func open() {
        model.selection = .node(node.label)
        model.showInspector = true
    }

    /// Where it came from and its lever's record; the rest is in the inspector.
    private var meta: String? {
        var parts: [String] = []
        switch node.origin {
        case "surprise": parts.append("surprise from \(node.parent ?? "?")")
        case "followup": parts.append("follow-up from \(node.parent ?? "?")")
        case "user": parts.append("asked by you")
        case "rebase": parts.append("rebase after a merge conflict")
        case "fork": parts.append("sub-hypothesis of \(node.parent ?? "?")")
        default: if let p = node.parent { parts.append("from \(p)") }
        }
        if let trial = node.trial, trial > 1 { parts.append("trial \(trial)") }
        if let lever = node.lever {
            if let r = node.leverRecord, r.tested > 0 {
                parts.append("\(lever): \(r.supported) of \(r.tested) won")
            } else {
                parts.append(lever)
            }
        }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }
}

/// Priority as a short bar against the top of the queue (log scale: priorities span orders of magnitude).
struct PriorityBar: View {
    let value: Double
    let top: Double

    var body: some View {
        let fraction = top > 0 ? max(0.06, min(1, log1p(max(value, 0)) / log1p(top))) : 0
        Capsule()
            .fill(Color.secondary.opacity(0.18))
            .frame(width: 44, height: 5)
            .overlay(alignment: .leading) {
                Capsule().fill(Color.accentColor.opacity(0.75)).frame(width: 44 * fraction, height: 5)
            }
            .help("Priority \(Format.number(value, digits: 3)): agents take the highest first. It's the idea's score times its lever's track record.")
    }
}
