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

    @Test func helloMessageWithRunningList() throws {
        let hello = try EngineClient.decoder.decode(EngineMessage.self, from: Data(#"{"type":"hello","running":[1,2]}"#.utf8))
        #expect(hello.type == "hello" && hello.running == nil)
        let status = try EngineClient.decoder.decode(EngineMessage.self,
                                                     from: Data(#"{"type":"status","project":3,"running":true,"held":false}"#.utf8))
        #expect(status.project == 3 && status.running == true)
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
}
