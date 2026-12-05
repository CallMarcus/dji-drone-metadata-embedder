"""Still-photo location model and exporters (GeoJSON, KML).

One batch ExifTool scan of a photo directory (JPG/JPEG/DNG/HEIC) yields a
:class:`PhotoPoint` list — the single model every photomap writer consumes:
GeoJSON and KML here, the clustered HTML map in :mod:`.photomap_html`.
"""

from __future__ import annotations

import base64
import io
import json
import logging
import os
import re
import struct
import subprocess
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path
from xml.sax.saxutils import escape

from ..utilities import is_gps_fix, redact_coords
from ..utils.exiftool import exiftool_exe
from ..utils.ffmpeg import ffmpeg_exe
from .links import link_href

logger = logging.getLogger(__name__)


class PhotomapError(RuntimeError):
    """Raised when a photo directory cannot be scanned."""


_EXIFTOOL_INSTALL_HINT = (
    "ExifTool not found. Run: dji-embed doctor --install exiftool "
    "(downloads a pinned, checksum-verified copy; no admin rights needed). "
    "Alternatively install it from https://exiftool.org or set "
    "DJIEMBED_EXIFTOOL_PATH to the executable."
)

# One batch call reads GPS, capture metadata, and the EXIF-embedded thumbnail
# for every photo in a single subprocess. -n makes the Composite GPS tags
# signed decimal degrees; -b returns ThumbnailImage as "base64:..." in JSON.
_SCAN_TAGS = [
    "-Composite:GPSLatitude",
    "-Composite:GPSLongitude",
    "-Composite:GPSAltitude",
    "-EXIF:DateTimeOriginal",
    "-EXIF:Model",
    "-EXIF:ISO",
    "-EXIF:ExposureTime",
    "-EXIF:FNumber",
    "-EXIF:ThumbnailImage",
    # Phone photos (#623): portrait and front-camera shots are stored in
    # sensor orientation and flagged with Orientation, and the EXIF thumbnail
    # is stored the same way without a tag of its own. Make and the full
    # image size gate the squashed-thumbnail correction below.
    "-EXIF:Orientation",
    "-EXIF:Make",
    "-EXIF:ExifImageWidth",
    "-EXIF:ExifImageHeight",
    # DJI DNGs carry no EXIF:ThumbnailImage; their preview is PreviewImage
    # (IFD0/SubIFD). Requested for all photos, used only as a fallback below.
    "-PreviewImage",
    # XMP GPano marks stitched panoramas (DJI, Insta360, Google Camera, ...).
    # equirectangular => the HTML map can open the photo in a 360 viewer.
    "-XMP-GPano:ProjectionType",
    # Initial view (#309): the author's chosen opening direction/zoom for the
    # 360 viewer. Headings are compass degrees; PoseHeadingDegrees (the
    # heading of the image center, written by the stitcher) anchors them to
    # the image frame.
    "-XMP-GPano:PoseHeadingDegrees",
    "-XMP-GPano:InitialViewHeadingDegrees",
    "-XMP-GPano:InitialViewPitchDegrees",
    "-XMP-GPano:InitialHorizontalFOVDegrees",
    # Attribution (#310): shown as a credit line in popups and the 360
    # viewer. EXIF first; XMP Dublin Core is the per-field fallback.
    "-EXIF:Artist",
    "-EXIF:Copyright",
    "-XMP-dc:Creator",
    "-XMP-dc:Rights",
]
# HEIC/HEIF (#624, stage 1): phones' default format. ExifTool reads its GPS
# and capture tags like a JPEG's, but returns no thumbnail or preview (the
# embedded one is HEVC-coded), so a preview has to be decoded (see below).
_PHOTO_EXTS = ("jpg", "jpeg", "dng", "heic", "heif")
_NO_PREVIEW_SUFFIXES = (".heic", ".heif")
_NO_PREVIEW_NOTE = "No preview available for this HEIC photo"

# Ingestion-enforced invariant: thumbnail_b64 only ever holds base64 text, so
# writers may embed it in CDATA/data URIs without further escaping.
_BASE64_RE = re.compile(r"[A-Za-z0-9+/=\s]+")

# Cap on a raw PreviewImage embed (~450 KB decoded). A real Air 3S preview is
# ~396 KB binary → ~527k base64 chars (#509), so the cap must clear that; the
# JSON shape ("base64:..." like ThumbnailImage) is verified against FC9113.
# Pillow-equipped installs never get near it — oversized previews are
# downscaled into the normal ~15-40 KB/photo embed budget instead.
_MAX_PREVIEW_B64_CHARS = 600_000

# Previews at or below this embed as-is even with Pillow present: they are
# already thumbnail-scale and a re-encode would only cost quality.
_PREVIEW_DOWNSCALE_MIN_CHARS = 60_000

# Downscale target: popups render at 260 CSS px, so 640 px covers 2x-DPI
# displays with margin while keeping the re-encoded JPEG in budget.
_PREVIEW_MAX_EDGE_PX = 640
_PREVIEW_JPEG_QUALITY = 80

# A photo with no embedded thumbnail gets one generated from its own pixels
# (#624 stage 2): many Android cameras write none.
# 320 px is twice the usual 160 px EXIF thumbnail, sharp in a 260 px popup,
# and costs ~15 KB per photo. A DNG without a PreviewImage is left out: it
# holds only raw sensor data.
_GENERATED_SUFFIXES = (".jpg", ".jpeg")
_GENERATED_MAX_EDGE_PX = 320
# A HEIC is decoded by FFmpeg (already required for embedding and shipped
# with the Windows installer), then shrunk like a JPEG. Verified on real
# iPhone files with FFmpeg 9.0.2: tile grids are stitched, rotation and
# front-camera mirroring applied. About 0.3 s per photo, hence the workers.
_HEIC_DECODE_TIMEOUT_S = 60
_PREVIEW_WORKERS = 4


@dataclass
class PhotoPoint:
    """One GPS-tagged photo: WGS84 lat/lon, altitude (m, ``None`` when the EXIF
    has no ``GPSAltitude``), source filename, and optional capture metadata for
    popups. ``None`` altitude is kept distinct from a real 0 m fix so writers
    can clamp such placemarks to the ground rather than burying them.
    ``is_pano`` marks GPano equirectangular panoramas (360 viewer candidates);
    ``pano_yaw``/``pano_pitch``/``pano_hfov`` are their viewer-ready initial
    view (#309). ``credit`` is the authorship line from Artist/Copyright
    metadata (#310)."""

    lat: float
    lon: float
    alt: float | None
    name: str
    timestamp: str | None = None
    model: str | None = None
    iso: int | None = None
    exposure: float | None = None
    fnum: float | None = None
    thumbnail_b64: str | None = None
    is_pano: bool = False
    pano_yaw: float | None = None
    pano_pitch: float | None = None
    pano_hfov: float | None = None
    credit: str | None = None
    # True when thumbnail_b64 is an opening-view crop (#441), not the
    # EXIF strip — popups label the two honestly.
    thumb_is_view: bool = False
    # Upright display size of the EXIF thumbnail (#623), set only when it
    # differs from the thumbnail's stored pixel size: the photo's
    # Orientation turns it, or ``thumb_stretch`` marks a squashed thumbnail
    # that viewers must stretch back to this shape.
    thumb_box: tuple[int, int] | None = None
    thumb_stretch: bool = False


def _display_datetime(value: object) -> str | None:
    """EXIF ``2026:06:15 12:30:45`` -> ``2026-06-15 12:30:45`` (display only)."""
    if not isinstance(value, str) or not value:
        return None
    date, _, time = value.partition(" ")
    return f"{date.replace(':', '-')} {time}".strip()


def _maybe_int(value: object) -> int | None:
    try:
        return int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return None


def _maybe_float(value: object) -> float | None:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _maybe_str(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _credit_line(entry: dict) -> str | None:
    """Combine authorship tags into one display line (#310).

    EXIF ``Artist``/``Copyright`` win; XMP Dublin Core (``Creator``, a list,
    and ``Rights``) is the per-field fallback. When the copyright text
    already names the artist, the artist is not repeated.
    """
    creator = entry.get("Creator")
    if isinstance(creator, list):
        creator = ", ".join(s for c in creator if (s := str(c).strip()))
    artist = _maybe_str(entry.get("Artist")) or _maybe_str(creator)
    rights = _maybe_str(entry.get("Copyright")) or _maybe_str(entry.get("Rights"))
    artist = artist.strip() if artist else None
    rights = rights.strip() if rights else None
    if rights and artist:
        return rights if artist.lower() in rights.lower() else f"{rights} · {artist}"
    return rights or artist or None


def _pano_view(entry: dict) -> tuple[float | None, float | None, float | None]:
    """Map GPano initial-view tags to viewer-ready ``(yaw, pitch, hfov)`` (#309).

    ``InitialViewHeadingDegrees`` is a compass heading; the viewer wants yaw
    relative to the image center, whose compass heading is
    ``PoseHeadingDegrees`` (assumed North when the stitcher wrote none).
    Pitch is clamped to a physical range; a nonsensical FoV is dropped
    rather than handed to the viewer.
    """
    yaw = None
    heading = _maybe_float(entry.get("InitialViewHeadingDegrees"))
    if heading is not None:
        pose = _maybe_float(entry.get("PoseHeadingDegrees")) or 0.0
        yaw = (heading - pose + 180.0) % 360.0 - 180.0
    pitch = _maybe_float(entry.get("InitialViewPitchDegrees"))
    if pitch is not None:
        pitch = max(-90.0, min(90.0, pitch))
    hfov = _maybe_float(entry.get("InitialHorizontalFOVDegrees"))
    if hfov is not None and not (10.0 <= hfov <= 170.0):
        hfov = None
    return yaw, pitch, hfov


def _clean_base64(raw: object) -> str | None:
    """Return the base64 payload of an ExifTool ``-b`` blob (``base64:...``), else None."""
    if isinstance(raw, str) and raw.startswith("base64:"):
        candidate = raw[len("base64:") :]
        if _BASE64_RE.fullmatch(candidate):
            return candidate
    return None


def _jpeg_segments(data: bytes) -> Iterator[tuple[int, int]]:
    """Yield ``(marker, payload_offset)`` for each JPEG header segment.

    Walks the length-carrying marker segments between SOI and SOS and stops
    silently at anything malformed. Pure Python on purpose: thumbnails must
    be readable on a bare install, and Pillow is an optional extra the map
    writers cannot import.
    """
    if len(data) < 4 or data[:2] != b"\xff\xd8":
        return
    i = 2
    while i + 3 < len(data):
        if data[i] != 0xFF:
            return
        marker = data[i + 1]
        if marker == 0xFF:  # fill byte before a marker
            i += 1
            continue
        if 0xD0 <= marker <= 0xD9:  # RST/SOI/EOI: standalone, no length word
            i += 2
            continue
        if marker == 0xDA:  # SOS: entropy data follows, no headers after this
            return
        (length,) = struct.unpack(">H", data[i + 2 : i + 4])
        if length < 2:
            return
        yield marker, i + 4
        i += 2 + length


def _jpeg_dimensions(data: bytes) -> tuple[int, int] | None:
    """Return ``(width, height)`` from JPEG bytes, or ``None`` when unreadable.

    Reads the first SOF frame header (#472).
    """
    for marker, start in _jpeg_segments(data):
        # SOF0-SOF15 hold the frame size; C4/C8/CC are DHT/JPG/DAC, not frames.
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            if start + 5 > len(data):
                return None
            height, width = struct.unpack(">HH", data[start + 1 : start + 5])
            return (width, height) if width and height else None
    return None


_EXIF_HEADER = b"Exif\x00\x00"

# EXIF Orientation values that turn the image a quarter (width and height
# trade places); 2-4 only mirror or turn it upside down.
_QUARTER_TURNS = frozenset({5, 6, 7, 8})


def _orientation(value: object) -> int:
    """A usable EXIF Orientation (2-8), or 1 ("as stored") for anything else."""
    orientation = _maybe_int(value)
    return orientation if orientation is not None and 2 <= orientation <= 8 else 1


def _tag_jpeg_orientation(data: bytes, orientation: int) -> bytes | None:
    """Return *data* with an EXIF Orientation tag added, ``None`` if it can't be.

    An EXIF thumbnail is a bare JPEG: it is stored like its photo but carries
    no Orientation of its own, so viewers show it as stored (#623). Rather
    than re-encode the pixels (needs Pillow) or turn the ``<img>`` with CSS
    (HTML only), a minimal EXIF segment holding just the Orientation tag goes
    in right after SOI. Browsers and Google Earth then rotate and mirror the
    embedded copy themselves. A JPEG that already has EXIF is left alone.
    """
    if _jpeg_dimensions(data) is None:
        return None
    for marker, start in _jpeg_segments(data):
        if marker == 0xE1 and data[start : start + 6] == _EXIF_HEADER:
            return None
    tiff = (
        b"MM\x00\x2a\x00\x00\x00\x08"  # big-endian TIFF header, IFD0 at 8
        b"\x00\x01"  # one IFD entry
        b"\x01\x12\x00\x03\x00\x00\x00\x01"  # Orientation, SHORT, count 1
        + struct.pack(">H", orientation)
        + b"\x00\x00"  # value padding
        b"\x00\x00\x00\x00"  # no next IFD
    )
    payload = _EXIF_HEADER + tiff
    app1 = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    return data[:2] + app1 + data[2:]


def _upright_thumbnail(
    thumb_b64: str, entry: dict
) -> tuple[str, tuple[int, int] | None, bool]:
    """Make an EXIF thumbnail display like its photo (#623).

    Returns ``(thumbnail_b64, box, stretch)``. *box* is the upright display
    size, ``None`` when the thumbnail already displays correctly as stored.

    Two corrections, both verified on real iPhone JPEGs:

    * The photo's ``Orientation`` is written into the thumbnail copy, so a
      portrait or mirrored front-camera shot previews the right way round.
    * An Apple thumbnail that is square although its photo is not holds the
      whole frame squeezed into the square; *stretch* tells viewers to
      stretch it back to the photo's shape. Other shape mismatches are left
      alone on purpose: many cameras letterbox a 3:2 photo into a 4:3
      thumbnail, and a square thumbnail from another maker may be a crop.
    """
    try:
        data = base64.b64decode(thumb_b64)
    except ValueError:
        return thumb_b64, None, False
    dims = _jpeg_dimensions(data)
    if dims is None:
        return thumb_b64, None, False
    width, height = dims
    full_w = _maybe_int(entry.get("ExifImageWidth"))
    full_h = _maybe_int(entry.get("ExifImageHeight"))
    make = _maybe_str(entry.get("Make")) or ""
    stretch = bool(
        width == height
        and make.strip().lower().startswith("apple")
        and full_w
        and full_h
        and full_w != full_h
    )
    if stretch and full_w and full_h:
        # Keep the long edge at the thumbnail's size, shrink the other.
        if full_w > full_h:
            height = max(1, round(width * full_h / full_w))
        else:
            width = max(1, round(height * full_w / full_h))
    orientation = _orientation(entry.get("Orientation"))
    turned = False
    if orientation != 1:
        tagged = _tag_jpeg_orientation(data, orientation)
        if tagged is not None:
            thumb_b64 = base64.b64encode(tagged).decode("ascii")
            turned = True
            if orientation in _QUARTER_TURNS:
                width, height = height, width
    if not (turned or stretch):
        return thumb_b64, None, False
    return thumb_b64, (width, height), stretch


def _thumb_dimensions(thumb_b64: str) -> tuple[int, int] | None:
    """Pixel size of a base64 thumbnail, ``None`` for anything unparseable."""
    try:
        return _jpeg_dimensions(base64.b64decode(thumb_b64))
    except (ValueError, struct.error):
        return None


def _pil_image():
    """Pillow's ``Image`` module, or ``None`` when Pillow is absent.

    Imported lazily, like :mod:`.panoedit`: Pillow ships in the ``[terrain]``
    extra (and every packaged build), and a bare install must still map DNGs —
    just with raw rather than downscaled previews.
    """
    try:
        from PIL import Image  # type: ignore[import-untyped]
    except ImportError:
        return None
    return Image


def _downscale_preview(preview_b64: str) -> str | None:
    """Re-encode a large preview to ``_PREVIEW_MAX_EDGE_PX``, ``None`` on failure.

    Failure (no Pillow, undecodable bytes) is not an error: the caller falls
    back to embedding the raw preview under ``_MAX_PREVIEW_B64_CHARS``.
    """
    Image = _pil_image()
    if Image is None:
        return None
    try:
        with Image.open(io.BytesIO(base64.b64decode(preview_b64))) as im:
            rgb = im.convert("RGB")
        rgb.thumbnail((_PREVIEW_MAX_EDGE_PX, _PREVIEW_MAX_EDGE_PX), Image.LANCZOS)
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=_PREVIEW_JPEG_QUALITY)
    except (OSError, ValueError):
        return None
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _shrink_to_preview(source: Path | io.BytesIO) -> str | None:
    """Decode *source* with Pillow into a small upright JPEG, else ``None``."""
    Image = _pil_image()
    if Image is None:
        return None
    edge = _GENERATED_MAX_EDGE_PX
    try:
        from PIL import ImageOps  # type: ignore[import-untyped]

        with Image.open(source) as im:
            # Lets the JPEG decoder scale down while decoding: about twice as
            # fast on a 12 MP photo as decoding it whole. No-op elsewhere.
            im.draft("RGB", (edge * 2, edge * 2))
            # Bakes Orientation (turns and mirrors) into the pixels; the
            # re-encoded copy carries no EXIF of its own.
            rgb = ImageOps.exif_transpose(im).convert("RGB")
        rgb.thumbnail((edge, edge), Image.LANCZOS)
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=_PREVIEW_JPEG_QUALITY)
    except (OSError, ValueError, Image.DecompressionBombError):
        return None
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _heic_as_jpeg(path: Path, entry: dict) -> bytes | None:
    """The whole HEIC as an upright JPEG, decoded by FFmpeg; ``None`` if not.

    An iPhone HEIC is a grid of HEVC tiles. A current FFmpeg stitches the
    grid and applies the container's rotation and mirroring; an old one
    hands back a single tile. So when the photo states its size, the frame
    must match it (either way round), or the result is discarded.
    """
    exe = ffmpeg_exe()
    if exe is None or _pil_image() is None:
        return None
    args = [exe, "-nostdin", "-hide_banner", "-loglevel", "error"]
    # The photo is untrusted input. Pin the demuxer to ISO-BMFF and the
    # protocol to local files, so a playlist or script renamed to .heic
    # cannot make FFmpeg fetch URLs or open other files; the "file:" prefix
    # keeps an odd filename from being read as an option or a protocol.
    args += ["-protocol_whitelist", "file", "-f", "mov", "-i", f"file:{path}"]
    args += ["-frames:v", "1", "-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4"]
    args.append("pipe:1")
    try:
        proc = subprocess.run(
            args, capture_output=True, timeout=_HEIC_DECODE_TIMEOUT_S, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 or not proc.stdout:
        return None
    full_w = _maybe_int(entry.get("ExifImageWidth"))
    full_h = _maybe_int(entry.get("ExifImageHeight"))
    if full_w and full_h:
        dims = _jpeg_dimensions(proc.stdout)
        if dims is None or set(dims) != {full_w, full_h}:
            return None
    return proc.stdout


def _generate_preview(path: Path, entry: dict) -> str | None:
    """A small upright JPEG made from the photo itself, ``None`` on failure.

    The fallback for photos that carry no thumbnail to lift out: a JPEG is
    read by Pillow, a HEIC goes through FFmpeg first. The user's file is
    only read. Failure (no Pillow, no usable FFmpeg for a HEIC, an
    unreadable or undecodable file) is not an error: the pin simply has no
    preview, as before.
    """
    suffix = path.suffix.lower()
    if suffix in _GENERATED_SUFFIXES:
        return _shrink_to_preview(path)
    if suffix in _NO_PREVIEW_SUFFIXES:
        frame = _heic_as_jpeg(path, entry)
        return _shrink_to_preview(io.BytesIO(frame)) if frame else None
    return None


def _extract_thumbnail_b64(entry: dict) -> str | None:
    """Pick a preview blob: the small EXIF thumbnail, else the PreviewImage.

    Callers that need to know which one was picked check ``ThumbnailImage``
    themselves (see :func:`points_from_exiftool_json`).

    The EXIF thumbnail is always preferred (small, present on JPGs).
    PreviewImage is the DNG fallback (#509): small ones embed as-is, large
    ones are downscaled into the embed budget when Pillow is available, and
    otherwise embed raw as long as they fit ``_MAX_PREVIEW_B64_CHARS``.
    """
    thumb = _clean_base64(entry.get("ThumbnailImage"))
    if thumb is not None:
        return thumb
    preview = _clean_base64(entry.get("PreviewImage"))
    if preview is None:
        return None
    if len(preview) <= _PREVIEW_DOWNSCALE_MIN_CHARS:
        return preview
    scaled = _downscale_preview(preview)
    if scaled is not None:
        return scaled
    if len(preview) <= _MAX_PREVIEW_B64_CHARS:
        return preview
    return None


def format_exposure(exposure: float | None) -> str | None:
    """Format ExposureTime seconds for display: ``0.001`` -> ``1/1000 s``."""
    if not exposure or exposure <= 0:
        return None
    if exposure < 1:
        denom = round(1 / exposure)
        if denom >= 2 and abs(1 / denom - exposure) / exposure < 0.05:
            return f"1/{denom} s"
    return f"{exposure:g} s"


def camera_summary(p: PhotoPoint) -> str:
    """One display line, e.g. ``FC8482 · ISO 100 · 1/1000 s · f/1.7``.

    Missing parts are omitted; all-missing yields an empty string."""
    parts = [
        p.model,
        f"ISO {p.iso}" if p.iso is not None else None,
        format_exposure(p.exposure),
        # Rounded: phones report lens-exact values such as 1.899414062.
        f"f/{round(p.fnum, 2):g}" if p.fnum is not None else None,
    ]
    return " · ".join(x for x in parts if x)


def _display_name(source: str, root: Path | None) -> str:
    """Display name for a scanned photo.

    Basename by default. When *root* is given (recursive scans), use the path
    relative to the scan root so per-session archives don't collapse to
    indistinguishable ``DJI_0001.JPG`` pins — DJI restarts numbering per card.
    ExifTool echoes the directory argument's separators, so both sides are
    normalised to ``/`` before stripping; a SourceFile outside *root*
    (unexpected) falls back to the basename.
    """
    if root is None:
        return Path(source).name
    src = source.replace("\\", "/")
    prefix = str(root).replace("\\", "/").rstrip("/") + "/"
    if src.startswith(prefix):
        return src[len(prefix) :]
    return Path(source).name


def points_from_exiftool_json(
    data: list[dict], *, root: Path | None = None
) -> tuple[list[PhotoPoint], list[str]]:
    """Map an ExifTool ``-json`` scan to ``(points, skipped_names)``.

    Photos without a usable GPS fix (missing tags, or the (0, 0) no-fix
    placeholder) go to ``skipped_names``. Both lists are sorted by filename so
    output is deterministic regardless of scan order. When *root* is supplied,
    display names are relative to it (see :func:`_display_name`).
    """
    points: list[PhotoPoint] = []
    skipped: list[str] = []
    # Photos that need a preview made from their pixels: (index, path, entry).
    pending: list[tuple[int, Path, dict]] = []
    for entry in data:
        name = _display_name(str(entry.get("SourceFile", "?")), root)
        lat = _maybe_float(entry.get("GPSLatitude"))
        lon = _maybe_float(entry.get("GPSLongitude"))
        if lat is None or lon is None or not is_gps_fix(lat, lon):
            skipped.append(name)
            continue
        thumb_b64 = _extract_thumbnail_b64(entry)
        thumb_box, thumb_stretch = None, False
        # Only the EXIF thumbnail is known to share the photo's orientation;
        # a PreviewImage fallback is shown as stored.
        if thumb_b64 and _clean_base64(entry.get("ThumbnailImage")) is not None:
            thumb_b64, thumb_box, thumb_stretch = _upright_thumbnail(thumb_b64, entry)
        elif thumb_b64 is None and entry.get("SourceFile"):
            pending.append((len(points), Path(str(entry["SourceFile"])), entry))
        proj = entry.get("ProjectionType")
        is_pano = isinstance(proj, str) and proj.strip().lower() == "equirectangular"
        yaw, pitch, hfov = _pano_view(entry) if is_pano else (None, None, None)
        points.append(
            PhotoPoint(
                lat=lat,
                lon=lon,
                alt=_maybe_float(entry.get("GPSAltitude")),
                name=name,
                timestamp=_display_datetime(entry.get("DateTimeOriginal")),
                model=_maybe_str(entry.get("Model")),
                iso=_maybe_int(entry.get("ISO")),
                exposure=_maybe_float(entry.get("ExposureTime")),
                fnum=_maybe_float(entry.get("FNumber")),
                thumbnail_b64=thumb_b64,
                thumb_box=thumb_box,
                thumb_stretch=thumb_stretch,
                is_pano=is_pano,
                pano_yaw=yaw,
                pano_pitch=pitch,
                pano_hfov=hfov,
                credit=_credit_line(entry),
            )
        )
    if pending:
        # Decoding is the slow part and runs outside the GIL (Pillow's
        # decoder, the FFmpeg child process), so a few threads cut the wait.
        with ThreadPoolExecutor(max_workers=_PREVIEW_WORKERS) as pool:
            previews = pool.map(lambda job: _generate_preview(job[1], job[2]), pending)
            for (index, _, _), preview in zip(pending, previews):
                points[index].thumbnail_b64 = preview
    points.sort(key=lambda p: p.name)
    skipped.sort()
    return points, skipped


def _run_exiftool_scan(directory: Path, recursive: bool) -> list[dict]:
    """Run one batch ExifTool scan over *directory* and return its JSON.

    ExifTool exits 0 with empty stdout when no photo matches ``-ext``; that is
    "no photos", not an error. A non-zero exit with no JSON at all is a real
    failure (unreadable directory, broken install) and raises.
    """
    args = [exiftool_exe(), "-json", "-n", "-b"]
    if recursive:
        args.append("-r")
    args += _SCAN_TAGS
    for ext in _PHOTO_EXTS:
        args += ["-ext", ext]
    args.append(str(directory))
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except FileNotFoundError:
        raise PhotomapError(_EXIFTOOL_INSTALL_HINT) from None
    out = proc.stdout.strip()
    if not out:
        if proc.returncode != 0:
            stderr = proc.stderr.strip()[-300:]
            raise PhotomapError(
                f"ExifTool scan of {directory} failed (exit {proc.returncode}): "
                f"{stderr or 'no error output'}"
            )
        return []
    try:
        data = json.loads(out)
    except json.JSONDecodeError as exc:
        raise PhotomapError(f"Could not parse ExifTool JSON: {exc}") from exc
    if not isinstance(data, list):
        raise PhotomapError("Unexpected ExifTool JSON shape (expected a list)")
    return data


def folder_has_photos(directory: Path | str) -> bool:
    """Cheap recursive suffix check: does the tree hold any photo files?

    Lets callers skip the ExifTool scan entirely for photo-less folders;
    os.walk avoids a stat call per entry and short-circuits on the first hit.
    """
    suffixes = {f".{ext}" for ext in _PHOTO_EXTS}
    for _root, _dirs, filenames in os.walk(directory):
        for name in filenames:
            if os.path.splitext(name)[1].lower() in suffixes:
                return True
    return False


def scan_photos(
    directory: Path | str, recursive: bool = False
) -> tuple[list[PhotoPoint], list[str]]:
    """Scan *directory* for photos and return ``(gps_points, skipped_names)``."""
    directory = Path(directory)
    return points_from_exiftool_json(
        _run_exiftool_scan(directory, recursive),
        root=directory if recursive else None,
    )


def redact_photo_points(points: list[PhotoPoint], mode: str) -> list[PhotoPoint]:
    """Return *points* with coordinates coarsened per *mode*.

    ``fuzz`` rounds through the shared :func:`redact_coords` (3 decimals,
    ~100 m) so the privacy guarantee stays single-sourced with flightmap and
    convert. Any other mode returns the list unchanged. ``drop`` is not
    offered for photos — it would simply empty the map.
    """
    if mode != "fuzz" or not points:
        return points
    coords = redact_coords([(p.lat, p.lon) for p in points], "fuzz")
    return [replace(p, lat=lat, lon=lon) for p, (lat, lon) in zip(points, coords)]


def no_preview_note(p: PhotoPoint) -> str | None:
    """Why a pin has no thumbnail, for the format that needs extra help.

    A HEIC pin without a preview should not read as a bug (#624): it gets
    one only where a current FFmpeg and Pillow are present. A JPEG or DNG
    that still lacks a thumbnail gets no note: that is the photo's own
    business, not a limitation worth announcing.
    """
    if p.thumbnail_b64 or not p.name.lower().endswith(_NO_PREVIEW_SUFFIXES):
        return None
    return _NO_PREVIEW_NOTE


def _display_box(p: PhotoPoint) -> tuple[tuple[int, int] | None, bool]:
    """``(thumb_box, thumb_stretch)`` when they still describe the thumbnail.

    An opening-view crop (#441) replaces the EXIF thumbnail after the scan,
    so a box computed for the old thumbnail no longer applies.
    """
    if p.thumb_is_view:
        return None, False
    return p.thumb_box, p.thumb_stretch


def photos_to_geojson(
    points: list[PhotoPoint],
    *,
    include_thumbnails: bool = False,
    link_base: str | None = None,
) -> dict:
    """Return a GeoJSON ``FeatureCollection`` of photo ``Point`` features.

    Thumbnails are excluded by default — base64 blobs do not belong in the GIS
    interchange file. The HTML viewer opts in for its embedded copy.

    ``link_base`` (issue #253) is equally opt-in: when not ``None``, each
    feature gains a ``link`` property pointing at the original photo file
    (``""`` = alongside the map, else a folder/URL prefix). The standalone
    GeoJSON writer never passes it — a shared map must not accumulate fragile
    file references by default. Panoramic photos always carry ``"pano": true``
    (issue #283: it is type metadata, used for marker styling even when the
    360° viewer itself is link-gated); their initial view (``yaw``/``pitch``/
    ``hfov``, #309) and the ``credit`` line (#310) ride along the same way —
    photo metadata, not viewer plumbing.
    """
    features: list[dict] = []
    for p in points:
        props: dict = {"name": p.name}
        if p.is_pano:
            props["pano"] = True
            if p.pano_yaw is not None:
                props["yaw"] = round(p.pano_yaw, 2)
            if p.pano_pitch is not None:
                props["pitch"] = round(p.pano_pitch, 2)
            if p.pano_hfov is not None:
                props["hfov"] = round(p.pano_hfov, 2)
        if link_base is not None:
            props["link"] = link_href(p.name, link_base)
        if p.timestamp:
            props["timestamp"] = p.timestamp
        # Missing altitude is omitted entirely (no property, 2D coordinate)
        # rather than reported as a spurious 0 m.
        coords = [p.lon, p.lat] if p.alt is None else [p.lon, p.lat, p.alt]
        if p.alt is not None:
            props["alt"] = p.alt
        camera = camera_summary(p)
        if camera:
            props["camera"] = camera
        if p.credit:
            props["credit"] = p.credit
        note = no_preview_note(p) if include_thumbnails else None
        if note:
            props["noprev"] = note
        if include_thumbnails and p.thumbnail_b64:
            props["thumb"] = p.thumbnail_b64
            if p.thumb_is_view:
                props["vthumb"] = True
            # Pixel size for the popup <img> (#472): declared up front so the
            # viewer's pre-decode layout is already correct. Unparseable
            # thumbs simply carry no dimensions.
            # An upright box (#623) wins over the stored size; "tfix" asks
            # the viewer to stretch a squashed thumbnail to that box.
            box, stretch = _display_box(p)
            dims = box or _thumb_dimensions(p.thumbnail_b64)
            if dims is not None:
                props["tw"], props["th"] = dims
                if stretch:
                    props["tfix"] = True
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": coords},
                "properties": props,
            }
        )
    return {"type": "FeatureCollection", "features": features}


def write_photos_geojson(points: list[PhotoPoint], output_path: Path) -> Path:
    """Write *points* as GeoJSON to *output_path* and return it."""
    output_path.write_text(
        json.dumps(photos_to_geojson(points), indent=2), encoding="utf-8"
    )
    logger.info("GeoJSON file created: %s", output_path)
    return output_path


_KML_TEMPLATE = """<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>{name}</name>{placemarks}
  </Document>
</kml>
"""


def photos_to_kml(points: list[PhotoPoint], title: str) -> str:
    """Return a KML document with one placemark per photo.

    The balloon description carries the EXIF thumbnail as a data URI (shown by
    Google Earth Pro; Google My Maps import may strip images but keeps the
    placemark). CDATA is safe here: base64 and the escaped text parts cannot
    contain the ``]]>`` terminator.
    """
    placemarks = []
    for p in points:
        desc: list[str] = []
        if p.thumbnail_b64:
            # A squashed thumbnail (#623) is stretched back to the photo's
            # shape; every other thumbnail keeps its natural size.
            box, stretch = _display_box(p)
            size = f'width="{box[0]}" height="{box[1]}" ' if box and stretch else ""
            desc.append(
                f'<img src="data:image/jpeg;base64,{p.thumbnail_b64}" {size}'
                'style="max-width:320px" />'
            )
        note = no_preview_note(p)
        if note:
            desc.append(f"<i>{escape(note)}</i>")
        if p.timestamp:
            desc.append(escape(p.timestamp))
        camera = camera_summary(p)
        if camera:
            desc.append(escape(camera))
        if p.credit:
            desc.append(escape(p.credit))
        # No EXIF altitude -> clamp to terrain (a 0 m absolute placemark buries
        # the pin below ground in Google Earth); the altitude value is ignored
        # in that mode, so emit a placeholder 0.
        if p.alt is None:
            alt_mode, alt_coord = "clampToGround", "0"
        else:
            alt_mode, alt_coord = "absolute", f"{p.alt}"
            desc.append(f"altitude: {p.alt:g} m")
        placemarks.append(
            "\n    <Placemark>"
            f"<name>{escape(p.name)}</name>"
            f"<description><![CDATA[{'<br/>'.join(desc)}]]></description>"
            f"<Point><altitudeMode>{alt_mode}</altitudeMode>"
            f"<coordinates>{p.lon},{p.lat},{alt_coord}</coordinates></Point>"
            "</Placemark>"
        )
    return _KML_TEMPLATE.format(name=escape(title), placemarks="".join(placemarks))


def write_photos_kml(points: list[PhotoPoint], output_path: Path, title: str) -> Path:
    """Write *points* as KML to *output_path* and return it."""
    output_path.write_text(photos_to_kml(points, title), encoding="utf-8")
    logger.info("KML file created: %s", output_path)
    return output_path
