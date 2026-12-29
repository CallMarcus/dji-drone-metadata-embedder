"""Decide how a build is published: as a normal release or as a preview.

Used by ``release-installer.yml`` and ``release-macos.yml``, so both follow the
same rules and end up on the same GitHub release.

A preview is a GitHub pre-release. It is numbered ``X.Y.90`` to ``X.Y.99`` on
top of the current ``X.Y.Z``: a plain number, because the builds and macOS
accept nothing else, and one that the app's update check still sees as older
than the next minor release. Its tag is ``preview-X.Y.90``, without the ``v``,
so it can't start a release, and the changelog generator doesn't take it for
the previous one.

Usage::

    python tools/release_channel.py 2.22.90 --preview true

Prints ``name=value`` lines for ``$GITHUB_OUTPUT``. For a normal release, the
preview-only values are empty, which leaves the release action's defaults alone.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = Path("src/dji_metadata_embedder/__init__.py")

# Patch numbers from here on belong to previews.
FIRST_PREVIEW_PATCH = 90

PREVIEW_NOTES = (
    "**This is a preview.** It lets you try the next version early, and it may "
    "have bugs. It installs over the normal app, not beside it. To go back, "
    "install the [latest release]"
    "(https://github.com/CallMarcus/dji-drone-metadata-embedder/releases/latest) "
    "again. Found a problem? Please [open an issue]"
    "(https://github.com/CallMarcus/dji-drone-metadata-embedder/issues)."
)


def _parse(version: str) -> tuple[int, int, int]:
    # Strict X.Y.Z: the version ends up in shell commands and file names.
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError(f"unexpected version: {version!r} (need X.Y.Z)")
    major, minor, patch = (int(part) for part in version.split("."))
    return major, minor, patch


def current_version(root: Path = PROJECT_ROOT) -> str:
    """The version in the source tree, before the build changes it."""
    text = (root / VERSION_FILE).read_text(encoding="utf-8")
    match = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    if match is None:
        raise ValueError(f"no version found in {VERSION_FILE}")
    return match.group(1)


def release_channel(version: str, *, preview: bool, current: str) -> dict[str, str]:
    """The release settings for ``version``; ``ValueError`` if it doesn't fit."""
    major, minor, patch = _parse(version)
    if not preview:
        # Catches a forgotten preview tick, which would otherwise offer the
        # preview to everyone as the latest release.
        if patch >= FIRST_PREVIEW_PATCH:
            raise ValueError(
                f"{version} is a preview number: turn on the preview option"
            )
        return {
            "version": version,
            "tag": f"v{version}",
            "title": f"v{version}",
            "prerelease": "",
            "notes": "",
        }
    current_major, current_minor, _ = _parse(current)
    if (major, minor) != (current_major, current_minor) or not (
        FIRST_PREVIEW_PATCH <= patch <= 99
    ):
        prefix = f"{current_major}.{current_minor}"
        raise ValueError(
            f"{version} can't be a preview: the current version is {current}, so "
            f"use {prefix}.{FIRST_PREVIEW_PATCH} to {prefix}.99"
        )
    return {
        "version": version,
        "tag": f"preview-{version}",
        "title": f"Preview {version}",
        "prerelease": "true",
        "notes": PREVIEW_NOTES,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Choose the release channel")
    parser.add_argument("version")
    # A value, not a flag: the workflows pass their input as it is, and it is
    # empty when the build wasn't started by hand.
    parser.add_argument("--preview", choices=["true", "false", ""], default="")
    args = parser.parse_args(argv)
    try:
        settings = release_channel(
            args.version, preview=args.preview == "true", current=current_version()
        )
    except ValueError as exc:
        print(f"::error::{exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    for name, value in settings.items():
        print(f"{name}={value}")


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    main()
