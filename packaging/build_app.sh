#!/bin/zsh
# Builds CareerOS.app (a native macOS app wrapper) into ./dist.
# The app runs this project's code and data from the Backup Plus drive, so
# updates to the code show up without rebuilding.
set -e
cd "$(dirname "$0")/.."
ROOT="$PWD"
.venv/bin/python packaging/make_icon.py
APP="dist/CareerOS.app"
rm -rf "$APP.building"
mkdir -p "$APP.building/Contents/MacOS" "$APP.building/Contents/Resources"
cp packaging/CareerOS.icns "$APP.building/Contents/Resources/CareerOS.icns"
cat > "$APP.building/Contents/Info.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>CFBundleName</key><string>CareerOS</string>
  <key>CFBundleDisplayName</key><string>CareerOS</string>
  <key>CFBundleIdentifier</key><string>local.careeros.app</string>
  <key>CFBundleVersion</key><string>1.0</string>
  <key>CFBundleShortVersionString</key><string>1.0</string>
  <key>CFBundlePackageType</key><string>APPL</string>
  <key>CFBundleExecutable</key><string>CareerOS</string>
  <key>CFBundleIconFile</key><string>CareerOS</string>
  <key>LSMinimumSystemVersion</key><string>12.0</string>
  <key>NSHighResolutionCapable</key><true/>
  <key>LSApplicationCategoryType</key><string>public.app-category.productivity</string>
  <key>NSAppleEventsUsageDescription</key><string>CareerOS controls Spotify or Music only when you press play, pause or skip in its music panel.</string>
  <key>CareerOSProjectPath</key><string>$ROOT</string>
</dict></plist>
PLIST
cat > "$APP.building/Contents/MacOS/CareerOS" <<'LAUNCH'
#!/bin/zsh
# Finds the CareerOS project (next to the app, or the path recorded at build time).
HERE="$(cd "$(dirname "$0")/../.." && pwd)"
ROOT="$(/usr/libexec/PlistBuddy -c 'Print :CareerOSProjectPath' "$HERE/Contents/Info.plist" 2>/dev/null)"
[ -f "$HERE/../../app/desktop.py" ] && [ -x "$HERE/../../.venv/bin/python" ] && ROOT="$(cd "$HERE/../.." && pwd)"
if [ ! -x "$ROOT/.venv/bin/python" ]; then
  osascript -e 'display alert "CareerOS can’t find its files" message "If CareerOS lives on an external drive, connect it and open CareerOS again. Otherwise run “Install CareerOS” again." as warning' >/dev/null
  exit 1
fi
cd "$ROOT"
LOG="$HOME/Library/Logs/CareerOS.log"
[ -f "$LOG" ] && [ $(stat -f%z "$LOG") -gt 2000000 ] && mv -f "$LOG" "$LOG.1"
echo "--- $(date) starting CareerOS" >> "$LOG"
exec "$ROOT/.venv/bin/python" -m app.desktop "$@" >> "$LOG" 2>&1
LAUNCH
chmod +x "$APP.building/Contents/MacOS/CareerOS"
rm -rf "$APP" && mv "$APP.building" "$APP"
touch "$APP"
echo "Built $ROOT/$APP"
