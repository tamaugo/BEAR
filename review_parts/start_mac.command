#!/usr/bin/env bash
# Double-click this file on macOS (or run: bash review_parts/start_mac.command)
# to launch the local BEAR Part Review app.
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
APP_DIR="$DIR/app"

if ! command -v node >/dev/null 2>&1 || ! command -v npm >/dev/null 2>&1; then
  echo "Node.js is needed once to run the Mac review app."
  echo "Install it from https://nodejs.org (LTS), then double-click start_mac.command again."
  read -r -p "Press Enter to close..."
  exit 1
fi

# Compile Apple Vision OCR helper once on macOS so every photo reads in under a second.
if command -v swiftc >/dev/null 2>&1; then
  if [ ! -x "$APP_DIR/mac_ocr" ] || [ "$DIR/mac_ocr.swift" -nt "$APP_DIR/mac_ocr" ]; then
    echo "Building local Apple Vision OCR helper..."
    swiftc -O "$DIR/mac_ocr.swift" -o "$APP_DIR/mac_ocr" || true
  fi
fi

cd "$APP_DIR"
if [ ! -f "node_modules/electron/path.txt" ]; then
  echo "First-time setup: installing the desktop window (takes about 30 seconds)..."
  npm install --no-audit --no-fund
  if [ ! -f "node_modules/electron/path.txt" ] && [ -f "node_modules/electron/install.js" ]; then
    echo "Downloading Electron for macOS..."
    (cd node_modules/electron && node install.js) || true
  fi
  # Node 26's extract-zip can stop early on macOS without writing path.txt; use macOS unzip if needed.
  if [ ! -f "node_modules/electron/path.txt" ]; then
    ZIP="$(find "$HOME/Library/Caches/electron" -name "electron-v*.zip" 2>/dev/null | head -n 1 || true)"
    if [ -n "$ZIP" ]; then
      echo "Extracting Electron with macOS unzip..."
      rm -rf node_modules/electron/dist
      mkdir -p node_modules/electron/dist
      unzip -qo "$ZIP" -d node_modules/electron/dist
      printf "%s" "Electron.app/Contents/MacOS/Electron" > node_modules/electron/path.txt
    fi
  fi
fi

echo "Starting BEAR Part Review..."
exec npm start
