from __future__ import annotations

from pathlib import Path

from conftest import requires_syft, write_node_lockfile

from envdiff.syft_collector import collect_from_target


@requires_syft
def test_uv_lock_excludes_inactive_marker(sample_lockfile: Path) -> None:
    packages = collect_from_target(f"file:{sample_lockfile}")
    names = {p.name.lower() for p in packages}

    assert "click" in names
    # Unlike the native parser, syft can't tell an `editable` root (actually
    # pip-installed into its own venv) from a `virtual` one (uv init's app
    # default, never installed) — both show up as metadata.index == ".". We
    # default to excluding the root package here since a false "removed" for
    # the common non-packaged case is worse than a false "added" for the
    # less common packaged one; see the docstring in syft_collector.py.
    assert "sample-app" not in names
    # Same case as the native parser: colorama is win32-only via click's
    # marker and must not show up when scanned on a non-Windows runner.
    assert "colorama" not in names


@requires_syft
def test_node_lockfile_is_parsed(sample_node_project: Path) -> None:
    packages = collect_from_target(str(sample_node_project))
    by_name = {p.name.lower(): p for p in packages}

    assert "lodash" in by_name
    assert by_name["lodash"].version == "4.17.21"
    assert by_name["lodash"].ecosystem == "npm"


@requires_syft
def test_node_lockfile_version_drift_detected(tmp_path: Path) -> None:
    old_dir = tmp_path / "old"
    new_dir = tmp_path / "new"
    old_dir.mkdir()
    new_dir.mkdir()
    write_node_lockfile(old_dir, lodash_version="4.17.21")
    write_node_lockfile(new_dir, lodash_version="4.16.0")

    old_packages = {p.name.lower(): p.version for p in collect_from_target(str(old_dir))}
    new_packages = {p.name.lower(): p.version for p in collect_from_target(str(new_dir))}

    assert old_packages["lodash"] != new_packages["lodash"]
