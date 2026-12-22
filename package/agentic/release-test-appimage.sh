#!/usr/bin/env bash
# SPDX-License-Identifier: LGPL-2.1-or-later
# Tests a release AppImage on the machine it runs on:
#   - --version reports the release (Revision: agentic-VERSION (COMMIT));
#   - the stdio smoke test through the AppImage file itself (FreeCAD);
#   - from the extracted AppImage (one extraction instead of one per start):
#     the end-to-end scenario over stdio with FreeCAD and FreeCADCmd, over HTTP
#     and against the viewer, and the capability switches
#     (AGENTIC_CAPABILITIES_OFF: network and code) with both binaries.
# The AppImage's AppRun starts FreeCAD on the xcb platform, so every GUI run is
# under xvfb-run. HOME and the XDG folders point into a temporary folder.
# Needs python3 and xvfb-run, and the host libraries every AppImage expects
# (OpenGL, fontconfig). Runs without FUSE (APPIMAGE_EXTRACT_AND_RUN).
#
# Usage: package/agentic/release-test-appimage.sh APPIMAGE VERSION
set -euo pipefail

if [ $# -ne 2 ]; then
  echo "usage: $0 APPIMAGE VERSION" >&2
  exit 2
fi
APPIMAGE="$(realpath "$1")"
VERSION="$2"
HERE="$(cd "$(dirname "$0")" && pwd)"
TESTS="$HERE/../../tests/agentic"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

export APPIMAGE_EXTRACT_AND_RUN=1
export LIBGL_ALWAYS_SOFTWARE=1
export HOME="$WORK/home" XDG_CONFIG_HOME="$WORK/config" XDG_DATA_HOME="$WORK/data" \
  XDG_CACHE_HOME="$WORK/cache"
mkdir -p "$HOME" "$XDG_CONFIG_HOME" "$XDG_DATA_HOME" "$XDG_CACHE_HOME"
unset AGENTIC_CAPABILITIES_OFF

REPORTED="$("$APPIMAGE" freecadcmd --version 2>&1)"
echo "$REPORTED"
case "$REPORTED" in
  *"Revision: agentic-${VERSION} ("*) ;;
  *) echo "error: --version does not report agentic-${VERSION}" >&2; exit 1 ;;
esac

xvfb-run -a python3 "$TESTS/stdio_smoke.py" "$APPIMAGE"

(cd "$WORK" && "$APPIMAGE" --appimage-extract >/dev/null)
GUI="$WORK/squashfs-root/AppRun"
CMD="$WORK/freecadcmd"
printf '#!/bin/sh\nexec "%s" freecadcmd "$@"\n' "$GUI" > "$CMD"
chmod +x "$CMD"

xvfb-run -a python3 "$TESTS/e2e.py" stdio "$GUI"
python3 "$TESTS/e2e.py" stdio "$CMD"
xvfb-run -a python3 "$TESTS/e2e.py" http "$GUI"
xvfb-run -a python3 "$TESTS/e2e.py" viewer "$GUI"
python3 "$TESTS/capabilities_check.py" "$CMD"
xvfb-run -a python3 "$TESTS/capabilities_check.py" "$GUI"
echo "AppImage OK"
