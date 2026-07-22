from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from click.testing import CliRunner
from conftest import requires_npm, requires_syft, write_node_lockfile

from envdiff.cli import main


def test_snapshot_writes_valid_json(tmp_path: Path) -> None:
    runner = CliRunner()
    out_file = tmp_path / "snap.json"
    result = runner.invoke(main, ["snapshot", "--label", "test", "-o", str(out_file)])

    assert result.exit_code == 0
    data = json.loads(out_file.read_text())
    assert data["label"] == "test"
    assert any(p["name"].lower() == "click" for p in data["packages"])
    assert data["env_vars"] == {}


def test_snapshot_include_env(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ENVDIFF_CLI_TEST_VAR", "hello")
    runner = CliRunner()
    out_file = tmp_path / "snap.json"
    result = runner.invoke(
        main,
        ["snapshot", "-o", str(out_file), "--include-env", "--env-allow", "ENVDIFF_CLI_TEST_VAR"],
    )

    assert result.exit_code == 0
    data = json.loads(out_file.read_text())
    assert data["env_vars"] == {"ENVDIFF_CLI_TEST_VAR": "hello"}


def test_diff_self_is_clean(tmp_path: Path) -> None:
    runner = CliRunner()
    snap_file = tmp_path / "snap.json"
    runner.invoke(main, ["snapshot", "-o", str(snap_file)])

    result = runner.invoke(main, ["diff", str(snap_file), str(snap_file)])
    assert result.exit_code == 0
    assert "No drift detected" in result.output


def test_diff_reports_added_package(tmp_path: Path) -> None:
    runner = CliRunner()
    old_file = tmp_path / "old.json"
    new_file = tmp_path / "new.json"
    runner.invoke(main, ["snapshot", "--label", "old", "-o", str(old_file)])
    runner.invoke(main, ["snapshot", "--label", "new", "-o", str(new_file)])

    data = json.loads(new_file.read_text())
    data["packages"].append({"name": "totally-new-package", "version": "1.0.0", "ecosystem": "python"})
    new_file.write_text(json.dumps(data))

    result = runner.invoke(main, ["diff", str(old_file), str(new_file), "--format", "json"])
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["has_drift"] is True
    added = [p for p in payload["packages"] if p["name"] == "totally-new-package"]
    assert added and added[0]["change"] == "added"


def test_check_clean_exits_zero(tmp_path: Path) -> None:
    runner = CliRunner()
    snap_file = tmp_path / "snap.json"
    runner.invoke(main, ["snapshot", "-o", str(snap_file)])

    result = runner.invoke(main, ["check", "--expected", str(snap_file)])
    assert result.exit_code == 0


def test_check_drift_exits_one(tmp_path: Path) -> None:
    runner = CliRunner()
    snap_file = tmp_path / "snap.json"
    runner.invoke(main, ["snapshot", "-o", str(snap_file)])

    data = json.loads(snap_file.read_text())
    for p in data["packages"]:
        if p["name"].lower() == "click":
            p["version"] = "0.0.1"
    snap_file.write_text(json.dumps(data))

    result = runner.invoke(main, ["check", "--expected", str(snap_file)])
    assert result.exit_code == 1


def test_check_missing_expected_exits_two(tmp_path: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(main, ["check", "--expected", str(tmp_path / "nope.json")])
    assert result.exit_code == 2


def test_lockfile_sync_in_sync(sample_pyproject: Path, sample_lockfile: Path) -> None:
    runner = CliRunner()
    result = runner.invoke(
        main,
        ["lockfile-sync", "--pyproject", str(sample_pyproject), "--lockfile", str(sample_lockfile)],
    )
    assert result.exit_code == 0
    assert "in sync" in result.output


def test_lockfile_sync_detects_drift(sample_pyproject: Path, sample_lockfile: Path) -> None:
    sample_pyproject.write_text(sample_pyproject.read_text().replace("click>=8.4.2", "click>=9.0.0"))

    runner = CliRunner()
    result = runner.invoke(
        main,
        ["lockfile-sync", "--pyproject", str(sample_pyproject), "--lockfile", str(sample_lockfile)],
    )
    assert result.exit_code == 1


@requires_syft
def test_syft_source_self_diff_is_clean(sample_node_project: Path) -> None:
    runner = CliRunner()
    target = f"syft:{sample_node_project}"
    result = runner.invoke(main, ["diff", target, target])
    assert result.exit_code == 0
    assert "No drift detected" in result.output


@requires_syft
def test_syft_source_detects_version_drift(tmp_path: Path) -> None:
    old_dir = tmp_path / "old"
    new_dir = tmp_path / "new"
    old_dir.mkdir()
    new_dir.mkdir()
    write_node_lockfile(old_dir, lodash_version="4.17.21")
    write_node_lockfile(new_dir, lodash_version="4.16.0")

    runner = CliRunner()
    result = runner.invoke(
        main, ["diff", f"syft:{old_dir}", f"syft:{new_dir}", "--format", "json"]
    )
    assert result.exit_code == 0
    payload = json.loads(result.output)
    assert payload["has_drift"] is True
    lodash = [p for p in payload["packages"] if p["name"] == "lodash"]
    assert lodash and lodash[0]["change"] == "changed"


@requires_syft
def test_check_actual_option_gates_on_non_python_source(tmp_path: Path) -> None:
    # Regression test: `check`'s "actual" side used to be hardcoded to the
    # native Python collector (Snapshot.capture()), which made CI gating
    # meaningless for non-Python projects — --expected could point at an npm
    # lockfile, but --actual would silently compare against whatever Python
    # environment happened to be on the runner. --actual now goes through
    # the same _resolve() as --expected, so both sides can be `syft:`.
    expected_dir = tmp_path / "expected"
    actual_dir = tmp_path / "actual"
    expected_dir.mkdir()
    actual_dir.mkdir()
    write_node_lockfile(expected_dir, lodash_version="4.17.21")
    write_node_lockfile(actual_dir, lodash_version="4.17.21")

    runner = CliRunner()
    clean_result = runner.invoke(
        main,
        ["check", "--expected", f"syft:{expected_dir}", "--actual", f"syft:{actual_dir}"],
    )
    assert clean_result.exit_code == 0

    write_node_lockfile(actual_dir, lodash_version="4.16.0")
    drift_result = runner.invoke(
        main,
        ["check", "--expected", f"syft:{expected_dir}", "--actual", f"syft:{actual_dir}"],
    )
    assert drift_result.exit_code == 1


@requires_syft
@requires_npm
def test_check_auto_detects_npm_project_with_no_flags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    subprocess.run(["npm", "init", "-y"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["npm", "install", "lodash@4.17.21", "--silent"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    monkeypatch.chdir(tmp_path)

    runner = CliRunner()
    clean_result = runner.invoke(main, ["check"])
    assert clean_result.exit_code == 0

    # Edit the lockfile only (not node_modules) — simulates someone bumping
    # the declared/locked version without actually reinstalling, which is
    # exactly the "expected" (lockfile) vs "actual" (installed) drift this
    # auto-detected default is supposed to catch.
    lock_path = tmp_path / "package-lock.json"
    lock_path.write_text(lock_path.read_text().replace("4.17.21", "4.99.0"))

    drift_result = runner.invoke(main, ["check"])
    assert drift_result.exit_code == 1


def test_check_auto_detect_cargo_only_exits_two_with_helpful_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "Cargo.lock").write_text("")
    monkeypatch.chdir(tmp_path)

    runner = CliRunner()
    result = runner.invoke(main, ["check"])
    assert result.exit_code == 2
    assert "Cargo.lock" in result.output
