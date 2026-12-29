"""Canonical flight-track model built from parsed SRT telemetry.

A :class:`Track` is the single source of truth every exporter and viewer
consumes. Redaction is applied here, once, so no downstream renderer can leak
exact coordinates.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ..mp4_telemetry import is_video
from ..utilities import TelemetrySample, load_samples, redact_coords, resolve_utc_offset


@dataclass
class TrackPoint:
    """One GPS-fixed sample: WGS84 lat/lon, absolute altitude (m), raw cue time,
    best-effort UTC datetime, and optional footprint inputs (AGL via rel_alt,
    35mm-equivalent focal length, gimbal yaw/pitch) when the format carries them.

    ``segment`` is the index of the source recording a point came from: DJI
    closes the container at 4 GB and keeps recording, so one flight can span
    several files. It rides on the point because :func:`_decimate_points` thins
    the track after joining, which would invalidate any boundary index.
    """

    lat: float
    lon: float
    alt: float
    timestamp: str
    utc: datetime | None = None
    rel_alt: float | None = None
    focal_len: float | None = None
    gimbal_yaw: float | None = None
    gimbal_pitch: float | None = None
    segment: int = 0


@dataclass
class Track:
    """A named ordered sequence of :class:`TrackPoint`.

    ``segments`` lists the source file names when the track was stitched from
    size-split recordings (see :func:`..flightmap.join_split_flights`); it is
    ``None`` for a track built from a single file.

    ``media`` holds one href per entry of ``segments`` (or a single-element
    list for an unsplit flight) once :func:`..media.resolve_media` has run;
    ``None`` means no video was linked or none was found.

    ``utc_source`` records whether point UTCs came from telemetry datetimes
    or were synthesized from the file mtime, because the SRT logs no datetime
    or its timezone is unknown. The flight record and the airspace popups
    label the first case and show logged local times in the second.

    ``local_start`` is the first wall-clock time the SRT logged, set only when
    its timezone is unknown: the point UTCs then hold the file's saved time,
    so summaries show this instead (#695).

    ``local_offset`` is the resolved local→UTC offset (local = utc +
    offset): the explicit ``--tz-offset`` or the auto-detected one for SRT,
    the explicit offset only for video (whose telemetry is already UTC),
    ``None`` when unknown. The flight record's cover table prints local
    times from it (#422).
    """

    name: str
    points: list[TrackPoint]
    segments: list[str] | None = None
    media: list[str | None] | None = None
    utc_source: str = "telemetry"
    local_offset: timedelta | None = None
    local_start: datetime | None = None

    @property
    def local_shift(self) -> timedelta | None:
        """What to add to a point UTC to get the logged local time back, when
        the timezone is unknown and the UTCs hold the file's saved time (#713).
        ``None`` in every other case."""
        if self.local_start is None or not self.points or self.points[0].utc is None:
            return None
        return self.local_start - self.points[0].utc


def _cue_seconds(cue: str) -> float | None:
    """Convert an SRT cue ``HH:MM:SS,mmm`` into total seconds.

    ``None`` for an unparseable cue: 0.0 would masquerade as the video's
    first frame, and the 3D map's crossfade would silently show frame zero
    while its HUD reports a later second (#384). Callers that only need a
    clock offset fall back to 0.0 themselves — a degraded clock is clamped
    downstream, but a fabricated media timecode is not recoverable.
    """
    m = re.match(r"(\d{2}):(\d{2}):(\d{2}),(\d{3})", cue)
    if not m:
        return None
    h, mnt, s, ms = (int(g) for g in m.groups())
    return h * 3600 + mnt * 60 + s + ms / 1000.0


def build_track(
    srt_file: Path | str,
    redact: str = "none",
    tz_offset: timedelta | None = None,
) -> Track:
    """Build a :class:`Track` from a DJI ``.SRT`` or a video (MP4/MOV).

    SRT ``dt`` is local wall-clock, so its UTC is resolved from ``tz_offset`` or
    the file mtime (unchanged behaviour). A video's ``dt`` is already absolute
    UTC (ExifTool ``GPSDateTime``), so it is used directly with a zero offset.
    ``redact`` mirrors the embed pipeline: ``"drop"`` empties the track,
    ``"fuzz"`` coarsens to ~100 m, ``"none"`` keeps coordinates.
    """
    path = Path(srt_file)
    samples = load_samples(path)
    if is_video(path):
        return build_track_from_samples(
            path.stem, samples, redact, assume_utc=True, tz_offset=tz_offset
        )
    mtime_utc = datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).replace(
        tzinfo=None
    )
    return build_track_from_samples(
        path.stem, samples, redact, tz_offset=tz_offset, mtime_utc=mtime_utc
    )


def build_track_from_samples(
    name: str,
    samples: list[TelemetrySample],
    redact: str = "none",
    *,
    assume_utc: bool = False,
    tz_offset: timedelta | None = None,
    mtime_utc: datetime | None = None,
) -> Track:
    """Assemble a :class:`Track` from samples, resolving each point's UTC.

    ``assume_utc`` (video): each ``sample.dt`` is already UTC -> zero offset.
    Otherwise (SRT): resolve the local->UTC offset from ``tz_offset``/``mtime_utc``
    and synthesise a monotonic UTC from the cue when a sample has no datetime.
    """
    if assume_utc:
        offset: timedelta | None = timedelta(0)
        abs_times: list[datetime] = []
    else:
        abs_times = [s.dt for s in samples if s.dt is not None]
        assert mtime_utc is not None, "mtime_utc is required when assume_utc is False"
        offset = resolve_utc_offset(abs_times, tz_offset, mtime_utc)
    utc_source = "telemetry"
    local_start: datetime | None = None
    if offset is None:
        # No datetime at all, or one whose timezone could not be detected.
        utc_source = "mtime"
        local_start = abs_times[0] if abs_times else None
    base_cue = (_cue_seconds(samples[0].cue) or 0.0) if samples else 0.0

    coords = redact_coords([(s.lat, s.lon) for s in samples], redact)
    if redact == "drop":
        return Track(name=name, points=[], local_offset=None)
    if len(coords) != len(samples):
        raise ValueError(
            f"redact_coords returned {len(coords)} coords for {len(samples)} "
            f"points (mode={redact!r}); cannot preserve alt/timestamp alignment"
        )
    points: list[TrackPoint] = []
    for c, s in zip(coords, samples):
        if s.dt is not None and offset is not None:
            utc = s.dt - offset
        elif mtime_utc is not None:
            utc = mtime_utc + timedelta(seconds=(_cue_seconds(s.cue) or 0.0) - base_cue)
        else:
            utc = None
        points.append(
            TrackPoint(
                lat=c[0],
                lon=c[1],
                alt=s.alt,
                timestamp=s.cue,
                utc=utc,
                rel_alt=s.rel_alt,
                focal_len=s.focal_len,
                gimbal_yaw=s.gimbal_yaw,
                gimbal_pitch=s.gimbal_pitch,
            )
        )
    # Video telemetry is already UTC, so its local offset is only known
    # when the user stated one; SRT keeps the resolved (explicit or
    # auto-detected) offset, or None when nothing carried a datetime.
    return Track(
        name=name,
        points=points,
        utc_source=utc_source,
        local_offset=tz_offset if assume_utc else offset,
        local_start=local_start,
    )
