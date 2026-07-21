from __future__ import annotations

import os
import re

_SECRET_PATTERN = re.compile(r"(secret|token|password|passwd|api[_-]?key|access[_-]?key|credential)", re.IGNORECASE)
_REDACTED = "***REDACTED***"


def collect_env_vars(include: bool, allow: set[str] | None = None) -> dict[str, str]:
    """Capture environment variables. Opt-in and redacted by default, since
    snapshots are meant to be shareable/committable CI artifacts.

    Even when an env var is included (either via `include=True` or an
    explicit `allow` set), values whose *name* looks secret-shaped are
    redacted rather than exposed.
    """
    if not include:
        return {}

    names = allow if allow is not None else set(os.environ)

    result: dict[str, str] = {}
    for name in sorted(names):
        if name not in os.environ:
            continue
        value = os.environ[name]
        if _SECRET_PATTERN.search(name):
            value = _REDACTED
        result[name] = value
    return result
