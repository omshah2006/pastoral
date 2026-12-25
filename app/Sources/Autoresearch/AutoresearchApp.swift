import AppKit
import AutoresearchKit
import SwiftUI

@main
struct AutoresearchApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @State private var model = AppModel()

    var body: some Scene {
        Window("Pastoral", id: "main") {
            ContentView()
                .environment(model)
                .task { await model.start() }
        }
        .defaultSize(width: 1320, height: 820)
        .commands {
            CommandGroup(replacing: .newItem) {
                Button("New Research") { model.newResearch() }
                    .keyboardShortcut("n")
                    .disabled(model.client == nil)
                Button("Improve Code…") { model.showNewProject = true }
                    .keyboardShortcut("n", modifiers: [.command, .shift])
                    .disabled(model.client == nil)
            }
            CommandMenu("Project") {
                let pausable = model.selectedProject?.running == true && model.selectedProject?.held != true
                Button(pausable ? "Pause" : model.selectedProject?.held == true ? "Resume" : "Run") {
                    if pausable { model.pause() } else { model.run() }  // Run while pausing resumes
                }
                .keyboardShortcut("r")
                .disabled(model.selectedProject == nil || model.client == nil)
                Button("Ask a Question…") { model.showAsk = true }
                    .keyboardShortcut("k")
                    .disabled(model.selectedProject == nil || model.client == nil)
                Divider()
                Toggle("Hide Closed Branches", isOn: Binding(get: { model.hideClosed }, set: { model.hideClosed = $0 }))
                    .keyboardShortcut("h", modifiers: [.command, .shift])
                Button("Refresh") { Task { await model.refreshProjects(); await model.refreshState() } }
                    .keyboardShortcut("r", modifiers: [.command, .shift])
            }
            CommandMenu("Engine") {
                Button("Reconnect") { Task { await model.connect() } }
                Button("Restart Engine") { model.restartEngine() }
                    .disabled(model.client == nil)
                Button("Stop Engine") { model.stopEngine() }
                    .disabled(model.client == nil)
            }
        }

        Settings {
            SettingsView().environment(model)
        }

        MenuBarExtra {
            MenuBarContent().environment(model)
        } label: {
            Image(systemName: model.projects.contains(where: \.running) ? "mountain.2.fill" : "mountain.2")
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        // Needed when run as a bare executable (swift run); harmless in the app bundle.
        NSApp.setActivationPolicy(.regular)
        if !AppModel.driverActive { NSApp.activate() }  // a UI-test run shouldn't take focus from the user
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false  // the menu bar item stays; the engine keeps working either way
    }
}

/// The menu bar: what's running, and how many agents are working.
struct MenuBarContent: View {
    @Environment(AppModel.self) private var model
    @Environment(\.openWindow) private var openWindow

    var body: some View {
        if model.projects.isEmpty {
            Text(model.connection == .connected ? "No projects" : "Engine not connected")
        }
        ForEach(model.projects) { p in
            Button {
                model.sidebarSelection = .project(p.id)
                openWindow(id: "main")
                NSApp.activate()
            } label: {
                Text("\(p.name) — \(p.running ? (p.held ? "pausing" : "running, \(p.working) of \(p.budget) agents") : "idle")")
            }
        }
        Divider()
        Button("Open Pastoral") {
            openWindow(id: "main")
            NSApp.activate()
        }
        Button("Quit") { NSApp.terminate(nil) }
            .keyboardShortcut("q")
    }
}
