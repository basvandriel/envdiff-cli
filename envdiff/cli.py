from __future__ import annotations

import sys
from pathlib import Path

import click

from .differ import diff_snapshots
from .lockfile_sync import check_lockfile_sync
from .render import (
    render_json,
    render_lockfile_sync_json,
    render_lockfile_sync_table,
    render_table,
)
from .snapshot import (
    Snapshot,
    load_lockfile_snapshot,
    load_snapshot,
    load_syft_snapshot,
)

_SEVERITY = {"patch": 1, "minor": 2, "major": 3, "unknown": 1}
_THRESHOLD = {"patch": 1, "minor": 2, "major": 3, "any": 0}

_ENV_OPTIONS = [
    click.option(
        "--include-env",
        is_flag=True,
        default=False,
        help="Capture environment variables (opt-in, redacted).",
    ),
    click.option(
        "--env-allow",
        default=None,
        help="Comma-separated env var names to capture. Defaults to all (still redacted) when --include-env is set.",
    ),
]


def _env_options(fn):
    for option in _ENV_OPTIONS:
        fn = option(fn)
    return fn


def _parse_env_allow(env_allow: str | None) -> set[str] | None:
    if env_allow is None:
        return None
    return {name.strip() for name in env_allow.split(",") if name.strip()}


class CollectionError(click.ClickException):
    exit_code = 2


@click.group()
def main() -> None:
    """envdiff — detect environment and dependency drift in CI/CD pipelines."""


@main.command()
@click.option(
    "--label", default="snapshot", show_default=True, help="Label for this snapshot."
)
@click.option(
    "--output",
    "-o",
    type=click.Path(path_type=Path, dir_okay=False),
    default=None,
    help="Write the snapshot to a file instead of stdout.",
)
@_env_options
def snapshot(
    label: str, output: Path | None, include_env: bool, env_allow: str | None
) -> None:
    """Capture the current environment's installed package versions."""
    snap = Snapshot.capture(
        label=label, include_env=include_env, env_allow=_parse_env_allow(env_allow)
    )
    text = snap.to_json()
    if output:
        output.write_text(text)
        click.echo(f"Wrote snapshot to {output}")
    else:
        click.echo(text)


def _resolve(
    source: str, *, include_env: bool = False, env_allow: set[str] | None = None
) -> Snapshot:
    try:
        if source == "env":
            return Snapshot.capture(
                label="env", include_env=include_env, env_allow=env_allow
            )
        if source == "lockfile":
            return load_lockfile_snapshot(Path("uv.lock"))
        if source.startswith("syft:"):
            return load_syft_snapshot(source[len("syft:") :])

        path = Path(source)
        if path.suffix == ".lock" or path.name == "uv.lock":
            return load_lockfile_snapshot(path)
        return load_snapshot(path)
    except FileNotFoundError as e:
        raise CollectionError(str(e)) from e
    except RuntimeError as e:
        raise CollectionError(str(e)) from e


@main.command()
@click.argument("old")
@click.argument("new")
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["table", "json"]),
    default="table",
    show_default=True,
)
@_env_options
def diff(
    old: str, new: str, fmt: str, include_env: bool, env_allow: str | None
) -> None:
    """Compare two snapshots.

    OLD and NEW may each be a snapshot file path, the literal 'lockfile'
    (reads ./uv.lock), 'env' (captures the live environment), or
    'syft:<target>' (scans a directory/file/image via syft — requires syft
    on PATH). --include-env/--env-allow only affect an 'env' side.
    """
    allow = _parse_env_allow(env_allow)
    old_snap = _resolve(old, include_env=include_env, env_allow=allow)
    new_snap = _resolve(new, include_env=include_env, env_allow=allow)
    result = diff_snapshots(old_snap, new_snap)

    if fmt == "json":
        click.echo(render_json(result))
    else:
        render_table(result, old_snap.label, new_snap.label)


@main.command()
@click.option(
    "--baseline",
    default="lockfile",
    show_default=True,
    help="Baseline ('expected') to compare against: 'lockfile', a snapshot file path, or 'syft:<target>'.",
)
@click.option(
    "--actual",
    default="env",
    show_default=True,
    help=(
        "The 'actual' side to check: 'env' (native Python collector, the running interpreter's "
        "own venv), a snapshot file path, or 'syft:<target>'. Only 'env' inspects a Python "
        "environment — for non-Python projects (npm, Cargo, ...) pass a 'syft:<target>' here too, "
        "since 'env' would otherwise compare against an unrelated Python environment."
    ),
)
@click.option(
    "--fail-on",
    type=click.Choice(["any", "major", "minor", "patch"]),
    default="any",
    show_default=True,
    help="Minimum version-bump severity that triggers a non-zero exit. Added/removed packages always trigger.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["table", "json"]),
    default="table",
    show_default=True,
)
@_env_options
def check(
    baseline: str,
    actual: str,
    fail_on: str,
    fmt: str,
    include_env: bool,
    env_allow: str | None,
) -> None:
    """Compare an 'actual' environment against a baseline and exit non-zero on drift.

    Intended for CI gating, e.g. `envdiff check --baseline lockfile` (defaults
    --actual to 'env', the running Python environment). For non-Python
    ecosystems, both sides need to be 'syft:<target>', e.g.
    `envdiff check --baseline syft:package-lock.json --actual syft:.`
    """
    allow = _parse_env_allow(env_allow)
    baseline_snap = _resolve(baseline, include_env=include_env, env_allow=allow)
    current_snap = _resolve(actual, include_env=include_env, env_allow=allow)
    result = diff_snapshots(baseline_snap, current_snap)

    if fmt == "json":
        click.echo(render_json(result))
    else:
        render_table(result, baseline_snap.label, current_snap.label)

    threshold = _THRESHOLD[fail_on]
    triggering = [
        d
        for d in result.packages
        if d.change in ("added", "removed")
        or _SEVERITY.get(d.bump or "unknown", 1) >= threshold
    ]

    sys.exit(
        1
        if (
            triggering
            or result.python_version_changed
            or result.platform_changed
            or result.env_var_diffs
        )
        else 0
    )


@main.command(name="lockfile-sync")
@click.option(
    "--pyproject",
    "pyproject_path",
    type=click.Path(path_type=Path, dir_okay=False),
    default=Path("pyproject.toml"),
    show_default=True,
    help="Path to pyproject.toml.",
)
@click.option(
    "--lockfile",
    "lockfile_path",
    type=click.Path(path_type=Path, dir_okay=False),
    default=Path("uv.lock"),
    show_default=True,
    help="Path to uv.lock.",
)
@click.option(
    "--format",
    "fmt",
    type=click.Choice(["table", "json"]),
    default="table",
    show_default=True,
)
def lockfile_sync(pyproject_path: Path, lockfile_path: Path, fmt: str) -> None:
    """Check whether uv.lock's recorded requirements match pyproject.toml.

    Catches editing a version constraint in pyproject.toml and forgetting to
    run `uv lock` — CI would otherwise install from the stale lock while the
    new constraint silently doesn't apply.
    """
    try:
        result = check_lockfile_sync(pyproject_path, lockfile_path)
    except FileNotFoundError as e:
        raise CollectionError(str(e)) from e

    if fmt == "json":
        click.echo(render_lockfile_sync_json(result))
    else:
        render_lockfile_sync_table(result)

    sys.exit(0 if result.in_sync else 1)
