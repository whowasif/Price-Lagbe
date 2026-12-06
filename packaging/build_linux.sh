#!/usr/bin/env bash
# Build Price Lagbe for Linux:
#   release/PriceLagbe-<version>-linux-x86_64.tar.gz   (portable: unpack, run ./install.sh)
#   release/pricelagbe_<version>_amd64.deb             (Debian / Ubuntu / Kali: sudo apt install ./file.deb)
set -euo pipefail
cd "$(dirname "$0")/.."

PY="${PYTHON:-.venv/bin/python}"
VERSION="$("$PY" -c 'import app; print(app.__version__)')"
echo "Building Price Lagbe $VERSION for Linux"

rm -rf build dist
"$PY" -m PyInstaller --noconfirm --log-level WARN pricelagbe.spec
mkdir -p release

# ---- portable tar.gz -------------------------------------------------------
STAGE="build/PriceLagbe-$VERSION-linux"
rm -rf "$STAGE"
mkdir -p "$STAGE"
cp -r dist/PriceLagbe "$STAGE/PriceLagbe"
cp assets/icon.png "$STAGE/icon.png"
cp packaging/linux/install.sh packaging/linux/uninstall.sh "$STAGE/"
cp packaging/USER-GUIDE.md "$STAGE/USER-GUIDE.md"
chmod +x "$STAGE"/*.sh "$STAGE/PriceLagbe/PriceLagbe"
tar -C build -czf "release/PriceLagbe-$VERSION-linux-x86_64.tar.gz" "PriceLagbe-$VERSION-linux"

# ---- .deb ------------------------------------------------------------------
DEB="build/deb"
rm -rf "$DEB"
mkdir -p "$DEB/DEBIAN" "$DEB/opt/pricelagbe" "$DEB/usr/bin" \
         "$DEB/usr/share/applications" "$DEB/usr/share/icons/hicolor/512x512/apps" "$DEB/usr/share/doc/pricelagbe"
cp -r dist/PriceLagbe/. "$DEB/opt/pricelagbe/"
ln -s /opt/pricelagbe/PriceLagbe "$DEB/usr/bin/pricelagbe"
cp assets/icon.png "$DEB/usr/share/icons/hicolor/512x512/apps/pricelagbe.png"
cp packaging/linux/pricelagbe.desktop "$DEB/usr/share/applications/pricelagbe.desktop"
cp packaging/USER-GUIDE.md "$DEB/usr/share/doc/pricelagbe/USER-GUIDE.md"
SIZE_KB="$(du -sk "$DEB/opt" | cut -f1)"
sed -e "s/@VERSION@/$VERSION/" -e "s/@SIZE@/$SIZE_KB/" packaging/linux/control > "$DEB/DEBIAN/control"
find "$DEB" -type d -exec chmod 755 {} +
chmod -R go-w "$DEB"
chmod 755 "$DEB/opt/pricelagbe/PriceLagbe"
dpkg-deb --root-owner-group --build "$DEB" "release/pricelagbe_${VERSION}_amd64.deb" >/dev/null

ls -lh release/
echo "Done."
