#!/bin/bash
# Build the app and install it as ~/Applications/Pastoral.app.
#
# The engine isn't bundled: the app runs it from this repository's engine/ folder with uv (the path
# is recorded in Info.plist as AREngineDir), so there is one engine, and engine changes apply the
# next time it starts (Engine > Restart Engine). Rerun this script after changing the app itself;
# quitting and reopening the app doesn't stop the engine or the research it is running.
set -euo pipefail
cd "$(dirname "$0")/.."
APP_DIR="$PWD"
ENGINE_DIR="$(cd "$APP_DIR/../engine" && pwd)"
BUNDLE="$HOME/Applications/Pastoral.app"

swift build -c release --product Autoresearch
BIN="$(swift build -c release --show-bin-path)/Autoresearch"

TMP="$BUNDLE.partial"
rm -rf "$TMP"
mkdir -p "$TMP/Contents/MacOS" "$TMP/Contents/Resources"
cp "$BIN" "$TMP/Contents/MacOS/Autoresearch"

# The icon, drawn by scripts/icon.swift, at every size macOS asks for.
ICONSET="$(mktemp -d)/AppIcon.iconset"
mkdir -p "$ICONSET"
swift scripts/icon.swift "$ICONSET/icon_512x512@2x.png" >/dev/null
for s in 16 32 128 256 512; do
    sips -z $s $s "$ICONSET/icon_512x512@2x.png" --out "$ICONSET/icon_${s}x${s}.png" >/dev/null
    [ $s -lt 512 ] && sips -z $((s * 2)) $((s * 2)) "$ICONSET/icon_512x512@2x.png" --out "$ICONSET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$ICONSET" -o "$TMP/Contents/Resources/AppIcon.icns"
rm -rf "$(dirname "$ICONSET")"
cat > "$TMP/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleName</key><string>Pastoral</string>
    <key>CFBundleDisplayName</key><string>Pastoral</string>
    <key>CFBundleIdentifier</key><string>dev.autoresearch.app</string>
    <key>CFBundleIconFile</key><string>AppIcon</string>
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
codesign --force --sign - "$TMP" >/dev/null 2>&1 || true  # ad hoc, for this Mac
rm -rf "$BUNDLE"
mkdir -p "$(dirname "$BUNDLE")"
mv "$TMP" "$BUNDLE"
rm -rf "$HOME/Applications/Autoresearch.app"  # the app's name before Pastoral
touch "$BUNDLE"  # so Finder and the Dock pick up the icon
echo "Installed $BUNDLE"

# A running copy keeps showing the old build until it's reopened. Quitting doesn't stop the engine.
if pgrep -f "$BUNDLE/Contents/MacOS/Autoresearch" >/dev/null; then
    osascript -e 'tell application id "dev.autoresearch.app" to quit' >/dev/null 2>&1 || true
    for _ in $(seq 1 20); do pgrep -f "$BUNDLE/Contents/MacOS/Autoresearch" >/dev/null || break; sleep 0.5; done
    open "$BUNDLE"
    echo "Reopened Pastoral"
fi
