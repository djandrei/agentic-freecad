#!/usr/bin/env bash
# SPDX-License-Identifier: LGPL-2.1-or-later
# Builds the x86_64 AppImage of an agentic-freecad release from its source
# tarball (package/agentic/release-source.sh):
#   OUTDIR/agentic-freecad-VERSION-x86_64.AppImage
#
# Upstream FreeCAD builds its AppImage from its pixi (conda-forge)
# environment, and so does this script:
#   1. unpacks the tarball into WORKDIR and installs the tarball's own pixi
#      environment from pixi.lock (--locked); nothing outside WORKDIR changes;
#   2. builds and installs FreeCAD into that environment with upstream's
#      package/bundle/build.sh, unchanged (the conda-linux-release preset);
#   3. bundles the environment with the steps of upstream's
#      package/bundle/linux/create_bundle.sh (copied from commit 9946038aac;
#      its AppRun and translations are used as they are), with these
#      differences:
#        - the fork's file name, and nothing is uploaded;
#        - no update information: upstream's points at FreeCAD's own releases,
#          so an AppImage updater would replace the fork with FreeCAD;
#        - appimagetool and the AppImage runtime are pinned releases checked
#          by sha256, not the continuous builds;
#        - packages.txt lists the bundled environment (upstream lists the
#          environment of its packaging tools);
#        - the AppRun translations are compiled with the host's msgfmt.
#
# Usage: package/agentic/release-appimage.sh TARBALL VERSION OUTDIR [WORKDIR]
# Needs pixi (or PIXI=/path/to/pixi), curl and msgfmt. WORKDIR (about 20 GB)
# is kept when given, and removed at the end when not.
set -euo pipefail

if [ $# -lt 3 ] || [ $# -gt 4 ]; then
  echo "usage: $0 TARBALL VERSION OUTDIR [WORKDIR]" >&2
  exit 2
fi
TARBALL="$(realpath "$1")"
VERSION="$2"
mkdir -p "$3"
OUTDIR="$(realpath "$3")"
if [ $# -eq 4 ]; then
  mkdir -p "$4"
  WORK="$(realpath "$4")"
else
  WORK="$(mktemp -d)"
  trap 'rm -rf "$WORK"' EXIT
fi
PIXI="${PIXI:-pixi}"
NAME="agentic-freecad-${VERSION}"
APPIMAGE="$OUTDIR/${NAME}-x86_64.AppImage"

APPIMAGETOOL_URL=https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage
APPIMAGETOOL_SHA256=ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0
RUNTIME_URL=https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64
RUNTIME_SHA256=2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d

fetch() {  # URL SHA256 FILE
  curl -fsSL --retry 3 -o "$3" "$1"
  echo "$2  $3" | sha256sum -c -
}

# 1. Source and environment.
cd "$WORK"
tar -xzf "$TARBALL"
SRC="$WORK/$NAME"
test -f "$SRC/src/Build/Version.h" || { echo "error: $SRC/src/Build/Version.h missing" >&2; exit 1; }
cd "$SRC"
"$PIXI" install --locked

# 2. Build and install into the environment (upstream's script, unchanged).
"$PIXI" run --locked bash package/bundle/build.sh
ENV="$SRC/.pixi/envs/default"
"$PIXI" list -e default > "$WORK/packages.txt"

# 3. Bundle, following package/bundle/linux/create_bundle.sh.
APPDIR="$WORK/AppDir"
rm -rf "$APPDIR"
cp -a "$SRC/package/bundle/linux/AppDir" "$APPDIR"
conda_env="$APPDIR/usr"
mkdir -p "$conda_env"
cp -a "$ENV"/* "$conda_env"

rm -rf "${conda_env}/include"
find "${conda_env}" -name '*.a' -delete

mv "${conda_env}/bin" "${conda_env}/bin_tmp"
mkdir "${conda_env}/bin"
for tool in freecad freecadcmd ccx python pip pyside6-rcc gmsh dot unflatten; do
  cp "${conda_env}/bin_tmp/$tool" "${conda_env}/bin/"
done
rm -rf "${conda_env}/bin_tmp"

"${conda_env}/bin/dot" -c

sed -i '1s|.*|#!/usr/bin/env python|' "${conda_env}/bin/pip"

cp "${conda_env}/share/applications/org.freecad.FreeCAD.desktop" "$APPDIR/"
sed -i 's/Exec=FreeCAD/Exec=AppRun/g' "$APPDIR/org.freecad.FreeCAD.desktop"
cp "${conda_env}/share/icons/hicolor/scalable/apps/org.freecad.FreeCAD.svg" "$APPDIR/"

find "$APPDIR" -path '*/__pycache__/*' -delete
find "$APPDIR" -name '*.pyc' -type f -delete

rm -rf "${conda_env}/conda"
rm -rf "${conda_env}/conda-meta"
rm -rf "${conda_env}/doc"
rm -rf "${conda_env}/etc/conda"
rm -rf "${conda_env}/lib/clang"
rm -rf "${conda_env}/lib/cmake"
rm -rf "${conda_env}/lib/gcc"
rm -rf "${conda_env}/lib/libarcher.so.bak"
rm -rf "${conda_env}"/lib/libasan.*
rm -rf "${conda_env}"/lib/libhwasan.*
rm -rf "${conda_env}"/lib/libgmock*.*
rm -rf "${conda_env}"/lib/libgtest.*
rm -rf "${conda_env}"/lib/liblsan.*
rm -rf "${conda_env}"/lib/libtsan.*
rm -rf "${conda_env}"/lib/libubsan.*
rm -rf "${conda_env}"/lib/libnode.so.*
rm -rf "${conda_env}"/lib/libclang-cpp.so.*
rm -rf "${conda_env}"/lib/libclang.so.*
rm -rf "${conda_env}"/lib/libLLVM-*.so
rm -rf "${conda_env}"/lib/libLLVM.so.*
rm -rf "${conda_env}"/lib/libdrm*.so*
rm -rf "${conda_env}/lib/node_modules"
rm -rf "${conda_env}/lib/objects-Release"
rm -rf "${conda_env}/lib/perl5"
rm -rf "${conda_env}"/lib/python*/site-packages/conda
rm -rf "${conda_env}"/lib/python*/site-packages/distlib
rm -rf "${conda_env}"/lib/python*/site-packages/pandas/tests
rm -rf "${conda_env}"/lib/python*/site-packages/pre_commit
rm -rf "${conda_env}"/lib/python*/site-packages/pycparser
rm -rf "${conda_env}"/lib/python*/site-packages/pyright*
rm -rf "${conda_env}"/lib/python*/site-packages/qtpy/tests
rm -rf "${conda_env}"/lib/python*/site-packages/tests
rm -rf "${conda_env}"/lib/python*/site-packages/tornado
rm -rf "${conda_env}"/lib/python*/site-packages/zstandard
rm -rf "${conda_env}/lib/qt6/bin"
rm -rf "${conda_env}/libexec/gcc"
rm -rf "${conda_env}/libexec/git-core"
rm -rf "${conda_env}/man"
rm -rf "${conda_env}/share/cmake"
rm -rf "${conda_env}"/share/cmake-*
rm -rf "${conda_env}/share/emacs"
rm -rf "${conda_env}/share/git-core"
rm -rf "${conda_env}/share/git-gui"
rm -rf "${conda_env}/share/gitk"
rm -rf "${conda_env}/share/gitweb"
rm -rf "${conda_env}/share/gtk-doc"
rm -rf "${conda_env}/share/info"
rm -rf "${conda_env}/share/man"
rm -rf "${conda_env}/share/swig"
rm -rf "${conda_env}/share/vim"
rm -rf "${conda_env}/aarch64-conda-linux-gnu"
rm -rf "${conda_env}/x86_64-conda-linux-gnu"

find "$APPDIR" -name '*.h' -type f -delete
find "$APPDIR" -name '*.cmake' -type f -delete

{ printf '\nLIST OF PACKAGES:\n'; tail -n +2 "$WORK/packages.txt"; } > "$APPDIR/packages.txt"

cp "$SRC/src/Gui/Icons/launch-error.svg" "$APPDIR/"
for po in "$APPDIR"/locale/*/AppRun.po; do
  LC_MESSAGES_DIR="$(dirname "$po")/LC_MESSAGES"
  mkdir -p "$LC_MESSAGES_DIR"
  msgfmt -o "$LC_MESSAGES_DIR/AppRun.mo" "$po"
done

echo "smoke test: freecadcmd --version"
"${conda_env}/bin/freecadcmd" --safe-mode --version
echo "smoke test: bundled Pivy"
"${conda_env}/bin/freecadcmd" --safe-mode --console \
  "import pivy; from pivy import coin; print(pivy.__file__); print(coin.SoDB.getVersion())"

fetch "$APPIMAGETOOL_URL" "$APPIMAGETOOL_SHA256" "$WORK/appimagetool"
fetch "$RUNTIME_URL" "$RUNTIME_SHA256" "$WORK/runtime"
chmod +x "$WORK/appimagetool" "$APPDIR/AppRun"
# No FUSE needed (containers, CI): the tool extracts itself and runs.
APPIMAGE_EXTRACT_AND_RUN=1 VERSION="$VERSION" "$WORK/appimagetool" \
  --runtime-file "$WORK/runtime" \
  --comp zstd \
  --mksquashfs-opt -Xcompression-level \
  --mksquashfs-opt 22 \
  "$APPDIR" "$APPIMAGE"

ls -l "$APPIMAGE"
