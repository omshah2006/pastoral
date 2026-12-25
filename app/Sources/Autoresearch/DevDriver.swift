import AppKit
import AutoresearchKit

/// Development aid for UI testing without Accessibility permission: with AUTORESEARCH_DRIVER=/dir
/// set, the app reads commands from /dir/in/*.json (one JSON object per file, run in name order)
/// and writes each result to /dir/out/<name>.json, plus PNGs for "snap". Everything happens inside
/// the app's own process through its accessibility tree and menus, so no system permission is
/// needed and the app never takes focus from whatever the user is doing.
///
/// Commands ({"cmd": ...}):
///   tree                                  the accessibility tree of every visible window
///   find    label [role]                  elements whose title, label or value contains `label`
///   press   label [role] [index]          AXPress on a matching element
///   action  label name [role] [index]     any AX action (AXShowMenu, AXIncrement, ...)
///   setvalue label value [role] [index]   set an element's AXValue (text fields, toggles)
///   focus   label [role] [index]          give an element keyboard focus
///   type    text                          insert text into the focused field
///   key     key [mods]                    a key equivalent (e.g. "n" ["cmd"], "return", "escape")
///   menus                                 the main menu with each item's enabled state
///   menu    path                          pick a main-menu item, e.g. ["Project", "Run"]
///   popup                                 the items of the menu being tracked (context menus)
///   pick    title                         pick an item in the tracked menu
///   model                                 the app model's state
///   select  node|finding|project|draft|lead|details|none [label]  set the selection, as clicking a row does
///   click   label|x,y [role] [button]     a synthesized mouse click ("right" for a context menu)
///   custom  label [name]                  list or perform an element's named accessibility actions
///   axprobe                               make SwiftUI build its accessibility tree
///
/// Debug builds only: the release bundle (scripts/install.sh) has none of this.
///   snap                                  PNGs of every visible window
///   windows                               visible windows with frames
#if DEBUG
extension AppModel {
    func runDriverIfRequested() {
        guard let dir = ProcessInfo.processInfo.environment["AUTORESEARCH_DRIVER"], !dir.isEmpty else { return }
        DevDriver.shared.start(model: self, directory: URL(fileURLWithPath: dir))
    }

    static var driverActive: Bool {
        !(ProcessInfo.processInfo.environment["AUTORESEARCH_DRIVER"] ?? "").isEmpty
    }
}

@MainActor
final class DevDriver {
    static let shared = DevDriver()

    private weak var model: AppModel?
    private var inbox: URL!
    private var outbox: URL!
    private var timer: Timer?
    private var busy = false
    private var busySince: Date?
    private var current: String?
    private var trackedMenu: NSMenu?
    private var observers: [NSObjectProtocol] = []

    func start(model: AppModel, directory: URL) {
        self.model = model
        inbox = directory.appendingPathComponent("in", isDirectory: true)
        outbox = directory.appendingPathComponent("out", isDirectory: true)
        try? FileManager.default.createDirectory(at: inbox, withIntermediateDirectories: true)
        try? FileManager.default.createDirectory(at: outbox, withIntermediateDirectories: true)
        let center = NotificationCenter.default
        observers.append(center.addObserver(forName: NSMenu.didBeginTrackingNotification, object: nil, queue: .main) { note in
            nonisolated(unsafe) let menu = note.object as? NSMenu
            MainActor.assumeIsolated { DevDriver.shared.trackedMenu = menu }
        })
        observers.append(center.addObserver(forName: NSMenu.didEndTrackingNotification, object: nil, queue: .main) { note in
            nonisolated(unsafe) let menu = note.object as? NSMenu
            MainActor.assumeIsolated { if DevDriver.shared.trackedMenu === menu { DevDriver.shared.trackedMenu = nil } }
        })
        // A timer in the common modes keeps firing while a menu is being tracked.
        let timer = Timer(timeInterval: 0.15, repeats: true) { _ in
            MainActor.assumeIsolated { DevDriver.shared.poll() }
        }
        RunLoop.main.add(timer, forMode: .common)
        self.timer = timer
        write("ready", ["ok": true, "pid": ProcessInfo.processInfo.processIdentifier])
    }

    private func poll() {
        // An Objective-C exception inside a command unwinds past Swift's `defer`, so a command
        // that never finished must not wedge the driver: give up on it after 20 seconds.
        if busy, let since = busySince, Date().timeIntervalSince(since) < 20 { return }
        if busy, let stuck = current { write(stuck, ["ok": false, "error": "the command raised or hung"]) }
        busy = false
        let files = (try? FileManager.default.contentsOfDirectory(at: inbox, includingPropertiesForKeys: nil)) ?? []
        guard let next = files.filter({ $0.pathExtension == "json" }).sorted(by: { $0.lastPathComponent < $1.lastPathComponent }).first
        else { return }
        let name = next.deletingPathExtension().lastPathComponent
        let data = try? Data(contentsOf: next)
        try? FileManager.default.removeItem(at: next)
        guard let data, let command = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] else {
            write(name, ["ok": false, "error": "unreadable command"])
            return
        }
        busy = true
        busySince = Date()
        current = name
        let result = run(command, name: name)
        busy = false
        current = nil
        write(name, result)
    }

    private func write(_ name: String, _ result: [String: Any]) {
        guard let data = try? JSONSerialization.data(withJSONObject: result, options: [.prettyPrinted, .sortedKeys]) else { return }
        let tmp = outbox.appendingPathComponent(".\(name).tmp")
        try? data.write(to: tmp)
        try? FileManager.default.moveItem(at: tmp, to: outbox.appendingPathComponent("\(name).json"))
    }

    // MARK: - Commands

    private func run(_ c: [String: Any], name: String) -> [String: Any] {
        let cmd = c["cmd"] as? String ?? ""
        let label = c["label"] as? String
        let role = c["role"] as? String
        let index = c["index"] as? Int ?? 0
        switch cmd {
        case "tree":
            var lines: [String] = []
            for (i, w) in visibleWindows().enumerated() {
                lines.append("window \(i): \(describe(window: w))")
                dump(w, depth: 1, window: w, into: &lines)
            }
            return ["ok": true, "tree": lines.joined(separator: "\n")]
        case "find":
            let found = matches(label ?? "", role: role)
            return ["ok": true, "count": found.count, "elements": found.map { summary($0.element, window: $0.window) }]
        case "press", "action", "setvalue", "focus":
            let found = matches(label ?? "", role: role)
            guard index < found.count else {
                return ["ok": false, "error": "no element \(index) matching \(label ?? "") \(role ?? "")", "count": found.count]
            }
            let (element, window) = found[index]
                        var done: Bool?
            switch cmd {
            case "press":
                done = perform(element, "accessibilityPerformPress")
            case "action":
                let methods = ["AXShowMenu": "accessibilityPerformShowMenu", "AXIncrement": "accessibilityPerformIncrement",
                               "AXDecrement": "accessibilityPerformDecrement", "AXConfirm": "accessibilityPerformConfirm",
                               "AXCancel": "accessibilityPerformCancel", "AXPick": "accessibilityPerformPick"]
                guard let method = methods[c["name"] as? String ?? ""] else { return ["ok": false, "error": "unsupported action"] }
                done = perform(element, method)
            case "setvalue":
                guard element.responds(to: NSSelectorFromString("setAccessibilityValue:")) else { break }
                element.setValue(c["value"], forKey: "accessibilityValue")
                done = true
            default:
                guard element.responds(to: NSSelectorFromString("setAccessibilityFocused:")) else { break }
                element.setValue(true, forKey: "accessibilityFocused")
                done = true
            }
            return ["ok": done == true, "count": found.count, "element": summary(element, window: window),
                    "performed": done.map { $0 ? "yes" : "refused" } ?? "unsupported"]
        case "type":
            guard let text = c["text"] as? String else { return ["ok": false, "error": "no text"] }
            let window = NSApp.windows.first { $0.isVisible && $0.firstResponder is NSTextView && $0.attachedSheet == nil }
                ?? NSApp.windows.first { $0.isVisible && $0.firstResponder is NSTextView }
            guard let view = window?.firstResponder as? NSTextView else { return ["ok": false, "error": "no focused text field"] }
            if c["replace"] as? Bool == true { view.selectAll(nil) }
            view.insertText(text, replacementRange: view.selectedRange())
            return ["ok": true, "window": window.map(describe(window:)) ?? ""]
        case "key":
            return key(c["key"] as? String ?? "", mods: c["mods"] as? [String] ?? [])
        case "menus":
            guard let main = NSApp.mainMenu else { return ["ok": false, "error": "no main menu"] }
            var lines: [String] = []
            for top in main.items {
                guard let sub = top.submenu else { continue }
                prepare(sub)
                lines.append(top.title)
                for item in sub.items {
                    lines.append("  " + (item.isSeparatorItem ? "---" :
                        "\(item.title)\(item.isEnabled ? "" : " [disabled]")\(item.state == .on ? " [on]" : "")\(item.keyEquivalent.isEmpty ? "" : " ⌘\(item.keyEquivalent)")"))
                }
            }
            return ["ok": true, "menus": lines.joined(separator: "\n")]
        case "menu":
            let path = c["path"] as? [String] ?? []
            guard var menu = NSApp.mainMenu, !path.isEmpty else { return ["ok": false, "error": "bad path"] }
            for title in path.dropLast() {
                guard let sub = menu.items.first(where: { $0.title == title })?.submenu else {
                    return ["ok": false, "error": "no menu \(title)"]
                }
                menu = sub
            }
            prepare(menu)
            guard let i = menu.items.firstIndex(where: { $0.title == path.last! }) else {
                return ["ok": false, "error": "no item \(path.last!)", "items": menu.items.map(\.title)]
            }
            guard menu.items[i].isEnabled else { return ["ok": false, "error": "disabled", "item": path.last!] }
            menu.performActionForItem(at: i)
            return ["ok": true]
        case "popup":
            guard let menu = trackedMenu else { return ["ok": false, "error": "no menu is open"] }
            menu.delegate?.menuNeedsUpdate?(menu)
            menu.update()
            return ["ok": true, "items": menu.items.map { $0.isSeparatorItem ? "---" : "\($0.title)\($0.isEnabled ? "" : " [disabled]")" }]
        case "pick":
            guard let menu = trackedMenu else { return ["ok": false, "error": "no menu is open"] }
            menu.delegate?.menuNeedsUpdate?(menu)
            guard let i = menu.items.firstIndex(where: { $0.title == c["title"] as? String }) else {
                return ["ok": false, "error": "no item", "items": menu.items.map(\.title)]
            }
            menu.cancelTracking()
            menu.performActionForItem(at: i)
            return ["ok": true]
        case "closepopup":
            trackedMenu?.cancelTracking()
            return ["ok": true]
        case "model":
            return ["ok": true, "model": modelState()]
        case "select":
            switch c["kind"] as? String {
            case "node": model?.selection = .node(label ?? "")
            case "finding": model?.selection = .finding(label ?? "")
            case "project":  // as the sidebar would (a background app can't take the click itself)
                guard let p = model?.projects.first(where: { $0.name == label }) else { return ["ok": false, "error": "no project \(label ?? "")"] }
                model?.sidebarSelection = .project(p.id)
            case "draft":  // a conversation with the lead, by its name or id
                guard let d = model?.drafts.first(where: { $0.name == label || String($0.id) == label }) else {
                    return ["ok": false, "error": "no draft \(label ?? "")"]
                }
                model?.sidebarSelection = .draft(d.id)
            case "lead": model?.inspectorTab = .lead
            case "details": model?.inspectorTab = .details
            default: model?.selection = nil
            }
            return ["ok": true]
        case "snap":
            var paths: [String] = []
            for (i, w) in visibleWindows().enumerated() {
                let path = outbox.appendingPathComponent("\(name)-\(i).png").path
                if capture(w, to: path) { paths.append(path) }
            }
            return ["ok": true, "files": paths]
        case "windows":
            return ["ok": true, "windows": visibleWindows().map(describe(window:))]
        case "click":
            // A synthesized mouse click at window coordinates (top-left origin, points), or at the
            // centre of the element matching `label`. Delivered after this command returns, so a
            // context menu's tracking loop doesn't block the driver.
            let windows = visibleWindows()
            var target = windows.first { $0.isSheet } ?? windows.first { $0.frame.width > 400 }
            var point: CGPoint?
            if let label {
                let found = matches(label, role: role)
                guard index < found.count, let f = frame(found[index].element, in: found[index].window) else {
                    return ["ok": false, "error": "no element with a frame matching \(label)", "count": found.count]
                }
                target = found[index].window
                point = CGPoint(x: f.midX, y: f.midY)
            } else if let x = c["x"] as? Double, let y = c["y"] as? Double {
                point = CGPoint(x: x, y: y)
            }
            guard let window = target, let point else { return ["ok": false, "error": "no point or window"] }
            let right = c["button"] as? String == "right"
            let location = NSPoint(x: point.x, y: window.frame.height - point.y)
            func event(_ type: NSEvent.EventType) -> NSEvent? {
                NSEvent.mouseEvent(with: type, location: location, modifierFlags: [],
                                   timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: window.windowNumber,
                                   context: nil, eventNumber: 0, clickCount: c["count"] as? Int ?? 1, pressure: 1)
            }
            nonisolated(unsafe) let down = event(right ? .rightMouseDown : .leftMouseDown)
            nonisolated(unsafe) let up = event(right ? .rightMouseUp : .leftMouseUp)
            nonisolated(unsafe) let w = window
            if right {
                RunLoop.main.perform(inModes: [.default]) {
                    MainActor.assumeIsolated { if let down { w.sendEvent(down) } }
                }
            } else if let down, let up {
                // Through the event queue, as real clicks arrive: controls that track the mouse
                // (tables, outlines, sliders) wait for the mouse-up there.
                NSApp.postEvent(down, atStart: false)
                NSApp.postEvent(up, atStart: false)
            }
            return ["ok": true, "at": "\(Int(point.x)),\(Int(point.y))", "window": describe(window: window)]
        case "scroll":
            // Scrolls the innermost scroll view under a window point (top-left origin, points) by `dy`
            // points; positive scrolls down. Synthesized wheel events don't reach SwiftUI reliably.
            guard let window = visibleWindows().first(where: { $0.frame.width > 400 }), let root = window.contentView,
                  let x = c["x"] as? Double, let y = c["y"] as? Double else { return ["ok": false, "error": "no point or window"] }
            let point = NSPoint(x: x, y: window.frame.height - y)
            func scrollViews(_ view: NSView) -> [NSScrollView] {
                ((view as? NSScrollView).map { [$0] } ?? []) + view.subviews.flatMap(scrollViews)
            }
            guard let scroll = scrollViews(root).last(where: { $0.bounds.contains($0.convert(point, from: nil)) }) else {
                return ["ok": false, "error": "no scroll view there"]
            }
            let clip = scroll.contentView
            let dy = CGFloat(c["dy"] as? Double ?? 400)
            let room = max((scroll.documentView?.frame.height ?? 0) - clip.bounds.height, 0)
            var origin = clip.bounds.origin
            origin.y = min(max(origin.y + (clip.isFlipped ? dy : -dy), 0), room)
            clip.scroll(to: origin)
            scroll.reflectScrolledClipView(clip)
            return ["ok": true, "y": Int(origin.y), "room": Int(room)]
        case "custom":
            // Named accessibility actions (SwiftUI's .accessibilityAction(named:)): list, or perform `name`.
            let found = matches(label ?? "", role: role)
            guard index < found.count else { return ["ok": false, "error": "no element", "count": found.count] }
            let actions = kv(found[index].element, "accessibilityCustomActions") as? [NSAccessibilityCustomAction] ?? []
            guard let name = c["name"] as? String else { return ["ok": true, "actions": actions.map(\.name)] }
            guard let action = actions.first(where: { $0.name == name }) else {
                return ["ok": false, "error": "no action \(name)", "actions": actions.map(\.name)]
            }
            if let handler = action.handler { _ = handler() }
            else if let target = action.target as? NSObject, let selector = action.selector { _ = target.perform(selector, with: action) }
            return ["ok": true]
        case "axprobe":
            // Query this process through the AX client API from a background thread, which makes
            // SwiftUI build its accessibility tree the way a real assistive client would.
            let pid = ProcessInfo.processInfo.processIdentifier
            let semaphore = DispatchSemaphore(value: 0)
            nonisolated(unsafe) var outcome = "pending"
            DispatchQueue.global().async {
                let app = AXUIElementCreateApplication(pid)
                var value: CFTypeRef?
                let err = AXUIElementCopyAttributeValue(app, kAXWindowsAttribute as CFString, &value)
                outcome = "error \(err.rawValue), windows \((value as? [AXUIElement])?.count ?? -1), trusted \(AXIsProcessTrusted())"
                semaphore.signal()
            }
            // The main thread must keep serving the AX request, so spin the run loop while waiting.
            let deadline = Date().addingTimeInterval(8)
            while semaphore.wait(timeout: .now()) == .timedOut && Date() < deadline {
                RunLoop.current.run(mode: .default, before: Date().addingTimeInterval(0.05))
            }
            return ["ok": true, "outcome": outcome]
        default:
            return ["ok": false, "error": "unknown command \(cmd)"]
        }
    }

    /// What AppKit does just before showing a menu: let its delegate rebuild it, then validate.
    private func prepare(_ menu: NSMenu) {
        menu.delegate?.menuNeedsUpdate?(menu)
        menu.delegate?.menuWillOpen?(menu)
        menu.update()
        menu.delegate?.menuDidClose?(menu)
    }

    private func modelState() -> [String: Any] {
        guard let m = model else { return [:] }
        var selection = "none"
        switch m.selection {
        case .node(let l): selection = "node:\(l)"
        case .finding(let l): selection = "finding:\(l)"
        case nil: break
        }
        var connection = "connecting"
        switch m.connection {
        case .connected: connection = "connected"
        case .failed(let message): connection = "failed: \(message)"
        case .stopping: connection = "stopping"
        case .connecting: break
        }
        return [
            "connection": connection,
            "projects": m.projects.map { "\($0.id):\($0.name) running=\($0.running) held=\($0.held) budget=\($0.budget) active=\($0.active)" },
            "selectedProjectID": m.selectedProjectID as Any,
            "stateProject": m.state?.project.id as Any,
            "selection": selection,
            "nodeDetail": m.nodeDetail?.label as Any,
            "showNewProject": m.showNewProject,
            "showAsk": m.showAsk,
            "showInspector": m.showInspector,
            "hideClosed": m.hideClosed,
            "errorMessage": m.errorMessage as Any,
            "queue": m.state?.queue.count as Any,
            "notice": m.state?.project.notice.map { "\($0.kind): \($0.message)" } as Any,
        ]
    }

    private func key(_ key: String, mods: [String]) -> [String: Any] {
        let named: [String: (UInt16, String)] = ["return": (36, "\r"), "escape": (53, "\u{1b}"), "tab": (48, "\t"),
                                                 "space": (49, " "), "delete": (51, "\u{7f}"),
                                                 "up": (126, "\u{F700}"), "down": (125, "\u{F701}")]
        let letters: [String: UInt16] = ["a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9,
                                         "b": 11, "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "o": 31, "u": 32,
                                         "i": 34, "p": 35, "l": 37, "j": 38, "k": 40, "n": 45, "m": 46, ",": 43]
        let (code, chars) = named[key] ?? (letters[key] ?? 0, key)
        var flags: NSEvent.ModifierFlags = []
        if mods.contains("cmd") { flags.insert(.command) }
        if mods.contains("shift") { flags.insert(.shift) }
        if mods.contains("option") { flags.insert(.option) }
        if mods.contains("control") { flags.insert(.control) }
        // The frontmost of this app's windows: a sheet if one is up, else the main window.
        let windows = visibleWindows()
        let target = windows.first { $0.isSheet } ?? windows.first { $0.attachedSheet == nil && $0.frame.width > 400 }
        guard let window = target,
              let event = NSEvent.keyEvent(with: .keyDown, location: .zero, modifierFlags: flags,
                                           timestamp: ProcessInfo.processInfo.systemUptime,
                                           windowNumber: window.windowNumber, context: nil,
                                           characters: chars, charactersIgnoringModifiers: chars,
                                           isARepeat: false, keyCode: code)
        else { return ["ok": false, "error": "no window"] }
        var handled = window.performKeyEquivalent(with: event)
        if !handled, !flags.isEmpty { handled = NSApp.mainMenu?.performKeyEquivalent(with: event) ?? false }
        if !handled {
            window.sendEvent(event)
        }
        return ["ok": true, "handledAsKeyEquivalent": handled, "window": describe(window: window)]
    }

    // MARK: - Accessibility tree

    private func visibleWindows() -> [NSWindow] {
        NSApp.windows.filter { $0.isVisible && $0.frame.width > 40 && $0.frame.height > 40 }
            .sorted { ($0.isSheet ? 0 : 1, -$0.level.rawValue) < ($1.isSheet ? 0 : 1, -$1.level.rawValue) }
    }

    private func describe(window w: NSWindow) -> String {
        "\(type(of: w)) \"\(w.title)\" sheet=\(w.isSheet) key=\(w.isKeyWindow) frame=\(Int(w.frame.minX)),\(Int(w.frame.minY)) \(Int(w.frame.width))x\(Int(w.frame.height))"
    }

    // Only the modern NSAccessibilityProtocol API: its optional methods return nil when an element
    // doesn't support something, where the old attribute API can raise.
    /// Reads an accessibility getter by name. SwiftUI's nodes implement the modern getters without
    /// formally adopting NSAccessibilityProtocol, and the old attribute API can raise, so this
    /// checks `responds(to:)` and reads through key-value coding.
    private func kv(_ e: NSObject, _ getter: String) -> Any? {
        guard e.responds(to: NSSelectorFromString(getter)) else { return nil }
        return e.value(forKey: getter)
    }

    private func children(_ e: NSObject) -> [NSObject] {
        (kv(e, "accessibilityChildren") as? [Any] ?? legacy(e, .children) as? [Any] ?? []).compactMap { $0 as? NSObject }
    }

    /// AppKit's table and outline rows answer only the older attribute API. Ask only for
    /// attributes an element lists, because asking for others can raise.
    private func legacy(_ e: NSObject, _ attribute: NSAccessibility.Attribute) -> Any? {
        guard e.responds(to: #selector(NSObject.accessibilityAttributeNames)),
              e.accessibilityAttributeNames().contains(attribute) else { return nil }
        return e.accessibilityAttributeValue(attribute)
    }

    private func string(_ v: Any?) -> String? {
        if let s = v as? String { return s.isEmpty ? nil : s }
        if let s = v as? NSAttributedString { return s.string.isEmpty ? nil : s.string }
        if let n = v as? NSNumber { return n.stringValue }
        return nil
    }

    private func role(_ e: NSObject) -> String? { string(kv(e, "accessibilityRole")) ?? string(legacy(e, .role)) }

    private func texts(_ e: NSObject) -> [String] {
        let out: [String?] = ["accessibilityTitle", "accessibilityLabel", "accessibilityValue", "accessibilityHelp",
                              "accessibilityIdentifier"].map { string(kv(e, $0)) }
            + [string(kv(e, "accessibilityPlaceholderValue")).map { "placeholder: \($0)" }]
            + [NSAccessibility.Attribute.title, .description, .value].map { string(legacy(e, $0)) }
        var seen = Set<String>()
        return out.compactMap { $0 }.filter { !$0.isEmpty && seen.insert($0).inserted }
    }

    private func frame(_ e: NSObject, in window: NSWindow) -> CGRect? {
        var screen = (kv(e, "accessibilityFrame") as? NSValue)?.rectValue ?? .zero
        if screen == .zero, let origin = (legacy(e, .position) as? NSValue)?.pointValue,
           let size = (legacy(e, .size) as? NSValue)?.sizeValue {
            screen = CGRect(origin: origin, size: size)
        }
        guard screen != .zero else { return nil }
        let local = window.convertFromScreen(screen)
        // Top-left origin, like a screenshot of the window.
        return CGRect(x: local.minX, y: window.frame.height - local.maxY, width: local.width, height: local.height)
    }

    /// Runs an accessibility action method (accessibilityPerformPress and the like) if the element has it.
    private func perform(_ e: NSObject, _ method: String) -> Bool? {
        let selector = NSSelectorFromString(method)
        guard e.responds(to: selector) else { return nil }
        _ = e.perform(selector)
        return true
    }

    private func summary(_ e: NSObject, window: NSWindow) -> String {
        let enabled = (kv(e, "isAccessibilityEnabled") as? NSNumber)?.boolValue ?? true
        let f = frame(e, in: window).map { " @\(Int($0.minX)),\(Int($0.minY)) \(Int($0.width))x\(Int($0.height))" } ?? ""
        let pressable = e.responds(to: NSSelectorFromString("accessibilityPerformPress")) && role(e) != "AXGroup" ? " press" : ""
        return "\(role(e) ?? "?\(type(of: e))") \(texts(e).map { "\"\($0.prefix(80))\"" }.joined(separator: " "))\(enabled ? "" : " [disabled]")\(pressable)\(f)"
    }

    private func dump(_ e: NSObject, depth: Int, window: NSWindow, into lines: inout [String]) {
        guard depth < 40, lines.count < 4000 else { return }
        for child in children(e) {
            lines.append(String(repeating: "  ", count: depth) + summary(child, window: window))
            dump(child, depth: depth + 1, window: window, into: &lines)
        }
    }

    private func matches(_ label: String, role: String?) -> [(element: NSObject, window: NSWindow)] {
        var exact: [(NSObject, NSWindow)] = []
        var partial: [(NSObject, NSWindow)] = []
        func walk(_ e: NSObject, window: NSWindow, depth: Int) {
            guard depth < 40 else { return }
            for child in children(e) {
                if role == nil || self.role(child) == role {
                    let t = texts(child)
                    if t.contains(label) { exact.append((child, window)) }
                    else if t.contains(where: { $0.localizedCaseInsensitiveContains(label) }) { partial.append((child, window)) }
                }
                walk(child, window: window, depth: depth + 1)
            }
        }
        for w in visibleWindows() { walk(w, window: w, depth: 0) }
        return (exact + partial).map { (element: $0.0, window: $0.1) }
    }

    @discardableResult
    private func capture(_ window: NSWindow, to path: String) -> Bool {
        guard let content = window.contentView else { return false }
        let view = content.superview ?? content
        guard let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) else { return false }
        view.cacheDisplay(in: view.bounds, to: rep)
        guard let data = rep.representation(using: .png, properties: [:]) else { return false }
        return (try? data.write(to: URL(fileURLWithPath: path))) != nil
    }
}
#else
extension AppModel {
    func runDriverIfRequested() {}
    static var driverActive: Bool { false }
}
#endif
