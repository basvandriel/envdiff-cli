from __future__ import annotations

from dataclasses import dataclass
from importlib.metadata import distributions


@dataclass(frozen=True)
class PackageInfo:
    name: str
    version: str
    ecosystem: str = "python"


def collect_packages() -> list[PackageInfo]:
    """Collect installed packages from the current interpreter."""
    packages: dict[str, PackageInfo] = {}
    for dist in distributions():
        name = dist.metadata.get("Name")
        if not name:
            continue
        packages[name.lower()] = PackageInfo(name=name, version=dist.version, ecosystem="python")
    return sorted(packages.values(), key=lambda p: p.name.lower())
