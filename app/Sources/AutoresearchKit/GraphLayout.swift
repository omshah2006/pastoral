import Foundation

/// Lays out the research graph's lanes the way a git client does.
///
/// Rows come oldest first. Column 0 is `main`. Each hypothesis lane spans from where it starts to
/// the row it ends on (its last row, or the main row that merges it), and takes the lowest free
/// column over that span. A lane forked from main starts at its own first row, branching off
/// main's line there, so lanes only hold a column while they are live; the row's text says which
/// version it forked from. A surprise forks from the exact row where it was noticed. The app
/// draws newest rows at the top, so "up" means toward newer rows.
public struct GraphLayout: Sendable {
    public struct Link: Sendable, Hashable {
        public let lane: String
        public let column: Int
    }

    /// What to draw in one row's graph cell.
    public struct Cell: Sendable, Hashable {
        public var lane: String
        public var column: Int
        /// The lane continues to newer rows above this dot / to older rows below it.
        public var up = false
        public var down = false
        /// Lanes passing straight through this row.
        public var through: [Link] = []
        /// Lanes that branch off at this dot and continue upward in their own column.
        public var forks: [Link] = []
        /// Lanes that come up from below in their own column and merge into this dot.
        public var joins: [Link] = []
        /// This lane branches off another lane's line (main) just below this dot.
        public var branchesFrom: Link?
    }

    public let rows: [TimelineRow]
    public let cells: [Cell]
    public let columns: [String: Int]
    public let columnCount: Int

    public init(rows: [TimelineRow]) {
        self.rows = rows
        let index = Dictionary(rows.enumerated().map { ($1.id, $0) }, uniquingKeysWith: { a, _ in a })

        // Each branch lane's own rows, fork source and end.
        var own: [String: [Int]] = [:]
        var forkSource: [String: Int] = [:]  // surprises: the parent-lane row they fork from
        var forkedFromMain: Set<String> = []
        var joinRow: [String: Int] = [:]
        for (i, row) in rows.enumerated() {
            if !row.isMain {
                own[row.lane, default: []].append(i)
                if let fork = row.fork, let f = index[fork], f < i, own[row.lane]!.count == 1 {
                    if rows[f].isMain { forkedFromMain.insert(row.lane) } else { forkSource[row.lane] = f }
                }
            }
            for lane in row.joins where joinRow[lane] == nil { joinRow[lane] = i }
        }

        struct Span { let lane: String; let start: Int; let end: Int }
        var spans: [Span] = []
        for (lane, idx) in own {
            let first = idx.min()!, last = idx.max()!
            let start = forkSource[lane] ?? first
            // A lane that hasn't ended is live: it holds its column up to the newest row.
            let ended = idx.contains { rows[$0].ends }
            let end = joinRow[lane].map { max($0, last) } ?? (ended ? last : rows.count - 1)
            spans.append(Span(lane: lane, start: start, end: end))
        }
        spans.sort { ($0.start, rows[own[$0.lane]!.min()!].id) < ($1.start, rows[own[$1.lane]!.min()!].id) }

        // Lowest free column over each span (strictly after the previous occupant ends).
        var columnEnds: [Int] = []  // columnEnds[c - 1] = last row used by column c
        var columns: [String: Int] = ["main": 0]
        for span in spans {
            if let c = columnEnds.firstIndex(where: { $0 < span.start }) {
                columnEnds[c] = span.end
                columns[span.lane] = c + 1
            } else {
                columnEnds.append(span.end)
                columns[span.lane] = columnEnds.count
            }
        }
        self.columns = columns
        self.columnCount = columnEnds.count + 1

        // Main runs from its first row to the top of the graph.
        let firstMain = rows.firstIndex(where: \.isMain) ?? 0
        var cells = rows.enumerated().map { i, row in
            Cell(lane: row.isMain ? "main" : row.lane, column: columns[row.isMain ? "main" : row.lane] ?? 0)
        }
        for i in rows.indices {
            if rows[i].isMain {
                cells[i].down = i > firstMain
                cells[i].up = i < rows.count - 1
            } else if i > firstMain {
                cells[i].through.append(Link(lane: "main", column: 0))
            }
        }

        for span in spans {
            let column = columns[span.lane]!
            let link = Link(lane: span.lane, column: column)
            let mine = Set(own[span.lane]!)
            for i in span.start...span.end {
                if mine.contains(i) {
                    cells[i].down = i > span.start
                    cells[i].up = i < span.end
                    if i == span.start, forkedFromMain.contains(span.lane) {
                        cells[i].branchesFrom = Link(lane: span.lane, column: 0)
                    }
                } else if i == span.start {
                    cells[i].forks.append(link)
                } else if i == span.end, joinRow[span.lane] == i {
                    cells[i].joins.append(link)
                } else {
                    cells[i].through.append(link)
                }
            }
        }
        self.cells = cells
    }

    /// Collapses every hypothesis lane not in `expanded` to one row: its newest, which keeps the
    /// lane's fork (when the row it forked from is still shown) and whether the lane has ended, so
    /// the graph still branches off and merges back. Main's rows are all kept. `counts` is how many
    /// rows each lane had.
    public static func grouping(_ rows: [TimelineRow], expanded: Set<String>)
        -> (rows: [TimelineRow], counts: [String: Int]) {
        var first: [String: TimelineRow] = [:]
        var last: [String: Int] = [:]
        var ended: Set<String> = []
        var counts: [String: Int] = [:]
        for row in rows where !row.isMain {
            if first[row.lane] == nil { first[row.lane] = row }
            last[row.lane] = row.id
            counts[row.lane, default: 0] += 1
            if row.ends { ended.insert(row.lane) }
        }
        var kept: [TimelineRow] = []
        var keptIDs: Set<Int> = []
        for row in rows {
            if row.isMain || expanded.contains(row.lane) {
                kept.append(row)
            } else if last[row.lane] == row.id {
                // Fork from a row that is still drawn; a fork into a collapsed lane starts fresh.
                let fork = first[row.lane]?.fork.flatMap { keptIDs.contains($0) ? $0 : nil }
                kept.append(row.standingIn(fork: fork, ends: ended.contains(row.lane)))
            } else {
                continue
            }
            keptIDs.insert(row.id)
        }
        return (kept, counts)
    }

    /// Rows whose lane belongs to one of `hidden` are dropped before layout; forks that pointed at
    /// a dropped row start fresh. Used to fold closed branches.
    public static func filtering(_ rows: [TimelineRow], hiding hidden: Set<String>) -> [TimelineRow] {
        rows.filter { hidden.isEmpty || $0.isMain || !hidden.contains($0.lane) }
    }
}
