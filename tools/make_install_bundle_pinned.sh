#!/bin/sh
# Same as the shared adapter's agents/make_install_bundle.sh (benchmark commit dff66d9c), with one
# change: the CLI is installed as a local npm project under npm/lib with the override
# chevrotain=13.3.0. chevrotain@13.4.0, pulled in by @prismshadow/penguin-core@0.2.23, depends on
# @chevrotain/cst-dts-gen@13.4.0, which is not on the npm registry (ETARGET, checked 2026-12-17).
# The tree keeps the path npm/lib/node_modules/@prismshadow/penguin-cli that the adapter's shim uses.
#
#   make_install_bundle_pinned.sh <ADAPTER_DIR> <out.tar.gz> [penguin_version] [node_version] [package-lock.json]
#
# With a package-lock.json (penguin-bench-0.2.23.package-lock.json in the #172 records is the lock of
# the bundle the runs used), the tree is installed with `npm ci` from that lock, so every dependency
# has the exact version of the original bundle; without one, npm resolves the current versions.
set -eu
HERE="$1"
OUT="$2"
PENGUIN_VERSION="${3:-0.2.23}"
NODE_VERSION="${4:-24.18.0}"
LOCK="${5:-}"

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE" "$OUT.partial"' EXIT
ROOT="$STAGE/penguin-bench"
mkdir -p "$ROOT/bin" "$ROOT/npm/lib"

sh "$HERE/penguin_agent/node_install.sh" "$NODE_VERSION" "$ROOT/node"
cat > "$ROOT/npm/lib/package.json" <<JSON
{"name": "penguin-bench", "private": true,
 "dependencies": {"@prismshadow/penguin-cli": "$PENGUIN_VERSION"},
 "overrides": {"chevrotain": "13.3.0"}}
JSON
if [ -n "$LOCK" ]; then
  cp "$LOCK" "$ROOT/npm/lib/package-lock.json"
  (cd "$ROOT/npm/lib" && PATH="$ROOT/node/bin:$PATH" npm ci --ignore-scripts --no-audit \
    --no-fund --no-update-notifier --loglevel=error --cache "$STAGE/npm-cache")
else
  (cd "$ROOT/npm/lib" && PATH="$ROOT/node/bin:$PATH" npm install --ignore-scripts --no-audit \
    --no-fund --no-update-notifier --loglevel=error --cache "$STAGE/npm-cache")
fi
rm -rf "$STAGE/npm-cache"

cat > "$ROOT/bin/penguin" <<'SHIM'
#!/bin/sh
exec /opt/penguin-bench/node/bin/node /opt/penguin-bench/npm/lib/node_modules/@prismshadow/penguin-cli/dist/penguin.js "$@"
SHIM
chmod 755 "$ROOT/bin/penguin"

INSTALLED="$("$ROOT/node/bin/node" -p "require('$ROOT/npm/lib/node_modules/@prismshadow/penguin-cli/package.json').version")"
[ "$INSTALLED" = "$PENGUIN_VERSION" ] || { echo "installed $INSTALLED, expected $PENGUIN_VERSION" >&2; exit 1; }
CHEV="$("$ROOT/node/bin/node" -p "require('$ROOT/npm/lib/node_modules/chevrotain/package.json').version")"
printf '{"penguin_version": "%s", "node_version": "%s", "arch": "%s", "built_at": "%s", "npm_overrides": {"chevrotain": "%s"}}\n' \
  "$PENGUIN_VERSION" "$NODE_VERSION" "$(uname -m)" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$CHEV" > "$ROOT/bundle.json"

mkdir -p "$(dirname "$OUT")"
tar -czf "$OUT.partial" -C "$STAGE" penguin-bench
mv "$OUT.partial" "$OUT"
sha256sum "$OUT"
