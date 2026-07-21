from __future__ import annotations

import json
import platform
import tomllib
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from packaging.markers import Marker

from .collectors import PackageInfo, collect_packages
from .env_collector import collect_env_vars


@dataclass
class Snapshot:
    label: str
    created_at: str
    python_version: str
    platform: str
    packages: list[PackageInfo]
    env_vars: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "created_at": self.created_at,
            "python_version": self.python_version,
            "platform": self.platform,
            "packages": [asdict(p) for p in self.packages],
            "env_vars": self.env_vars,
        }

    @classmethod
    def from_dict(cls, data: dict) -> Snapshot:
        return cls(
            label=data["label"],
            created_at=data["created_at"],
            python_version=data["python_version"],
            platform=data["platform"],
            packages=[PackageInfo(**p) for p in data["packages"]],
            env_vars=data.get("env_vars", {}),
        )

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent)

    @classmethod
    def from_json(cls, text: str) -> Snapshot:
        return cls.from_dict(json.loads(text))

    @classmethod
    def capture(cls, label: str, *, include_env: bool = False, env_allow: set[str] | None = None) -> Snapshot:
        return cls(
            label=label,
            created_at=datetime.now(timezone.utc).isoformat(),
            python_version=platform.python_version(),
            platform=platform.platform(),
            packages=collect_packages(),
            env_vars=collect_env_vars(include=include_env, allow=env_allow),
        )


def load_snapshot(path: Path) -> Snapshot:
    if not path.exists():
        raise FileNotFoundError(f"Snapshot file not found: {path}")
    return Snapshot.from_json(path.read_text())


def _normalize(name: str) -> str:
    return name.lower().replace("_", "-")


def _resolve_lockfile_packages(data: dict) -> dict[str, PackageInfo]:
    """Walk the dependency graph from the root project, honoring PEP 508
    environment markers so platform/extra-conditional packages that don't
    apply to the current environment (e.g. colorama on non-Windows) aren't
    reported as drift.
    """
    raw_packages = {_normalize(pkg["name"]): pkg for pkg in data.get("package", []) if "name" in pkg}

    root = next(
        (pkg for pkg in raw_packages.values() if "editable" in pkg.get("source", {}) or "virtual" in pkg.get("source", {})),
        None,
    )

    if root is None:
        # No local project root found (e.g. a bare dependency lockfile) — fall
        # back to including every resolved package unconditionally.
        return {
            name: PackageInfo(name=pkg["name"], version=pkg["version"])
            for name, pkg in raw_packages.items()
            if "version" in pkg
        }

    included: dict[str, PackageInfo] = {}
    # A `virtual` root (uv init's default for an app, no [build-system]) is
    # never actually pip-installed into its own venv — only `editable` roots
    # (a real build-system present) are. Expecting the virtual root itself to
    # be "installed" would be a permanent false-positive "removed" drift.
    if "editable" in root.get("source", {}) and "version" in root:
        included[_normalize(root["name"])] = PackageInfo(name=root["name"], version=root["version"])

    # `dependencies` covers the main dependency graph; `dev-dependencies` is a
    # separate table (group name -> deps) that `uv sync` also installs by
    # default, so it has to be walked too or dev-only tools show up as
    # false-positive "added" drift.
    queue = list(root.get("dependencies", []))
    for group_deps in root.get("dev-dependencies", {}).values():
        queue.extend(group_deps)
    visited: set[str] = set()

    while queue:
        dep = queue.pop()
        marker = dep.get("marker")
        if marker and not Marker(marker).evaluate():
            continue

        dep_name = _normalize(dep["name"])
        if dep_name in visited:
            continue
        visited.add(dep_name)

        pkg = raw_packages.get(dep_name)
        if pkg is None or "version" not in pkg:
            continue

        included[dep_name] = PackageInfo(name=pkg["name"], version=pkg["version"])
        queue.extend(pkg.get("dependencies", []))

    return included


def load_lockfile_snapshot(path: Path) -> Snapshot:
    """Build a pseudo-snapshot from a uv.lock file's resolved package set."""
    if not path.exists():
        raise FileNotFoundError(f"Lockfile not found: {path}")

    data = tomllib.loads(path.read_text())
    packages = sorted(_resolve_lockfile_packages(data).values(), key=lambda p: p.name.lower())

    return Snapshot(
        label=f"lockfile:{path.name}",
        created_at=datetime.now(timezone.utc).isoformat(),
        python_version="",
        platform="",
        packages=packages,
    )


def load_syft_snapshot(target: str) -> Snapshot:
    """Build a pseudo-snapshot by scanning a directory, file, or image
    reference with syft. Covers ecosystems the native collectors don't
    (npm, cargo, apt/dpkg, etc.) at the cost of requiring syft on PATH.
    """
    from .syft_collector import collect_from_target

    packages = collect_from_target(target)

    return Snapshot(
        label=f"syft:{target}",
        created_at=datetime.now(timezone.utc).isoformat(),
        python_version="",
        platform="",
        packages=packages,
    )
