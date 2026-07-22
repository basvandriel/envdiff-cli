from __future__ import annotations

from pathlib import Path

import pytest

from envdiff.detect import AmbiguousEcosystemError, detect_check_defaults


def test_uv_lock_detected(tmp_path: Path) -> None:
    (tmp_path / "uv.lock").write_text("")
    assert detect_check_defaults(tmp_path) == ("lockfile", "env")


def test_package_lock_json_detected(tmp_path: Path) -> None:
    (tmp_path / "package-lock.json").write_text("{}")
    expected, actual = detect_check_defaults(tmp_path)
    assert expected == f"syft:{tmp_path / 'package-lock.json'}"
    assert actual == f"syft:{tmp_path}"


def test_uv_lock_takes_priority_over_package_lock_json(tmp_path: Path) -> None:
    # A polyglot repo with both — the native uv.lock path is more precise
    # (markers, dev-dependencies) than syft's, so it wins when both exist.
    (tmp_path / "uv.lock").write_text("")
    (tmp_path / "package-lock.json").write_text("{}")
    assert detect_check_defaults(tmp_path) == ("lockfile", "env")


def test_cargo_lock_alone_raises(tmp_path: Path) -> None:
    (tmp_path / "Cargo.lock").write_text("")
    with pytest.raises(AmbiguousEcosystemError, match="Cargo.lock"):
        detect_check_defaults(tmp_path)


def test_nothing_recognized_falls_back_to_original_default(tmp_path: Path) -> None:
    assert detect_check_defaults(tmp_path) == ("lockfile", "env")
