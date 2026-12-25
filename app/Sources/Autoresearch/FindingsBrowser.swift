import AutoresearchKit
import SwiftUI

/// Every finding of the project in one window-sized sheet: a searchable, filterable list on the left and the
/// selected finding's full card on the right.
struct FindingsBrowser: View {
    @Environment(AppModel.self) private var model
    @Environment(\.dismiss) private var dismiss
    let state: ProjectState

    enum Filter: String, CaseIterable, Identifiable {
        case all = "All", established = "Established", reverted = "Reverted"
        var id: Self { self }
    }

    @State private var query = ""
    @State private var filter: Filter = .all
    @State private var newestFirst = true
    @State private var selected: String?

    private var shown: [Finding] {
        let q = query.trimmingCharacters(in: .whitespaces).lowercased()
        let list = state.findings.filter { f in
            switch filter {
            case .all: true
            case .established: f.isEstablished
            case .reverted: !f.isEstablished
            }
        }.filter { f in
            q.isEmpty || f.label.lowercased().contains(q) || f.node.lowercased().contains(q)
                || f.claim.lowercased().contains(q) || (f.noveltyNote?.lowercased().contains(q) ?? false)
        }
        return newestFirst ? list.reversed() : list
    }

    private var current: Finding? {
        state.findings.first { $0.label == selected } ?? shown.first
    }

    var body: some View {
        VStack(spacing: 0) {
            header
            Divider()
            HSplitView {
                list.frame(minWidth: 280, idealWidth: 340, maxWidth: 480)
                detail.frame(minWidth: 420, maxWidth: .infinity, maxHeight: .infinity)
            }
        }
        .frame(minWidth: 860, idealWidth: 1100, minHeight: 560, idealHeight: 760)
    }

    private var header: some View {
        HStack(spacing: 12) {
            Text("Findings").font(.title3.weight(.semibold))
            Text("\(state.findings.filter(\.isEstablished).count) established of \(state.findings.count)")
                .foregroundStyle(.secondary)
            Spacer()
            Picker("Show", selection: $filter) {
                ForEach(Filter.allCases) { Text($0.rawValue).tag($0) }
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .frame(width: 280)
            Button(newestFirst ? "Newest first" : "Oldest first") { newestFirst.toggle() }
                .help("Change the order")
            Button("Done") { dismiss() }.keyboardShortcut(.defaultAction)
        }
        .padding(12)
    }

    private var list: some View {
        VStack(spacing: 0) {
            TextField("Search claims, labels, hypotheses", text: $query)
                .textFieldStyle(.roundedBorder)
                .padding(8)
            List(shown, selection: Binding(get: { current?.label }, set: { selected = $0 })) { finding in
                FindingRow(finding: finding, direction: state.node(finding.node)?.direction)
                    .tag(finding.label)
            }
            .overlay {
                if shown.isEmpty {
                    Text(state.findings.isEmpty ? "No findings yet." : "No findings match.")
                        .foregroundStyle(.secondary)
                }
            }
        }
    }

    @ViewBuilder private var detail: some View {
        if let finding = current {
            ScrollView {
                VStack(alignment: .leading, spacing: 10) {
                    HStack {
                        if let dir = state.node(finding.node)?.direction,
                           let name = state.directions?.first(where: { $0.label == dir })?.name {
                            Text("\(dir) · \(name)").font(.caption).foregroundStyle(.secondary).lineLimit(1)
                        }
                        Spacer()
                        Button("Show \(finding.node) in the graph") {
                            model.selection = .node(finding.node)
                            model.inspectorTab = .details
                            model.showInspector = true
                            dismiss()
                        }
                        .buttonStyle(.link)
                    }
                    FindingCard(finding: finding, project: state.project, highlighted: false)
                }
                .padding(16)
            }
            .id(finding.label)
        } else {
            Text("Select a finding").foregroundStyle(.secondary)
                .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
    }
}

private struct FindingRow: View {
    let finding: Finding
    let direction: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 6) {
                Text(finding.label).font(.system(.callout, design: .monospaced).weight(.semibold))
                Text(finding.node).font(.caption).foregroundStyle(.secondary)
                if let direction { Text(direction).font(.caption).foregroundStyle(.secondary) }
                Spacer()
                if !finding.isEstablished {
                    Chip(text: finding.status == "withdrawn" ? "Withdrawn" : "Reverted", color: .red)
                } else if finding.stale {
                    Chip(text: "Stale", color: .orange)
                }
                if let novelty = finding.novelty { Chip(text: novelty.capitalized) }
            }
            Text(finding.claim)
                .font(.callout)
                .lineLimit(3)
                .foregroundStyle(finding.isEstablished ? .primary : .secondary)
        }
        .padding(.vertical, 3)
    }
}
