import logging
import logging.handlers
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from rich.console import Console
from rich.logging import RichHandler

logger = logging.getLogger(__name__)

# Seconds in a quarter hour — the granularity real-world UTC offsets use
# (whole hours plus the :30 and :45 zones like India and Nepal).
_QUARTER_HOUR = 15 * 60

# UTC offsets in use today, daylight saving included: every whole hour from
# UTC-12 to UTC+14 plus the zones on a half or quarter hour. Any other detected
# offset is proof the file mtime is not the recording time (#259). A fixed list,
# because Windows has no system timezone database for zoneinfo to read.
_REAL_OFFSETS = frozenset(
    timedelta(hours=h)
    for h in (
        *range(-12, 15),
        -9.5,  # Marquesas
        -3.5,  # Newfoundland
        -2.5,  # Newfoundland, summer
        3.5,  # Iran
        4.5,  # Afghanistan
        5.5,  # India, Sri Lanka
        5.75,  # Nepal
        6.5,  # Myanmar, Cocos Islands
        8.75,  # Eucla (Australia)
        9.5,  # Central Australia
        10.5,  # Central Australia, summer; Lord Howe Island
        12.75,  # Chatham Islands
        13.75,  # Chatham Islands, summer
    )
)

# DJI SRT blocks carry an absolute wall-clock datetime on their own line, with
# the milliseconds separated by either a comma (older firmware) or a dot
# (newer firmware): "2024-01-15 14:30:22,123" / "2026-05-27 13:14:22.911".
_ABS_DATETIME_RE = re.compile(
    r"(\d{4})-(\d{2})-(\d{2})\s+(\d{2}):(\d{2}):(\d{2})[.,](\d{3})"
)

# Mavic Pro and Matrice 300 write dots and no milliseconds:
# "2017.08.05 14:11:51", or "2017.8.5 14:11:51" on older Mavic Pro firmware.
_DOTTED_DATETIME_RE = re.compile(
    r"\b(\d{4})\.(\d{1,2})\.(\d{1,2})\s+(\d{1,2}):(\d{2}):(\d{2})"
)


def _parse_srt_datetime(text: str) -> datetime | None:
    """Return the absolute wall-clock datetime in *text*, or None if absent."""
    m = _ABS_DATETIME_RE.search(text)
    if not m:
        return _parse_dotted_datetime(text)
    year, month, day, hour, minute, second, millis = (int(g) for g in m.groups())
    # Naive on purpose: SRT timestamps are the camera's wall-clock; the UTC
    # offset is applied downstream where the flight's zone is known.
    return datetime(  # noqa: DTZ001
        year, month, day, hour, minute, second, millis * 1000
    )


def _parse_dotted_datetime(text: str) -> datetime | None:
    m = _DOTTED_DATETIME_RE.search(text)
    if not m:
        return None
    year, month, day, hour, minute, second = (int(g) for g in m.groups())
    try:
        # Naive on purpose, see _parse_srt_datetime.
        return datetime(year, month, day, hour, minute, second)  # noqa: DTZ001
    except ValueError:  # digits that are no date, like month 13
        return None


def parse_utc_offset(value: str | None) -> timedelta | None:
    """Parse a CLI UTC-offset string into a :class:`timedelta`.

    Returns ``None`` (meaning "auto-detect") for ``None``, an empty string, or
    ``"auto"``. Otherwise accepts a signed ``HH`` or ``HH:MM`` form such as
    ``"+05:30"``, ``"5:45"`` or ``"-8"``. Raises :class:`ValueError` on any
    other input.
    """
    if value is None:
        return None
    value = value.strip()
    if value == "" or value.lower() == "auto":
        return None
    m = re.fullmatch(r"([+-]?)(\d{1,2})(?::(\d{2}))?", value)
    if not m:
        raise ValueError(f"Invalid UTC offset: {value!r}")
    sign = -1 if m.group(1) == "-" else 1
    hours = int(m.group(2))
    minutes = int(m.group(3) or 0)
    return sign * timedelta(hours=hours, minutes=minutes)


def _format_offset(offset: timedelta) -> str:
    """``+05:30`` style, for messages."""
    minutes = round(offset.total_seconds() / 60)
    hours, rest = divmod(abs(minutes), 60)
    return f"{'-' if minutes < 0 else '+'}{hours:02d}:{rest:02d}"


def estimate_utc_offset(
    first_local: datetime,
    last_local: datetime,
    file_mtime_utc: datetime,
) -> timedelta | None:
    """Estimate the UTC offset of naive DJI SRT timestamps.

    DJI SRT wall-clock timestamps are local with no timezone, while the source
    file's mtime is UTC. We don't know whether the mtime marks the start or the
    end of the recording, so both hypotheses are tested: for each anchor the
    raw offset ``anchor - file_mtime_utc`` is rounded to the nearest quarter
    hour (covering offsets such as UTC+5:30 and UTC+5:45), and the residual
    distance from that boundary is kept. Hypotheses that give an offset no place
    uses (say -06:30) are dropped; of the rest the smaller residual wins, since a
    genuine offset lands cleanly on a quarter hour.

    Returns ``None`` when neither hypothesis gives an offset in use: the mtime
    then cannot be the recording time, typically because the file was saved
    later or reset by a zip or cloud transfer (#259). Callers fall back to raw
    cue timestamps.

    All three datetimes must be naive (``file_mtime_utc`` expressed in UTC).

    Re-implemented from the heuristic described in GPStitch
    (https://github.com/Romancha/GPStitch, GPLv3) — idea only, no code copied.
    """
    candidates: list[tuple[float, timedelta]] = []
    for anchor in (first_local, last_local):
        raw = (anchor - file_mtime_utc).total_seconds()
        rounded = round(raw / _QUARTER_HOUR) * _QUARTER_HOUR
        candidates.append((abs(raw - rounded), timedelta(seconds=rounded)))
    real = [c for c in candidates if c[1] in _REAL_OFFSETS]
    if real:
        # On a tie min() keeps the first, i.e. "mtime = recording start".
        return min(real, key=lambda c: c[0])[1]
    implied = min(candidates, key=lambda c: c[0])[1]
    logger.warning(
        "Timezone auto-detection failed: the file mtime does not match the "
        "recording window (implied offset %s, which no timezone uses). This is "
        "common after zip/cloud transfers or when the file was saved later. Pass "
        "--tz-offset for absolute UTC times.",
        _format_offset(implied),
    )
    return None


def resolve_utc_offset(
    abs_datetimes: list[datetime],
    tz_offset: timedelta | None,
    file_mtime_utc: datetime,
) -> timedelta | None:
    """Resolve the single local->UTC offset for an SRT file.

    Returns ``None`` when the file carries no absolute datetime (callers then
    fall back to the raw cue time). An explicit *tz_offset* wins; otherwise the
    offset is auto-detected from the file mtime via :func:`estimate_utc_offset`.
    """
    if not abs_datetimes:
        return None
    if tz_offset is not None:
        return tz_offset
    return estimate_utc_offset(abs_datetimes[0], abs_datetimes[-1], file_mtime_utc)


@dataclass
class TelemetrySample:
    """One GPS-fixed telemetry record.

    Position, raw cue time, absolute datetime, and the optional footprint
    inputs (relative altitude, 35mm-equivalent focal length, gimbal yaw/pitch)
    when the format carries them. ``real_s`` is the real recording clock when
    the source has one (DJI djmd ``TimeStamp``).
    """

    lat: float
    lon: float
    alt: float
    cue: str
    dt: datetime | None
    rel_alt: float | None = None
    focal_len: float | None = None
    gimbal_yaw: float | None = None
    gimbal_pitch: float | None = None
    # Real elapsed seconds, arbitrary origin: only spans are meaningful. On
    # slow-motion clips it advances slower than ``cue`` (playback time).
    real_s: float | None = None


# Bracketed position: ``[latitude: N] [longitude: N]`` on most models. Mavic 2
# puts a space before the colon and misspells the second field ``longtitude``.
_LATITUDE_RE = re.compile(r"\[latitude\s*:\s*([+-]?\d+\.?\d*)\]")
_LONGITUDE_RE = re.compile(r"\[(longt?itude)\s*:\s*([+-]?\d+\.?\d*)\]")
# ``[rel_alt: 1.300 abs_alt: 132.860]``. abs_alt closes the bracket, so a cue
# that was cut before that does not match, and its rel_alt isn't used either.
_ABS_ALT_RE = re.compile(r"abs_alt:\s*([+-]?\d+\.?\d*)\]")
_REL_ALT_RE = re.compile(r"rel_alt:\s*([+-]?\d+\.?\d*)")
# ``[altitude: 74.725998]``: the only altitude Mavic 2, Mavic Air 2 and Air 2S log.
_PLAIN_ALT_RE = re.compile(r"\[altitude\s*:\s*([+-]?\d+\.?\d*)\]")


@dataclass
class BracketPosition:
    """Position from a bracket-format cue; an altitude it lacks is ``None``."""

    lat: float
    lon: float
    abs_alt: float | None
    rel_alt: float | None


def parse_bracket_position(text: str) -> BracketPosition | None:
    """Read the bracketed position in cue *text*, or ``None`` without one.

    A plain ``[altitude: N]`` means different things by model. On the Mavic 2
    (``longtitude``) it is above sea level, give or take the weather: the figure
    seems to be barometric and can be tens of metres off. On the Mavic Air 2 and Air 2S
    (``longitude``) it is the height above takeoff: a public Mavic Air 2 clip
    logs 27 m where the ground is near 200 m. See docs/SRT_FORMATS.md.
    """
    lat = _LATITUDE_RE.search(text)
    lon = _LONGITUDE_RE.search(text)
    if not lat or not lon:
        return None
    abs_match = _ABS_ALT_RE.search(text)
    rel_match = _REL_ALT_RE.search(text)
    abs_alt = float(abs_match.group(1)) if abs_match else None
    rel_alt = float(rel_match.group(1)) if abs_match and rel_match else None
    plain = _PLAIN_ALT_RE.search(text)
    if plain and abs_alt is None:
        if lon.group(1) == "longtitude":
            abs_alt = float(plain.group(1))
        else:
            rel_alt = float(plain.group(1))
    return BracketPosition(float(lat.group(1)), float(lon.group(2)), abs_alt, rel_alt)


def iso6709(lat: float, lon: float, alt: float = 0.0) -> str:
    """Return an ISO 6709 location string for QuickTime metadata."""
    return f"{lat:+08.4f}{lon:+09.4f}{alt:+07.1f}/"


def is_gps_fix(lat: float, lon: float) -> bool:
    """Return ``True`` when ``(lat, lon)`` is a real GPS fix.

    DJI firmware emits ``[latitude: 0.000000] [longitude: 0.000000]`` for every
    frame recorded before the receiver acquires a fix. That exact ``(0, 0)``
    sentinel (Null Island) is never a genuine drone location, so it must be
    excluded from geotagging and exported tracks.
    """
    return not (lat == 0.0 and lon == 0.0)


# ``F/5.6, SS 400, ...``: the compact single-line cue of the Phantom 4 Pro,
# Phantom 4 RTK and Mavic Mini.
_COMPACT_CUE_RE = re.compile(r"\bF/\d+(?:\.\d+)?\s*,\s*SS\s")
# ``HOME(149.0251,-20.2532) 2017.08.05 14:11:51``: the Mavic Pro cue, where a
# dotted date follows the home point.
_HOME_DATE_CUE_RE = re.compile(r"HOME\s*\([^)]*\)\s*\d{4}\.\d{1,2}\.\d{1,2}\s")


def order_position(first: float, second: float, cue: str) -> tuple[float, float]:
    """Return ``(lat, lon)`` for the two numbers of a ``GPS(...)``/``HOME(...)``.

    DJI wrote these in either order, depending on the model. A number past 90
    can only be a longitude. When both fit in a latitude, the layout of the
    rest of the *cue* decides: the compact and the Mavic Pro layouts are
    longitude-first, anything else is latitude-first (Matrice 300).
    """
    if abs(second) > 90.0:
        return first, second
    if (
        abs(first) > 90.0
        or _COMPACT_CUE_RE.search(cue)
        or _HOME_DATE_CUE_RE.search(cue)
    ):
        return second, first
    return first, second


# ``GPS(39.90,116.39,69.800)``, ``GPS(36.61,-6.11,0.0M)`` (Matrice 300, unit
# suffix) and ``GPS (-58.85, -34.23, 15)`` (compact layout, space before the
# parenthesis). The third group is the number, the fourth its unit.
_PAREN_GPS_RE = re.compile(
    r"GPS\s*\(([+-]?\d+\.?\d*),\s*([+-]?\d+\.?\d*),\s*([+-]?\d+\.?\d*)([A-Za-z]*)\)"
)


@dataclass
class ParenPosition:
    """Position from a ``GPS(a,b,c)`` cue.

    ``third`` is the last number as written. ``abs_alt`` is that number only
    when it is an altitude, else ``None``.
    """

    lat: float
    lon: float
    third: float
    abs_alt: float | None


def parse_paren_position(text: str) -> ParenPosition | None:
    """Read the ``GPS(...)`` position in cue *text*, or ``None`` without one.

    An altitude has decimals or a unit. The Mavic Pro, Phantom 4 and Mavic Mini
    write a bare whole number instead, which is the satellite count: in the
    public samples it stays between 4 and 19 while the drone climbs 120 m.
    """
    m = _PAREN_GPS_RE.search(text)
    if not m:
        return None
    lat, lon = order_position(float(m.group(1)), float(m.group(2)), text)
    third = float(m.group(3))
    is_altitude = "." in m.group(3) or bool(m.group(4))
    return ParenPosition(lat, lon, third, third if is_altitude else None)


def parse_position(text: str) -> BracketPosition | None:
    """Read the position in cue *text* in either DJI format, or ``None``."""
    position = parse_bracket_position(text)
    if position is not None:
        return position
    paren = parse_paren_position(text)
    if paren is None:
        return None
    return BracketPosition(paren.lat, paren.lon, paren.abs_alt, None)


def _normalize_focal_len(raw: str) -> float | None:
    """Normalize a DJI ``focal_len`` token to a 35mm-equivalent in mm.

    DJI writes it two ways: legacy ``240`` (== 24 mm, x10) and newer literal
    ``24.00``. Values >= 100 are treated as the x10 form. The one ambiguous
    case (a real >= 100 mm-equivalent literal, i.e. a long tele) is rare on the
    supported models; documented in docs/SRT_FORMATS.md.
    """
    try:
        value = float(raw)
    except ValueError:
        return None
    return value / 10.0 if value >= 100.0 else value


def parse_telemetry_samples(srt_path: Path) -> list[TelemetrySample]:
    """Parse an SRT file into :class:`TelemetrySample` records.

    Same GPS extraction as the legacy 4-tuple parser (bracket format, ``GPS(...)``
    compact form, M300 altitude unit suffix, ``(0,0)`` no-fix filtering) plus the
    block's absolute wall-clock datetime when present.
    """
    content = srt_path.read_text(encoding="utf-8")
    blocks = content.strip().split("\n\n")
    samples: list[TelemetrySample] = []
    for block in blocks:
        lines = block.strip().split("\n")
        if len(lines) < 3:
            continue
        ts_line = lines[1]
        ts_match = re.search(r"(\d{2}:\d{2}:\d{2},\d{3})", ts_line)
        timestamp = ts_match.group(1) if ts_match else ""
        tele_line = " ".join(lines[2:])
        # The closing tag is written last, so it proves the cue is whole.
        complete = "</font>" in tele_line
        if "<font" in tele_line:
            tele_line = re.sub(r"<[^>]+>", "", tele_line)
        dt = _parse_srt_datetime(tele_line)
        rel_match = re.search(r"rel_alt:\s*([+-]?\d+\.?\d*)", tele_line)
        focal_match = re.search(r"\[focal_len\s*:\s*([+-]?\d+\.?\d*)", tele_line)
        gb_yaw_match = re.search(r"gb_yaw:\s*([+-]?\d+\.?\d*)", tele_line)
        gb_pitch_match = re.search(r"gb_pitch:\s*([+-]?\d+\.?\d*)", tele_line)
        rel_alt = float(rel_match.group(1)) if rel_match else None
        focal_len = _normalize_focal_len(focal_match.group(1)) if focal_match else None
        gimbal_yaw = float(gb_yaw_match.group(1)) if gb_yaw_match else None
        gimbal_pitch = float(gb_pitch_match.group(1)) if gb_pitch_match else None
        position = parse_bracket_position(tele_line)
        if position is not None:
            if position.abs_alt is None and position.rel_alt is None and not complete:
                # Every bracket format but the early Mavic 2 one carries an
                # altitude after the coordinates, so without it the block was
                # cut mid-write (drone powered off while flushing the final
                # block). Drop the sample rather than fabricate alt=0.0.
                continue
            lat, lon = position.lat, position.lon
            # 0.0 stands for "not recorded", as in the video readers.
            alt = position.abs_alt if position.abs_alt is not None else 0.0
            rel_alt = position.rel_alt
        else:
            paren = parse_paren_position(tele_line)
            if paren is None:
                continue
            # The raw third number, which on some models is no altitude.
            lat, lon, alt = paren.lat, paren.lon, paren.third
        # Skip pre-GPS-lock ``(0, 0)`` no-fix frames so exported tracks do
        # not include Null Island points.
        if is_gps_fix(lat, lon):
            samples.append(
                TelemetrySample(
                    lat,
                    lon,
                    alt,
                    timestamp,
                    dt,
                    rel_alt=rel_alt,
                    focal_len=focal_len,
                    gimbal_yaw=gimbal_yaw,
                    gimbal_pitch=gimbal_pitch,
                )
            )
    return samples


def load_samples(path: Path) -> list[TelemetrySample]:
    """Load telemetry samples from an SRT, an Autel ``.ass``, or a video.

    SRT and ``.ass`` files are parsed directly. Videos are read via the
    ExifTool-backed :mod:`dji_metadata_embedder.mp4_telemetry` extractor.
    Imported lazily to avoid a module-load cycle (``mp4_telemetry`` imports
    from this module).
    """
    from .mp4_telemetry import extract_samples, is_video

    path = Path(path)
    if path.suffix.lower() == ".ass":
        return parse_autel_ass_text(path.read_text(encoding="utf-8-sig"))
    if is_video(path):
        return extract_samples(path)
    return parse_telemetry_samples(path)


def parse_telemetry_points(srt_path: Path) -> list[tuple[float, float, float, str]]:
    """Parse an SRT file into a list of (lat, lon, alt, timestamp).

    Backwards-compatible 4-tuple view over :func:`parse_telemetry_samples`.
    """
    return [(s.lat, s.lon, s.alt, s.cue) for s in parse_telemetry_samples(srt_path)]


def redact_coords(
    coords: list[tuple[float, float]], mode: str
) -> list[tuple[float, float]]:
    """Redact or fuzz coordinate list based on ``mode``."""
    if mode == "drop":
        return []
    if mode == "fuzz":
        return [(round(lat, 3), round(lon, 3)) for lat, lon in coords]
    return coords


@dataclass
class Home:
    """The drone's recorded HOME (launch) point — the operator's location.

    Extracted only on explicit opt-in (``--extract-home``) and always passed
    through :func:`redact_home`. Never written into the embedded MP4.
    """

    lat: float
    lon: float
    alt: float | None = None


# Autel number: optional fraction, and the 2019 firmware bug that writes a
# second minus immediately after the decimal (``-117.-9605``). The sign in
# front of the integer is the real sign; the extra minus is dropped by
# :func:`_normalize_autel_number`.
_AUTEL_NUM = r"([+-]?\d+(?:\.-?\d*)?)"
_AUTEL_HEMI = rf"([NSEW])\s*:\s*{_AUTEL_NUM}"
# Letter form, either axis first: HOME(W: 109.3, N: 40.7) / HOME(S: 33.9, E: 18.4).
_AUTEL_HOME_HEMI_RE = re.compile(rf"HOME\s*\(\s*{_AUTEL_HEMI}\s*,\s*{_AUTEL_HEMI}\s*\)")
# Signed two-component form, longitude first when it is Autel:
# HOME(-117.9606, 33.6324). A closing paren (no third altitude component)
# leaves DJI's ``HOME (lon, lat, altm)`` to the DJI regex below.
_AUTEL_HOME_SIGNED_RE = re.compile(rf"HOME\s*\(\s*{_AUTEL_NUM}\s*,\s*{_AUTEL_NUM}\s*\)")
# GPS with hemisphere letters, then altitude (optional ``m``).
_AUTEL_GPS_HEMI_RE = re.compile(
    rf"GPS\s*\(\s*{_AUTEL_HEMI}\s*,\s*{_AUTEL_HEMI}\s*,\s*{_AUTEL_NUM}\s*m?"
)
# GPS(lon, lat, alt) with no letters. Only used inside an .ass cue, where
# longitude-first is the Autel convention; DJI SRT GPS comes in either order
# and is parsed elsewhere.
_AUTEL_GPS_SIGNED_RE = re.compile(
    rf"GPS\s*\(\s*{_AUTEL_NUM}\s*,\s*{_AUTEL_NUM}\s*,\s*{_AUTEL_NUM}\s*m?"
)
# G.PRY (pitch, roll, yaw) — same component order as DJI's token. The degree
# symbol is optional. Roll is not stored; footprints use pitch and yaw.
_AUTEL_GPRY_RE = re.compile(
    r"G\.PRY\s*\(\s*([+-]?\d+\.?\d*)\s*°?\s*,\s*"
    r"([+-]?\d+\.?\d*)\s*°?\s*,\s*([+-]?\d+\.?\d*)"
)
_AUTEL_REH_RE = re.compile(r"ReH\s*:\s*([+-]?\d+\.?\d*)")
# 2019.9.8 16:49:24 and 2023-09-12 10:28:07. Not DJI's millisecond form.
_AUTEL_DT_RE = re.compile(
    r"(?<!\d)(\d{4})[.-](\d{1,2})[.-](\d{1,2})[ T](\d{1,2}):(\d{2}):(\d{2})"
)
_ASS_TIME_RE = re.compile(r"(\d+):(\d{2}):(\d{2})\.(\d{1,3})")
# A two-component signed HOME whose magnitudes both fit in a latitude is
# indistinguishable from DJI Format 2 unless the rest of the cue is Autel.
# DJI never writes a hemisphere letter inside GPS(), a ReH token, or a minus
# sign after the decimal point. F.PRY is intentionally absent: DJI Format 2c
# uses it too.
_AUTEL_CONTEXT_RE = re.compile(r"GPS\s*\(\s*[NSEW]\s*:|ReH\s*:|\d+\.-\d+")
_BROKEN_DECIMAL_RE = re.compile(r"(\d)\.-(\d)")


def _normalize_autel_number(raw: str) -> float:
    """Parse an Autel coordinate or altitude, repairing ``-117.-9605``.

    The extra minus sits after the decimal and is not a second sign. The
    sign in front of the integer part is kept.
    """
    return float(_BROKEN_DECIMAL_RE.sub(r"\1.\2", raw.strip()))


def _signed_by_hemisphere(letter: str | None, raw: str) -> float:
    """Apply an ``N``/``S``/``E``/``W`` letter, or keep the numeric sign.

    When a letter is present it wins: ``W: -117.-9605`` and ``W: 109.3``
    are both west. The 2019 letters repeat the sign; the 2023 letters are
    the only sign.
    """
    value = _normalize_autel_number(raw)
    if letter is None:
        return value
    magnitude = abs(value)
    if letter.upper() in ("S", "W"):
        return -magnitude
    return magnitude


def _pair_by_hemisphere(
    letter_a: str, raw_a: str, letter_b: str, raw_b: str
) -> tuple[float, float] | None:
    """Return ``(lat, lon)`` from two lettered components, in either order."""
    coords: dict[str, float] = {}
    for letter, raw in ((letter_a, raw_a), (letter_b, raw_b)):
        if letter.upper() in ("N", "S"):
            axis = "lat"
        elif letter.upper() in ("E", "W"):
            axis = "lon"
        else:
            return None
        if axis in coords:
            return None
        coords[axis] = _signed_by_hemisphere(letter, raw)
    if "lat" not in coords or "lon" not in coords:
        return None
    return coords["lat"], coords["lon"]


def _parse_autel_home(text: str) -> "Home | None":
    """Longitude-first Autel HOME, or ``None`` when the line is DJI's.

    Letter form is unambiguous. The signed two-component form is Autel when
    the first magnitude cannot be a latitude (``|lon| > 90``) or the
    surrounding text carries an Autel marker. Anything else is left for the
    DJI regex, including ``HOME (lon, lat, altm)``.
    """
    hemi = _AUTEL_HOME_HEMI_RE.search(text)
    if hemi:
        pair = _pair_by_hemisphere(
            hemi.group(1), hemi.group(2), hemi.group(3), hemi.group(4)
        )
        if pair is None:
            return None
        lat, lon = pair
        return Home(lat=lat, lon=lon)
    signed = _AUTEL_HOME_SIGNED_RE.search(text)
    if signed is None:
        return None
    first = _normalize_autel_number(signed.group(1))
    second = _normalize_autel_number(signed.group(2))
    if abs(second) > 90.0:
        return None
    if abs(first) > 90.0 or _AUTEL_CONTEXT_RE.search(text):
        return Home(lat=second, lon=first)
    return None


def _ass_time_to_cue(value: str) -> str:
    """ASS ``H:MM:SS.cs`` (1–3 fractional digits) to an SRT ``HH:MM:SS,mmm`` cue."""
    match = _ASS_TIME_RE.fullmatch(value.strip())
    if match is None:
        return ""
    hours, minutes, seconds, frac = match.groups()
    millis = int(frac) * (10 ** (3 - len(frac)))
    return f"{int(hours):02d}:{minutes}:{seconds},{millis:03d}"


def _iter_ass_dialogues(text: str):
    """Yield ``(start, end, payload)`` for Dialogue lines inside ``[Events]``."""
    in_events = False
    for raw in text.splitlines():
        line = raw.strip()
        lowered = line.lower()
        if lowered == "[events]":
            in_events = True
            continue
        if in_events and line.startswith("[") and line.endswith("]"):
            break
        if not in_events or not lowered.startswith("dialogue:"):
            continue
        body = line.split(":", 1)[1].lstrip()
        # The text field is last and may itself contain commas.
        parts = body.split(",", 9)
        if len(parts) < 10:
            continue
        yield parts[1].strip(), parts[2].strip(), parts[9]


def _autel_datetime(text: str) -> datetime | None:
    match = _AUTEL_DT_RE.search(text)
    if match is None:
        return None
    year, month, day, hour, minute, second = (int(group) for group in match.groups())
    try:
        # Naive on purpose: Autel writes the camera's wall clock, not UTC.
        return datetime(year, month, day, hour, minute, second)  # noqa: DTZ001
    except ValueError:
        return None


def parse_autel_ass_text(text: str) -> list[TelemetrySample]:
    """Parse an Autel ``.ass`` document into GPS-fixed samples.

    Dialogue payloads are split on the ASS hard break ``\\N``. Both the
    2019 signed style (``GPS(W: -117.-9605, N: 33.6323, -37)``, longitude
    first, broken decimals) and the later letter style (``GPS(W: 109.3, N:
    40.7, 2371.76m)``, unsigned magnitudes) are accepted. Timestamps are
    local. Gimbal ``G.PRY`` is pitch, roll, yaw.
    """
    samples: list[TelemetrySample] = []
    for start, _end, payload in _iter_ass_dialogues(text):
        body = payload.replace("\\N", "\n").replace("\\n", "\n")
        lat: float | None = None
        lon: float | None = None
        alt: float | None = None
        hemi = _AUTEL_GPS_HEMI_RE.search(body)
        if hemi:
            pair = _pair_by_hemisphere(
                hemi.group(1), hemi.group(2), hemi.group(3), hemi.group(4)
            )
            if pair is None:
                continue
            lat, lon = pair
            alt = _normalize_autel_number(hemi.group(5))
        else:
            signed = _AUTEL_GPS_SIGNED_RE.search(body)
            if signed is None:
                continue
            lon = _normalize_autel_number(signed.group(1))
            lat = _normalize_autel_number(signed.group(2))
            alt = _normalize_autel_number(signed.group(3))
        if abs(lat) > 90.0 or abs(lon) > 180.0 or not is_gps_fix(lat, lon):
            continue
        relative = _AUTEL_REH_RE.search(body)
        pry = _AUTEL_GPRY_RE.search(body)
        samples.append(
            TelemetrySample(
                lat,
                lon,
                alt,
                _ass_time_to_cue(start),
                _autel_datetime(body),
                rel_alt=float(relative.group(1)) if relative else None,
                gimbal_pitch=float(pry.group(1)) if pry else None,
                gimbal_yaw=float(pry.group(3)) if pry else None,
            )
        )
    return samples


# Every Autel cue carries a GPS( token; ordinary captions never do.
_AUTEL_GPS_TOKEN_RE = re.compile(r"GPS\s*\(")


def is_autel_ass(path: Path) -> bool:
    """True when an ``.ass`` file is Autel telemetry, not ordinary captions.

    ``.ass`` is a general subtitle format, so a folder of edited clips can
    hold caption files that are nobody's flight log. A file that cannot be
    read or decoded counts as telemetry: the loader then reports it, which
    is better than dropping a real sidecar without a word.
    """
    try:
        text = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return True
    return any(
        _AUTEL_GPS_TOKEN_RE.search(payload)
        for _start, _end, payload in _iter_ass_dialogues(text)
    )


def autel_ass_to_srt(text: str) -> str:
    """Render Autel ASS dialogue cues as an SRT document.

    Cue times become ``HH:MM:SS,mmm`` and ``\\N`` hard breaks become real
    newlines. The payload text is kept as the drone wrote it (including a
    broken decimal); this is the subtitle track, not the parsed track.
    """
    blocks: list[str] = []
    for index, (start, end, payload) in enumerate(_iter_ass_dialogues(text), start=1):
        body = payload.replace("\\N", "\n").replace("\\n", "\n").strip()
        cue_start = _ass_time_to_cue(start)
        cue_end = _ass_time_to_cue(end) or cue_start
        blocks.append(f"{index}\n{cue_start} --> {cue_end}\n{body}\n")
    return "\n".join(blocks)


# Two documented SRT variants (docs/SRT_FORMATS.md):
#   HOME(39.906206,116.391400) D=5.2m H=1.5m            -> no space, no altitude
#   HOME (-58.847509, -34.232707, -57.98m), D 698.70m,  -> space, altitude with trailing m
# The order of the two coordinates depends on the model, see
# :func:`order_position`. Autel HOME is handled by :func:`_parse_autel_home`
# before this regex runs.
_HOME_RE = re.compile(
    r"HOME\s*\(\s*([+-]?\d+\.?\d*)\s*,\s*([+-]?\d+\.?\d*)"
    r"(?:\s*,\s*([+-]?\d+\.?\d*)\s*m?)?\s*\)"
)


def parse_home(text: str) -> "Home | None":
    """Return the first HOME point in *text*, or ``None``.

    Autel lines are tried first, because they have markers of their own. The
    caller is responsible for gating on the opt-in flag; this function does
    not check it. HOME is constant within a file, so the first match is used.
    """
    autel = _parse_autel_home(text)
    if autel is not None:
        return autel
    m = _HOME_RE.search(text)
    if not m:
        return None
    alt = float(m.group(3)) if m.group(3) is not None else None
    lat, lon = order_position(float(m.group(1)), float(m.group(2)), text)
    return Home(lat=lat, lon=lon, alt=alt)


def redact_home(home: "Home | None", mode: str) -> "Home | None":
    """Apply GPS redaction to a HOME point: ``drop`` -> ``None``; ``fuzz`` ->
    coordinates rounded to 3 decimals (~100 m); ``none`` -> unchanged."""
    if home is None or mode == "drop":
        return None
    if mode == "fuzz":
        return Home(
            lat=round(home.lat, 3),
            lon=round(home.lon, 3),
            alt=round(home.alt, 3) if home.alt is not None else None,
        )
    return home


# Where a telemetry cue can state a position, in every documented format:
#   [latitude: 59.302335] [longitude: 18.203059]   (``longtitude`` on old models)
_BRACKET_POSITION_RE = re.compile(
    r"\[\s*(?:latitude|longt?itude)\s*:[^\]]*\][ \t]*", re.IGNORECASE
)
#   GPS(39.9,116.3,69.8), GPS (-58.8, -34.2, 15), GPS(W: -117.9, N: 33.6, -37), HOME(...)
_PAREN_POSITION_RE = re.compile(
    r"\b(?:GPS|HOME)\s*\([^)\n]*\)?[ \t]*,?[ \t]*", re.IGNORECASE
)
# Decimals past the third. ``\.-?`` also takes Autel's malformed ``-117.-9605``.
_EXTRA_DECIMALS_RE = re.compile(r"(\d\.-?\d{3})\d+")


def redact_telemetry_text(text: str, mode: str) -> str:
    """Redact the positions inside telemetry subtitle text.

    ``drop`` removes every position, ``fuzz`` cuts it to three decimals
    (~100 m) and ``none`` returns *text* unchanged. HOME, the launch point, is
    treated like any other position. Everything else in the cue stays.
    """
    if mode == "none":
        return text
    for pattern in (_BRACKET_POSITION_RE, _PAREN_POSITION_RE):
        if mode == "drop":
            text = pattern.sub("", text)
        else:
            text = pattern.sub(
                lambda m: _EXTRA_DECIMALS_RE.sub(r"\1", m.group(0)), text
            )
    return text


def apply_redaction(telemetry: dict, mode: str) -> None:
    """Modify ``telemetry`` in place according to the redaction ``mode``."""
    telemetry["gps_coords"] = redact_coords(telemetry.get("gps_coords", []), mode)
    if "home" in telemetry:
        telemetry["home"] = redact_home(telemetry["home"], mode)

    if mode == "drop":
        telemetry["first_gps"] = None
        telemetry["avg_gps"] = None
    elif mode == "fuzz":
        if telemetry.get("first_gps"):
            lat, lon = telemetry["first_gps"]
            telemetry["first_gps"] = (round(lat, 3), round(lon, 3))
        if telemetry.get("avg_gps"):
            lat, lon = telemetry["avg_gps"]
            telemetry["avg_gps"] = (round(lat, 3), round(lon, 3))


def setup_logging(
    verbose: bool = False,
    quiet: bool = False,
    json_logs: bool = False,
) -> None:
    """Configure application wide logging.

    All log output goes to stderr (issue #282): stdout is reserved for real
    command output — summaries, exported data, ``--progress jsonl`` events.
    The json_logs branch already logs to stderr (logging's default); the
    Rich branch needs an explicit stderr console because RichHandler's
    default console writes to stdout.
    """
    level = logging.INFO
    if verbose:
        level = logging.DEBUG
    elif quiet:
        level = logging.WARNING

    # Pillow logs every chunk and tag it reads at DEBUG, which buries our own
    # lines under --verbose. Its warnings still come through.
    logging.getLogger("PIL").setLevel(max(level, logging.INFO))

    if json_logs:
        # Use standard logging for JSON output
        logging.basicConfig(
            level=level,
            format="%(message)s",
            datefmt="[%X]",
        )
    else:
        # Use Rich for pretty output
        logging.basicConfig(
            level=level,
            format="%(message)s",
            datefmt="[%X]",
            handlers=[
                RichHandler(
                    rich_tracebacks=True,
                    console=Console(stderr=True),
                )
            ],
        )


def make_logging_nonblocking(
    target: logging.Logger | None = None,
) -> logging.handlers.QueueListener | None:
    """Move *target*'s handler I/O onto a sacrificial listener thread.

    A long-lived server command launched by the GUI logs to a stderr pipe
    the GUI may never read; once the pipe fills, the next log write blocks
    the thread that made it — inside panoedit's save chain that froze every
    later save until the app was closed (#490). After this call the calling
    thread only ever enqueues; the listener thread does the real writes,
    and if those wedge, only the listener wedges.

    The listener thread is a daemon and is deliberately never joined at
    exit: joining would trade the save deadlock for a shutdown hang on the
    same wedged pipe. (``logging.shutdown`` may still flush the wrapped
    handlers at exit via ``logging._handlerList`` — acceptable, since by
    then nothing is holding application locks.) Two known costs of the
    stock ``QueueHandler``: records cross the queue pre-formatted with
    ``exc_info`` stripped, so RichHandler renders plain rather than rich
    tracebacks, and ``args`` are burned into the message string. Both are
    cosmetic here. Returns the listener, or ``None`` when there was
    nothing to wrap (no handlers, or already fully wrapped).
    """
    import queue

    log = target if target is not None else logging.getLogger()
    queued = [h for h in log.handlers if isinstance(h, logging.handlers.QueueHandler)]
    handlers = [h for h in log.handlers if h not in queued]
    if not handlers:
        return None
    q: queue.SimpleQueue = queue.SimpleQueue()
    listener = logging.handlers.QueueListener(q, *handlers, respect_handler_level=True)
    # Existing queue handlers stay wired: dropping one would orphan its
    # listener and silently cut off every handler behind it.
    log.handlers = [*queued, logging.handlers.QueueHandler(q)]
    listener.start()
    return listener


def get_tool_versions() -> dict[str, str]:
    """Get versions of external tools if available."""
    import os
    import platform
    from pathlib import Path

    tools = {"ffmpeg": ["ffmpeg", "-version"], "exiftool": ["exiftool", "-ver"]}
    versions: dict[str, str] = {}

    # Add dji-embed bin directory to PATH temporarily (Windows only)
    original_path = os.environ.get("PATH", "")
    path_modified = False

    if platform.system() == "Windows":
        bin_dir = Path.home() / "AppData" / "Local" / "dji-embed" / "bin"
        if bin_dir.exists() and str(bin_dir) not in original_path:
            os.environ["PATH"] = str(bin_dir) + os.pathsep + original_path
            path_modified = True

    try:
        for name, cmd in tools.items():
            # Check environment variables first (set by bootstrap script)
            env_var = f"DJIEMBED_{name.upper()}_PATH"
            tool_path = os.environ.get(env_var)

            if name == "exiftool":
                # Shared resolver: env override → provisioned copy → PATH
                from .utils.exiftool import exiftool_exe

                test_cmd = [exiftool_exe()] + cmd[1:]
            elif tool_path and Path(tool_path).exists():
                test_cmd = [tool_path] + cmd[1:]
            else:
                test_cmd = cmd

            try:
                result = subprocess.run(
                    test_cmd,
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                )
                if result.returncode == 0:
                    output = result.stdout or result.stderr
                    # Parse version from output
                    if name == "ffmpeg":
                        # Extract version from "ffmpeg version X.Y.Z" line
                        import re

                        match = re.search(r"ffmpeg version ([^\s]+)", output)
                        if match:
                            versions[name] = match.group(1)
                        else:
                            versions[name] = "unknown"
                    elif name == "exiftool":
                        # ExifTool returns just the version number
                        versions[name] = output.strip()
                    else:
                        versions[name] = "detected"
                else:
                    versions[name] = "not available"
            except (
                subprocess.TimeoutExpired,
                subprocess.SubprocessError,
                FileNotFoundError,
            ):
                versions[name] = "not available"
    finally:
        # Restore original PATH
        if path_modified:
            os.environ["PATH"] = original_path

    return versions


def check_dependencies() -> tuple[bool, list[str]]:
    """Return ``(True, [])`` if external tools are available."""
    import os
    import platform
    from pathlib import Path

    tools = {"ffmpeg": ["ffmpeg", "-version"], "exiftool": ["exiftool", "-ver"]}
    missing: list[str] = []

    # Add dji-embed bin directory to PATH temporarily (Windows only)
    original_path = os.environ.get("PATH", "")
    path_modified = False

    if platform.system() == "Windows":
        bin_dir = Path.home() / "AppData" / "Local" / "dji-embed" / "bin"
        if bin_dir.exists() and str(bin_dir) not in original_path:
            os.environ["PATH"] = str(bin_dir) + os.pathsep + original_path
            path_modified = True

    try:
        for name, cmd in tools.items():
            # Check environment variables first (set by bootstrap script)
            env_var = f"DJIEMBED_{name.upper()}_PATH"
            tool_path = os.environ.get(env_var)

            if tool_path and Path(tool_path).exists():
                # Use the explicit path from environment variable
                test_cmd = [tool_path] + cmd[1:]
                try:
                    subprocess.run(test_cmd, capture_output=True, check=True)
                    continue  # Tool found, skip to next
                except (subprocess.CalledProcessError, FileNotFoundError):
                    pass  # Fall through to normal check

            # Copy provisioned via `dji-embed doctor --install exiftool`
            if name == "exiftool":
                from .utils.provision import provisioned_exiftool

                prov = provisioned_exiftool()
                if prov is not None:
                    try:
                        subprocess.run(
                            [str(prov), "-ver"], capture_output=True, check=True
                        )
                        continue  # Tool found, skip to next
                    except (subprocess.CalledProcessError, OSError):
                        pass  # Fall through to normal check

            # Normal check
            try:
                # Use shell=True on Windows to find executables in PATH
                subprocess.run(
                    cmd,
                    capture_output=True,
                    check=True,
                    shell=(platform.system() == "Windows"),
                )
            except (subprocess.CalledProcessError, FileNotFoundError):
                missing.append(name)
    finally:
        # Restore original PATH if we modified it
        if path_modified:
            os.environ["PATH"] = original_path

    return (not missing), missing


def parse_dji_srt(srt_path: Path) -> dict:
    """Standalone wrapper around :class:`DJIMetadataEmbedder` parsing."""
    from .embedder import DJIMetadataEmbedder

    embedder = DJIMetadataEmbedder(str(srt_path.parent))
    return embedder.parse_dji_srt(srt_path)
