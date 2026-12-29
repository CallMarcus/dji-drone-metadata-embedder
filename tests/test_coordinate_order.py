"""DJI wrote ``GPS(...)`` and ``HOME(...)`` in either order (#696).

The cues are the first ones of the public samples in JuanIrache/DJI_SRT_Parser.
"""

from pathlib import Path

import pytest

from dji_metadata_embedder.embedder import DJIMetadataEmbedder
from dji_metadata_embedder.utilities import parse_home, parse_telemetry_points

MAVIC_PRO = (
    "HOME(149.0251,-20.2532) 2017.08.05 14:11:51\n"
    "GPS(149.0251,-20.2533,16) BAROMETER:1.9\n"
    "ISO:100 Shutter:60 EV: Fnum:2.2"
)
# Both numbers fit in a latitude, so only the layout tells the order.
MAVIC_PRO_SPAIN = (
    "HOME(-1.2218,42.4668) 2018.08.19 08:00:36\n"
    "GPS(-1.2218,42.4668,11) BAROMETER:0.0\n"
    "ISO:100 Shutter:60 EV: Fnum:2.2"
)
P4P = (
    "F/3.2, SS 160, ISO 100, EV 0, GPS (8.2090, 47.4692, 18), D 49.21m, "
    "H 45.60m, H.S 0.00m/s, V.S 0.00m/s"
)
P4_RTK = (
    "F/5.6, SS 400, ISO 100, EV 0, GPS (-58.851745, -34.237922, 15), "
    "HOME (-58.847509, -34.232707, -57.98m), D 698.70m, H 85.80m"
)
MAVIC_MINI = (
    "F/2.8, SS 30.15, ISO 260, EV -1.7, GPS (-121.7458, 48.0771, 17), "
    "D 221.21m, H 200.70m, H.S n/a, V.S n/a"
)
M300 = "2022.06.21 16:06:17\nGPS(36.6146,-6.1120,0.0M) BAROMETER:0.3M"
LATITUDE_FIRST = "GPS(39.906217,116.391305,69.800) BAROMETER(91.2)"


@pytest.mark.parametrize(
    ("cue", "expected"),
    [
        pytest.param(MAVIC_PRO, (-20.2533, 149.0251), id="mavic-pro"),
        pytest.param(MAVIC_PRO_SPAIN, (42.4668, -1.2218), id="mavic-pro-spain"),
        pytest.param(P4P, (47.4692, 8.2090), id="p4p"),
        pytest.param(P4_RTK, (-34.237922, -58.851745), id="p4-rtk"),
        pytest.param(MAVIC_MINI, (48.0771, -121.7458), id="mavic-mini"),
        pytest.param(M300, (36.6146, -6.1120), id="m300"),
        pytest.param(LATITUDE_FIRST, (39.906217, 116.391305), id="latitude-first"),
    ],
)
def test_position_order_follows_the_layout(
    tmp_path: Path, cue: str, expected: tuple[float, float]
) -> None:
    srt = tmp_path / "DJI_0001.SRT"
    srt.write_text(f"1\n00:00:00,000 --> 00:00:01,000\n{cue}\n", encoding="utf-8")

    # The two parsers read the position on their own, so check both.
    assert parse_telemetry_points(srt)[0][:2] == expected
    telemetry = DJIMetadataEmbedder(tmp_path).parse_dji_srt(srt)
    assert telemetry["first_gps"] == expected


@pytest.mark.parametrize(
    ("cue", "expected"),
    [
        pytest.param(MAVIC_PRO, (-20.2532, 149.0251), id="mavic-pro"),
        pytest.param(MAVIC_PRO_SPAIN, (42.4668, -1.2218), id="mavic-pro-spain"),
        pytest.param(P4_RTK, (-34.232707, -58.847509), id="p4-rtk"),
    ],
)
def test_home_has_the_order_of_gps(cue: str, expected: tuple[float, float]) -> None:
    home = parse_home(cue)
    assert home is not None
    assert (home.lat, home.lon) == expected
