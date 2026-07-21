The problem is that for CI/CD pipelines you get alot of 'envirnoment drift'. This can turn into flaky tests or alot of digging what is actually wrong. Often, dependencies are often not defined clearly.

## What envdiff does

`envdiff` snapshots dependency state and diffs it, so drift shows up as a
readable report and a CI-gateable exit code instead of a mystery test
failure.

```
envdiff snapshot [--label NAME] [-o FILE] [--include-env] [--env-allow NAMES]
envdiff diff OLD NEW [--format table|json]
envdiff check [--baseline lockfile|FILE|syft:TARGET] [--fail-on any|major|minor|patch]
envdiff lockfile-sync [--pyproject FILE] [--lockfile FILE]
```

`OLD`/`NEW`/`--baseline` accept:
- a snapshot JSON file (from `envdiff snapshot`)
- `env` — capture the live environment
- `lockfile` — parse `./uv.lock` directly (fast, no external tools)
- `syft:<target>` — scan a directory, file, or image via [syft](https://github.com/anchore/syft) (`syft` must be on `PATH`); works for any ecosystem syft supports (npm, cargo, gem, go, apt/dpkg/rpm, ...), not just Python

Exit codes: `0` no drift, `1` drift detected, `2` usage/collection error (missing file, `syft` not installed, etc.) — safe to use `envdiff check` directly as a CI gate step.

## What gets compared

- **Package versions** — installed vs. locked/baseline, with added/removed/changed and semver bump classification (major/minor/patch).
- **`pyproject.toml` ↔ `uv.lock` sync** (`lockfile-sync`) — catches editing a version constraint without re-running `uv lock`.
- **Python version and platform** (OS/arch).
- **Environment variables** — opt-in only (`--include-env`), redacted by name pattern (`SECRET`/`TOKEN`/`PASSWORD`/`KEY`/`CREDENTIAL`) even when included, since snapshots are meant to be shareable CI artifacts.

Not covered, by design: arbitrary system config (locale, timezone, DNS, ulimits, `/etc/*`). That space is open-ended enough that we'd rather add a specific collector when something in it has actually caused pain, instead of guessing at what to watch.

## Known limitations of the `syft:` source

Validated empirically, not assumed:

- **Environment markers**: syft's `uv.lock` cataloger records each dependency edge's PEP 508 marker (e.g. `sys_platform == 'win32'`) as raw text but never evaluates it — scanning `uv.lock` directly would report every locked package unconditionally, including ones inactive on the current platform. `envdiff` re-applies marker evaluation on top of syft's output for uv.lock specifically (see `syft_collector.py`); this hasn't been verified for other ecosystems' equivalent (npm `optionalDependencies`, Cargo `target`-specific deps, ...).
- **Dev-dependencies are invisible to syft.** `uv.lock` stores a project's `dev` dependency group in a separate `[package.dev-dependencies]` table. Syft's cataloger doesn't expose this at all (not even as raw metadata, unlike the marker case) — there is no way to recover it from syft's JSON output. A project with a `dev` group will always show those packages as false-positive "removed" drift when comparing a real environment against `syft:uv.lock`. The native `lockfile`/`uv.lock` path (`snapshot.py`) does not have this problem, since it reads `[package.dev-dependencies]` directly from the TOML — use it instead of `syft:uv.lock` when dev-dependencies matter.
- **No specifier data at all.** Syft's data model only carries resolved versions, never declared constraint strings (`>=8.4.2`). This is why `lockfile-sync` is implemented as its own direct TOML parser rather than built on syft, and why an npm/Cargo/etc. equivalent of `lockfile-sync` would need the same from-scratch treatment — it isn't something syft adoption buys for free.
- **Can't tell an `editable` root from a `virtual` one.** A uv project with a real `[build-system]` (`source = { editable = "." }`) gets pip-installed into its own venv; `uv init`'s default app template (`source = { virtual = "." }`) never does. Only the former should ever be expected as "installed". Syft's JSON reports `metadata.index == "."` identically for both, so this is unrecoverable from its output. `envdiff` defaults to treating the root as *not* installed when using `syft:uv.lock`, since that matches the more common non-packaged `uv init` case — the tradeoff is a genuinely packaged project will show a false "added" for its own root package via `syft:uv.lock`. The native `lockfile` source reads the TOML directly and gets this right in both cases.

**Overall pattern**: syft is unconditionally solid for enumerating what's *actually installed*, in any ecosystem it supports. For what a lockfile *declares should be there*, it's shallower than a dedicated parser — four separate gaps found for `uv.lock` alone. Prefer `syft:` freely for the installed side of a comparison; prefer the native `lockfile` source over `syft:uv.lock` for the declared side when precision matters.

## Requirements

- Python >= 3.13
- [`syft`](https://github.com/anchore/syft) on `PATH`, only if you use a `syft:` source (e.g. `brew install syft`)

## Testing

- `uv run pytest` — unit + CLI tests. Syft-backed tests auto-skip if `syft` isn't on `PATH`.
- `scripts/showcase-python.sh` — builds several real `uv`-managed Python projects at runtime (clean, package drift, lockfile-sync drift, syft-backed check) and asserts `envdiff` produces the right exit code for each. Requires `envdiff` on `PATH` as a standalone command (not `uv run envdiff`), since it's meant to catch bugs that only show up when envdiff runs against a project other than itself — which is how `.github/workflows/ci.yml`'s `showcase-python` job runs it.
