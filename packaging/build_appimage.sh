#!/bin/bash
# Gera SyncScope-x86_64.AppImage
#  - Python portátil (python-build-standalone, glibc >= 2.17) em PYSRC
#  - PySide6-Essentials instalado via pip
#  - rclone oficial em VENDOR/rclone (conferido por SHA256)
#  - runtime AppImage tipo 2 em VENDOR/runtime-x86_64
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PYSRC="${PYSRC:-/usr/local}"
PYVER="${PYVER:-3.13}"
RCLONE_BIN="${RCLONE_BIN:-$ROOT/../vendor/rclone/rclone}"
RUNTIME="${RUNTIME:-$ROOT/../vendor/runtime/runtime-x86_64}"
OUT="${OUT:-$ROOT/dist}"
APPDIR="$ROOT/build/SyncScope.AppDir"
VERSION=$(sed -n 's/^APP_VERSION = "\(.*\)"/\1/p' "$ROOT/src/syncscope/config.py")

rm -rf "$APPDIR"; mkdir -p "$APPDIR"/usr/{python/bin,python/lib,lib/syncscope,lib/fallback,share/syncscope}

echo ">> Python $PYVER"
cp "$PYSRC/bin/python$PYVER" "$APPDIR/usr/python/bin/python3"
cp -a "$PYSRC/lib/libz.so"* "$APPDIR/usr/python/lib/" 2>/dev/null || true
rsync -a --exclude site-packages --exclude dist-packages --exclude test --exclude tests --exclude idlelib \
      --exclude tkinter --exclude turtledemo --exclude ensurepip --exclude __pycache__ \
      --exclude 'config-*' --exclude pydoc_data --exclude '_arena_huge_pages*' \
      "$PYSRC/lib/python$PYVER" "$APPDIR/usr/python/lib/"
mkdir -p "$APPDIR/usr/python/lib/python$PYVER/site-packages"

echo ">> PySide6-Essentials"
QTV=$(python3 -c "import PySide6;print(PySide6.__version__)")
pip install --quiet --no-deps --target "$APPDIR/usr/python/lib/python$PYVER/site-packages" \
    "PySide6_Essentials==$QTV" "shiboken6==$QTV"
SP="$APPDIR/usr/python/lib/python$PYVER/site-packages"
# remove o que o app não usa (deixa o AppImage menor)
pushd "$SP/PySide6" >/dev/null
rm -rf Qt/qml Qt/translations/qtwebengine* Qt/plugins/sqldrivers Qt/plugins/qmltooling \
       Qt/plugins/designer Qt/plugins/assetimporters Qt/plugins/sceneparsers \
       include typesystems glue scripts assistant designer linguist lrelease lupdate \
       qmlformat qmllint qmlls qmlcachegen qmltyperegistrar rcc uic balsam* svgtoqml 2>/dev/null || true
for m in QtQml QtQuick QtQuickWidgets QtQuickControls2 QtQuickTest QtTest QtSql QtConcurrent \
         QtDesigner QtHelp QtOpenGL QtOpenGLWidgets QtPrintSupport QtXml QtUiTools QtStateMachine; do
    rm -f "$m".*.so "$m".pyi Qt/lib/libQt6"${m#Qt}".so* 2>/dev/null || true
done
rm -f Qt/lib/libQt6Qml*.so* Qt/lib/libQt6Quick*.so* Qt/lib/libQt6Test*.so* Qt/lib/libQt6Sql*.so* \
      Qt/lib/libQt6Designer*.so* Qt/lib/libQt6Pdf*.so* Qt/lib/libQt6ShaderTools*.so* \
      Qt/lib/libQt6Labs*.so* Qt/lib/libQt6Lottie*.so* Qt/lib/libQt6WaylandCompositor*.so* \
      Qt/lib/libQt6WaylandEgl*.so* Qt/lib/libQt6WlShell*.so* Qt/lib/libQt6EglFs*.so* \
      QtLabs*.so QtLabs*.pyi QtQmlFeatures*.so QtQmlFeatures*.pyi 2>/dev/null || true
rm -rf Qt/plugins/wayland-graphics-integration-server Qt/plugins/wayland-shell-integration-server \
       Qt/plugins/egldeviceintegrations Qt/plugins/platforms/libqeglfs.so Qt/plugins/platforms/libqvnc.so \
       Qt/plugins/platforms/libqvkkhrdisplay.so Qt/plugins/platforms/libqlinuxfb.so \
       Qt/plugins/platforms/libqminimalegl.so Qt/plugins/qmllint Qt/plugins/qmlls 2>/dev/null || true
popd >/dev/null
find "$APPDIR" -name __pycache__ -prune -exec rm -rf {} +

echo ">> libs X11 de reserva"
for l in libxcb-cursor.so.0 libxcb-icccm.so.4 libxcb-image.so.0 libxcb-keysyms.so.1 \
         libxcb-render-util.so.0 libxcb-util.so.1 libxkbcommon-x11.so.0; do
    f=$(ldconfig -p | awk -v n="$l" '$1==n && /x86-64/ {print $NF; exit}')
    [ -n "$f" ] && cp -L "$f" "$APPDIR/usr/lib/fallback/$l"
done

echo ">> rclone embutido"
install -m755 "$RCLONE_BIN" "$APPDIR/usr/lib/syncscope/rclone"

echo ">> app"
cp -r "$ROOT/src/syncscope" "$APPDIR/usr/share/syncscope/"
find "$APPDIR/usr/share/syncscope" -name __pycache__ -prune -exec rm -rf {} +
"$APPDIR/usr/python/bin/python3" -I -m compileall -q "$APPDIR/usr/python/lib/python$PYVER" "$APPDIR/usr/share/syncscope" >/dev/null || true

install -m755 "$ROOT/packaging/AppRun" "$APPDIR/AppRun"
cp "$ROOT/packaging/syncscope.desktop" "$APPDIR/"
cp "$ROOT/packaging/syncscope.png" "$APPDIR/syncscope.png"
ln -sf syncscope.png "$APPDIR/.DirIcon"
mkdir -p "$APPDIR/usr/share/icons/hicolor/256x256/apps" "$APPDIR/usr/share/applications"
cp "$ROOT/packaging/syncscope.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/"
cp "$ROOT/packaging/syncscope.desktop" "$APPDIR/usr/share/applications/"

echo ">> squashfs + runtime"
mkdir -p "$OUT"
IMG="$OUT/SyncScope-$VERSION-x86_64.AppImage"
rm -f "$ROOT/build/app.squashfs"
mksquashfs "$APPDIR" "$ROOT/build/app.squashfs" -root-owned -noappend -comp zstd -Xcompression-level 19 -quiet
cat "$RUNTIME" "$ROOT/build/app.squashfs" > "$IMG"
chmod +x "$IMG"
ls -lh "$IMG"
