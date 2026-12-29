"""Mavic Pro and Matrice 300 write the date as ``2017.08.05 14:11:51`` (#702)."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from dji_metadata_embedder.geo.slowmo import slowmo_factor
from dji_metadata_embedder.geo.track import build_track
from dji_metadata_embedder.telemetry_converter import (
    extract_telemetry_to_csv,
    extract_telemetry_to_gpx,
    summarize_sun,
)
from dji_metadata_embedder.utilities import (
    _parse_srt_datetime,
    parse_telemetry_samples,
)

from .test_convert_paren_gps import _rows, _srt
from .test_coordinate_order import M300, MAVIC_PRO, P4P

# Older firmware leaves the leading zeros out (public old_format.SRT).
OLD_MAVIC_PRO = MAVIC_PRO.replace("2017.08.05", "2017.8.5")
QUEENSLAND = timedelta(hours=10)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("2017.08.05 14:11:51", datetime(2017, 8, 5, 14, 11, 51)),
        ("2017.8.5 14:11:51", datetime(2017, 8, 5, 14, 11, 51)),
        ("2022.06.21 16:06:17 GPS(", datetime(2022, 6, 21, 16, 6, 17)),
        ("2024-01-15 14:30:22,123", datetime(2024, 1, 15, 14, 30, 22, 123000)),
        ("2017.13.45 14:11:51", None),
        ("firmware 12017.08.05 14:11:51", None),
        ("no date", None),
    ],
)
def test_parse(text: str, expected: datetime | None) -> None:
    assert _parse_srt_datetime(text) == expected


@pytest.mark.parametrize("cue", [MAVIC_PRO, OLD_MAVIC_PRO], ids=["new", "old"])
def test_mavic_pro_exports(tmp_path: Path, cue: str) -> None:
    srt = _srt(tmp_path, cue)

    sun = summarize_sun(srt, tz_offset=QUEENSLAND)
    assert sun["utc_start"] == "2017-08-05T04:11:51Z"
    assert (sun["sun_computed"], sun["flags"]) == (1, [])
    # Early afternoon in the southern winter: the sun is high in the north-west.
    assert 300 < sun["azimuth_start"] < 340
    assert 35 < sun["elevation_max"] < 50

    gpx = extract_telemetry_to_gpx(srt, tz_offset=QUEENSLAND).read_text("utf-8")
    assert gpx.count("<time>2017-08-05T04:11:51Z</time>") == 2  # metadata + point

    (row,) = _rows(extract_telemetry_to_csv(srt, tz_offset=QUEENSLAND))
    assert row["datetime_utc"] == "2017-08-05T04:11:51Z"
    assert float(row["sun_elevation"]) == sun["elevation_max"]


def test_matrice_300_sun(tmp_path: Path) -> None:
    sun = summarize_sun(_srt(tmp_path, M300), tz_offset=timedelta(hours=2))
    assert sun["utc_start"] == "2022-06-21T14:06:17Z"
    assert sun["sun_computed"] == 1


def test_no_date_still_gives_no_sun(tmp_path: Path) -> None:
    sun = summarize_sun(_srt(tmp_path, P4P), tz_offset=timedelta(hours=2))
    assert (sun["points"], sun["flags"]) == (1, ["sun_not_computable"])


def test_track_uses_the_logged_time(tmp_path: Path) -> None:
    track = build_track(_srt(tmp_path, MAVIC_PRO), tz_offset=QUEENSLAND)
    assert track.utc_source == "telemetry"
    assert track.points[0].utc == datetime(2017, 8, 5, 4, 11, 51)


def test_whole_second_clock_is_not_slow_motion(tmp_path: Path) -> None:
    """Cues are a second apart and now and then two share the same second."""
    seconds = [51, 52, 53, 53, 55, 56, 57]
    cues = [MAVIC_PRO.replace("14:11:51", f"14:11:{s}") for s in seconds]
    samples = parse_telemetry_samples(_srt(tmp_path, *cues))
    assert slowmo_factor(samples, use_datetimes=True).factor == 1.0
