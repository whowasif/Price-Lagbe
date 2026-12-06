#!/usr/bin/env bash
# Install Price Lagbe for this user only (no admin rights needed).
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.local/opt/pricelagbe"
mkdir -p "$DEST" "$HOME/.local/bin" "$HOME/.local/share/applications" "$HOME/.local/share/icons/hicolor/512x512/apps"
rm -rf "$DEST"
cp -r "$HERE/PriceLagbe" "$DEST"
ln -sf "$DEST/PriceLagbe" "$HOME/.local/bin/pricelagbe"
cp "$HERE/icon.png" "$HOME/.local/share/icons/hicolor/512x512/apps/pricelagbe.png"
cat > "$HOME/.local/share/applications/pricelagbe.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Price Lagbe
Comment=Keep your website in line with StarTech
Exec=$DEST/PriceLagbe
Icon=pricelagbe
Terminal=false
Categories=Office;Utility;
DESKTOP
update-desktop-database "$HOME/.local/share/applications" >/dev/null 2>&1 || true
echo "Installed. Open “Price Lagbe” from your applications menu, or run: $DEST/PriceLagbe"
