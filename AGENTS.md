# AGENTS.md — guidance for AI coding agents and new contributors

> **Purpose:** This file is the starting point for anyone — human or AI
> assistant — making changes to this repository. It describes how the project
> is built, tested, and released, and the conventions changes must follow.
> It is a **living document**: keep it accurate when workflows change, and
> keep it **generic** — no maintainer-specific setup, credentials, private
> context, or environment details belong here.

## What this project is

**dji-drone-metadata-embedder** processes DJI drone footage locally:
it embeds SRT telemetry into MP4 videos (via FFmpeg, no re-encoding),
converts telemetry to GPX/CSV/GeoJSON/KML/CoT/HTML, and maps flights and
GPS-tagged photos as interactive HTML maps. Two front doors share one
engine: the `dji-embed` CLI (Python) and a Windows and macOS desktop app
(`gui/`, Avalonia/.NET) that shells out to the CLI over a JSONL contract.
Everything runs on the user's machine; nothing is uploaded anywhere.

## Repository map

```
src/dji_metadata_embedder/   Python package (CLI entry point: dji-embed)
├── cli.py                   Click commands
├── embedder.py              SRT→MP4 metadata embedding + SRT parsers
├── geo/                     photomap/flightmap/exports (one module per format)
├── core/                    processing pipeline, SRT validation
└── utils/                   ExifTool resolution + pinned provisioning
gui/                         Avalonia desktop app + headless xunit.v3 tests
tests/                       unit tests (pytest) — fast, run on every change
validation_tests/            E2E tests
samples/                     golden fixtures per DJI model
docs/                        user + developer docs (MkDocs)
tools/, scripts/             build/release/maintenance helpers
installer/                   Inno Setup script for the Windows installer
.github/workflows/           CI + tag-driven release automation
```

## Development setup

```bash
uv sync --extra dev            # install project + dev tools into .venv
uv run pytest -q               # unit tests
uv run dji-embed doctor        # verify the tool runs and finds dependencies
```

The GUI needs the .NET SDK (version per `gui/*/[*.csproj]` TargetFramework):

```bash
dotnet test gui/DjiEmbed.Gui.sln
```

## Before every commit — all four must pass

```bash
uv run pytest -q
uv run ruff check .
uv run ruff format --check .   # or `uv run ruff format .` to apply
uv run mypy
```

CI enforces all four on Linux (Python 3.11, 3.12 and 3.14) and Windows
(Python 3.12), plus the GUI test suite on Linux and Windows. If you touched `gui/`, also run
`dotnet test gui/DjiEmbed.Gui.sln`.

## Conventions

- **Tests first.** Every behavior change ships with a test in `tests/` (or
  `gui/DjiEmbed.Gui.Tests/`). Use the golden fixtures in `samples/` for
  parser work.
- **Conventional Commits** (`feat:`, `fix:`, `docs:`, `ci:`, `test:`,
  `chore:`, `refactor:`) — the changelog is generated from them.
- **Branch names:** `feat/issue-<N>-<slug>`, `fix/issue-<N>-<slug>`,
  `docs/<slug>`, `ci/<slug>`, `chore/<slug>`.
- **PRs:** one issue/feature per PR, conventional-commit title, reference
  the issue (`Closes #N`).
- **Style:** PEP 8 via ruff, formatted by `ruff format` (black-compatible,
  88 columns), type hints on new functions, comment every non-obvious
  regex. The rule set is ruff's default plus the E/F rules
  listed in `pyproject.toml`; a `noqa` always carries the reason on the
  same line (`# noqa: BLE001  # why`), never a bare code.

## Invariants — do not break these

- **No re-encoding.** Embedding must never transcode video.
- **Users' files are never modified.** Outputs are new files; originals
  (including their EXIF) stay untouched.
- **stdout is a contract.** Under `--progress jsonl`
  (see `docs/PROGRESS_JSONL.md`), stdout carries only JSONL events; all
  logging goes to stderr. The desktop app depends on this.
- **Pinned tooling.** ExifTool is provisioned at a pinned, checksum-verified
  version (`utils/provision.py`); the installer pins FFmpeg the same way.
  Bumps change the pin *and* the checksums, nothing else.
- **Privacy features are load-bearing.** `--redact`, `--popup-fields`, and
  friends exist so shared outputs disclose only what the user chose. Don't
  weaken them for convenience.
- **Never commit real footage or GPS-bearing media.** Test media lives in
  `samples/` as small, synthetic, or explicitly cleared fixtures.
- **Don't bump version numbers.** Versions are synchronized by
  `tools/sync_version.py` and driven by release tags; release automation is
  maintainer-run (see `docs/RELEASE.md`).

## When you change user-facing behavior, update the docs

| Change | Update |
| --- | --- |
| New CLI command/option | `docs/cli-reference.md` + `docs/user_guide.md` |
| New DJI model support | `docs/SRT_FORMATS.md` model table + the model name in `README.md` |
| Mapping/geo features | `docs/geospatial.md` |
| Common problem solved | `docs/troubleshooting.md` |
| Anything an end-user's AI should know | `HELP.md` |

The README is a short landing page for drone hobbyists, not a reference.
Keep option tables, format details, and long notes in `docs/`; add to the
README only a new row in its "Which command do I need?" table, a one-line
feature bullet, or a model name. Link from it to the docs site
(`https://callmarcus.github.io/dji-drone-metadata-embedder/...`) rather than
to `docs/*.md`, because PyPI renders the README and can't resolve relative
links.

## Adding support for a new DJI model

1. Get sample SRT (and ideally MP4) files.
2. Add a parser pattern in `embedder.py` with the regex documented.
3. Add fixtures under `samples/<model>/` and tests against them.
4. Add a row to the model table in `docs/SRT_FORMATS.md` and the model's
   name to the README's "Supported drones" paragraph.

## Desktop app: how it works and what to keep

No design spec is binding for the desktop app. The
[GUI 2.0 design of 2026-07-18](https://github.com/CallMarcus/dji-drone-metadata-embedder/blob/e51ab2a/docs/superpowers/specs/2026-07-18-gui-full-workspace-design.md)
is history: it explains why the app became a single window, but the layout has
moved on since. For what the app does today, read `docs/desktop-app.md` and the
code. The current redesign is discussed in
[#642](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/642).

**Layout today**

- One window. The top bar holds the source button (recent folders and the
  folder and file pickers), the mode tabs and the Tools button. Below it, the
  selected mode's options and Run button are on the left, and the folder
  summary, progress and results are on the right.
- Six modes: Flight map, Photo map, Embed, Convert, Verify and 360° views.
  They are defined in `gui/DjiEmbed.Gui/ViewModels/WorkspaceMode.cs`.
- Setup is not a mode. The Tools button shows whether FFmpeg and ExifTool were
  found, installs ExifTool and opens the full `doctor` report.
- Every mode takes a folder. Convert and Verify also take a single file. The
  accepted file types are in `gui/DjiEmbed.Gui/Services/file-rules.json`,
  and `tests/test_gui_file_rules_contract.py` checks that they match the CLI.
  If the CLI's file types change, change that file too.

**Keep these when you change it**

- **Thin front end.** The app runs the bundled CLI and reads its
  `--progress jsonl` output. Don't reimplement CLI logic in C#. The CLI stays
  fully supported and documented in its own right.
- **Few options.** Each mode shows a small, curated set, with less common ones
  under *Advanced*. Rare flags stay CLI-only. The strip by the Run button
  always shows the exact command.
- **The WebView is only for the preview pane.** Without a usable WebView,
  results open in the user's browser.
- **Nothing drawn over the WebView.** On Windows an in-window overlay is hidden
  behind it. Use a popup such as a `Flyout`, which gets its own native window.
- **Little stored state.** There is no settings dialog. `state.json` holds
  recent folders, window bounds and the time of the last update check.
- **Light and dark.** The app follows the system theme, so check a visual
  change in both.
