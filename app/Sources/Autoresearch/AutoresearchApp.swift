import AppKit
import AutoresearchKit
import SwiftUI

@main
struct AutoresearchApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @State private var model = AppModel()

    var body: some Scene {
        Window("Autoresearch", id: "main") {
            ContentView()
                .environment(model)
                .task { await model.start() }
        }
        .defaultSize(width: 1320, height: 820)
        .commands {
            CommandGroup(replacing: .newItem) {
                Button("New Project…") { model.showNewProject = true }
                    .keyboardShortcut("n")
                    .disabled(model.client == nil)
            }
            CommandMenu("Project") {
                Button(model.selectedProject?.running == true ? "Pause" : "Run") {
                    if model.selectedProject?.running == true { model.pause() } else { model.run() }
                }
                .keyboardShortcut("r")
                .disabled(model.selectedProject == nil)
                Button("Ask a Question…") { model.showAsk = true }
                    .keyboardShortcut("k")
                    .disabled(model.selectedProject == nil)
                Divider()
                Toggle("Hide Closed Branches", isOn: Binding(get: { model.hideClosed }, set: { model.hideClosed = $0 }))
                    .keyboardShortcut("h", modifiers: [.command, .shift])
                Button("Refresh") { Task { await model.refreshProjects(); await model.refreshState() } }
                    .keyboardShortcut("r", modifiers: [.command, .shift])
            }
            CommandMenu("Engine") {
                Button("Reconnect") { Task { await model.connect() } }
                Button("Stop Engine") { model.stopEngine() }
                    .disabled(model.client == nil)
            }
        }

        MenuBarExtra {
            MenuBarContent().environment(model)
        } label: {
            Image(systemName: model.projects.contains(where: \.running) ? "circle.hexagongrid.fill" : "circle.hexagongrid")
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        // Needed when run as a bare executable (swift run); harmless in the app bundle.
        NSApp.setActivationPolicy(.regular)
        NSApp.activate()
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false  // the menu bar item stays; the engine keeps working either way
    }
}

/// The menu bar: what's running and how much budget is used.
struct MenuBarContent: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        if model.projects.isEmpty {
            Text(model.connection == .connected ? "No projects" : "Engine not connected")
        }
        ForEach(model.projects) { p in
            Button {
                model.selectedProjectID = p.id
                openWindow(id: "main")
                NSApp.activate()
            } label: {
                Text("\(p.name) — \(p.running ? (p.held ? "pausing" : "running, \(p.active) agents") : "idle") · \(p.spent)/\(p.budget)")
            }
        }
        Divider()
        Button("Open Autoresearch") {
            openWindow(id: "main")
            NSApp.activate()
        }
        Button("Quit") { NSApp.terminate(nil) }
            .keyboardShortcut("q")
    }
}
