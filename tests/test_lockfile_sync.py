from __future__ import annotations

from pathlib import Path

import pytest

from envdiff.lockfile_sync import check_lockfile_sync


def test_in_sync(sample_pyproject: Path, sample_lockfile: Path) -> None:
    result = check_lockfile_sync(sample_pyproject, sample_lockfile)
    assert result.in_sync


def test_detects_changed_specifier(sample_pyproject: Path, sample_lockfile: Path) -> None:
    sample_pyproject.write_text(sample_pyproject.read_text().replace("click>=8.4.2", "click>=9.0.0"))

    result = check_lockfile_sync(sample_pyproject, sample_lockfile)
    assert not result.in_sync
    assert len(result.changed) == 1
    assert result.changed[0].name == "click"
    assert result.changed[0].pyproject_specifier == ">=9.0.0"
    assert result.changed[0].lockfile_specifier == ">=8.4.2"


def test_detects_dependency_missing_from_lockfile(sample_pyproject: Path, sample_lockfile: Path) -> None:
    text = sample_pyproject.read_text().replace(
        'dependencies = [\n    "click>=8.4.2",\n]',
        'dependencies = [\n    "click>=8.4.2",\n    "requests>=2.0.0",\n]',
    )
    sample_pyproject.write_text(text)

    result = check_lockfile_sync(sample_pyproject, sample_lockfile)
    assert not result.in_sync
    assert [d.name for d in result.missing_from_lockfile] == ["requests"]


def test_detects_stale_entry_in_lockfile(sample_pyproject: Path, sample_lockfile: Path) -> None:
    sample_pyproject.write_text(
        sample_pyproject.read_text().replace('dependencies = [\n    "click>=8.4.2",\n]', "dependencies = []")
    )

    result = check_lockfile_sync(sample_pyproject, sample_lockfile)
    assert not result.in_sync
    assert [d.name for d in result.missing_from_pyproject] == ["click"]


def test_missing_pyproject_raises(tmp_path: Path, sample_lockfile: Path) -> None:
    with pytest.raises(FileNotFoundError):
        check_lockfile_sync(tmp_path / "nope.toml", sample_lockfile)


def test_missing_lockfile_raises(tmp_path: Path, sample_pyproject: Path) -> None:
    with pytest.raises(FileNotFoundError):
        check_lockfile_sync(sample_pyproject, tmp_path / "nope.lock")
