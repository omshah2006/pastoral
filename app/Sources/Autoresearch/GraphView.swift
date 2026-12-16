import AutoresearchKit
import SwiftUI

/// The research graph as a git graph: main is established knowledge, each hypothesis is a
/// branch, newest rows on top. Queued ideas sit above as dashed stubs.
struct GraphView: View {
    @Environment(AppModel.self) private var model
    let state: ProjectState
    @State private var showQueue = true
    @State private var showWholeQueue = false

    /// Queued ideas pile up fast with real agents; show the next few so the history stays in view.
    private static let queuePreview = 4

    var body: some View {
        let rows = GraphLayout.filtering(state.timeline, hiding: model.hiddenLanes)
        let layout = GraphLayout(rows: rows)
        let colors = LaneColors(state: state)
        let graphWidth = CGFloat(max(layout.columnCount, 2)) * Style.laneWidth + 8
        let statuses = Dictionary(state.nodes.map { ($0.label, $0) }, uniquingKeysWith: { a, _ in a })
        let items = Array(zip(layout.rows, layout.cells).reversed())
        let latestRowOfLane = Dictionary(layout.rows.map { ($0.lane, $0.id) }, uniquingKeysWith: { _, b in b })
        let dimmed = Set(state.nodes.filter { ["closed", "parked", "reverted"].contains($0.status) }.map(\.label))

        ScrollView {
            LazyVStack(alignment: .leading, spacing: 0, pinnedViews: [.sectionHeaders]) {
                if !state.queue.isEmpty {
                    Section {
                        if showQueue {
                            let hidden = state.queue.count - Self.queuePreview
                            ForEach(Array(state.queue.enumerated()), id: \.element.id) { index, node in
                                if showWholeQueue || index < Self.queuePreview || model.selection == .node(node.label) {
                                    QueueRow(node: node, rank: index + 1,
                                             graphWidth: graphWidth, color: colors[node.isQuestion ? "main" : node.label],
                                             selected: model.selection == .node(node.label))
                                }
                            }
                            if hidden > 0 {
                                Button(showWholeQueue ? "Show the next \(Self.queuePreview) only" : "Show \(hidden) more") {
                                    showWholeQueue.toggle()
                                }
                                .buttonStyle(.link)
                                .font(.caption)
                                .padding(.leading, graphWidth + 14)
                                .padding(.vertical, 6)
                            }
                        }
                    } header: {
                        ListHeader(title: "Queue", detail: "\(state.queue.count) waiting for an agent",
                                   expanded: $showQueue)
                    }
                }
                Section {
                    ForEach(items, id: \.0.id) { row, cell in
                        let node = row.node.flatMap { statuses[$0] }
                        GraphRow(
                            row: row, cell: cell, graphWidth: graphWidth, colors: colors,
                            dimmed: dimmed,
                            working: !row.isMain && node?.status == "active" && latestRowOfLane[row.lane] == row.id,
                            phase: node?.phase,
                            selected: isSelected(row),
                            primaryMetric: state.project.primaryMetric?.name
                        )
                        .onTapGesture { select(row) }
                    }
                } header: {
                    ListHeader(title: "History", detail: "main is v\(state.project.version) · \(state.findings.filter(\.isEstablished).count) findings",
                               expanded: nil)
                }
            }
            .padding(.bottom, 20)
        }
        .background(Color(nsColor: .textBackgroundColor))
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

struct ListHeader: View {
    let title: String
    let detail: String
    let expanded: Binding<Bool>?

    var body: some View {
        HStack(spacing: 6) {
            if let expanded {
                Button {
                    withAnimation(.snappy) { expanded.wrappedValue.toggle() }
                } label: {
                    Image(systemName: "chevron.right")
                        .rotationEffect(.degrees(expanded.wrappedValue ? 90 : 0))
                        .font(.caption.weight(.semibold))
                        .frame(width: 12)
                }
                .buttonStyle(.plain)
            }
            Text(title).font(.subheadline.weight(.semibold))
            Text(detail).font(.caption).foregroundStyle(.secondary)
            Spacer()
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 6)
        .background(.bar)
    }
}

struct GraphRow: View {
    let row: TimelineRow
    let cell: GraphLayout.Cell
    let graphWidth: CGFloat
    let colors: LaneColors
    let dimmed: Set<String>
    let working: Bool
    let phase: String?
    let selected: Bool
    let primaryMetric: String?

    var body: some View {
        HStack(spacing: 10) {
            LaneCell(row: row, cell: cell, colors: colors, dimmed: dimmed, working: working)
                .frame(width: graphWidth, height: Style.rowHeight)
            tag.frame(width: 44, alignment: .leading)
            VStack(alignment: .leading, spacing: 2) {
                Text(row.title)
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
                    Text(Format.phase(phase ?? "working")).font(.caption).foregroundStyle(.blue)
                }
            }
            Text(Format.relative(row.ts))
                .font(.caption)
                .foregroundStyle(.tertiary)
                .frame(width: 64, alignment: .trailing)
        }
        .padding(.trailing, 12)
        .frame(height: Style.rowHeight)
        .background(selected ? Color.accentColor.opacity(0.14) : Color.clear)
        .contentShape(Rectangle())
    }

    private var isDim: Bool { !row.isMain && dimmed.contains(row.lane) }

    @ViewBuilder private var tag: some View {
        if let version = row.version {
            Chip(text: "v\(version)", color: .primary, filled: false)
        } else if row.isMain, let finding = row.finding {
            Text(finding)
                .font(.system(.caption, design: .monospaced).weight(.semibold))
                .foregroundStyle(.secondary)
        } else if let node = row.node {
            Text(node)
                .font(.system(.caption, design: .monospaced).weight(.semibold))
                .foregroundStyle(row.isMain && row.kind != "question" ? Color.secondary : colors[row.isMain ? "main" : row.lane])
        }
    }

    private var detailText: String? {
        if let metric = primaryMetric, let v = row.metrics?.val?[metric], let t = row.metrics?.test?[metric] {
            let scores = "\(metric) val \(Format.number(v, digits: 4)) · test \(Format.number(t, digits: 4))"
            return row.detail.map { "\(scores) · \($0)" } ?? scores
        }
        return row.detail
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

/// A queued idea: a dashed stub with no agent yet.
struct QueueRow: View {
    @Environment(AppModel.self) private var model
    let node: NodeSummary
    let rank: Int
    let graphWidth: CGFloat
    let color: Color
    let selected: Bool

    var body: some View {
        HStack(spacing: 10) {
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
            Text(node.label)
                .font(.system(.caption, design: .monospaced).weight(.semibold))
                .foregroundStyle(color)
                .frame(width: 44, alignment: .leading)
            VStack(alignment: .leading, spacing: 2) {
                Text(node.text).lineLimit(1)
                Text(subtitle).font(.caption).foregroundStyle(.secondary).lineLimit(1)
            }
            Spacer(minLength: 8)
            if node.rank != nil { Image(systemName: "pin.fill").font(.caption).foregroundStyle(.secondary) }
            Text("#\(rank)").font(.caption.monospacedDigit()).foregroundStyle(.tertiary)
                .frame(width: 64, alignment: .trailing)
        }
        .padding(.trailing, 12)
        .frame(height: Style.rowHeight)
        .background(selected ? Color.accentColor.opacity(0.14) : Color.clear)
        .contentShape(Rectangle())
        .onTapGesture {
            model.selection = .node(node.label)
            model.showInspector = true
        }
        .contextMenu {
            Button("Run Next") { model.runNext(node.label) }
            if node.rank != nil { Button("Clear Priority") { model.clearRank(node.label) } }
        }
    }

    private var subtitle: String {
        var parts: [String] = []
        if node.isQuestion { parts.append("question") }
        switch node.origin {
        case "surprise": parts.append("surprise from \(node.parent ?? "?")")
        case "followup": parts.append("follow-up from \(node.parent ?? "?")")
        case "user": parts.append("asked by you")
        case "rebase": parts.append("rebase after a merge conflict")
        default: if let p = node.parent { parts.append("from \(p)") }
        }
        if let lever = node.lever {
            if let r = node.leverRecord, r.tested > 0 {
                parts.append("\(lever): \(r.supported) of \(r.tested) won")
            } else {
                parts.append(lever)
            }
        }
        if node.ready == false { parts.append("waits for its parent's result") }
        if node.waitingForIdeas == true { parts.append("waits until the queue runs low") }
        parts.append("priority \(Format.number(node.priority ?? node.score, digits: 3))")
        return parts.joined(separator: " · ")
    }
}
