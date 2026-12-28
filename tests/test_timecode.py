"""Start timecode from a ``tmcd`` track, on hand-built files (ExifTool and
FFmpeg are not needed). The layout follows what FFmpeg's ``-timecode`` writes."""

import json
import struct
import subprocess
from fractions import Fraction

import pytest

from dji_metadata_embedder.geo import clipprobe
from dji_metadata_embedder.geo.timecode import TimecodeError, read_start

F25 = Fraction(25)
F2997 = Fraction(30000, 1001)
F5994 = Fraction(60000, 1001)


def _box(kind, data):
    return struct.pack(">I4s", len(data) + 8, kind) + data


def _full(kind, data):
    return _box(kind, bytes(4) + data)


def _trak(handler, stbl=b""):
    hdlr = _full(b"hdlr", b"mhlr" + handler + bytes(12))
    return _box(b"trak", _box(b"mdia", hdlr + _box(b"minf", _box(b"stbl", stbl))))


def _movie(number, timescale, frame_duration, *, co64=False, entry=b"tmcd"):
    """ftyp, mdat holding the frame number, then moov with two tracks."""
    ftyp = _box(b"ftyp", b"qt  " + bytes(4))
    mdat = _box(b"mdat", b"junk" + struct.pack(">I", number))
    offset = len(ftyp) + 12
    nominal = round(timescale / frame_duration)
    desc = bytes(6) + struct.pack(
        ">HIIIIBx", 1, 0, 0, timescale, frame_duration, nominal
    )
    stsd = _full(b"stsd", struct.pack(">I", 1) + _box(entry, desc))
    chunks = (
        _full(b"co64", struct.pack(">IQ", 1, offset))
        if co64
        else _full(b"stco", struct.pack(">II", 1, offset))
    )
    moov = _box(b"moov", _trak(b"vide") + _trak(b"tmcd", stsd + chunks))
    return ftyp + mdat + moov


@pytest.fixture
def clip(tmp_path):
    def write(data):
        path = tmp_path / "clip.mov"
        path.write_bytes(data)
        return path

    return write


@pytest.mark.parametrize("co64", [False, True])
def test_reads_the_first_frame_number(clip, co64):
    path = clip(_movie(90005, 25, 1, co64=co64))  # 01:00:00:05
    assert read_start(path, F25) == Fraction(90005, 25)


@pytest.mark.parametrize(
    "number",
    [
        108005,  # 01:00:00:05 non-drop
        107897,  # 01:00:00;05 drop-frame: 108 labels skipped, frames counted
    ],
)
def test_ntsc_start_is_on_the_frame_grid(clip, number):
    path = clip(_movie(number, 30000, 1001))
    assert read_start(path, F2997) == Fraction(number * 1001, 30000)


def test_a_2997_clip_labelled_30_counts_the_clips_frames(clip):
    path = clip(_movie(108000, 30, 1))
    assert read_start(path, F2997) == Fraction(108000 * 1001, 30000)


def test_60p_clip_with_30_fps_timecode(clip):
    path = clip(_movie(1000, 30000, 1001))
    assert read_start(path, F5994) == Fraction(2000 * 1001, 60000)


def test_no_timecode_track(clip):
    assert read_start(clip(_box(b"moov", _trak(b"vide"))), F25) is None
    assert read_start(clip(b""), F25) is None


@pytest.mark.parametrize(
    "data",
    [
        _box(b"moov", _trak(b"tmcd")),
        _movie(1, 25, 1, entry=b"tc64"),
        _movie(0xFFFFFFFF, 25, 1),
        _movie(1, 25, 1, entry=b"tmcd").replace(b"stco", b"free"),
    ],
)
def test_a_broken_timecode_track_is_an_error(clip, data):
    with pytest.raises(TimecodeError):
        read_start(clip(data), F25)


def _probe(monkeypatch, path):
    tags = {
        "QuickTime:Duration": 2.0,
        "Track1:HandlerType": "vide",
        "Track1:VideoFrameRate": 25.0,
        "Track1:ImageWidth": 3840,
        "Track1:ImageHeight": 2160,
    }
    monkeypatch.setattr(
        clipprobe,
        "_run",
        lambda args: subprocess.CompletedProcess(args, 0, json.dumps([tags]), ""),
    )
    return clipprobe.probe_clip(path)


def test_probe_carries_the_start_and_no_warning(clip, monkeypatch):
    f = _probe(monkeypatch, clip(_movie(90000, 25, 1)))
    assert (f.tc_start, f.tc_note) == (Fraction(3600), None)


def test_probe_notes_a_track_it_cannot_read(clip, monkeypatch):
    f = _probe(monkeypatch, clip(_box(b"moov", _trak(b"tmcd"))))
    assert f.tc_start is None and "timecode" in (f.tc_note or "")
