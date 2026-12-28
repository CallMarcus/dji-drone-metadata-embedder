"""djmd TimeStamp is the real recording clock (slow-motion clips): it must
reach TelemetrySample.real_s. Coordinates are synthetic."""

from datetime import datetime, timedelta

import pytest

from dji_metadata_embedder import mp4_telemetry as mt

CREATED = datetime(2026, 8, 15, 12, 19, 32)


def _doc(sample_time, timestamp=None):
    doc = {
        "SampleTime": sample_time,
        "GPSLatitude": 10.0,
        "GPSLongitude": 20.0,
        "AbsoluteAltitude": 100.0,
    }
    if timestamp is not None:
        doc["TimeStamp"] = timestamp
    return doc


def test_djmd_timestamp_maps_to_real_s():
    data = [
        {
            "SourceFile": "x.MP4",
            "Doc1": _doc(0.0, 44.187883),
            "Doc2": _doc(0.0333667, 44.19205),
        }
    ]
    samples, saw = mt._samples_from_exiftool(data)
    assert saw
    assert [s.real_s for s in samples] == [44.187883, 44.19205]


def test_missing_timestamp_leaves_real_s_none():
    data = [{"SourceFile": "x.MP4", "Doc1": _doc(0.0), "Doc2": _doc(0.0333667)}]
    samples, _ = mt._samples_from_exiftool(data)
    assert [s.real_s for s in samples] == [None, None]


def _clip(playback_s, factor, *, hz=10, clock="created", stamps=True, no_fix_s=0.0):
    """ExifTool output for a clip slowed down ``factor`` times. ``clock``:
    "created" is ExifTool's CreateDate + SampleTime, "own" a date the drone
    wrote itself, which runs on real time."""
    docs = {}
    for i in range(int(playback_s * hz) + 1):
        played = i / hz
        doc = _doc(played, 44.187883 + played / factor if stamps else None)
        if played < no_fix_s:
            doc["GPSLatitude"] = doc["GPSLongitude"] = 0.0
        at = CREATED + timedelta(seconds=played / (factor if clock == "own" else 1))
        doc["GPSDateTime"] = f"{at:%Y:%m:%d %H:%M:%S}.{at.microsecond // 1000:03d}Z"
        docs[f"Doc{i + 1}"] = doc
    return [{"SourceFile": "x.MP4", **docs}]


def _offsets(data):
    samples, _ = mt._samples_from_exiftool(data)
    return [(s.dt - CREATED).total_seconds() for s in samples], samples


@pytest.mark.parametrize("factor", [2, 4, 8])
def test_slow_motion_times_run_on_the_recording_clock(factor):
    offsets, samples = _offsets(_clip(80, factor))
    assert offsets[0] == 0.0
    assert offsets[-1] == pytest.approx(80 / factor, abs=0.002)
    assert offsets[400] == pytest.approx(40 / factor, abs=0.002)
    assert samples[-1].cue == "00:01:20,000"  # the cue stays on playback time


def test_short_slow_motion_clip_is_corrected_too():
    offsets, _ = _offsets(_clip(8, 8))
    assert offsets[-1] == pytest.approx(1.0, abs=0.002)


def test_slow_motion_with_a_late_fix_counts_from_the_first_frame():
    offsets, _ = _offsets(_clip(80, 8, no_fix_s=16))
    assert offsets[0] == pytest.approx(2.0, abs=0.002)
    assert offsets[-1] == pytest.approx(10.0, abs=0.002)


def test_records_without_a_timestamp_do_not_block_the_correction():
    data = _clip(80, 8)
    data[0]["Doc900"] = {"SampleTime": 0.0}  # the debug track has no TimeStamp
    offsets, _ = _offsets(data)
    assert offsets[-1] == pytest.approx(10.0, abs=0.002)


@pytest.mark.parametrize(
    "clip",
    [
        _clip(20, 1),
        _clip(20, 1.001),  # clocks drift apart a little at normal speed
        _clip(20, 1 / 30),  # time-lapse
        _clip(80, 8, stamps=False),  # Mini 4 Pro, Mini 5 Pro, Mavic 3
    ],
)
def test_other_clips_keep_exiftools_time(clip):
    offsets, samples = _offsets(clip)
    assert offsets[-1] == pytest.approx((len(samples) - 1) / 10)


def test_a_date_written_by_the_drone_is_left_alone():
    offsets, _ = _offsets(_clip(80, 8, clock="own"))
    assert offsets[-1] == pytest.approx(10.0, abs=0.002)


def test_a_timestamp_running_backwards_is_not_used():
    data = _clip(80, 8)
    data[0]["Doc500"]["TimeStamp"] = 1.0
    offsets, _ = _offsets(data)
    assert offsets[-1] == pytest.approx(80.0)
