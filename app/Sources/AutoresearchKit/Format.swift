import Foundation

public enum Format {
    /// A signed number with sensible precision: +0.0208, -0.116, +12.3.
    public static func signed(_ x: Double, digits: Int = 3) -> String {
        let s = number(abs(x), digits: digits)
        return (x < 0 ? "−" : "+") + s
    }

    public static func number(_ x: Double, digits: Int = 3) -> String {
        if x == 0 { return "0" }
        let magnitude = abs(x)
        if magnitude >= 1000 || magnitude < 0.001 {
            return String(format: "%.\(max(digits - 1, 1))e", x)
        }
        let decimals = max(0, digits - Int(floor(log10(magnitude))) - 1)
        return String(format: "%.\(min(decimals, 6))f", x)
    }

    public static func pValue(_ p: Double?) -> String {
        guard let p else { return "—" }
        if p < 1e-10 { return "<1e-10" }  // past this, the exact digits are noise (and 0 would print as 0e+00)
        if p < 0.0001 { return String(format: "%.0e", p) }
        return String(format: "%.2g", p)
    }

    public static func interval(_ low: Double, _ high: Double) -> String {
        "[\(signed(low)), \(signed(high))]"
    }

    public static func percent(_ x: Double, digits: Int = 0) -> String {
        String(format: "%.\(digits)f%%", x * 100)
    }

    public static func cost(_ usd: Double?) -> String {
        guard let usd else { return "—" }
        return usd < 10 ? String(format: "$%.2f", usd) : String(format: "$%.0f", usd)
    }

    public static func duration(ms: Int?) -> String {
        guard let ms else { return "—" }
        let s = Double(ms) / 1000
        if s < 60 { return String(format: "%.0fs", s) }
        return String(format: "%dm %02ds", Int(s) / 60, Int(s) % 60)
    }

    /// What an agent call cost, with only the parts that were reported: "4 turns · 12s · $0.03".
    public static func session(turns: Int?, durationMs: Int?, costUsd: Double?) -> String {
        var parts: [String] = []
        if let turns { parts.append("\(turns) turn\(turns == 1 ? "" : "s")") }
        if durationMs != nil { parts.append(duration(ms: durationMs)) }
        if costUsd != nil { parts.append(cost(costUsd)) }
        return parts.joined(separator: " · ")
    }

    /// A guardrail's change as a person reads it; tiny changes are "unchanged" (never "-0.0% better").
    public static func guardrailChange(_ regression: Double?) -> String {
        guard let regression else { return "not reported" }
        if abs(regression) < 0.0005 { return "unchanged" }
        return regression < 0 ? "\(percent(-regression, digits: 1)) better" : "\(percent(regression, digits: 1)) worse"
    }

    public static func shortSHA(_ sha: String?) -> String {
        guard let sha else { return "—" }
        return String(sha.prefix(8))
    }

    nonisolated(unsafe) private static let iso: ISO8601DateFormatter = {  // read-only after init; parsing is thread-safe
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f
    }()

    public static func date(_ ts: String) -> Date? {
        iso.date(from: ts)
    }

    /// "2m ago", "3h ago", or a date for older events.
    public static func relative(_ ts: String, now: Date = Date()) -> String {
        guard let d = date(ts) else { return "" }
        let s = now.timeIntervalSince(d)
        if s < 45 { return "now" }
        if s < 3600 { return "\(Int(s / 60))m ago" }
        if s < 86400 { return "\(Int(s / 3600))h ago" }
        return d.formatted(date: .abbreviated, time: .omitted)
    }

    public static func timestamp(_ ts: String) -> String {
        guard let d = date(ts) else { return ts }
        return d.formatted(date: .abbreviated, time: .standard)
    }

    /// Phase names for display.
    public static func phase(_ p: String) -> String {
        p.prefix(1).uppercased() + p.dropFirst()
    }

    public static func status(_ s: String, reason: String? = nil) -> String {
        if Status.isWaiting(s, reason) { return "Waiting" }
        switch s {
        case "awaiting_merge": return "Awaiting merge"
        case "merged": return "Established"
        default: return s.replacingOccurrences(of: "_", with: " ").capitalized
        }
    }
}
