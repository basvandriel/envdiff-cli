from __future__ import annotations

import subprocess
from pathlib import Path

from conftest import requires_npm, requires_syft, write_node_lockfile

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


@requires_syft
@requires_npm
def test_real_npm_install_detected_without_lockfile(tmp_path: Path) -> None:
    # Regression test: syft's default "directory" scan profile doesn't
    # include javascript-package-cataloger (tagged only image/installed, not
    # directory) the way it does for Python's installed-package cataloger.
    # Verified empirically: without --select-catalogers
    # +javascript-package-cataloger in syft_collector.py, this returned zero
    # artifacts despite a real, fully `npm install`-ed node_modules present.
    subprocess.run(
        ["npm", "init", "-y"], cwd=tmp_path, check=True, capture_output=True
    )
    subprocess.run(
        ["npm", "install", "lodash@4.17.21", "--silent"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )
    (tmp_path / "package-lock.json").unlink()  # force reliance on the installed cataloger

    packages = collect_from_target(str(tmp_path))
    by_name = {p.name.lower(): p for p in packages}

    assert "lodash" in by_name
    assert by_name["lodash"].version == "4.17.21"
    assert by_name["lodash"].ecosystem == "npm"


@requires_syft
@requires_npm
def test_installed_state_wins_over_stale_lockfile_in_same_directory(tmp_path: Path) -> None:
    # Regression test: a directory can contain both a lockfile and its real
    # installed state (package-lock.json alongside node_modules) — syft
    # reports both as separate artifacts for the same package. If someone
    # edits the lockfile without reinstalling, a naive dedup could silently
    # report the (stale, wrong) lockfile version instead of what's actually
    # installed — which would break "directory scan == actual state" for
    # every real npm project, since node_modules and package-lock.json
    # always sit in the same directory.
    subprocess.run(["npm", "init", "-y"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(
        ["npm", "install", "lodash@4.17.21", "--silent"],
        cwd=tmp_path,
        check=True,
        capture_output=True,
    )

    lock_path = tmp_path / "package-lock.json"
    lock_path.write_text(lock_path.read_text().replace("4.17.21", "4.99.0"))

    packages = collect_from_target(str(tmp_path))
    by_name = {p.name.lower(): p for p in packages}

    assert by_name["lodash"].version == "4.17.21"
