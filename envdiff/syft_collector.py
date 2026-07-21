from __future__ import annotations

import json
import shutil
import subprocess

from packaging.markers import Marker

from .collectors import PackageInfo

_UV_LOCK_METADATA_TYPE = "python-uv-lock-entry"


def is_available() -> bool:
    return shutil.which("syft") is not None


def _run_syft(target: str) -> dict:
    if not is_available():
        raise FileNotFoundError(
            "syft not found on PATH. Install it (e.g. `brew install syft`) to use 'syft:' sources."
        )

    result = subprocess.run(
        ["syft", target, "-o", "json"],
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"syft failed scanning {target!r}: {result.stderr.strip()}")

    return json.loads(result.stdout)


def _normalize(name: str) -> str:
    return name.lower().replace("_", "-")


def _resolve_uv_lock_artifacts(artifacts: list[dict]) -> dict[str, PackageInfo]:
    """Mirror snapshot._resolve_lockfile_packages, but walking syft's JSON
    schema instead of raw uv.lock TOML.

    Syft's uv.lock cataloger preserves each dependency edge's PEP 508 marker
    as raw text (e.g. "sys_platform == 'win32'") but never evaluates it, so
    scanning uv.lock directly reports every locked package unconditionally —
    including ones that don't apply on the current platform. We have to
    re-apply the same marker evaluation we use for the native TOML path.
    """
    by_name = {_normalize(a["name"]): a for a in artifacts}

    root = next(
        (
            a
            for a in artifacts
            if a.get("metadataType") == _UV_LOCK_METADATA_TYPE
            and not (a.get("metadata", {}).get("index") or "").startswith("http")
        ),
        None,
    )

    if root is None:
        # No local project root detected (e.g. a bare dependency lockfile) —
        # fall back to including every resolved package unconditionally.
        return {
            _normalize(a["name"]): PackageInfo(name=a["name"], version=a["version"], ecosystem=a.get("type", "python"))
            for a in artifacts
            if a.get("name") and a.get("version")
        }

    included: dict[str, PackageInfo] = {
        _normalize(root["name"]): PackageInfo(
            name=root["name"], version=root["version"], ecosystem=root.get("type", "python")
        )
    }

    queue = list(root.get("metadata", {}).get("dependencies") or [])
    visited: set[str] = set()

    while queue:
        dep = queue.pop()
        marker = dep.get("markers")
        if marker and not Marker(marker).evaluate():
            continue

        dep_name = _normalize(dep["name"])
        if dep_name in visited:
            continue
        visited.add(dep_name)

        artifact = by_name.get(dep_name)
        if artifact is None or not artifact.get("version"):
            continue

        included[dep_name] = PackageInfo(
            name=artifact["name"], version=artifact["version"], ecosystem=artifact.get("type", "python")
        )
        queue.extend(artifact.get("metadata", {}).get("dependencies") or [])

    return included


def collect_from_target(target: str) -> list[PackageInfo]:
    """Collect packages from a directory, file, or image reference via syft.

    For uv.lock scans specifically, this applies the same PEP 508 marker
    evaluation as the native lockfile parser (see snapshot.py) — syft records
    markers as metadata but doesn't act on them. Other ecosystems are
    reported as syft finds them, unconditionally.
    """
    data = _run_syft(target)
    artifacts = data.get("artifacts", [])

    has_uv_lock_entries = any(a.get("metadataType") == _UV_LOCK_METADATA_TYPE for a in artifacts)
    if has_uv_lock_entries:
        packages = _resolve_uv_lock_artifacts(artifacts)
        return sorted(packages.values(), key=lambda p: p.name.lower())

    seen: dict[str, PackageInfo] = {}
    for a in artifacts:
        name = a.get("name")
        version = a.get("version")
        if not name or not version:
            continue
        seen[_normalize(name)] = PackageInfo(name=name, version=version, ecosystem=a.get("type", "unknown"))

    return sorted(seen.values(), key=lambda p: p.name.lower())
