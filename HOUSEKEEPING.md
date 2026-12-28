# Repository Housekeeping

**Last refreshed:** 2026-12-28
**Current state:** v2.22.0, production-ready

What lives where in this repository, and how to keep it tidy. The rules for
making changes are in [`AGENTS.md`](AGENTS.md).

## Layout

### Root directory

Only two scripts belong here, because people run them directly:

| File | Purpose |
|------|---------|
| `process_drone_footage.bat` | Windows double-click wrapper around `dji-embed embed` |
| `process_drone_footage.sh` | macOS/Linux shell wrapper around `dji-embed embed` |

Put any other script in `tools/` (build, release and user tools) or `scripts/`
(repository upkeep).

### Tests

- `tests/`: the pytest suite, run on every change. `tests/browser/` drives the
  generated maps in headless Chromium.
- `gui/DjiEmbed.Gui.Tests/`: the desktop app's tests.
- `validation_tests/`: end-to-end checks that need FFmpeg, ExifTool and real
  footage. `docs/ci_baseline.md` says what to expect without them.

### `tools/`

Check `.github/workflows/`, `docs/` and `tests/` before you move or remove any
of these.

| File | Purpose |
|------|---------|
| `bootstrap.ps1` | One-line Windows install. Users run it straight from `master`, so a merged change is live at once |
| `mtp-copy.ps1` | Copies flight records off a DJI remote controller over USB |
| `diagnostic_script.py` | Checks a user's setup |
| `sync_version.py` | Keeps the version number the same in every file that states it |
| `build_exe.py`, `test_exe.py` | Build the standalone command line and check that it runs |
| `build_installer_local.ps1` | Fallback for building the Windows installer outside CI |
| `macos_bundle.py` | Assembles the macOS app |
| `make_app_icon.py` | Generates the app icons |

### Kept out of the repository

`.gitignore` covers design specs and plans (`docs/superpowers/`), `CLAUDE.md`,
and real footage and telemetry. Only small, cleared fixtures under `samples/`
and `examples/` are committed.

## Regular upkeep

### Branches

- Name branches as `AGENTS.md` describes.
- Delete a branch once its pull request is merged. GitHub can do this for you:
  Settings > General > "Automatically delete head branches".
- `scripts/delete-stale-branches.sh` and its `.ps1` version pick branches **by
  name only**. They don't check whether a branch is merged, so read the dry run
  and compare it with the open pull requests before you delete anything.

### Documentation

- `docs/development_roadmap.md`: update it when something ships, or when an
  issue it lists is closed.
- `docs/external-tool-versions.md`: update it when an FFmpeg or ExifTool pin
  changes.
- `docs/ci_baseline.md`: update it when the checks or their expected results
  change.
- `CHANGELOG.md`: see `docs/CHANGELOG_AUTOMATION.md`.

`tools/sync_version.py` updates the version number in this file, the roadmap
and the tool versions page. It doesn't touch the dates or the text around them.

### Checklist

1. Run `git fetch --all --prune` and look through `git branch -r` for branches
   whose pull request is merged or closed.
2. Look at the root directory. Move or delete anything users don't run
   directly.
3. Check that every issue the roadmap lists as open is still open.
4. Compare `docs/external-tool-versions.md` with the pins it names.
5. Run the checks in `AGENTS.md`.

## History

This file began in August 2025 as a clean-up plan for 132 branches and several
ad-hoc release scripts. That work was finished in early 2026, and the original
plan is in this file's git history.
