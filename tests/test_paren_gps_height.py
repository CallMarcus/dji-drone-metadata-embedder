"""``GPS(lon,lat,18)`` ends in a satellite count; the height is elsewhere (#701)."""

from pathlib import Path

import pytest

from dji_metadata_embedder.geo.flightmap import flights_to_geojson
from dji_metadata_embedder.geo.geojson import track_to_geojson
from dji_metadata_embedder.geo.track import build_track
from dji_metadata_embedder.telemetry_converter import extract_telemetry_to_csv
from dji_metadata_embedder.utilities import parse_telemetry_samples

from .test_convert_paren_gps import _rows, _srt
from .test_coordinate_order import (
    LATITUDE_FIRST,
    M300,
    MAVIC_MINI,
    MAVIC_PRO,
    P4_RTK,
    P4P,
)

# Same flight on older firmware, from the public old_format.SRT.
OLD_MAVIC_PRO = (
    "HOME(149.0251,-20.2532) 2017.8.5 14:11:51\n"
    "GPS(149.0251,-20.2533,16) Hb:1.9 Hs:1.7\n"
    "ISO:100 TV:60 EV: 0 IR:F2.8"
)
# id -> (cue, absolute altitude or 0.0 for "not recorded", height above takeoff)
CUES = {
    "mavic-pro": (MAVIC_PRO, 0.0, 1.9),
    "mavic-pro-old": (OLD_MAVIC_PRO, 0.0, 1.9),
    "p4p": (P4P, 0.0, 45.6),
    "p4-rtk": (P4_RTK, 0.0, 85.8),
    "mavic-mini": (MAVIC_MINI, 0.0, 200.7),
    "m300": (M300, 0.0, 0.3),
    # A real altitude is kept. BAROMETER(...) in parentheses is not read as a
    # height: no real file has shown what it is measured from.
    "with-altitude": (LATITUDE_FIRST, 69.8, None),
}


@pytest.mark.parametrize(("cue", "alt", "height"), CUES.values(), ids=list(CUES.keys()))
def test_samples_carry_the_height(
    tmp_path: Path, cue: str, alt: float, height: float | None
) -> None:
    (sample,) = parse_telemetry_samples(_srt(tmp_path, cue))
    assert sample.alt == alt
    assert sample.rel_alt == height


def test_height_below_takeoff(tmp_path: Path) -> None:
    (sample,) = parse_telemetry_samples(
        _srt(tmp_path, MAVIC_PRO.replace("BAROMETER:1.9", "BAROMETER:-1.7"))
    )
    assert sample.rel_alt == -1.7


def test_flight_map_shows_the_height(tmp_path: Path) -> None:
    second = P4P.replace("H 45.60m", "H 47.10m")
    track = build_track(_srt(tmp_path, P4P, second))
    (flight,) = flights_to_geojson([track])["features"]
    props = flight["properties"]
    assert (props["height_min"], props["height_max"]) == (45.6, 47.1)
    assert props["agl_m"] == [45.6, 47.1]


def test_geojson_has_no_satellite_count(tmp_path: Path) -> None:
    point = track_to_geojson(build_track(_srt(tmp_path, P4P)))["features"][1]
    assert point["geometry"]["coordinates"] == [8.209, 47.4692, 0.0]
    assert point["properties"]["abs_alt"] == 0.0


def test_csv_has_the_height_above_takeoff(tmp_path: Path) -> None:
    (row,) = _rows(extract_telemetry_to_csv(_srt(tmp_path, P4P)))
    assert (row["rel_altitude"], row["abs_altitude"]) == ("45.6", "")
