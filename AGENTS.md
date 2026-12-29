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
(Python 3.12), plus the browser tests and the GUI test suite on Linux and
Windows. All of them must pass before a pull request is merged.

**If you touched the generated maps** (HTML or JavaScript in `geo/`), also run
the browser tests. Plain `pytest` skips them when Playwright isn't installed:

```bash
uv sync --extra dev --extra browser
uv run playwright install chromium
uv run pytest tests/browser -v
```

**If you touched `gui/`**, also run `dotnet test gui/DjiEmbed.Gui.sln`.

**Read the list of skipped tests** at the end of a `pytest` run. Without
ExifTool and FFmpeg, the photo map and embedding tests that need them are
skipped, but CI runs them. `uv run dji-embed doctor --install exiftool` installs
ExifTool; FFmpeg you install yourself. `docs/ci_baseline.md` shows what a healthy
checkout looks like.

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

1. **Get a sample without real positions.** One or two blocks from the middle
   of an SRT are enough. Before anyone posts them, every digit after the decimal
   point in the coordinates becomes 0, in `GPS(...)`, `HOME(...)` and anywhere
   else they appear: `GPS(39.906217,116.391305,69.800)` becomes
   `GPS(39.000000,116.000000,69.800)`. The rest stays as it is, because the
   layout matters. Never ask for a whole SRT in public: it holds the exact flight
   path and often the pilot's home.
2. **Extend the shared position parsers in `utilities.py`**, with the regex
   documented: `parse_bracket_position` for `[latitude: ...]` layouts,
   `parse_paren_position` for `GPS(...)` layouts. `embed`, the maps, `convert`,
   `verify-sun` and `validate` all build on them, so don't add a position regex
   to one command. `docs/SRT_FORMATS.md` explains where to connect a completely
   new layout.
3. **Check what the numbers mean** against the whole cue, not just the first
   match:
   - *Coordinate order.* Some models write the longitude first. A number past
     ±90 can only be a longitude; otherwise the layout decides, in
     `order_position`.
   - *The third number in `GPS(...)`.* On some models it is the satellite count,
     not an altitude.
   - *Altitude reference.* Keep height above takeoff (`rel_alt`) apart from
     height above sea level (`abs_alt`), and leave a missing one as `None`.
4. **Make `--redact` cover it.** If the layout writes the position in a new way,
   add it to `redact_telemetry_text` and to `tests/test_redact_telemetry_text.py`.
   Otherwise `embed --redact` leaves exact positions in the video's telemetry
   track.
5. **Add a fixture** under `samples/<model>/` with made-up positions in the real
   layout, and tests that cover `embed`, a map and `convert`.
6. **Update the docs:** a row in the model table in `docs/SRT_FORMATS.md` and the
   model's name in the README's "Supported drones" paragraph.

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
