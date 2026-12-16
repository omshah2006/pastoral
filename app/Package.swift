// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "Autoresearch",
    platforms: [.macOS(.v15)],
    products: [
        .executable(name: "Autoresearch", targets: ["Autoresearch"]),
    ],
    targets: [
        // API models, the engine client and launcher, and the graph's lane layout. No UI.
        .target(name: "AutoresearchKit"),
        // The SwiftUI app.
        .executableTarget(name: "Autoresearch", dependencies: ["AutoresearchKit"]),
        .testTarget(name: "AutoresearchKitTests", dependencies: ["AutoresearchKit"], resources: [.copy("Fixtures")]),
    ]
)
