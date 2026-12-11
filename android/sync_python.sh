#!/usr/bin/env bash
# fbforge/android/sync_python.sh - copy the real fbforge package into the apk sources
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
src="$here/../fbforge"
dst="$here/app/src/main/python/fbforge"
rm -rf "$dst"
mkdir -p "$dst"
(cd "$src" && tar -cf - --exclude=__pycache__ --exclude='*.pyc' .) | (cd "$dst" && tar -xf -)
count="$(find "$dst" -name '*.py' | wc -l)"
echo "synced $count python files into $dst"
