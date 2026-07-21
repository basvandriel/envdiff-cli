# envdiff

[![CI](https://github.com/basvandriel/envdiff-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/basvandriel/envdiff-cli/actions/workflows/ci.yml)

**Environment drift, caught before it becomes a flaky test or a 2am incident.**

`envdiff` snapshots dependency state — installed packages, lockfiles, runtime
version, platform, even opt-in environment variables — and diffs two
snapshots against each other. Drift shows up as a readable report and a
CI-gateable exit code, instead of a mystery failure someone has to dig into
by hand.

## Motivation

CI/CD pipelines accumulate "environment drift": the gap between what a
project *declares* it depends on and what's *actually* installed wherever
it runs. A dependency gets bumped locally but the lockfile never gets
regenerated. A CI runner resolves a floating version differently than a
laptop did yesterday. A deploy environment quietly diverges from the one
that was tested. None of this shows up as an error — it shows up as a test
that's flaky for no visible reason, or a production bug that "works on my
machine."

The dependencies causing this are often not pinned or verified clearly
enough for anyone to notice before it costs debugging time. `envdiff`
doesn't try to prevent drift (that's what hermetic builds and lockfiles are
for) — it makes drift *visible and gateable*, so it's caught at a CI step
instead of during an incident retro.

## What envdiff does

```
envdiff snapshot [--label NAME] [-o FILE] [--include-env] [--env-allow NAMES]
envdiff diff OLD NEW [--format table|json]
envdiff check [--expected lockfile|FILE|syft:TARGET] [--actual env|FILE|syft:TARGET] [--fail-on any|major|minor|patch]
envdiff lockfile-sync [--pyproject FILE] [--lockfile FILE]
```

`OLD`/`NEW`/`--expected`/`--actual` accept:
- a snapshot JSON file (from `envdiff snapshot`)
- `env` — capture the live environment (default for `--actual`; only makes sense for a Python project)
- `lockfile` — parse `./uv.lock` directly (fast, no external tools)
- `syft:<target>` — scan a directory, file, or image via [syft](https://github.com/anchore/syft) (`syft` must be on `PATH`); works for any ecosystem syft supports (npm, cargo, gem, go, apt/dpkg/rpm, ...), not just Python

Exit codes: `0` no drift, `1` drift detected, `2` usage/collection error
(missing file, `syft` not installed, etc.) — safe to use `envdiff check`
directly as a CI gate step.

## Installation

Not published to a package index yet. Install straight from the repo with `uv`:

```bash
uv tool install git+https://github.com/basvandriel/envdiff-cli
```

Or, working inside a checkout:

```bash
git clone https://github.com/basvandriel/envdiff-cli
cd envdiff-cli && uv sync
uv run envdiff --help
```

## Usage guide

### Everyday commands

```bash
# Take a labeled snapshot of the current environment
envdiff snapshot --label local -o local.json

# Compare two snapshots (or 'env'/'lockfile'/'syft:target' as shorthand sources)
envdiff diff local.json ci.json
envdiff diff env lockfile

# Does pyproject.toml still agree with what uv.lock actually recorded?
envdiff lockfile-sync
```

### Comparing expected vs. actual in CI

The core CI use case is: **"expected" is what the project declares (a
lockfile, or a snapshot taken earlier), "actual" is what's really there
right now.** `envdiff check` is built to gate a pipeline step on the
difference.

**1. Single job — is this environment what the lockfile says it should be?**

```yaml
# .github/workflows/ci.yml
jobs:
  drift-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: curl -LsSf https://astral.sh/uv/install.sh | sh
      - run: uv sync

      # expected: pyproject.toml's constraints == what uv.lock resolved
      - name: Verify lockfile is in sync with pyproject.toml
        run: uv run envdiff lockfile-sync

      # expected: uv.lock's resolved versions == what's actually installed
      - name: Verify installed environment matches the lockfile
        run: uv run envdiff check --expected lockfile --fail-on any
```

Both steps fail the job (non-zero exit) the moment either kind of drift
shows up, with the diff table printed right there in the CI log.

**2. Across stages — did the deploy environment drift from the one that was built and tested?**

This is the "expected vs. actual across pipeline stages" case from the
original problem: capture the *expected* environment once, hand it forward
as a build artifact, and diff the *actual* environment against it later —
catching drift between build and deploy, not just within one job.

```yaml
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: uv sync
      - name: Record the expected environment
        run: uv run envdiff snapshot --label expected -o expected.json
      - uses: actions/upload-artifact@v4
        with:
          name: expected-env
          path: expected.json

  deploy:
    needs: build
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: uv sync
      - uses: actions/download-artifact@v4
        with:
          name: expected-env
      - name: Fail if the deploy environment drifted from what was built
        run: uv run envdiff check --expected expected.json --fail-on major
```

**3. Non-Python projects (npm, Cargo, ...) — both sides have to be `syft:`.**

`check` has two sides: `--expected` and `--actual`. `--actual`
defaults to `env`, which uses the native Python collector — correct for a
Python project, but meaningless for an npm or Cargo one, since it would
silently diff against whatever unrelated Python happens to be on the
runner instead of the project you're actually checking. For a non-Python
project, point `--actual` at a `syft:` source too:

```yaml
# npm project
steps:
  - uses: actions/checkout@v4
  - run: npm ci
  - name: Verify installed node_modules matches package-lock.json
    run: envdiff check --expected syft:package-lock.json --actual syft:.
```

```yaml
# Cargo project — no per-project "installed" state to check against, so
# compare today's Cargo.lock against a saved expected state instead (same
# artifact-passing pattern as example 2)
steps:
  - uses: actions/checkout@v4
  - uses: actions/download-artifact@v4
    with:
      name: expected-cargo-lock
  - name: Fail if Cargo.lock drifted from the saved expected state
    run: envdiff check --expected syft:expected/Cargo.lock --actual syft:.
```

Verified against real `npm install`/`cargo add` projects, not just
described — see `scripts/showcase-node.sh` and `scripts/showcase-rust.sh`.

## What gets compared

- **Package versions** — installed vs. locked/expected, with added/removed/changed and semver bump classification (major/minor/patch).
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

## Language support beyond Python

`syft:` sources are genuinely multi-language, verified (not assumed) against real npm and Cargo projects, not just Python:

- **Node/npm**: `syft:<dir>` scans real, `npm install`-ed `node_modules` directly (no lockfile required) *and* `package-lock.json`. One gap found and fixed: syft's default "directory" scan profile doesn't include `javascript-package-cataloger` (the one that reads actually-installed `node_modules/*`) — it's tagged `image, installed`, not `directory`, unlike Python's `python-installed-package-cataloger` which is tagged `directory` and works out of the box. `envdiff` explicitly requests it (`syft_collector.py`) so installed-vs-locked drift works the same way it does for Python.
- **Rust/Cargo**: `syft:<dir>` reads `Cargo.lock` cleanly with no code changes needed. Rust has no per-project "installed" directory analogous to a venv or `node_modules` (crates compile from a global registry cache) — so the meaningful comparison is `Cargo.lock` across two points in time (e.g. a saved expected state vs. today), not installed-vs-locked.
- Neither gets the Python-specific glue (PEP 508 marker evaluation, dev-dependency handling) — that logic is `uv.lock`-specific by construction. An npm/Cargo equivalent of those Python-only fixes hasn't been needed yet because neither showcase has hit the same failure mode.

## Requirements

- Python >= 3.13
- [`syft`](https://github.com/anchore/syft) on `PATH`, only if you use a `syft:` source (e.g. `brew install syft`)

## Testing

- `uv run pytest` — unit + CLI tests. Syft-backed tests auto-skip if `syft` isn't on `PATH`; one Node-specific regression test also skips if `npm` isn't on `PATH`.
- `scripts/showcase-{python,node,rust}.sh` — each builds real projects at runtime with the language's own tooling (`uv`, `npm`, `cargo` — no canned fixtures) and asserts `envdiff` produces the right result for a clean case and a drift case. They're meant to catch bugs that only show up when envdiff runs against a project *other than itself*, which unit tests can't (see the venv-detection and editable-vs-virtual-root fixes in git history — both were found this way). Each requires `envdiff` on `PATH` as a standalone command (not `uv run envdiff`). Run via the `showcase` matrix job (python/node/rust) in `.github/workflows/ci.yml`.
