# CI Baseline: What a Healthy Checkout Looks Like

_Last verified: 2026-12-28 on Linux with Python 3.13 (v2.22.0)._

Run these checks before you start work, so you can tell a problem you caused
from one that was already there.

## The checks

```bash
uv sync --extra dev
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest -q
```

| Check | Expected result |
|-------|-----------------|
| `ruff check` | `All checks passed!` |
| `ruff format --check` | `N files already formatted` |
| `mypy` | `Success: no issues found` |
| `pytest` | No failures. On 2026-12-28: 1856 passed, 17 skipped, in about 30 seconds |

The number of tests grows, so look for "no failures" rather than an exact count.

If you changed `gui/`, also run the desktop app's tests. They need the .NET 10
SDK:

```bash
dotnet test gui/DjiEmbed.Gui.sln
```

To run the browser tests of the generated maps:

```bash
uv sync --extra dev --extra browser
uv run playwright install chromium
uv run pytest tests/browser -v
```

## Skipped tests are normal

`pytest` ends with a list of skipped tests and the reason for each. The usual
reasons are:

- ExifTool isn't installed. `dji-embed doctor --install exiftool` fixes that.
- FFmpeg isn't installed.
- The browser extra or Chromium isn't installed.
- The test needs Windows, network access or real footage.

## The validation suite is out of date

`validation_tests/run_all_tests.py` predates the current checks, and it reports
**0 of 5 categories passing** even with FFmpeg and ExifTool installed. It still
looks for Python packages the project no longer uses (`piexif` and
`ffmpeg-python`), and for footage in a fixed Windows folder. Don't read those
failures as a problem with your change, and don't use the suite as a release
check until it has been updated.

## What CI checks

Every pull request runs `.github/workflows/ci.yml`:

| Job | What it runs |
|-----|--------------|
| `build` | `ruff`, `mypy`, `pytest`, a package build and command-line smoke tests, on Linux with Python 3.11, 3.12 and 3.14 and on Windows with Python 3.12 |
| `browser` | The generated maps in headless Chromium. It passes straight away when a change can't affect them |
| `gui`, `gui-windows` | The desktop app's tests on Linux and on Windows |

The release workflows are described in the [release process](RELEASE.md).

## Keeping this page current

Update the date and the counts when you change the checks, the dependencies or
what a clean run looks like.
