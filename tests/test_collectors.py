from __future__ import annotations

from pathlib import Path

import pytest

from envdiff.collectors import collect_packages


def _make_fake_venv(venv_dir: Path, name: str, version: str) -> None:
    site_packages = venv_dir / "lib" / "python3.13" / "site-packages"
    dist_info = site_packages / f"{name}-{version}.dist-info"
    dist_info.mkdir(parents=True)
    (dist_info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n")


def test_collect_packages_uses_cwd_venv_not_running_interpreter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Regression test: collect_packages() must reflect the project being
    # checked (its own .venv), not whatever interpreter happens to be
    # running envdiff itself — otherwise a separately-installed envdiff
    # (uvx, pipx, global) run against someone else's project would report
    # envdiff's own dependencies instead of the target project's.
    _make_fake_venv(tmp_path / ".venv", "totally-fake-package", "1.2.3")
    monkeypatch.delenv("VIRTUAL_ENV", raising=False)
    monkeypatch.chdir(tmp_path)

    packages = collect_packages()
    names = {p.name.lower() for p in packages}

    assert names == {"totally-fake-package"}
    assert "click" not in names  # click is a dep of envdiff itself, not this fake project


def test_collect_packages_respects_virtual_env_override(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_venv = tmp_path / "activated-venv"
    _make_fake_venv(real_venv, "activated-package", "9.9.9")
    # A `.venv` in cwd that should be ignored in favor of $VIRTUAL_ENV.
    _make_fake_venv(tmp_path / ".venv", "cwd-package", "1.0.0")

    monkeypatch.setenv("VIRTUAL_ENV", str(real_venv))
    monkeypatch.chdir(tmp_path)

    packages = collect_packages()
    names = {p.name.lower() for p in packages}

    assert names == {"activated-package"}


def test_collect_packages_finds_known_dependency() -> None:
    packages = collect_packages()
    names = {p.name.lower() for p in packages}
    assert "click" in names


def test_collect_packages_is_sorted_and_deduped() -> None:
    packages = collect_packages()
    names = [p.name.lower() for p in packages]
    assert names == sorted(names)
    assert len(names) == len(set(names))


def test_collect_packages_tags_python_ecosystem() -> None:
    packages = collect_packages()
    assert all(p.ecosystem == "python" for p in packages)
