import AppKit
import AutoresearchKit
import SwiftUI

/// A conversation with the lead before its project starts: the chat on the left, the brief it is writing on the
/// right. The user can edit the brief too, and presses Start when it's ready.
struct DraftView: View {
    @Environment(AppModel.self) private var model
    let draft: Draft
    @State private var confirmDiscard = false

    var body: some View {
        HSplitView {
            ChatPanel(messages: draft.messages, busy: draft.busy,
                      activity: model.leadActivity[draft.id] ?? draft.activity,
                      prompt: "Describe what you want to find out…",
                      empty: AnyView(DraftIntro()),
                      send: model.sendToLead)
                .frame(minWidth: 380, idealWidth: 560, maxWidth: .infinity, maxHeight: .infinity)
            BriefPanel(draft: draft)
                .frame(minWidth: 340, idealWidth: 430, maxWidth: 620, maxHeight: .infinity)
        }
        .navigationTitle(draft.brief.name.isEmpty ? "New research" : draft.brief.name)
        .toolbar {
            ToolbarItem(placement: .primaryAction) {
                Button(role: .destructive) {
                    confirmDiscard = true
                } label: {
                    Label("Discard", systemImage: "trash")
                }
                .help("Discard this conversation and its brief")
            }
        }
        .confirmationDialog("Discard this conversation?", isPresented: $confirmDiscard) {
            Button("Discard", role: .destructive) { model.deleteDraft(draft.id) }
        } message: {
            Text("The chat and the brief are deleted. Nothing has started yet, so no research is lost.")
        }
    }
}

private struct DraftIntro: View {
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Label("Start with a conversation", systemImage: "bubble.left.and.text.bubble.right")
                .font(.title3.weight(.semibold))
            Text("Tell the lead what you want to find out: an open problem, a new finding, or a number to improve. It reads the prior work, asks what it needs, and writes a brief on the right: the question, the directions to explore, and what will count as evidence.")
                .fixedSize(horizontal: false, vertical: true)
            Text("When the brief is ready, press Start. Research agents take over, and the lead stays beside the graph to answer questions.")
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            Text("For example: “Find something new that extends the Platonic Representation Hypothesis, using small open models I can run on this Mac.”")
                .font(.callout)
                .foregroundStyle(.secondary)
                .italic()
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: 520, alignment: .leading)
        .padding(24)
    }
}

// MARK: - Chat

/// Messages with the lead and a box to write the next one. Used for drafts and, after Start, beside the graph.
/// Laid out like a chat with an assistant: the lead's replies as plain text under its name, yours as bubbles on
/// the right, and a rounded composer at the bottom.
struct ChatPanel: View {
    let messages: [ChatMessage]
    let busy: Bool
    let activity: String?
    let prompt: String
    var empty: AnyView?
    var suggestions: [String] = []
    let send: (String) -> Void
    @State private var text = ""
    @FocusState private var focused: Bool

    var body: some View {
        VStack(spacing: 0) {
            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 22) {
                        if messages.isEmpty {
                            if let empty { empty }
                            if !suggestions.isEmpty { suggestionList }
                        }
                        ForEach(messages) { message in
                            ChatBubble(message: message).id(message.id)
                        }
                        if busy {
                            ThinkingRow(activity: activity).id("activity")
                        }
                    }
                    .padding(.horizontal, 18)
                    .padding(.top, 18)
                    .padding(.bottom, 12)
                    .frame(maxWidth: .infinity, alignment: .leading)
                }
                .onAppear { scrollToEnd(proxy) }
                .onChange(of: messages.count) { scrollToEnd(proxy) }
                .onChange(of: busy) { scrollToEnd(proxy) }
            }
            composer
        }
        .onAppear { focused = true }
    }

    private var suggestionList: some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(suggestions, id: \.self) { s in
                Button { send(s) } label: {
                    HStack(spacing: 8) {
                        Image(systemName: "arrow.up.right").font(.caption.weight(.semibold)).foregroundStyle(.secondary)
                        Text(s).multilineTextAlignment(.leading)
                        Spacer(minLength: 0)
                    }
                    .padding(.horizontal, 10)
                    .padding(.vertical, 6)
                    .contentShape(Rectangle())
                    .background(RoundedRectangle(cornerRadius: 6).fill(Color.secondary.opacity(0.08)))
                }
                .buttonStyle(.plain)
                .disabled(busy)
            }
        }
    }

    private var composer: some View {
        VStack(spacing: 5) {
            HStack(alignment: .bottom, spacing: 6) {
                TextField(prompt, text: $text, axis: .vertical)
                    .textFieldStyle(.plain)
                    .lineLimit(1...10)
                    .focused($focused)
                    .onSubmit(submit)
                    .padding(.vertical, 3)
                    .padding(.leading, 2)
                Button(action: submit) {
                    Image(systemName: "arrow.up.circle.fill").font(.title2)
                }
                .buttonStyle(.plain)
                .foregroundStyle(canSend ? Color.accentColor : Color.secondary)
                .disabled(!canSend)
                .help(busy ? "The lead is still answering" : "Send (Return)")
            }
            .padding(6)
            .background(RoundedRectangle(cornerRadius: 6).fill(Color(nsColor: .textBackgroundColor)))
            .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color.secondary.opacity(0.25)))
            .contentShape(Rectangle())
            .onTapGesture { focused = true }
            Text("Return to send · ⌥Return for a new line")
                .font(.caption2)
                .foregroundStyle(.tertiary)
        }
        .padding(.horizontal, 12)
        .padding(.top, 8)
        .padding(.bottom, 8)
        .overlay(alignment: .top) { Divider() }
    }

    private var canSend: Bool { !busy && !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    private func submit() {
        guard canSend else { return }
        send(text.trimmingCharacters(in: .whitespacesAndNewlines))
        text = ""
    }

    private func scrollToEnd(_ proxy: ScrollViewProxy) {
        if busy {
            proxy.scrollTo("activity", anchor: .bottom)
        } else if let last = messages.last {
            proxy.scrollTo(last.id, anchor: .bottom)
        }
    }
}

/// The lead's name and mark above each of its replies.
private struct LeadHeader: View {
    var trailing: String?

    var body: some View {
        HStack(spacing: 6) {
            Text("Lead").font(.callout.weight(.semibold))
            if let trailing { Text(trailing).font(.caption).foregroundStyle(.tertiary) }
        }
    }
}

private struct ThinkingRow: View {
    let activity: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            LeadHeader()
            HStack(spacing: 8) {
                ProgressView().controlSize(.small)
                Text(activity ?? "Thinking…")
                    .font(.callout)
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
            }
            
        }
    }
}

struct ChatBubble: View {
    let message: ChatMessage
    @State private var hovering = false

    var body: some View {
        switch message.role {
        case "user":
            HStack {
                Spacer(minLength: 48)
                Text(message.text)
                    .textSelection(.enabled)
                    .lineSpacing(2)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 7)
                    .background(RoundedRectangle(cornerRadius: 6).fill(Color.accentColor.opacity(0.16)))
            }
        case "lead":
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    LeadHeader(trailing: footer)
                    Spacer()
                    Button {
                        NSPasteboard.general.clearContents()
                        NSPasteboard.general.setString(message.text, forType: .string)
                    } label: { Image(systemName: "doc.on.doc") }
                        .buttonStyle(.borderless)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .help("Copy this reply")
                        .opacity(hovering ? 1 : 0)
                }
                RichText(text: message.text)
            }
            .onHover { hovering = $0 }
        default:
            Label(message.text, systemImage: "info.circle")
                .font(.caption)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .center)
        }
    }

    /// How long the reply took and what the lead did, from the engine's note on the message.
    private var footer: String? {
        guard case .number(let seconds)? = message.data?["seconds"] else { return nil }
        var parts = [Format.duration(ms: Int(seconds * 1000))]
        if case .array(let tools)? = message.data?["tools"], !tools.isEmpty {
            let edits = tools.filter { $0.description == "update_brief" }.count
            if edits > 0 { parts.append("updated the brief") }
        }
        return parts.joined(separator: " · ")
    }

    static func markdown(_ text: String) -> AttributedString {
        (try? AttributedString(markdown: text, options: .init(interpretedSyntax: .inlineOnlyPreservingWhitespace)))
            ?? AttributedString(text)
    }
}

/// A reply's markdown as blocks: paragraphs with room between them, bullet and numbered lists, and headings.
struct RichText: View {
    let text: String

    enum Block: Hashable {
        case paragraph(String)
        case heading(String)
        case item(marker: String, text: String)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            ForEach(Array(Self.blocks(text).enumerated()), id: \.offset) { _, block in
                switch block {
                case .paragraph(let s):
                    Text(ChatBubble.markdown(s)).lineSpacing(3)
                        .fixedSize(horizontal: false, vertical: true)
                case .heading(let s):
                    Text(ChatBubble.markdown(s)).font(.headline).padding(.top, 2)
                case .item(let marker, let s):
                    HStack(alignment: .firstTextBaseline, spacing: 7) {
                        Text(marker).foregroundStyle(.secondary).monospacedDigit()
                            .frame(minWidth: 12, alignment: .trailing)
                        Text(ChatBubble.markdown(s)).lineSpacing(3)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        }
        .textSelection(.enabled)
    }

    static func blocks(_ text: String) -> [Block] {
        var out: [Block] = []
        var para: [String] = []
        func flush() {
            if !para.isEmpty { out.append(.paragraph(para.joined(separator: "\n"))); para = [] }
        }
        for raw in text.components(separatedBy: "\n") {
            let line = raw.trimmingCharacters(in: .whitespaces)
            if line.isEmpty { flush(); continue }
            if line.hasPrefix("#") {
                flush()
                out.append(.heading(String(line.drop(while: { $0 == "#" })).trimmingCharacters(in: .whitespaces)))
            } else if line.hasPrefix("- ") || line.hasPrefix("* ") || line.hasPrefix("• ") {
                flush()
                out.append(.item(marker: "•", text: String(line.dropFirst(2))))
            } else if let dot = line.firstIndex(of: "."), line[..<dot].count <= 3,
                      line[..<dot].allSatisfy(\.isNumber), !line[..<dot].isEmpty,
                      line[line.index(after: dot)...].hasPrefix(" ") {
                flush()
                out.append(.item(marker: String(line[...dot]),
                                 text: String(line[line.index(dot, offsetBy: 2)...])))
            } else {
                para.append(line)
            }
        }
        flush()
        return out
    }
}

// MARK: - The brief

struct BriefPanel: View {
    @Environment(AppModel.self) private var model
    let draft: Draft
    @State private var problem: String?
    @State private var starting = false
    @State private var agent = "claude"
    @State private var newDirection = BriefDirection(name: "", description: "")

    private var brief: Brief { draft.brief }

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    VStack(alignment: .leading, spacing: 3) {
                        Text("Brief").font(.title3.weight(.semibold))
                        Text("The lead keeps this up to date as you talk. Edit anything; the lead sees your changes.")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    field("Name") {
                        CommitField(placeholder: "letters, digits, - or _", value: brief.name) { save(BriefEdit(name: $0)) }
                    }
                    field("Question") {
                        CommitField(placeholder: "What should the research answer?", value: brief.question, multiline: true) {
                            save(BriefEdit(question: $0))
                        }
                    }
                    field("What's known") {
                        CommitEditor(value: brief.background) { save(BriefEdit(background: $0)) }
                    }
                    if !brief.sources.isEmpty { sources }
                    directions
                    evidence
                    setup
                    if !brief.openItems.isEmpty {
                        field("The lead still needs") {
                            VStack(alignment: .leading, spacing: 4) {
                                ForEach(brief.openItems, id: \.self) { item in
                                    Label(item, systemImage: "questionmark.circle").font(.callout)
                                        .fixedSize(horizontal: false, vertical: true)
                                }
                            }
                        }
                    }
                }
                .padding(16)
            }
            Divider()
            startBar
        }
        .background(Color(nsColor: .windowBackgroundColor))
    }

    private func field<Content: View>(_ title: String, @ViewBuilder content: () -> Content) -> some View {
        VStack(alignment: .leading, spacing: 5) {
            Text(title).font(.headline)
            content()
        }
    }

    private var sources: some View {
        field("Sources") {
            VStack(alignment: .leading, spacing: 6) {
                ForEach(brief.sources, id: \.self) { source in
                    VStack(alignment: .leading, spacing: 2) {
                        if let url = source.url.flatMap(URL.init(string:)), !(source.url ?? "").isEmpty {
                            Link(source.title, destination: url).font(.callout)
                        } else {
                            Text(source.title).font(.callout)
                        }
                        if let note = source.note, !note.isEmpty {
                            Text(note).font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
            }
        }
    }

    private var directions: some View {
        field("Directions") {
            VStack(alignment: .leading, spacing: 8) {
                if brief.directions.isEmpty {
                    Text("None yet. With none, the first agent draws the map.")
                        .font(.callout).foregroundStyle(.secondary)
                }
                ForEach(Array(brief.directions.enumerated()), id: \.offset) { index, d in
                    HStack(alignment: .firstTextBaseline) {
                        VStack(alignment: .leading, spacing: 2) {
                            Text(d.name).fontWeight(.medium)
                            if !d.description.isEmpty {
                                Text(d.description).font(.caption).foregroundStyle(.secondary)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        Spacer()
                        Button {
                            var list = brief.directions
                            list.remove(at: index)
                            save(BriefEdit(directions: list))
                        } label: {
                            Image(systemName: "minus.circle").foregroundStyle(.secondary)
                        }
                        .buttonStyle(.plain)
                        .help("Remove this direction")
                    }
                }
                HStack {
                    TextField("Add a direction", text: $newDirection.name)
                        .onSubmit(addDirection)
                    Button("Add", action: addDirection)
                        .disabled(newDirection.name.trimmingCharacters(in: .whitespaces).isEmpty)
                }
                Text("Results decide how many agents each direction gets.").font(.caption).foregroundStyle(.secondary)
            }
        }
    }

    private func addDirection() {
        let name = newDirection.name.trimmingCharacters(in: .whitespaces)
        guard !name.isEmpty else { return }
        save(BriefEdit(directions: brief.directions + [BriefDirection(name: name, description: "")]))
        newDirection = BriefDirection(name: "", description: "")
    }

    private var evidence: some View {
        field("What counts as evidence") {
            VStack(alignment: .leading, spacing: 5) {
                if brief.target.isEmpty {
                    Text("No target metric. Every finding needs a check the platform runs: a measure compared against a control condition, or a computation that passes or fails. Deterministic work runs once; anything that varies gets a statistical test, and a result picked from a sweep or refined over trials repeats on fresh seeds\(brief.heldout == nil ? "" : " and held-back data") before it counts.")
                        .font(.callout)
                        .fixedSize(horizontal: false, vertical: true)
                } else {
                    ForEach(brief.target, id: \.self) { m in
                        Text("Target: \(m.direction == "min" ? "lower" : "higher") \(m.name), by at least \(Format.number(m.minEffect, digits: 4))")
                            .font(.callout)
                    }
                }
                Text("This locks at Start. Ask the lead to change it before then.")
                    .font(.caption).foregroundStyle(.secondary)
            }
        }
    }

    private var setup: some View {
        field("How experiments run") {
            VStack(alignment: .leading, spacing: 8) {
                PathRow(title: "Code", value: brief.baseline, empty: "None: start from a skeleton", folder: true) {
                    save(BriefEdit(baseline: $0))
                }
                PathRow(title: "Python", value: brief.python, empty: "The engine's own", folder: false) {
                    save(BriefEdit(python: $0))
                }
                PathRow(title: "Held-back data", value: brief.heldout, empty: "None", folder: true) {
                    save(BriefEdit(heldout: $0))
                }
                HStack {
                    Text("Agents at once").foregroundStyle(.secondary).frame(width: 110, alignment: .leading)
                    Stepper(value: Binding(get: { brief.budget }, set: { save(BriefEdit(budget: $0)) }),
                            in: BudgetLimits.range) {
                        Text("\(brief.budget)").monospacedDigit()
                    }
                }
                .font(.callout)
            }
        }
    }

    private var startBar: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let problem {
                Label(problem, systemImage: "exclamationmark.triangle.fill")
                    .font(.callout).foregroundStyle(.red)
                    .fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)
            } else if !draft.missing.isEmpty {
                Text("Start needs " + draft.missing.joined(separator: "; ") + ".")
                    .font(.callout).foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
            HStack {
                if starting { ProgressView().controlSize(.small) }
                Spacer()
                Picker("Agents", selection: $agent) {
                    ForEach(ProviderStatus.order, id: \.self) { key in
                        let status = model.providers[key]
                        Text(status?.name ?? ProviderStatus.names[key] ?? key)
                            .tag(key)
                            .selectionDisabled(key != "claude" && status?.ready != true)
                    }
                }
                .fixedSize()
                .help("Which AI runs this project's agents. Connect ChatGPT or Gemini in Settings.")
                .task { await model.loadProviders() }
                Button {
                    starting = true
                    problem = nil
                    Task {
                        problem = await model.startDraft(agent: agent)
                        starting = false
                    }
                } label: {
                    Label("Start", systemImage: "play.fill").frame(minWidth: 80)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled(!draft.missing.isEmpty || draft.busy || starting)
                .help(draft.busy ? "Wait for the lead to finish its reply" : "Start the research loop with this brief")
            }
        }
        .padding(12)
    }

    private func save(_ edit: BriefEdit) {
        Task { problem = await model.editBrief(edit) }
    }
}

/// A text field that saves when you press Return or leave it, and follows the brief while you aren't editing it.
struct CommitField: View {
    let placeholder: String
    let value: String
    var multiline = false
    let commit: (String) -> Void
    @State private var text = ""
    @FocusState private var focused: Bool

    var body: some View {
        field
            .focused($focused)
            .onSubmit(save)
            .onChange(of: focused) { if !focused { save() } }
            .onAppear { text = value }
            .onChange(of: value) { if !focused { text = value } }
    }

    // A rounded-border field never wraps on macOS, so the multi-line one is drawn by hand.
    @ViewBuilder private var field: some View {
        if multiline {
            TextField(placeholder, text: $text, axis: .vertical)
                .textFieldStyle(.plain)
                .lineLimit(1...6)
                .padding(.horizontal, 6)
                .padding(.vertical, 4)
                .background(RoundedRectangle(cornerRadius: 6).fill(Color(nsColor: .textBackgroundColor)))
                .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color.secondary.opacity(0.25)))
        } else {
            TextField(placeholder, text: $text)
                .textFieldStyle(.roundedBorder)
        }
    }

    private func save() {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed != value { commit(trimmed) }
    }
}

/// A multi-line editor that saves when you leave it.
struct CommitEditor: View {
    let value: String
    let commit: (String) -> Void
    @State private var text = ""
    @FocusState private var focused: Bool

    var body: some View {
        TextEditor(text: $text)
            .font(.callout)
            .frame(minHeight: 90, maxHeight: 220)
            .scrollContentBackground(.hidden)
            .padding(4)
            .background(RoundedRectangle(cornerRadius: 6).fill(Color(nsColor: .textBackgroundColor)))
            .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(Color.secondary.opacity(0.25)))
            .focused($focused)
            .onChange(of: focused) { if !focused, text != value { commit(text) } }
            .onAppear { text = value }
            .onChange(of: value) { if !focused { text = value } }
    }
}

/// A folder or program on disk: shown by its path, chosen with an Open panel, cleared with ×.
struct PathRow: View {
    let title: String
    let value: String?
    let empty: String
    let folder: Bool
    let commit: (String) -> Void

    var body: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(title).foregroundStyle(.secondary).frame(width: 110, alignment: .leading)
            Text(value.map { ($0 as NSString).abbreviatingWithTildeInPath } ?? empty)
                .foregroundStyle(value == nil ? .secondary : .primary)
                .lineLimit(1)
                .truncationMode(.middle)
                .help(value ?? "")
            Spacer(minLength: 4)
            if value != nil {
                Button {
                    commit("")
                } label: {
                    Image(systemName: "xmark.circle.fill").foregroundStyle(.secondary)
                }
                .buttonStyle(.plain)
                .help("Clear")
            }
            Button("Choose…", action: choose).controlSize(.small)
        }
        .font(.callout)
    }

    private func choose() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = folder
        panel.canChooseFiles = !folder
        panel.allowsMultipleSelection = false
        panel.treatsFilePackagesAsDirectories = true
        panel.showsHiddenFiles = !folder  // virtual environments live in hidden folders like .venv
        panel.prompt = "Choose"
        panel.message = folder ? "Choose the \(title.lowercased()) folder" : "Choose the Python interpreter (for example .venv/bin/python)"
        if panel.runModal() == .OK, let url = panel.url { commit(url.path) }
    }
}
