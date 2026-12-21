"""The desktop app's file rules must match what each CLI command reads.

The app's folder summary (#642) lists which files a command will use. Its
extension lists live in ``gui/DjiEmbed.Gui/Services/file-rules.json`` so the
C# side never hard-codes them; this test pins that file to the CLI's own
constants, so adding an extension here without updating the app fails CI.
"""

import json
from collections.abc import Iterable
from pathlib import Path

import pytest

from dji_metadata_embedder import embedder, metadata_check, mp4_telemetry
from dji_metadata_embedder.core import validator
from dji_metadata_embedder.geo import flightmap, photomap

RULES_PATH = (
    Path(__file__).resolve().parents[1]
    / "gui"
    / "DjiEmbed.Gui"
    / "Services"
    / "file-rules.json"
)


def _suffixes(items: Iterable[str]) -> set[str]:
    """Normalise globs ("*.MP4"), suffixes (".SRT") and bare extensions
    ("jpg") to lower-case ".ext"."""
    out = set()
    for item in items:
        ext = item.removeprefix("*").lower()
        out.add(ext if ext.startswith(".") else "." + ext)
    return out


CLI_RULES = {
    "flight_logs": _suffixes(flightmap._SRT_PATTERNS),
    "photos": _suffixes(photomap._PHOTO_EXTS),
    "telemetry_videos": _suffixes(mp4_telemetry.VIDEO_SUFFIX_PREFERENCE),
    "proxy_videos": _suffixes(mp4_telemetry._PROXY_SUFFIXES),
    "embed_videos": _suffixes(embedder._VIDEO_EXTENSIONS),
    "check_media": _suffixes(metadata_check._MEDIA_GLOBS),
    "validate_videos": _suffixes(validator._VALIDATE_VIDEO_GLOBS),
    "validate_logs": _suffixes(validator._VALIDATE_SRT_SUFFIXES),
    # Not a suffix list: the GoPro full-res prefixes a GL proxy is matched
    # against (drop_proxy_duplicates), so the app drops the same proxies.
    "gopro_full_res_prefixes": {
        p.lower() for p in mp4_telemetry._GOPRO_FULL_RES_PREFIXES
    },
}


def _load_rules() -> dict[str, list[str]]:
    rules: dict[str, list[str]] = json.loads(RULES_PATH.read_text(encoding="utf-8"))
    return rules


@pytest.mark.parametrize("key", sorted(CLI_RULES))
def test_gui_file_rules_match_cli(key: str) -> None:
    rules = _load_rules()
    assert key in rules, f"{RULES_PATH} has no '{key}'"
    assert set(rules[key]) == CLI_RULES[key], (
        f"'{key}' in {RULES_PATH} no longer matches the CLI; update the JSON "
        "together with the CLI change so the desktop app lists the same files"
    )


def test_gui_file_rules_has_no_unknown_keys() -> None:
    assert set(_load_rules()) == set(CLI_RULES)
