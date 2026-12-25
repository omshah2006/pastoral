import Foundation

/// Finds the local engine, starting it when it isn't running.
///
/// The engine is the Python package in `engine/`, run with uv as `autoresearch serve`. It keeps
/// running after the app quits, so research continues with the window closed. Until the engine is
/// bundled inside the app, the app finds it in this order: the `AUTORESEARCH_ENGINE_DIR`
/// environment variable, the `AREngineDir` key in the app's Info.plist (set by scripts/install.sh),
/// or the nearest `engine/pyproject.toml` above the executable (true for `swift run`).
public enum EngineLauncher {
    /// `~/Library/Application Support/Autoresearch`, or `AUTORESEARCH_HOME` for development.
    public static var defaultHome: URL {
        if let home = ProcessInfo.processInfo.environment["AUTORESEARCH_HOME"], !home.isEmpty {
            return URL(fileURLWithPath: (home as NSString).expandingTildeInPath, isDirectory: true)
        }
        return FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("Autoresearch", isDirectory: true)
    }

    public static func readInfo(home: URL) -> EngineInfo? {
        guard let data = try? Data(contentsOf: home.appendingPathComponent("engine.json")) else { return nil }
        return try? JSONDecoder().decode(EngineInfo.self, from: data)
    }

    public static func engineDirectory(environment: [String: String] = ProcessInfo.processInfo.environment,
                                       bundle: Bundle = .main) -> URL? {
        let fm = FileManager.default
        func isEngine(_ url: URL) -> Bool { fm.fileExists(atPath: url.appendingPathComponent("pyproject.toml").path) }
        if let path = environment["AUTORESEARCH_ENGINE_DIR"] {
            let url = URL(fileURLWithPath: (path as NSString).expandingTildeInPath)
            if isEngine(url) { return url }
        }
        if let path = bundle.object(forInfoDictionaryKey: "AREngineDir") as? String {
            let url = URL(fileURLWithPath: path)
            if isEngine(url) { return url }
        }
        var dir = (bundle.executableURL ?? URL(fileURLWithPath: CommandLine.arguments[0])).resolvingSymlinksInPath()
        for _ in 0..<12 {
            dir = dir.deletingLastPathComponent()
            let candidate = dir.appendingPathComponent("engine", isDirectory: true)
            if isEngine(candidate) { return candidate }
            if dir.path == "/" { break }
        }
        return nil
    }

    /// Start `autoresearch serve` in the background. It runs through a login shell so it finds uv,
    /// git and claude the way a terminal would; paths are passed as arguments, never interpolated.
    public static func launch(engineDir: URL, home: URL, log: URL) throws -> Process {
        try FileManager.default.createDirectory(at: home, withIntermediateDirectories: true)
        FileManager.default.createFile(atPath: log.path, contents: nil)
        let handle = try FileHandle(forWritingTo: log)
        handle.seekToEndOfFile()
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/bin/zsh")
        process.arguments = ["-lc", #"exec uv run --project "$1" autoresearch serve --home "$2""#, "autoresearch",
                             engineDir.path, home.path]
        process.currentDirectoryURL = engineDir
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = handle
        process.standardError = handle
        try process.run()
        return process
    }

    /// Connect to the engine for `home`, starting it if needed. Waits up to `timeout` seconds.
    public static func connect(home: URL = defaultHome, timeout: TimeInterval = 60) async throws -> EngineClient {
        if let client = await reachable(home: home) { return client }
        guard let engineDir = engineDirectory() else {
            throw EngineFailure("Couldn't find the engine. Set AUTORESEARCH_ENGINE_DIR to the repository's engine folder.")
        }
        let log = home.appendingPathComponent("engine.log")
        let process = try launch(engineDir: engineDir, home: home, log: log)
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            try await Task.sleep(for: .milliseconds(300))
            if let client = await reachable(home: home) { return client }
            if !process.isRunning {
                let tail = (try? String(contentsOf: log, encoding: .utf8))?.split(separator: "\n").suffix(8)
                    .joined(separator: "\n") ?? ""
                throw EngineFailure("The engine exited while starting (status \(process.terminationStatus)).\n\(tail)")
            }
        }
        throw EngineFailure("The engine didn't start within \(Int(timeout)) seconds. See \(log.path).")
    }

    /// A client for the running engine, if engine.json points at one that answers with its token.
    public static func reachable(home: URL) async -> EngineClient? {
        guard let info = readInfo(home: home) else { return nil }
        let client = EngineClient(info: info)
        guard let health = try? await client.health(), health.ok else { return nil }
        return client
    }
}
