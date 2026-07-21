from __future__ import annotations

import os
from dataclasses import dataclass
from importlib.metadata import distributions
from pathlib import Path


@dataclass(frozen=True)
class PackageInfo:
    name: str
    version: str
    ecosystem: str = "python"


def _find_site_packages(venv_dir: Path) -> Path | None:
    windows_candidate = venv_dir / "Lib" / "site-packages"
    if windows_candidate.is_dir():
        return windows_candidate
    return next(iter(sorted(venv_dir.glob("lib/python*/site-packages"))), None)


def _target_venv_site_packages() -> Path | None:
    """Find the site-packages directory for the project being checked.

    `importlib.metadata.distributions()` with no path reflects whatever
    interpreter is running envdiff itself — not the project in the current
    directory. That's correct when invoked as `uv run envdiff` from inside
    the target project (the interpreter *is* the project's venv), but wrong
    whenever envdiff runs as a separately-installed tool (`uvx envdiff`,
    `pipx`, a global install) pointed at some other project via `cd`.
    `$VIRTUAL_ENV` (explicit activation) takes precedence over a `.venv` in
    the current directory (the uv/venv convention).
    """
    candidates = []
    if virtual_env := os.environ.get("VIRTUAL_ENV"):
        candidates.append(Path(virtual_env))
    candidates.append(Path.cwd() / ".venv")

    for venv_dir in candidates:
        if venv_dir.is_dir():
            site_packages = _find_site_packages(venv_dir)
            if site_packages is not None:
                return site_packages
    return None


def collect_packages() -> list[PackageInfo]:
    """Collect installed packages for the project being checked."""
    site_packages = _target_venv_site_packages()
    dists = distributions(path=[str(site_packages)]) if site_packages else distributions()

    packages: dict[str, PackageInfo] = {}
    for dist in dists:
        name = dist.metadata.get("Name")
        if not name:
            continue
        packages[name.lower()] = PackageInfo(name=name, version=dist.version, ecosystem="python")
    return sorted(packages.values(), key=lambda p: p.name.lower())
