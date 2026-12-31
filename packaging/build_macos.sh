#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON_BIN="${PYTHON_BIN:-python3}"
ARCH="$(uname -m)"

echo "Generating macOS multi-resolution .icns icon..."
QT_QPA_PLATFORM=offscreen PYTHONPATH="$ROOT/src" "$PYTHON_BIN" -c \
  "from pathlib import Path; from PySide6.QtGui import QGuiApplication; from lumina_control.ui.branding import export_macos_icns; app = QGuiApplication([]); export_macos_icns(Path('packaging/lumina_control.icns'))"

echo "Building LuminaControl.app via PyInstaller..."
"$PYTHON_BIN" -m PyInstaller --noconfirm --clean packaging/lumina_control_macos.spec

APP_BUNDLE="$ROOT/dist/LuminaControl.app"
if [ ! -d "$APP_BUNDLE" ]; then
  echo "ERROR: $APP_BUNDLE not created!"
  exit 1
fi

# Ad-hoc sign so macOS Gatekeeper handles the bundle cleanly after quarantine removal
if command -v codesign >/dev/null 2>&1; then
  echo "Ad-hoc signing LuminaControl.app..."
  codesign --force --deep --sign - "$APP_BUNDLE" || true
fi

ZIP_OUT="$ROOT/dist/LuminaControl-macos-${ARCH}.zip"
rm -f "$ZIP_OUT"
echo "Creating $ZIP_OUT..."
ditto -c -k --sequesterRsrc --keepParent "$APP_BUNDLE" "$ZIP_OUT"

DMG_OUT="$ROOT/dist/LuminaControl-macos-${ARCH}.dmg"
rm -f "$DMG_OUT"
if command -v hdiutil >/dev/null 2>&1; then
  echo "Creating $DMG_OUT..."
  STAGE_DIR="$(mktemp -d)"
  cp -R "$APP_BUNDLE" "$STAGE_DIR/"
  ln -s /Applications "$STAGE_DIR/Applications"
  hdiutil create -volname "Lumina Control" -srcfolder "$STAGE_DIR" -ov -format UDZO "$DMG_OUT"
  rm -rf "$STAGE_DIR"
fi

echo "macOS build succeeded!"
ls -lh "$ROOT/dist"/LuminaControl-macos-*
