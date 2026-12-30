"""Shared ExifTool executable resolver.

A single place to resolve the ExifTool binary so every call site (MP4 timed
metadata, the photomap scan, and any future consumer) agrees on the same
semantics: ``DJIEMBED_EXIFTOOL_PATH`` when it points at a real file, else the
copy provisioned by ``dji-embed doctor --install exiftool``, else ``exiftool``
on ``PATH``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from .provision import provisioned_exiftool


def exiftool_exe() -> str:
    """Resolve the ExifTool executable (env override → provisioned → PATH)."""
    env = os.environ.get("DJIEMBED_EXIFTOOL_PATH")
    if env and Path(env).exists():
        return env
    provisioned = provisioned_exiftool()
    if provisioned is not None:
        return str(provisioned)
    return "exiftool"


def exiftool_available() -> bool:
    """True when :func:`exiftool_exe` resolves to something that exists.

    The resolver falls back to the bare name ``exiftool``, which only works
    when it is on PATH; callers that want to fail fast with the install hint
    (rather than once per file) check this first.
    """
    exe = exiftool_exe()
    if os.sep in exe or (os.altsep and os.altsep in exe):
        return Path(exe).exists()
    return shutil.which(exe) is not None


def exiftool_source() -> str:
    """How :func:`exiftool_exe` resolved: ``env``, ``provisioned``, or ``PATH``."""
    env = os.environ.get("DJIEMBED_EXIFTOOL_PATH")
    if env and Path(env).exists():
        return "env"
    if provisioned_exiftool() is not None:
        return "provisioned"
    return "PATH"


def exiftool_version(exe: str | None = None) -> str | None:
    """``-ver`` output of the resolved (or given) ExifTool, or ``None``."""
    try:
        proc = subprocess.run(
            [exe or exiftool_exe(), "-ver"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return proc.stdout.strip() or None


# Minimum ExifTool release that decodes DJI djmd/dbgi timed metadata at all.
EXIFTOOL_BASELINE = "13.05"

# Per-model floors: schema key (matched against probe()'s pb_file string)
# -> (human model name, minimum ExifTool release that decodes it).
EXIFTOOL_FLOORS: dict[str, tuple[str, str]] = {
    "dvtm_dji_neo.proto": ("Neo", "13.35"),
    "dvtm_Air3s.proto": ("Air 3S", "13.39"),
    "dvtm_Mini5Pro.proto": ("Mini 5 Pro", "13.52"),
    # Verified on real footage at the 13.59 pin (2026-08-26); the gimbal block
    # comes from dji-embed's bundled ExifTool config, not ExifTool itself.
    "dvtm_Mavic4.proto": ("Mavic 4 Pro", "13.59"),
    # Verified on real footage at 13.60 and 13.69 (2026-12-16, identical
    # samples): GPS and altitude only, no gimbal block is decoded (#635).
    "dvtm_NEO2.proto": ("Neo 2", "13.60"),
    # Added in 13.60 according to its DJI.pm; not checked on real footage.
    "dvtm_Lito_X1.proto": ("Lito X1", "13.60"),
    "dvtm_wm260.proto": ("Mavic 3 Cine", "13.60"),
}

_INSTALL_HINT = "run: dji-embed doctor --install exiftool"


def version_key(ver: str) -> tuple[int, int]:
    """Sort key for ExifTool ``MAJOR.MINOR`` versions ("13.5" sorts below "13.39")."""
    major, _, minor = ver.strip().partition(".")
    try:
        return int(major), int(minor or 0)
    except ValueError:
        return (0, 0)


def decode_floor(schema: str | None) -> str:
    """Minimum ExifTool version needed to decode ``schema`` (baseline if unknown)."""
    if schema:
        for key, (_model, floor) in EXIFTOOL_FLOORS.items():
            if key in schema:
                return floor
    return EXIFTOOL_BASELINE


def describe_decode_capability(ver: str) -> str:
    """One-line doctor verdict for MP4 timed-metadata decoding at version ``ver``."""
    if version_key(ver) < version_key(EXIFTOOL_BASELINE):
        return (
            f"UNAVAILABLE — {ver} is below the {EXIFTOOL_BASELINE} baseline; "
            f"{_INSTALL_HINT}"
        )
    lagging = [
        (model, floor)
        for model, floor in EXIFTOOL_FLOORS.values()
        if version_key(ver) < version_key(floor)
    ]
    if lagging:
        detail = ", ".join(f"{model} needs >= {floor}" for model, floor in lagging)
        return f"LIMITED — {ver}: {detail}; {_INSTALL_HINT}"
    newest = max((floor for _model, floor in EXIFTOOL_FLOORS.values()), key=version_key)
    return f"OK ({ver} >= {newest}, covers all supported models)"
