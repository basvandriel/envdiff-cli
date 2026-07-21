from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .snapshot import Snapshot

BumpLevel = Literal["major", "minor", "patch", "unknown"]
ChangeKind = Literal["added", "removed", "changed"]


@dataclass
class PackageDiff:
    name: str
    old_version: str | None
    new_version: str | None
    change: ChangeKind
    ecosystem: str = "python"
    bump: BumpLevel | None = None


@dataclass
class EnvVarDiff:
    name: str
    old_value: str | None
    new_value: str | None
    change: ChangeKind


@dataclass
class DiffResult:
    packages: list[PackageDiff]
    python_version_changed: bool
    old_python_version: str
    new_python_version: str
    platform_changed: bool
    old_platform: str
    new_platform: str
    env_var_diffs: list[EnvVarDiff]

    @property
    def has_drift(self) -> bool:
        return (
            bool(self.packages)
            or self.python_version_changed
            or self.platform_changed
            or bool(self.env_var_diffs)
        )


def _version_parts(version: str) -> list[int] | None:
    parts: list[int] = []
    for chunk in version.split(".")[:3]:
        digits = ""
        for ch in chunk:
            if ch.isdigit():
                digits += ch
            else:
                break
        if not digits:
            return None
        parts.append(int(digits))
    while len(parts) < 3:
        parts.append(0)
    return parts


def _classify_bump(old: str, new: str) -> BumpLevel:
    old_parts = _version_parts(old)
    new_parts = _version_parts(new)
    if old_parts is None or new_parts is None:
        return "unknown"

    old_major, old_minor, old_patch = old_parts
    new_major, new_minor, new_patch = new_parts

    if old_major != new_major:
        return "major"
    if old_minor != new_minor:
        return "minor"
    if old_patch != new_patch:
        return "patch"
    return "unknown"


def _diff_env_vars(old: dict[str, str], new: dict[str, str]) -> list[EnvVarDiff]:
    diffs: list[EnvVarDiff] = []
    for name in sorted(set(old) | set(new)):
        old_val = old.get(name)
        new_val = new.get(name)

        if old_val is not None and new_val is None:
            diffs.append(EnvVarDiff(name, old_val, None, "removed"))
        elif new_val is not None and old_val is None:
            diffs.append(EnvVarDiff(name, None, new_val, "added"))
        elif old_val != new_val:
            diffs.append(EnvVarDiff(name, old_val, new_val, "changed"))

    return diffs


def diff_snapshots(old: Snapshot, new: Snapshot) -> DiffResult:
    old_packages = {p.name.lower(): p for p in old.packages}
    new_packages = {p.name.lower(): p for p in new.packages}

    diffs: list[PackageDiff] = []
    for name in sorted(set(old_packages) | set(new_packages)):
        old_pkg = old_packages.get(name)
        new_pkg = new_packages.get(name)

        if old_pkg and not new_pkg:
            diffs.append(PackageDiff(old_pkg.name, old_pkg.version, None, "removed", ecosystem=old_pkg.ecosystem))
        elif new_pkg and not old_pkg:
            diffs.append(PackageDiff(new_pkg.name, None, new_pkg.version, "added", ecosystem=new_pkg.ecosystem))
        elif old_pkg and new_pkg and old_pkg.version != new_pkg.version:
            diffs.append(
                PackageDiff(
                    new_pkg.name,
                    old_pkg.version,
                    new_pkg.version,
                    "changed",
                    ecosystem=new_pkg.ecosystem,
                    bump=_classify_bump(old_pkg.version, new_pkg.version),
                )
            )

    python_changed = bool(
        old.python_version and new.python_version and old.python_version != new.python_version
    )
    platform_changed = bool(old.platform and new.platform and old.platform != new.platform)

    return DiffResult(
        packages=diffs,
        python_version_changed=python_changed,
        old_python_version=old.python_version,
        new_python_version=new.python_version,
        platform_changed=platform_changed,
        old_platform=old.platform,
        new_platform=new.platform,
        env_var_diffs=_diff_env_vars(old.env_vars, new.env_vars),
    )
