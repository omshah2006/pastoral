#!/bin/bash
# Build Autoresearch.app from this package: app/build/Autoresearch.app
#
# The engine isn't bundled yet: the app runs it from this repository's engine/ folder with uv,
# whose path is recorded in Info.plist (AREngineDir).
set -euo pipefail
cd "$(dirname "$0")/.."
APP_DIR="$PWD"
ENGINE_DIR="$(cd "$APP_DIR/../engine" && pwd)"
CONFIG="${1:-release}"

swift build -c "$CONFIG" --product Autoresearch
BIN="$(swift build -c "$CONFIG" --show-bin-path)/Autoresearch"

BUNDLE="$APP_DIR/build/Autoresearch.app"
rm -rf "$BUNDLE"
mkdir -p "$BUNDLE/Contents/MacOS" "$BUNDLE/Contents/Resources"
cp "$BIN" "$BUNDLE/Contents/MacOS/Autoresearch"

cat > "$BUNDLE/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>Autoresearch</string>
    <key>CFBundleDisplayName</key><string>Autoresearch</string>
    <key>CFBundleIdentifier</key><string>dev.autoresearch.app</string>
    <key>CFBundleExecutable</key><string>Autoresearch</string>
    <key>CFBundlePackageType</key><string>APPL</string>
    <key>CFBundleShortVersionString</key><string>0.1.0</string>
    <key>CFBundleVersion</key><string>1</string>
    <key>LSMinimumSystemVersion</key><string>15.0</string>
    <key>NSHighResolutionCapable</key><true/>
    <key>LSApplicationCategoryType</key><string>public.app-category.developer-tools</string>
    <key>AREngineDir</key><string>$ENGINE_DIR</string>
</dict>
</plist>
PLIST

codesign --force --sign - "$BUNDLE" >/dev/null 2>&1 || true  # ad hoc, for local use
echo "Built $BUNDLE"
