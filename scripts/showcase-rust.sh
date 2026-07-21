#!/usr/bin/env bash
# Showcases envdiff (via its syft: source) against real Cargo projects.
# Rust has no "installed" concept analogous to a Python venv or
# node_modules — crates are compiled from a global registry cache, not
# materialized per-project — so the meaningful comparison is Cargo.lock
# across two points in time, e.g. before/after a dependency bump.
#
# `envdiff diff` always exits 0 (read-only report); those scenarios assert
# on the `has_drift` field in --format json output. `envdiff check` is the
# actual CI-gating command and needs both --expected and --actual set to a
# `syft:` source for a non-Python project (see showcase-node.sh / the
# --actual option in cli.py for why).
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

  envdiff diff "$old" "$new"

  local actual
  actual="$(envdiff diff "$old" "$new" --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["has_drift"])')"

  if [ "$actual" = "$expected" ]; then
    echo "PASS  $name (has_drift=$actual, expected $expected)"
  else
    echo "FAIL  $name (has_drift=$actual, expected $expected)"
    FAILED=1
  fi
}

# run_check_scenario NAME EXPECTED_EXIT EXPECTED_SOURCE ACTUAL
run_check_scenario() {
  local name="$1" expected="$2" expected_source="$3" actual_target="$4"

  set +e
  envdiff check --expected "$expected_source" --actual "$actual_target"
  local actual_exit=$?
  set -e

  if [ "$actual_exit" -eq "$expected" ]; then
    echo "PASS  $name (exit $actual_exit, expected $expected)"
  else
    echo "FAIL  $name (exit $actual_exit, expected $expected)"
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
echo "== Scenario 2: dependency version changed since a saved expected state =="
EXPECTED_DIR="$WORKDIR/expected"
mkdir -p "$EXPECTED_DIR"
cp "$PROJECT_DIR/Cargo.lock" "$EXPECTED_DIR/Cargo.lock"
# Downgrade the locked serde version in the "current" copy directly — this
# is the same real-world scenario as the Node/Python showcases: today's
# resolved state no longer matches a previously saved expected state.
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

run_diff_scenario "drift: today's Cargo.lock vs saved expected state" "True" \
  "syft:$EXPECTED_DIR" "syft:$PROJECT_DIR"

echo
echo "== Scenario 3: envdiff check (real CI-gating exit codes, not just diff) =="
run_check_scenario "clean: check --expected/--actual both syft:" 0 \
  "syft:$EXPECTED_DIR" "syft:$EXPECTED_DIR"
run_check_scenario "drift: check --expected/--actual both syft:" 1 \
  "syft:$EXPECTED_DIR" "syft:$PROJECT_DIR"

echo
if [ "$FAILED" -eq 0 ]; then
  echo "All Rust showcase scenarios behaved as expected."
else
  echo "One or more Rust showcase scenarios did not behave as expected." >&2
fi
exit "$FAILED"
