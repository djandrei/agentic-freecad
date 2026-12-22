#!/usr/bin/env bash
# SPDX-License-Identifier: LGPL-2.1-or-later
# Builds the full source tarball of an agentic-freecad release:
#   OUTDIR/agentic-freecad-VERSION-src.tar.gz
# with every tracked file of the checkout and of its submodules (which
# GitHub's automatic "Source code" archives leave out) under one top folder
# agentic-freecad-VERSION/, plus VERSION.txt, COMMIT.txt and a generated
# src/Build/Version.h. FreeCAD's build uses that header as it is instead of
# asking git (src/Build/CMakeLists.txt), so a build from the tarball reports
# the release without git: "Revision: agentic-VERSION (COMMIT)".
#
# Usage: package/agentic/release-source.sh VERSION OUTDIR
# Run it from a clean checkout of the release commit with submodules
# initialized (git submodule update --init --recursive). The tarball is
# reproducible: file order, owners and timestamps come from the commit, and
# the permissions do not depend on the umask of the checkout.
set -euo pipefail

if [ $# -ne 2 ]; then
  echo "usage: $0 VERSION OUTDIR" >&2
  exit 2
fi
VERSION="$1"
OUTDIR="$2"
NAME="agentic-freecad-${VERSION}"

cd "$(git rev-parse --show-toplevel)"

# Files are read from the working tree, so it must match the commit exactly.
if ! git diff --quiet HEAD --; then
  echo "error: tracked files differ from HEAD; release from a clean checkout" >&2
  exit 1
fi
SUBMODULES_OFF="$(git submodule status --recursive | grep '^[^ ]' || true)"
if [ -n "$SUBMODULES_OFF" ]; then
  echo "error: submodules are missing or not at the recorded commits:" >&2
  echo "$SUBMODULES_OFF" >&2
  exit 1
fi
if [ -e src/Build/Version.h ]; then
  echo "error: src/Build/Version.h exists in the checkout" >&2
  exit 1
fi

COMMIT="$(git rev-parse --short=10 HEAD)"
HASH="$(git rev-parse HEAD)"
MTIME="$(git log -1 --format=%cI HEAD)"
DATE="$(git log -1 --format=%cd --date=format:'%Y/%m/%d %H:%M:%S' HEAD)"
YEAR="$(git log -1 --format=%cd --date=format:%Y HEAD)"
mkdir -p "$OUTDIR"
OUTDIR="$(cd "$OUTDIR" && pwd)"
STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

printf '%s\n' "$VERSION" > "$STAGE/VERSION.txt"
printf '%s\n' "$COMMIT" > "$STAGE/COMMIT.txt"

# src/Build/Version.h.cmake filled in as CMake and src/Tools/SubWCRev.py would,
# with the version numbers from version.json and the release as the revision.
mkdir -p "$STAGE/src/Build"
python3 - "$STAGE/src/Build/Version.h" "agentic-${VERSION} (${COMMIT})" "$DATE" "$YEAR" "$HASH" <<'PY'
import json, sys

out, revision, date, year, commit = sys.argv[1:]
version = json.load(open("version.json"))
values = {
    "PACKAGE_VERSION_MAJOR": str(version["version_major"]),
    "PACKAGE_VERSION_MINOR": str(version["version_minor"]),
    "PACKAGE_VERSION_NAME": "",
    "PACKAGE_VERSION_PATCH": str(version["version_patch"]),
    "PACKAGE_VERSION_SUFFIX": version["version_suffix"],
    "PACKAGE_COPYRIGHT_YEAR": year,
    "PACKAGE_WCREF": revision,
    "PACKAGE_WCDATE": date,
    "PACKAGE_WCURL": "https://github.com/djandrei/agentic-freecad",
}
text = open("src/Build/Version.h.cmake").read()
for key, value in values.items():
    text = text.replace("${" + key + "}", value)
if "${" in text:
    raise SystemExit("unfilled variable in src/Build/Version.h.cmake")
text += "// Git relevant stuff\n"
text += f'#define FCRepositoryHash   "{commit}"\n'
text += '#define FCRepositoryBranch "agentic"\n'
open(out, "w").write(text)
PY

# Tracked files (symlinks kept as links), then the generated files. The S flag
# keeps --transform from adding the top folder to symlink targets as well.
git ls-files -z --recurse-submodules > "$STAGE/files"
TAR_FLAGS=(--sort=name --mode=go=u-w --mtime="$MTIME" --owner=0 --group=0 --numeric-owner --no-recursion)
tar -cf "$STAGE/src.tar" "${TAR_FLAGS[@]}" --transform "s,^,${NAME}/,S" --null -T "$STAGE/files"
tar -rf "$STAGE/src.tar" "${TAR_FLAGS[@]}" -C "$STAGE" --transform "s,^,${NAME}/,S" \
  VERSION.txt COMMIT.txt src/Build/Version.h
gzip -n -9 < "$STAGE/src.tar" > "$OUTDIR/${NAME}-src.tar.gz"

echo "$OUTDIR/${NAME}-src.tar.gz ($(git ls-files --recurse-submodules | wc -l) tracked files, commit $COMMIT)"
