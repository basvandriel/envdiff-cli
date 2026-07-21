from __future__ import annotations

from envdiff.collectors import PackageInfo
from envdiff.differ import diff_snapshots
from envdiff.snapshot import Snapshot


def _snap(label: str, packages: list[PackageInfo], **kwargs) -> Snapshot:
    return Snapshot(
        label=label,
        created_at="2026-01-01T00:00:00+00:00",
        python_version=kwargs.get("python_version", "3.13.0"),
        platform=kwargs.get("platform", "test-platform"),
        packages=packages,
        env_vars=kwargs.get("env_vars", {}),
    )


def test_no_drift_when_identical() -> None:
    packages = [PackageInfo("click", "8.4.2")]
    result = diff_snapshots(_snap("a", packages), _snap("b", packages))
    assert not result.has_drift
    assert result.packages == []


def test_detects_added_and_removed() -> None:
    old = [PackageInfo("click", "8.4.2")]
    new = [PackageInfo("rich", "13.0.0")]
    result = diff_snapshots(_snap("a", old), _snap("b", new))

    changes = {(d.name, d.change) for d in result.packages}
    assert ("click", "removed") in changes
    assert ("rich", "added") in changes
    assert result.has_drift


def test_classifies_major_minor_patch_bumps() -> None:
    old = [PackageInfo("a", "1.0.0"), PackageInfo("b", "1.2.0"), PackageInfo("c", "1.2.3")]
    new = [PackageInfo("a", "2.0.0"), PackageInfo("b", "1.3.0"), PackageInfo("c", "1.2.4")]
    result = diff_snapshots(_snap("old", old), _snap("new", new))

    bumps = {d.name: d.bump for d in result.packages}
    assert bumps["a"] == "major"
    assert bumps["b"] == "minor"
    assert bumps["c"] == "patch"


def test_ecosystem_is_preserved_in_diff() -> None:
    old = [PackageInfo("lodash", "4.16.0", ecosystem="npm")]
    new = [PackageInfo("lodash", "4.17.21", ecosystem="npm")]
    result = diff_snapshots(_snap("old", old), _snap("new", new))
    assert result.packages[0].ecosystem == "npm"


def test_python_version_and_platform_diffing() -> None:
    old = _snap("old", [], python_version="3.12.0", platform="linux")
    new = _snap("new", [], python_version="3.13.0", platform="macos")
    result = diff_snapshots(old, new)

    assert result.python_version_changed
    assert result.platform_changed
    assert result.has_drift


def test_platform_diff_ignored_when_either_side_blank() -> None:
    # Lockfile/syft-derived snapshots leave python_version/platform blank;
    # that should never be reported as drift.
    old = _snap("lockfile", [], python_version="", platform="")
    new = _snap("env", [], python_version="3.13.0", platform="macos")
    result = diff_snapshots(old, new)

    assert not result.python_version_changed
    assert not result.platform_changed
    assert not result.has_drift


def test_env_var_diffing() -> None:
    old = _snap("old", [], env_vars={"A": "1", "B": "2"})
    new = _snap("new", [], env_vars={"B": "3", "C": "4"})
    result = diff_snapshots(old, new)

    changes = {(d.name, d.change) for d in result.env_var_diffs}
    assert ("A", "removed") in changes
    assert ("B", "changed") in changes
    assert ("C", "added") in changes
    assert result.has_drift
