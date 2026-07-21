#!/usr/bin/env bash
# Showcases envdiff against several real, freshly-built Python/uv projects,
# each demonstrating a different kind of drift it's meant to catch. Used by
# CI as an end-to-end sanity check beyond the pytest suite: every project
# here is built at runtime with real `uv` commands, not a canned fixture.
set -euo pipefail

if ! command -v envdiff >/dev/null 2>&1; then
  echo "envdiff not found on PATH" >&2
  exit 1
fi

WORKDIR="$(mktemp -d)"
trap 'rm -rf "$WORKDIR"' EXIT

FAILED=0

# run_scenario NAME EXPECTED_EXIT -- command...
run_scenario() {
  local name="$1" expected="$2"
  shift 2
  [ "$1" = "--" ] && shift

  set +e
  "$@"
  local actual=$?
  set -e

  if [ "$actual" -eq "$expected" ]; then
    echo "PASS  $name (exit $actual, expected $expected)"
  else
    echo "FAIL  $name (exit $actual, expected $expected)"
    FAILED=1
  fi
}

echo "== Scenario 1: clean project (no drift) =="
CLEAN_DIR="$WORKDIR/clean"
uv init --quiet --name showcase-clean --python 3.13 "$CLEAN_DIR"
(cd "$CLEAN_DIR" && uv add --quiet click && uv sync --quiet)
run_scenario "clean: check --baseline lockfile" 0 -- bash -c "cd '$CLEAN_DIR' && envdiff check --baseline lockfile"

echo
echo "== Scenario 2: package drift (installed version manually overridden) =="
DRIFT_DIR="$WORKDIR/drift"
uv init --quiet --name showcase-drift --python 3.13 "$DRIFT_DIR"
(cd "$DRIFT_DIR" && uv add --quiet click && uv sync --quiet)
(cd "$DRIFT_DIR" && uv pip install --quiet "click==8.1.7")
run_scenario "drift: check --baseline lockfile" 1 -- bash -c "cd '$DRIFT_DIR' && envdiff check --baseline lockfile"

echo
echo "== Scenario 3: lockfile-sync drift (constraint edited without re-locking) =="
SYNC_DIR="$WORKDIR/lockfile-sync"
uv init --quiet --name showcase-lockfile-sync --python 3.13 "$SYNC_DIR"
(cd "$SYNC_DIR" && uv add --quiet click && uv sync --quiet)
(cd "$SYNC_DIR" && sed -i.bak 's/click[<>=!~ ]*[0-9][0-9.]*"/click>=99.0.0"/' pyproject.toml && rm -f pyproject.toml.bak)
run_scenario "lockfile-sync: drift detected" 1 -- bash -c "cd '$SYNC_DIR' && envdiff lockfile-sync"

if command -v syft >/dev/null 2>&1; then
  echo
  echo "== Scenario 4: syft-backed check on the clean project =="
  run_scenario "clean: check --baseline syft:uv.lock" 0 -- bash -c "cd '$CLEAN_DIR' && envdiff check --baseline syft:uv.lock"
else
  echo
  echo "== Scenario 4 skipped: syft not installed =="
fi

echo
if [ "$FAILED" -eq 0 ]; then
  echo "All showcase scenarios behaved as expected."
else
  echo "One or more showcase scenarios did not behave as expected." >&2
fi
exit "$FAILED"
