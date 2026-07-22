from __future__ import annotations

from pathlib import Path


class AmbiguousEcosystemError(Exception):
    """Raised when a directory's ecosystem is recognized but has no
    meaningful default for `check`'s --expected/--actual (e.g. Cargo, which
    has no separate "installed" state distinct from the lockfile itself)."""


def detect_check_defaults(cwd: Path) -> tuple[str, str]:
    """Auto-detect sensible --expected/--actual defaults for `check` based
    on what's in the target directory, so a bare `envdiff check` behaves
    the same way regardless of ecosystem — extending the zero-flag
    simplicity the Python/uv.lock path already had to npm too.

    Order matters: uv.lock is checked first since the native path is more
    precise than syft for it (markers, dev-dependencies, editable-vs-virtual
    roots — see syft_collector.py) whenever both could apply.
    """
    if (cwd / "uv.lock").exists():
        return "lockfile", "env"

    if (cwd / "package-lock.json").exists():
        return f"syft:{cwd / 'package-lock.json'}", f"syft:{cwd}"

    if (cwd / "Cargo.lock").exists():
        raise AmbiguousEcosystemError(
            "Found Cargo.lock, but Rust has no separate 'installed' state to default "
            "--actual to (crates compile from a global registry cache, not a "
            "per-project directory) — comparing it against itself would be a "
            "meaningless no-op. Pass both explicitly, e.g. "
            "--expected syft:<a saved Cargo.lock> --actual syft:<this directory>."
        )

    # Nothing recognized — fall back to the original hardcoded default, which
    # errors clearly ("uv.lock not found") rather than guessing at something.
    return "lockfile", "env"
