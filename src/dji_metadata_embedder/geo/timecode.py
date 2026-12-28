"""Start timecode of an MP4/MOV, read from its ``tmcd`` track.

ExifTool reports that a timecode track exists but not its value, which sits
in the track's first media sample: one frame number. An editor addresses the
clip from that number, so the timeline's markers have to start there too.
Only box headers and the few small boxes needed are read, never the media.
"""

from __future__ import annotations

import struct
from collections.abc import Iterator
from fractions import Fraction
from pathlib import Path
from typing import BinaryIO

# Timecode counts whole frames, so 29.97 fps is often labelled 30. Rates
# closer than this are the same rate.
_SAME_RATE = Fraction(1, 200)
# Timecode wraps at 24 hours; the margin is non-drop 29.97 fps, which runs
# 0.1 % slower than the clock. Anything later is damage or a negative start.
_MAX_START_S = 86_400 * Fraction(1001, 1000)

Box = tuple[bytes, int, int]  # type, start and end of the content


class TimecodeError(RuntimeError):
    """There is a timecode track, but its start can't be read."""


def _boxes(fh: BinaryIO, start: int, end: int) -> Iterator[Box]:
    pos = start
    while pos + 8 <= end:
        fh.seek(pos)
        head = fh.read(16)
        if len(head) < 8:
            return
        size, kind = struct.unpack(">I4s", head[:8])
        body = pos + 8
        if size == 1 and len(head) == 16:  # 64-bit size follows the type
            size, body = struct.unpack(">Q", head[8:])[0], pos + 16
        elif size == 0:  # runs to the end of its parent
            size = end - pos
        if size < body - pos:
            return
        yield kind, body, min(pos + size, end)
        pos += size


def _find(fh: BinaryIO, parent: Box, *path: bytes) -> Box | None:
    box: Box | None = parent
    for name in path:
        if box is None:
            return None
        box = next((b for b in _boxes(fh, box[1], box[2]) if b[0] == name), None)
    return box


def _unpack(fh: BinaryIO, box: Box | None, fmt: str, offset: int) -> tuple[int, ...]:
    """``fmt`` at ``offset`` into the box, which must hold it."""
    size = struct.calcsize(fmt)
    if box is None or box[1] + offset + size > box[2]:
        raise TimecodeError("incomplete timecode track")
    fh.seek(box[1] + offset)
    return struct.unpack(fmt, fh.read(size))


def _track_start(fh: BinaryIO, stbl: Box, rate: Fraction) -> Fraction:
    # stsd: version/flags and entry count, then the entry: size, type,
    # 6 reserved bytes, data reference, reserved, flags, timescale, frame
    # duration. The type is tmcd: a 32-bit frame number per sample.
    stsd = _find(fh, stbl, b"stsd")
    kind, timescale, frame_duration = _unpack(fh, stsd, ">4s16xII", 12)
    if kind != b"tmcd" or not timescale or not frame_duration:
        raise TimecodeError("unknown timecode format")
    chunks = _find(fh, stbl, b"stco")
    if chunks is not None:
        (offset,) = _unpack(fh, chunks, ">I", 8)
    else:
        (offset,) = _unpack(fh, _find(fh, stbl, b"co64"), ">Q", 8)
    fh.seek(offset)
    (number,) = struct.unpack(">I", fh.read(4))
    # Drop-frame timecode skips labels, not frames, and the number stored is
    # already the frame count. So drop and non-drop convert the same way.
    tc_rate = Fraction(timescale, frame_duration)
    if number / tc_rate > _MAX_START_S:
        raise TimecodeError("timecode past 24 hours")
    if abs(tc_rate / rate - 1) <= _SAME_RATE:
        return number / rate
    return round(number / tc_rate * rate) / rate


def read_start(path: Path, rate: Fraction) -> Fraction | None:
    """Start timecode in seconds on the clip's ``rate`` grid.

    ``None`` when the clip has no timecode track. Raises
    :class:`TimecodeError` when it has one that can't be read.
    """
    try:
        with open(path, "rb") as fh:
            size = fh.seek(0, 2)
            moov = _find(fh, (b"", 0, size), b"moov")
            if moov is None:
                return None
            for trak in _boxes(fh, moov[1], moov[2]):
                if trak[0] != b"trak":
                    continue
                mdia = _find(fh, trak, b"mdia")
                hdlr = _find(fh, mdia, b"hdlr") if mdia else None
                if mdia is None or hdlr is None:
                    continue
                if _unpack(fh, hdlr, ">4s", 8) != (b"tmcd",):
                    continue
                stbl = _find(fh, mdia, b"minf", b"stbl")
                if stbl is None:
                    raise TimecodeError("incomplete timecode track")
                return _track_start(fh, stbl, rate)
    except (OSError, struct.error) as exc:
        raise TimecodeError("unreadable timecode track") from exc
    return None
