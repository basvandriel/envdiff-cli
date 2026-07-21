#!/usr/bin/env bash
# Showcases envdiff (via its syft: source) against real npm projects.
# Mirrors showcase-python.sh's structure but for the npm ecosystem: real
# `npm install`, real node_modules, no canned fixtures.
#
# Note: `envdiff diff` always exits 0 (it's a read-only report, unlike
# `envdiff check` which is the CI-gating command) — so scenarios here assert
# on the `has_drift` field in --format json output, not the exit code.
set -euo pipefail

if ! command -v envdiff >/dev/null 2>&1; then
  echo "envdiff not found on PATH" >&2
  exit 1
fi
if ! command -v npm >/dev/null 2>&1; then
  echo "npm not found on PATH" >&2
  exit 1
fi
if ! command -v syft >/dev/null 2>&1; then
  echo "syft not found on PATH (required for all envdiff npm scenarios)" >&2
  exit 1
fi

WORKDIR="$(mktemp -d)"
trap 'rm -rf "$WORKDIR"' EXIT

FAILED=0

# run_diff_scenario NAME EXPECTED_HAS_DRIFT OLD NEW
run_diff_scenario() {
  local name="$1" expected="$2" old="$3" new="$4"

  local output
  output="$(envdiff diff "$old" "$new" --format json)"
  local actual
  actual="$(echo "$output" | python3 -c 'import json,sys; print(json.load(sys.stdin)["has_drift"])')"

  if [ "$actual" = "$expected" ]; then
    echo "PASS  $name (has_drift=$actual, expected $expected)"
  else
    echo "FAIL  $name (has_drift=$actual, expected $expected)"
    echo "$output"
    FAILED=1
  fi
}

echo "== Scenario 1: clean project (installed matches lockfile) =="
CLEAN_DIR="$WORKDIR/clean"
mkdir -p "$CLEAN_DIR"
(cd "$CLEAN_DIR" && npm init -y --silent >/dev/null && npm install lodash@4.17.21 --silent >/dev/null)
run_diff_scenario "clean: installed vs package-lock.json" "False" \
  "syft:$CLEAN_DIR" "syft:$CLEAN_DIR/package-lock.json"

echo
echo "== Scenario 2: dependency version changed since a saved baseline =="
# syft's javascript-lock-cataloger keys off the exact filename
# "package-lock.json" (no content-sniffing of renamed files), so the saved
# baseline has to keep that filename — just in its own directory.
DRIFT_DIR="$WORKDIR/drift"
BASELINE_DIR="$WORKDIR/drift-baseline"
mkdir -p "$DRIFT_DIR" "$BASELINE_DIR"
(cd "$DRIFT_DIR" && npm init -y --silent >/dev/null && npm install lodash@4.17.21 --silent >/dev/null)
cp "$DRIFT_DIR/package-lock.json" "$BASELINE_DIR/package-lock.json"
(cd "$DRIFT_DIR" && npm install lodash@4.16.0 --silent >/dev/null)
run_diff_scenario "drift: today's state vs yesterday's baseline" "True" \
  "syft:$BASELINE_DIR" "syft:$DRIFT_DIR"

echo
if [ "$FAILED" -eq 0 ]; then
  echo "All Node showcase scenarios behaved as expected."
else
  echo "One or more Node showcase scenarios did not behave as expected." >&2
fi
exit "$FAILED"
