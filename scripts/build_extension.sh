#!/usr/bin/env bash
# Build a copy of the browser extension that talks to another platform address.
# Usage: scripts/build_extension.sh https://example.org [output-directory]
# The copy goes to output-directory (default: build/extension-<host>) and a .zip beside it.
set -euo pipefail
origin="${1:?platform origin, e.g. https://example.org}"
origin="${origin%/}"
[[ "$origin" =~ ^https?://[^/]+$ ]] || { echo "Give only scheme and host, e.g. https://example.org" >&2; exit 1; }
root="$(cd "$(dirname "$0")/.." && pwd)"
host="${origin#*://}"
out="${2:-$root/build/extension-$host}"
rm -rf "$out"; mkdir -p "$out"
cp -R "$root/browser_extension/." "$out/"
rm -rf "$out/tests"
printf "/* Address of the A11yResearch platform this copy of the extension talks to. */\nglobalThis.PLATFORM = '%s';\n" "$origin" > "$out/platform.js"
python3 - "$out/manifest.json" "$host" <<'PY'
import json, sys
path, host = sys.argv[1], sys.argv[2]
manifest = json.load(open(path))
manifest['description'] = manifest['description'].replace('localhost', host)
json.dump(manifest, open(path, 'w'), indent=2, ensure_ascii=False)
PY
(cd "$out" && rm -f "../extension-$host.zip" && zip -qr "../extension-$host.zip" .)
echo "$out"
