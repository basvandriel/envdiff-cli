from __future__ import annotations

import json

from rich.console import Console
from rich.table import Table

from .differ import DiffResult
from .lockfile_sync import LockfileSyncResult

_CHANGE_STYLE = {"added": "green", "removed": "red", "changed": "yellow"}


def render_table(result: DiffResult, old_label: str, new_label: str) -> None:
    console = Console()

    if not result.has_drift:
        console.print("[green]No drift detected.[/green]")
        return

    table = Table(title=f"envdiff: {old_label} -> {new_label}")
    table.add_column("Package")
    table.add_column("Ecosystem")
    table.add_column(old_label)
    table.add_column(new_label)
    table.add_column("Change")

    for d in sorted(result.packages, key=lambda x: x.name.lower()):
        label = f"{d.change} ({d.bump})" if d.bump and d.bump != "unknown" else d.change
        style = _CHANGE_STYLE.get(d.change)
        cell = f"[{style}]{label}[/{style}]" if style else label
        table.add_row(d.name, d.ecosystem, d.old_version or "-", d.new_version or "-", cell)

    for d in result.env_var_diffs:
        style = _CHANGE_STYLE.get(d.change)
        cell = f"[{style}]{d.change}[/{style}]" if style else d.change
        table.add_row(f"env:{d.name}", "env", d.old_value or "-", d.new_value or "-", cell)

    if result.python_version_changed:
        table.add_row("Python", "runtime", result.old_python_version, result.new_python_version, "differs")

    if result.platform_changed:
        table.add_row("Platform", "runtime", result.old_platform, result.new_platform, "differs")

    console.print(table)


def render_json(result: DiffResult) -> str:
    payload = {
        "has_drift": result.has_drift,
        "python_version_changed": result.python_version_changed,
        "old_python_version": result.old_python_version,
        "new_python_version": result.new_python_version,
        "platform_changed": result.platform_changed,
        "old_platform": result.old_platform,
        "new_platform": result.new_platform,
        "packages": [
            {
                "name": d.name,
                "ecosystem": d.ecosystem,
                "old_version": d.old_version,
                "new_version": d.new_version,
                "change": d.change,
                "bump": d.bump,
            }
            for d in result.packages
        ],
        "env_var_diffs": [
            {
                "name": d.name,
                "old_value": d.old_value,
                "new_value": d.new_value,
                "change": d.change,
            }
            for d in result.env_var_diffs
        ],
    }
    return json.dumps(payload, indent=2)


def render_lockfile_sync_table(result: LockfileSyncResult) -> None:
    console = Console()

    if result.in_sync:
        console.print("[green]pyproject.toml and uv.lock are in sync.[/green]")
        return

    table = Table(title="envdiff: lockfile-sync")
    table.add_column("Package")
    table.add_column("pyproject.toml")
    table.add_column("uv.lock")
    table.add_column("Issue")

    for d in result.missing_from_lockfile:
        table.add_row(d.name, d.pyproject_specifier or "-", "-", "[yellow]not locked[/yellow]")
    for d in result.missing_from_pyproject:
        table.add_row(d.name, "-", d.lockfile_specifier or "-", "[yellow]stale in lock[/yellow]")
    for d in result.changed:
        table.add_row(
            d.name,
            d.pyproject_specifier or "-",
            d.lockfile_specifier or "-",
            "[yellow]specifier differs[/yellow]",
        )

    console.print(table)
    console.print("[yellow]Run `uv lock` to resync.[/yellow]")


def render_lockfile_sync_json(result: LockfileSyncResult) -> str:
    def _serialize(items):
        return [
            {
                "name": d.name,
                "pyproject_specifier": d.pyproject_specifier,
                "lockfile_specifier": d.lockfile_specifier,
            }
            for d in items
        ]

    payload = {
        "in_sync": result.in_sync,
        "missing_from_lockfile": _serialize(result.missing_from_lockfile),
        "missing_from_pyproject": _serialize(result.missing_from_pyproject),
        "changed": _serialize(result.changed),
    }
    return json.dumps(payload, indent=2)
