from __future__ import annotations

from pathlib import Path

import pytest

from envdiff.snapshot import Snapshot, load_lockfile_snapshot, load_snapshot


def test_lockfile_snapshot_excludes_inactive_marker(sample_lockfile: Path) -> None:
    snap = load_lockfile_snapshot(sample_lockfile)
    names = {p.name.lower() for p in snap.packages}

    assert "click" in names
    assert "sample-app" in names
    # colorama is only pulled in via click's `sys_platform == 'win32'` marker;
    # this test process is never win32, so it must be excluded.
    assert "colorama" not in names


def test_lockfile_snapshot_includes_dev_dependencies(sample_lockfile: Path) -> None:
    # `uv sync` installs the dev group by default, so the lockfile-derived
    # baseline has to include it too, or dev tools show up as false-positive
    # "added" drift (regression test for the pytest/iniconfig/pluggy bug).
    snap = load_lockfile_snapshot(sample_lockfile)
    names = {p.name.lower() for p in snap.packages}
    assert "pytest" in names


def test_lockfile_snapshot_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_lockfile_snapshot(tmp_path / "does-not-exist.lock")


def test_snapshot_json_roundtrip() -> None:
    original = Snapshot.capture(label="test")
    restored = Snapshot.from_json(original.to_json())

    assert restored.label == original.label
    assert restored.python_version == original.python_version
    assert restored.platform == original.platform
    assert {p.name for p in restored.packages} == {p.name for p in original.packages}


def test_snapshot_from_dict_backfills_missing_env_vars() -> None:
    # Older snapshot files predate the env_vars field; loading them shouldn't crash.
    data = {
        "label": "old",
        "created_at": "2020-01-01T00:00:00+00:00",
        "python_version": "3.13.0",
        "platform": "test-platform",
        "packages": [{"name": "click", "version": "8.0.0"}],
    }
    snap = Snapshot.from_dict(data)
    assert snap.env_vars == {}


def test_capture_without_include_env_is_empty() -> None:
    snap = Snapshot.capture(label="test")
    assert snap.env_vars == {}


def test_capture_with_include_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENVDIFF_TEST_VAR", "hello")
    snap = Snapshot.capture(label="test", include_env=True, env_allow={"ENVDIFF_TEST_VAR"})
    assert snap.env_vars == {"ENVDIFF_TEST_VAR": "hello"}


def test_load_snapshot_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_snapshot(tmp_path / "nope.json")
