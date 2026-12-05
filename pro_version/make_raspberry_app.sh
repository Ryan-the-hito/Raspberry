#!/bin/zsh
# Raspberry.app = the Dock shell around the program (2026-11-29, Ryan's way). Run after PyInstaller:
#   ./make_raspberry_app.sh dist          →  dist/Raspberry.app  (contains dist/"Raspberry Agent.app")
# Then sign (inside out): the agent, then the Dock tile plug-in, then the outer app —
#   codesign --deep --force --options runtime --timestamp --sign "Developer ID…" "Raspberry.app/Contents/Helpers/Raspberry Agent.app"
#   codesign --force --options runtime --timestamp --sign "Developer ID…" "Raspberry.app/Contents/PlugIns/RaspberryDockTile.docktileplugin"
#   codesign --force --options runtime --timestamp --sign "Developer ID…" Raspberry.app
#   codesign --verify --deep --strict Raspberry.app
set -e
DIST="${1:?the PyInstaller dist folder}"
HERE="${0:A:h}"
AGENT="$DIST/Raspberry Agent.app"
OUT="$DIST/Raspberry.app"
[ -d "$AGENT" ] || { echo "no $AGENT"; exit 1; }
VERSION=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$AGENT/Contents/Info.plist")
BUILD=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleVersion' "$AGENT/Contents/Info.plist")
/bin/rm -rf "$OUT"
mkdir -p "$OUT/Contents/MacOS" "$OUT/Contents/Resources" "$OUT/Contents/Helpers"
SRC_DIR="$HERE"; [ -f "$SRC_DIR/raspberry-dock.c" ] || SRC_DIR="$HERE/dock_shell"       # packaging folder / source folder
clang -O2 -Wall -mmacosx-version-min=15.0 -arch arm64 -arch x86_64 -o "$OUT/Contents/MacOS/raspberry-dock" "$SRC_DIR/raspberry-dock.c"
cp "$HERE/Raspberry_desk.icns" "$OUT/Contents/Resources/Raspberry_desk.icns"
/bin/mv "$AGENT" "$OUT/Contents/Helpers/Raspberry Agent.app"
# the Dock icon while Raspberry is not running: Actions › Dock icon (Ryan 2026-11-29) — Apple's Dock tile plug-in
PLUGIN="$OUT/Contents/PlugIns/RaspberryDockTile.docktileplugin"
mkdir -p "$PLUGIN/Contents/MacOS" "$PLUGIN/Contents/Resources"
clang -O2 -Wall -fobjc-arc -bundle -mmacosx-version-min=15.0 -arch arm64 -arch x86_64 -framework AppKit \
      -o "$PLUGIN/Contents/MacOS/RaspberryDockTile" "$SRC_DIR/RaspberryDockTile.m"
cp "$HERE/Raspberry_desk2.icns" "$PLUGIN/Contents/Resources/Raspberry_desk2.icns"
cat > "$PLUGIN/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>RaspberryDockTile</string>
<key>CFBundleIdentifier</key><string>com.ryanthehito.raspberry.docktile</string>
<key>CFBundleName</key><string>RaspberryDockTile</string>
<key>CFBundlePackageType</key><string>BNDL</string>
<key>CFBundleShortVersionString</key><string>$VERSION</string>
<key>CFBundleVersion</key><string>$BUILD</string>
<key>NSPrincipalClass</key><string>RaspberryDockTilePlugIn</string>
</dict></plist>
PLIST
cat > "$OUT/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>raspberry-dock</string>
<key>CFBundleIdentifier</key><string>com.ryanthehito.raspberry</string>
<key>CFBundleName</key><string>Raspberry</string>
<key>CFBundleDisplayName</key><string>Raspberry</string>
<key>CFBundleIconFile</key><string>Raspberry_desk.icns</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>$VERSION</string>
<key>CFBundleVersion</key><string>$BUILD</string>
<key>LSMinimumSystemVersion</key><string>15.0</string>
<key>LSApplicationCategoryType</key><string>public.app-category.productivity</string>
<key>NSHumanReadableCopyright</key><string>Copyright © 2025 Yixiang SHEN. All rights reserved.</string>
<key>NSDockTilePlugIn</key><string>RaspberryDockTile.docktileplugin</string>
</dict></plist>
PLIST
# files copied in keep the Finder's extra information (Raspberry_desk2.icns had some): codesign refuses those
/usr/bin/xattr -cr "$OUT"
echo "made $OUT ($VERSION / $BUILD)"
