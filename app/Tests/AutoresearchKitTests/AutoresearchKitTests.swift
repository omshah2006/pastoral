import Foundation
import Testing
@testable import AutoresearchKit

private func fixture<T: Decodable>(_ name: String, as type: T.Type) throws -> T {
    let url = try #require(Bundle.module.url(forResource: name, withExtension: "json", subdirectory: "Fixtures"))
    return try EngineClient.decoder.decode(T.self, from: Data(contentsOf: url))
}

private func row(_ id: Int, _ lane: String, fork: Int? = nil, ends: Bool = false, joins: [String] = []) -> TimelineRow {
    TimelineRow(id: id, ts: "", lane: lane, kind: lane == "main" ? "version" : "commit", node: nil, title: "",
                detail: nil, tone: "neutral", fork: fork, ends: ends, joins: joins, version: nil, finding: nil,
                metrics: nil, status: nil)
}

@Suite struct DecodingTests {
    @Test func cloudViewDecodesAndEditsEncode() throws {
        struct Both: Decodable { let cloud: CloudView; let usage: UsageView }
        let both = try fixture("cloud", as: Both.self)
        let view = both.cloud
        #expect(both.usage.maxAgents == 0 && both.usage.callsToday == 0 && both.usage.lastUnavailable == nil)
        #expect(view.settings.maxGpusTotal == 8 && view.status.gpuHoursToday == 0)
        #expect(view.settings.project == "pastoral-test" && view.settings.memoryGb == 16 && !view.settings.active)
        #expect(view.status.spentTodayUsd == 0 && view.status.waiting == nil && !view.settingUp)
        #expect(view.settings.allowedGpus == ["l4", "a100", "h100"] && view.settings.maxGpus == 8)
        #expect(view.status.byProject.isEmpty && view.status.gpusInUse == 0)
        let data = try EngineClient.encoder.encode(CloudSettingsEdit(dailyCapUsd: 10, memoryGb: 32))
        let json = try #require(JSONSerialization.jsonObject(with: data) as? [String: Any])
        #expect(Set(json.keys) == ["daily_cap_usd", "memory_gb"])  // unset fields stay out, so they don't change
    }

    @Test func projectStateDecodes() throws {
        let state = try fixture("toy_state", as: ProjectState.self)
        #expect(state.project.name == "toy")
        #expect(state.project.version == 2)
        #expect(state.project.primaryMetric?.name == "loss")
        #expect(state.findings.map(\.label) == ["F1", "F2"])
        #expect(state.findings[0].doubts.count == 1)
        #expect(state.versions.map(\.version) == [0, 1, 2])
        #expect(state.versions.allSatisfy { $0.test?["loss"] != nil })
        #expect(state.timeline.contains { $0.kind == "merge" && $0.joins == ["H5"] })
        #expect(state.project.counts["closed"] == 3)  // snake_case conversion leaves dictionary keys alone
    }

    @Test func nodeDetailDecodes() throws {
        let h5 = try fixture("toy_node_H5", as: NodeDetail.self)
        #expect(h5.finding == "F1")
        #expect(h5.preregistration?.body["min_effect"] != nil)
        #expect(h5.results?.treatment["loss"]?.count == h5.results?.seeds.count)
        #expect(h5.diff?.contains("feature_scaling") == true)
        let q1 = try fixture("toy_node_Q1", as: NodeDetail.self)
        #expect(q1.isQuestion && q1.children.count >= 3)
    }

    @Test func openEndedProjectDecodes() throws {
        let state = try fixture("open_state", as: ProjectState.self)
        #expect(state.project.isOpenEnded && state.project.primaryMetric == nil)
        #expect(state.project.contract.checks == ["comparison", "computation"])
        #expect(state.directions?.map(\.label) == ["D1", "D2"])
        #expect(state.directions?.first?.findings == 1)
        #expect(state.node("H1")?.direction == "D1")
        let f1 = try #require(state.findings.first { $0.label == "F1" })
        #expect(f1.novelty == "extends" && f1.noveltySources?.first?.title == "The Platonic Representation Hypothesis")
        #expect(f1.checkKind == "comparison" && !f1.isImprovement && f1.mergeCommit != nil)
        // The old fixture predates these fields: it must still decode, as a targeted project.
        let toy = try fixture("toy_state", as: ProjectState.self)
        #expect(!toy.project.isOpenEnded && toy.directions == nil && toy.findings[0].novelty == nil)
    }

    @Test func checkNodesDecode() throws {
        let h1 = try fixture("open_node_H1", as: NodeDetail.self)
        #expect(h1.check?.isComparison == true && h1.check?.measure == "alignment")
        #expect(CheckSpec.describe(h1.check?.treatment) == "shuffle = no")
        #expect(h1.results?.againstControl == true)
        let h2 = try fixture("open_node_H2", as: NodeDetail.self)
        #expect(h2.check?.kind == "computation" && h2.result?.reason == "all 5 runs passed the check")
        let novelty = try fixture("open_node_novelty", as: NodeDetail.self)
        #expect(novelty.origin == "novelty" && novelty.parent == "H1")
    }

    @Test func branchesDecodeAndLayOut() throws {
        let h1 = try fixture("branch_node_H1", as: NodeDetail.self)
        #expect(h1.trial == 2 && h1.trials?.map(\.verdict) == ["refuted"])
        #expect(h1.trials?.first?.then == "20 fails on every third seed" && h1.forks == ["H2"])
        let state = try fixture("branch_state", as: ProjectState.self)
        #expect(state.node("H2")?.isFork == true && state.node("H2")?.parent == "H1")
        // H2 forks from a row on H1's lane and merges back into H1, not main.
        let layout = GraphLayout(rows: state.timeline)
        let fork = try #require(state.timeline.first { $0.lane == "H1" && $0.title == "Fork → H2" })
        #expect(state.timeline.first { $0.lane == "H2" }?.fork == fork.id)
        let join = try #require(state.timeline.firstIndex { $0.lane == "H1" && $0.joins == ["H2"] })
        #expect(layout.cells[join].joins.map(\.lane) == ["H2"])
        #expect(layout.columns["H2"] != layout.columns["H1"])
        // Old engines send neither field: still decodes.
        let old = try fixture("open_node_H1", as: NodeDetail.self)
        #expect(old.trials == nil && old.forks == nil)
    }

    @Test func draftDecodes() throws {
        let draft = try fixture("draft", as: Draft.self)
        #expect(!draft.started && draft.missing.isEmpty)
        #expect(draft.brief.directions.map(\.name) == ["input dependence"])
        #expect(draft.brief.sources.first?.note == "Alignment rises with scale.")
        #expect(draft.brief.openItems == ["Which Python has torch?"])
        #expect(draft.messages.map(\.role) == ["note", "user", "lead"])
        let drafts = try fixture("drafts", as: [DraftSummary].self)
        #expect(drafts.map(\.title) == ["platonic"])
    }

    @Test func leadMessagesDecode() throws {
        let chat = try EngineClient.decoder.decode(EngineMessage.self, from: Data(#"""
            {"type":"chat","draft":4,"project":null,"message":{"id":9,"draft_id":4,"role":"lead","text":"Hi","data":null,"created_at":"t"}}
            """#.utf8))
        #expect(chat.draft == 4 && chat.message?.role == "lead")
        let activity = try EngineClient.decoder.decode(EngineMessage.self,
                                                       from: Data(#"{"type":"lead_activity","draft":4,"text":"Searching the web: x"}"#.utf8))
        #expect(activity.text == "Searching the web: x")
    }

    @Test func briefEditsOmitWhatDidntChange() throws {
        let data = try EngineClient.encoder.encode(BriefEdit(question: "q", openItems: []))
        let object = try JSONSerialization.jsonObject(with: data) as? [String: Any]
        #expect(object?.keys.sorted() == ["open_items", "question"])
    }

    @Test func helloMessageWithRunningList() throws {
        let hello = try EngineClient.decoder.decode(EngineMessage.self, from: Data(#"{"type":"hello","running":[1,2]}"#.utf8))
        #expect(hello.type == "hello" && hello.running == nil)
        let status = try EngineClient.decoder.decode(EngineMessage.self,
                                                     from: Data(#"{"type":"status","project":3,"running":true,"held":false}"#.utf8))
        #expect(status.project == 3 && status.running == true)
    }
}

@Suite struct ProofCheckTests {
    @Test func aProofCheckDecodesWithoutAMeasure() throws {
        let check = try EngineClient.decoder.decode(CheckSpec.self, from: Data(#"""
        {"kind": "proof", "file": "proofs/H1.lean", "theorem": "H1.main", "statement": "∀ n : ℕ, n + 0 = n"}
        """#.utf8))
        #expect(check.isProof && !check.isComparison)
        #expect(check.measure == "proved" && check.theorem == "H1.main" && check.file == "proofs/H1.lean")
        let comparison = try EngineClient.decoder.decode(CheckSpec.self, from: Data(#"""
        {"kind": "comparison", "measure": "alignment", "better": "higher"}
        """#.utf8))
        #expect(comparison.measure == "alignment" && !comparison.isProof)
    }
}

@Suite struct GraphLayoutTests {
    @Test func forkAndMergeUseOneColumn() {
        // v0, H1 forks from v0, H1 commit, H1 merges into main.
        let rows = [row(1, "main"), row(2, "H1", fork: 1), row(3, "H1"), row(4, "main", joins: ["H1"])]
        let g = GraphLayout(rows: rows)
        #expect(g.columns["H1"] == 1 && g.columnCount == 2)
        #expect(g.cells[0].forks.isEmpty)  // a lane forked from main branches off at its own first row
        #expect(g.cells[1].branchesFrom == .init(lane: "H1", column: 0))
        #expect(!g.cells[1].down && g.cells[1].up)
        #expect(g.cells[2].down && g.cells[2].up)  // continues to the merge
        #expect(g.cells[3].joins == [.init(lane: "H1", column: 1)])
        #expect(g.cells[1].through.contains(.init(lane: "main", column: 0)))
    }

    @Test func overlappingLanesGetSeparateColumnsAndFreedColumnsAreReused() {
        let rows = [
            row(1, "main"),
            row(2, "H1", fork: 1), row(3, "H2", fork: 1),
            row(4, "H1", ends: true),
            row(5, "main"),
            row(6, "H3", fork: 5),  // forks after H1 ended: reuses column 1
            row(7, "H2", ends: true), row(8, "H3", ends: true),
            row(9, "H4", fork: 1),  // forked from v0 but staffed later: takes a freed column
            row(10, "H4"), row(11, "H5", fork: 1),
        ]
        let g = GraphLayout(rows: rows)
        #expect(g.columns["H1"] == 1 && g.columns["H2"] == 2)
        #expect(g.columns["H3"] == 1)
        #expect(g.columns["H4"] == 1 && g.columns["H5"] == 2)  // H4 is still live, so H5 can't take its column
        #expect(g.columnCount == 3)
        #expect(g.cells[9].up && g.cells[10].through.contains(.init(lane: "H4", column: 1)))
    }

    @Test func surpriseForksFromItsParentLane() {
        let rows = [row(1, "main"), row(2, "H1", fork: 1), row(3, "H1"), row(4, "H1", ends: true), row(5, "H2", fork: 3)]
        let g = GraphLayout(rows: rows)
        #expect(g.cells[2].forks.map(\.lane) == ["H2"])
        #expect(g.columns["H2"] != g.columns["H1"])  // H1 is still drawn at row 4 when H2's span begins
    }

    @Test func hidingALaneDropsItsForks() {
        let rows = [row(1, "main"), row(2, "H1", fork: 1), row(3, "H1", ends: true), row(4, "H2", fork: 3)]
        let visible = GraphLayout.filtering(rows, hiding: ["H1"])
        let g = GraphLayout(rows: visible)
        #expect(g.rows.map(\.id) == [1, 4])
        #expect(g.cells[1].forks.isEmpty && !g.cells[1].down)
    }

    @Test func realTimelineHasNoColumnCollisions() throws {
        let state = try fixture("toy_state", as: ProjectState.self)
        let g = GraphLayout(rows: state.timeline)
        for (i, cell) in g.cells.enumerated() {
            let used = [cell.column] + cell.through.map(\.column) + cell.forks.map(\.column) + cell.joins.map(\.column)
            #expect(Set(used).count == used.count, "row \(state.timeline[i].id) draws two lanes in one column")
        }
        let merges = state.timeline.enumerated().filter { $0.element.kind == "merge" }
        for (i, merge) in merges { #expect(g.cells[i].joins.map(\.lane) == merge.joins) }
    }
}

@Suite struct FormatTests {
    @Test func numbers() {
        #expect(Format.signed(0.02077) == "+0.0208")
        #expect(Format.signed(-0.1156) == "−0.116")
        #expect(Format.pValue(0.00022) == "0.00022")
        #expect(Format.pValue(7.4e-06) == "7e-06")
        #expect(Format.cost(0.6714) == "$0.67")
    }

    @Test func sessionsShowOnlyWhatWasReported() {
        #expect(Format.session(turns: 4, durationMs: nil, costUsd: nil) == "4 turns")
        #expect(Format.session(turns: 1, durationMs: 12_000, costUsd: 0.031) == "1 turn · 12s · $0.03")
        #expect(Format.session(turns: nil, durationMs: nil, costUsd: nil) == "")
    }

    @Test func guardrailChanges() {
        #expect(Format.guardrailChange(0) == "unchanged")
        #expect(Format.guardrailChange(-0.0) == "unchanged")
        #expect(Format.guardrailChange(-0.012) == "1.2% better")
        #expect(Format.guardrailChange(0.03) == "3.0% worse")
        #expect(Format.guardrailChange(nil) == "not reported")
    }
}

@Suite struct GroupingTests {
    private func r(_ id: Int, _ lane: String, fork: Int? = nil, ends: Bool = false, joins: [String] = []) -> TimelineRow {
        TimelineRow(id: id, ts: "", lane: lane, kind: lane == "main" ? "version" : "commit", node: lane, title: "\(id)",
                    detail: nil, tone: "neutral", fork: fork, ends: ends, joins: joins, version: nil, finding: nil,
                    metrics: nil, status: nil)
    }

    @Test func aCollapsedLaneKeepsItsNewestRowItsForkAndItsEnd() {
        let rows = [r(1, "main"), r(2, "H1", fork: 1), r(3, "H1"), r(4, "H2", fork: 1), r(5, "H1", ends: true),
                    r(6, "main", joins: ["H2"])]
        let (kept, counts) = GraphLayout.grouping(rows, expanded: [])
        #expect(kept.map(\.id) == [1, 4, 5, 6])
        #expect(counts == ["H1": 3, "H2": 1])
        let h1 = kept.first { $0.lane == "H1" }!
        #expect(h1.fork == 1 && h1.ends)  // still branches off main and still ends
        let layout = GraphLayout(rows: kept)
        #expect(layout.cells[2].branchesFrom != nil)
        #expect(layout.cells[3].joins.map(\.lane) == ["H2"])
    }

    @Test func anExpandedLaneKeepsEveryRow() {
        let rows = [r(1, "main"), r(2, "H1", fork: 1), r(3, "H1")]
        #expect(GraphLayout.grouping(rows, expanded: ["H1"]).rows.map(\.id) == [1, 2, 3])
    }

    @Test func aForkFromACollapsedRowStartsFresh() {
        // H2 is a surprise noticed on H1's first row, which collapsing hides.
        let rows = [r(1, "main"), r(2, "H1", fork: 1), r(3, "H2", fork: 2), r(4, "H1")]
        let kept = GraphLayout.grouping(rows, expanded: []).rows
        #expect(kept.first { $0.lane == "H2" }?.fork == nil)
    }
}


@Suite struct ProviderStatusTests {
    @Test func providersDecodeFromTheEngine() throws {
        let json = #"""
        {"claude": {"name": "Claude", "installed": true, "signed_in": true, "version": "2.1", "detail": "x", "settings": {}},
         "gemini": {"name": "Gemini", "installed": true, "signed_in": false, "account": null, "method": "oauth-personal",
                    "detail": "Not signed in", "settings": {"project": "my-proj"}}}
        """#
        let d = JSONDecoder(); d.keyDecodingStrategy = .convertFromSnakeCase
        let out = try d.decode([String: ProviderStatus].self, from: Data(json.utf8))
        #expect(out["claude"]?.ready == true)
        #expect(out["gemini"]?.ready == false)
        #expect(out["gemini"]?.settings["project"] == "my-proj")
    }
}
