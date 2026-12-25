import AutoresearchKit
import SwiftUI

enum Style {
    static let laneWidth: CGFloat = 16
    static let rowHeight: CGFloat = 44

    /// Lanes are colored by the question they came from, so sibling hypotheses read as a group.
    static let palette: [Color] = [.blue, .purple, .teal, .orange, .pink, .indigo, .mint, .brown, .cyan]

    static func tone(_ tone: String) -> Color? {
        switch tone {
        case "good": return .green
        case "bad": return .red
        case "warn": return .orange
        default: return nil
        }
    }

    static func status(_ status: String) -> Color {
        switch status {
        case "active": return .blue
        case "awaiting_merge": return .teal
        case "merged", "established": return .green
        case "closed", "reverted", "withdrawn": return .red
        case "parked": return .orange
        case "done": return .secondary
        default: return .secondary
        }
    }

    static func verdict(_ verdict: String) -> Color {
        switch verdict {
        case "supported": return .green
        case "refuted": return .red
        default: return .orange
        }
    }
}

/// Maps each hypothesis lane to its question's color.
struct LaneColors {
    private var colors: [String: Color] = ["main": .primary]

    init(state: ProjectState?) {
        guard let state else { return }
        let byLabel = Dictionary(state.nodes.map { ($0.label, $0) }, uniquingKeysWith: { a, _ in a })
        var questionIndex: [String: Int] = [:]
        for node in state.nodes where node.isQuestion {
            questionIndex[node.label] = questionIndex.count
        }
        for node in state.nodes where !node.isQuestion {
            // Walk up to the nearest question (a surprise's parent is a hypothesis).
            var parent = node.parent
            while let p = parent, let pn = byLabel[p], !pn.isQuestion { parent = pn.parent }
            let index = parent.flatMap { questionIndex[$0] } ?? 0
            colors[node.label] = Style.palette[index % Style.palette.count]
        }
    }

    subscript(lane: String) -> Color { colors[lane] ?? .gray }
}

struct Chip: View {
    let text: String
    var color: Color = .secondary
    var filled = false

    var body: some View {
        Text(text)
            .font(.caption.weight(.medium))
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .foregroundStyle(filled ? Color.white : color)
            .background(
                RoundedRectangle(cornerRadius: 4, style: .continuous)
                    .fill(filled ? color : color.opacity(0.12))
            )
    }
}

struct StatusChip: View {
    let status: String
    var reason: String?
    var body: some View {
        Chip(text: Format.status(status, reason: reason),
             color: Status.isWaiting(status, reason) ? .secondary : Style.status(status))
    }
}

struct SectionHeader: View {
    let title: String
    var trailing: String?

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(title).font(.headline)
            Spacer()
            if let trailing { Text(trailing).font(.caption).foregroundStyle(.secondary) }
        }
        .padding(.top, 6)
    }
}

/// A label/value line for provenance and pre-registration details.
struct FactRow: View {
    let label: String
    let value: String
    var monospaced = false

    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 8) {
            Text(label).foregroundStyle(.secondary).frame(width: 110, alignment: .leading)
            Text(value)
                .font(monospaced ? .system(.body, design: .monospaced) : .body)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)  // a long value wraps to its full height, never under the next section
                .frame(maxWidth: .infinity, alignment: .leading)
        }
        .font(.callout)
    }
}

extension String {
    var nonEmpty: String? { isEmpty ? nil : self }
}

// MARK: - Liquid Glass (macOS 26 and later), with the earlier look as the fallback

extension View {
    /// A capsule of glass behind small controls such as the map's direction chips.
    @ViewBuilder func glassCapsule() -> some View {
        if #available(macOS 26, *) {
            self.glassEffect(.regular, in: .capsule)
        } else {
            self.background(Capsule().fill(Color.secondary.opacity(0.1)))
        }
    }

    /// Glass buttons for compact actions (the queue's hover actions).
    @ViewBuilder func glassButtons() -> some View {
        if #available(macOS 26, *) {
            self.buttonStyle(.glass).controlSize(.small)
        } else {
            self.buttonStyle(.borderless)
        }
    }
}
