from __future__ import annotations

import json
import shutil
import subprocess

from packaging.markers import Marker

from .collectors import PackageInfo

_UV_LOCK_METADATA_TYPE = "python-uv-lock-entry"

# syft's default "directory" scan profile doesn't include every ecosystem's
# "installed" cataloger — python-installed-package-cataloger is tagged
# `directory` (so `syft .venv` works out of the box), but
# javascript-package-cataloger (reads actually-installed node_modules/*,
# as opposed to package-lock.json) is tagged only `image, installed` and is
# silently skipped on a plain directory scan unless added explicitly.
# Verified: without this, scanning a real npm-installed node_modules/
# directory (no lockfile) returns zero artifacts.
_EXTRA_CATALOGERS = ["+javascript-package-cataloger"]


def is_available() -> bool:
    return shutil.which("syft") is not None


def _run_syft(target: str) -> dict:
    if not is_available():
        raise FileNotFoundError(
            "syft not found on PATH. Install it (e.g. `brew install syft`) to use 'syft:' sources."
        )

    result = subprocess.run(
        ["syft", target, "-o", "json", "--select-catalogers", ",".join(_EXTRA_CATALOGERS)],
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

    Known gap, unfixable from here: syft's uv.lock cataloger doesn't expose
    `[package.dev-dependencies]` at all — not even as raw metadata the way it
    does for markers. So a project with a `dev` dependency group (pytest,
    etc.) will always show those packages as false-positive "removed" drift
    when comparing a real installed environment against `syft:uv.lock`,
    because the data needed to include them isn't in syft's output to begin
    with. The native lockfile path (snapshot.py) doesn't have this problem
    since it reads dev-dependencies directly from the TOML.

    Further gap: uv.lock distinguishes a root project that's actually
    pip-installed into its own venv (`source = { editable = "." }`, has a
    [build-system]) from one that isn't (`source = { virtual = "." }`,
    `uv init`'s default for an app) — only the former should ever be expected
    as "installed". Syft's JSON collapses both into the same
    `metadata.index == "."`, with no way to tell them apart. We default to
    treating the root as *not* installed (matching the more common `uv init`
    app case) rather than always including it, since always-including would
    permanently misreport every non-packaged project's own root as "removed"
    drift. The tradeoff: a genuinely packaged/editable project (like this
    one) scanned via `syft:uv.lock` will show its own root as false-positive
    "added" — use the native `lockfile` source for that case instead, since
    it reads the TOML directly and gets this right either way.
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

    included: dict[str, PackageInfo] = {}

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


def _is_lock_entry(metadata_type: str) -> bool:
    return metadata_type.endswith("-lock-entry")


def collect_from_target(target: str) -> list[PackageInfo]:
    """Collect packages from a directory, file, or image reference via syft.

    For uv.lock scans specifically, this applies the same PEP 508 marker
    evaluation as the native lockfile parser (see snapshot.py) — syft records
    markers as metadata but doesn't act on them. Other ecosystems are
    reported as syft finds them, unconditionally — with one exception below.
    """
    data = _run_syft(target)
    artifacts = data.get("artifacts", [])

    has_uv_lock_entries = any(a.get("metadataType") == _UV_LOCK_METADATA_TYPE for a in artifacts)
    if has_uv_lock_entries:
        packages = _resolve_uv_lock_artifacts(artifacts)
        return sorted(packages.values(), key=lambda p: p.name.lower())

    # A directory can contain both a lockfile and its real installed state
    # (e.g. package-lock.json alongside node_modules) — syft reports both as
    # separate artifacts for the same package, potentially with different
    # versions if someone edited the lockfile without reinstalling. When
    # that happens, prefer the "installed" reading: it's the more precise
    # ground truth for what a directory scan represents as "actual" state.
    # Verified this collision is real: editing package-lock.json alone (not
    # node_modules) makes syft return two lodash artifacts for one scan.
    seen: dict[str, tuple[PackageInfo, str]] = {}
    for a in artifacts:
        name = a.get("name")
        version = a.get("version")
        if not name or not version:
            continue

        key = _normalize(name)
        metadata_type = a.get("metadataType", "")

        if key in seen:
            _, existing_type = seen[key]
            if _is_lock_entry(metadata_type) and not _is_lock_entry(existing_type):
                continue

        seen[key] = (
            PackageInfo(name=name, version=version, ecosystem=a.get("type", "unknown")),
            metadata_type,
        )

    return sorted((pkg for pkg, _ in seen.values()), key=lambda p: p.name.lower())
