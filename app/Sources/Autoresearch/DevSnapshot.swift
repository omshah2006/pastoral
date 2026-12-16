import AppKit
import AutoresearchKit

/// Development aid: with AUTORESEARCH_SNAPSHOT=/path/prefix set, the app renders its own window to
/// PNGs (overview, a hypothesis, the findings panel) and, with AUTORESEARCH_SNAPSHOT_QUIT=1, quits.
/// It draws only this app's window, so it needs no screen-recording permission.
extension AppModel {
    func runSnapshotsIfRequested() {
        let env = ProcessInfo.processInfo.environment
        guard let prefix = env["AUTORESEARCH_SNAPSHOT"], !prefix.isEmpty else { return }
        Task { @MainActor in
            for _ in 0..<300 where state == nil { try? await Task.sleep(for: .milliseconds(100)) }
            try? await Task.sleep(for: .seconds(2))
            capture(to: "\(prefix)-1-overview.png")
            if let node = env["AUTORESEARCH_SNAPSHOT_NODE"] ?? state?.findings.first?.node ?? state?.timeline.last(where: { !$0.isMain })?.lane {
                selection = .node(node)
                try? await Task.sleep(for: .seconds(2))
                capture(to: "\(prefix)-2-node-\(node).png")
            }
            if let finding = state?.findings.first {
                selection = .finding(finding.label)
                try? await Task.sleep(for: .seconds(2))
                capture(to: "\(prefix)-3-findings.png")
            }
            if env["AUTORESEARCH_SNAPSHOT_QUIT"] == "1" { NSApp.terminate(nil) }
        }
    }

    private func capture(to path: String) {
        let windows = NSApp.windows.filter { $0.isVisible && $0.frame.width > 400 }
        guard let window = windows.max(by: { $0.frame.width < $1.frame.width }),
              let content = window.contentView else { return }
        let view = content.superview ?? content  // include the toolbar
        guard let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return }
        view.cacheDisplay(in: view.bounds, to: rep)
        try? rep.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: path))
    }
}
