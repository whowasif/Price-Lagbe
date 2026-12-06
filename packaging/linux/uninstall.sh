#!/usr/bin/env bash
# Remove the program. Your data (runs, log, saved key) stays in ~/.local/share/pricelagbe.
set -euo pipefail
rm -rf "$HOME/.local/opt/pricelagbe" "$HOME/.local/bin/pricelagbe" \
       "$HOME/.local/share/applications/pricelagbe.desktop" \
       "$HOME/.local/share/icons/hicolor/512x512/apps/pricelagbe.png"
echo "Removed. Your data is still in ~/.local/share/pricelagbe (delete that folder to remove it too)."
