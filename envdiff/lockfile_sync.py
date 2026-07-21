from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path

from packaging.requirements import Requirement


def _normalize(name: str) -> str:
    return name.lower().replace("_", "-")


@dataclass
class RequirementDrift:
    name: str
    pyproject_specifier: str | None
    lockfile_specifier: str | None


@dataclass
class LockfileSyncResult:
    missing_from_lockfile: list[RequirementDrift]
    missing_from_pyproject: list[RequirementDrift]
    changed: list[RequirementDrift]

    @property
    def in_sync(self) -> bool:
        return not (self.missing_from_lockfile or self.missing_from_pyproject or self.changed)


def _parse_pyproject_requirements(path: Path) -> dict[str, str]:
    data = tomllib.loads(path.read_text())
    deps = data.get("project", {}).get("dependencies", [])
    result = {}
    for dep in deps:
        req = Requirement(dep)
        result[_normalize(req.name)] = str(req.specifier)
    return result


def _parse_lockfile_requirements(path: Path) -> dict[str, str]:
    data = tomllib.loads(path.read_text())
    root = next(
        (
            pkg
            for pkg in data.get("package", [])
            if "editable" in pkg.get("source", {}) or "virtual" in pkg.get("source", {})
        ),
        None,
    )
    if root is None:
        return {}

    result = {}
    for req in root.get("metadata", {}).get("requires-dist", []):
        name = req.get("name")
        if not name:
            continue
        result[_normalize(name)] = req.get("specifier", "")
    return result


def check_lockfile_sync(pyproject_path: Path, lockfile_path: Path) -> LockfileSyncResult:
    """Compare declared dependencies in pyproject.toml against what uv.lock
    recorded when it was last generated.

    Catches the common case where someone edits a version constraint in
    pyproject.toml and forgets to run `uv lock` — CI ends up installing from
    a stale lock while everyone assumes the new constraint is in effect.
    """
    if not pyproject_path.exists():
        raise FileNotFoundError(f"pyproject.toml not found: {pyproject_path}")
    if not lockfile_path.exists():
        raise FileNotFoundError(f"Lockfile not found: {lockfile_path}")

    declared = _parse_pyproject_requirements(pyproject_path)
    locked = _parse_lockfile_requirements(lockfile_path)

    missing_from_lockfile = []
    missing_from_pyproject = []
    changed = []

    for name in sorted(set(declared) | set(locked)):
        decl_spec = declared.get(name)
        lock_spec = locked.get(name)
        if decl_spec is not None and lock_spec is None:
            missing_from_lockfile.append(RequirementDrift(name, decl_spec, None))
        elif lock_spec is not None and decl_spec is None:
            missing_from_pyproject.append(RequirementDrift(name, None, lock_spec))
        elif decl_spec != lock_spec:
            changed.append(RequirementDrift(name, decl_spec, lock_spec))

    return LockfileSyncResult(missing_from_lockfile, missing_from_pyproject, changed)
