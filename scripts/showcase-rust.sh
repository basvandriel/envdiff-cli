#!/usr/bin/env bash
# Showcases envdiff (via its syft: source) against real Cargo projects.
# Rust has no "installed" concept analogous to a Python venv or
# node_modules — crates are compiled from a global registry cache, not
# materialized per-project — so the meaningful comparison is Cargo.lock
# across two points in time, e.g. before/after a dependency bump.
#
# `envdiff diff` always exits 0 (read-only report); scenarios assert on the
# `has_drift` field in --format json output, same as showcase-node.sh.
set -euo pipefail

if ! command -v envdiff >/dev/null 2>&1; then
  echo "envdiff not found on PATH" >&2
  exit 1
fi
if ! command -v cargo >/dev/null 2>&1; then
  echo "cargo not found on PATH" >&2
  exit 1
fi
if ! command -v syft >/dev/null 2>&1; then
  echo "syft not found on PATH (required for all envdiff Cargo scenarios)" >&2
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

echo "== Building a real Cargo project (cargo init + cargo add) =="
PROJECT_DIR="$WORKDIR/project"
mkdir -p "$PROJECT_DIR"
(cd "$PROJECT_DIR" && cargo init --name showcase_rust --quiet && cargo add serde --quiet)

echo
echo "== Scenario 1: clean project (self-comparison, no drift) =="
run_diff_scenario "clean: project vs itself" "False" \
  "syft:$PROJECT_DIR" "syft:$PROJECT_DIR"

echo
echo "== Scenario 2: dependency version changed since a saved baseline =="
BASELINE_DIR="$WORKDIR/baseline"
mkdir -p "$BASELINE_DIR"
cp "$PROJECT_DIR/Cargo.lock" "$BASELINE_DIR/Cargo.lock"
# Downgrade the locked serde version in the "current" copy directly — this
# is the same real-world scenario as the Node/Python showcases: today's
# resolved state no longer matches a previously saved baseline.
python3 - "$PROJECT_DIR/Cargo.lock" <<'PYEOF'
import re
import sys

path = sys.argv[1]
text = open(path).read()
text = re.sub(
    r'(name = "serde"\nversion = )"[0-9.]+"',
    r'\1"1.0.200"',
    text,
    count=1,
)
open(path, "w").write(text)
PYEOF

run_diff_scenario "drift: today's Cargo.lock vs saved baseline" "True" \
  "syft:$BASELINE_DIR" "syft:$PROJECT_DIR"

echo
if [ "$FAILED" -eq 0 ]; then
  echo "All Rust showcase scenarios behaved as expected."
else
  echo "One or more Rust showcase scenarios did not behave as expected." >&2
fi
exit "$FAILED"
