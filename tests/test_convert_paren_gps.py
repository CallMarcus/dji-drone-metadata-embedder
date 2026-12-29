"""GPX, CSV and verify-sun read ``GPS(...)`` positions too (#699).

The real cues are the first ones of the public samples in
JuanIrache/DJI_SRT_Parser, the same ones test_coordinate_order.py uses.
"""

import csv
import json
import re
from pathlib import Path

import pytest
from click.testing import CliRunner

from dji_metadata_embedder.cli import main
from dji_metadata_embedder.telemetry_converter import (
    extract_telemetry_to_csv,
    extract_telemetry_to_gpx,
    summarize_sun,
)
from dji_metadata_embedder.utilities import parse_telemetry_points

from .test_coordinate_order import (
    LATITUDE_FIRST,
    M300,
    MAVIC_MINI,
    MAVIC_PRO,
    MAVIC_PRO_SPAIN,
    P4_RTK,
    P4P,
)

# id -> (cue, latitude, longitude, altitude or None when the cue has none)
CUES = {
    "latitude-first": (LATITUDE_FIRST, 39.906217, 116.391305, 69.8),
    "m300": (M300, 36.6146, -6.1120, 0.0),
    "mavic-pro": (MAVIC_PRO, -20.2533, 149.0251, None),
    "mavic-pro-spain": (MAVIC_PRO_SPAIN, 42.4668, -1.2218, None),
    "p4p": (P4P, 47.4692, 8.2090, None),
    "p4-rtk": (P4_RTK, -34.237922, -58.851745, None),
    "mavic-mini": (MAVIC_MINI, 48.0771, -121.7458, None),
}
all_cues = pytest.mark.parametrize(
    ("cue", "lat", "lon", "alt"), CUES.values(), ids=CUES.keys()
)
NO_FIX = "GPS(0.0000,0.0000,0.0M) BAROMETER:0.3M"
NO_POSITION = "ISO:100 Shutter:60 EV: Fnum:2.2"


def _srt(folder: Path, *cues: str, name: str = "DJI_0001.SRT") -> Path:
    path = folder / name
    path.write_text(
        "\n".join(
            f"{i}\n00:00:0{i},000 --> 00:00:0{i + 1},000\n{cue}\n"
            for i, cue in enumerate(cues, start=1)
        ),
        encoding="utf-8",
    )
    return path


def _trkpts(gpx: Path) -> list[tuple[float, float]]:
    found = re.findall(r'<trkpt lat="([^"]+)" lon="([^"]+)">', gpx.read_text("utf-8"))
    return [(float(lat), float(lon)) for lat, lon in found]


def _rows(path: Path) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


@all_cues
def test_gpx_has_the_position(tmp_path, cue, lat, lon, alt):
    out = extract_telemetry_to_gpx(_srt(tmp_path, cue))
    assert _trkpts(out) == [(lat, lon)]
    # GPX writes 0 for an unknown altitude, as it does for the Mavic Air 2.
    ele = re.search(r"<ele>([^<]+)</ele>", out.read_text("utf-8"))
    assert ele is not None
    assert float(ele.group(1)) == (alt or 0)


@all_cues
def test_csv_has_the_position(tmp_path, cue, lat, lon, alt):
    (row,) = _rows(extract_telemetry_to_csv(_srt(tmp_path, cue)))
    assert (float(row["latitude"]), float(row["longitude"])) == (lat, lon)
    # A bare whole number is a satellite count, never an altitude.
    assert row["abs_altitude"] == ("" if alt is None else f"{alt}")


@all_cues
def test_verify_sun_counts_the_position(tmp_path, cue, lat, lon, alt):
    assert summarize_sun(_srt(tmp_path, cue))["points"] == 1


def test_verify_sun_computes_the_sun_when_the_cue_has_a_time(tmp_path):
    from datetime import timedelta

    srt = _srt(tmp_path, f"2026-06-15 12:00:00.000 {P4P}")
    summary = summarize_sun(srt, tz_offset=timedelta(hours=2))
    assert summary["sun_computed"] == 1
    # Midsummer morning in Switzerland. Swapped, 8 N 47 E would be past noon.
    assert 90 < summary["azimuth_start"] < 180


def test_map_points_are_unchanged(tmp_path):
    """The maps keep the value they always had; only GPX and CSV are new."""
    assert parse_telemetry_points(_srt(tmp_path, P4P))[0][:3] == (47.4692, 8.209, 18.0)


@pytest.mark.parametrize("cue", [M300, P4_RTK], ids=["latitude-first", "lon-first"])
def test_drop_leaves_the_position_out(tmp_path, cue):
    srt = _srt(tmp_path, cue)
    assert _trkpts(extract_telemetry_to_gpx(srt, redact="drop")) == []
    (row,) = _rows(extract_telemetry_to_csv(srt, redact="drop"))
    assert row["latitude"] == row["longitude"] == ""


@pytest.mark.parametrize(
    ("cue", "expected"),
    [(M300, (36.615, -6.112)), (P4_RTK, (-34.238, -58.852))],
    ids=["latitude-first", "lon-first"],
)
def test_fuzz_rounds_the_position(tmp_path, cue, expected):
    srt = _srt(tmp_path, cue)
    assert _trkpts(extract_telemetry_to_gpx(srt, redact="fuzz")) == [expected]
    (row,) = _rows(extract_telemetry_to_csv(srt, redact="fuzz"))
    assert (float(row["latitude"]), float(row["longitude"])) == expected


@pytest.mark.parametrize("fmt", ["gpx", "csv"])
@pytest.mark.parametrize("cue", [NO_POSITION, NO_FIX], ids=["no-position", "no-fix"])
def test_convert_warns_without_positions(tmp_path, fmt, cue):
    srt = _srt(tmp_path, cue)
    res = CliRunner().invoke(main, ["convert", fmt, str(srt), "-q"])
    assert res.exit_code == 0, res.output
    assert "DJI_0001.SRT: No GPS positions found" in res.stderr
    assert res.stdout == ""


@pytest.mark.parametrize("fmt", ["gpx", "csv"])
def test_convert_jsonl_warns_per_file(tmp_path, fmt):
    _srt(tmp_path, NO_POSITION, name="DJI_0001.SRT")
    _srt(tmp_path, M300, name="DJI_0002.SRT")
    res = CliRunner().invoke(
        main, ["convert", fmt, str(tmp_path), "-b", "--progress", "jsonl"]
    )
    assert res.exit_code == 0, res.output
    events = [json.loads(line) for line in res.stdout.splitlines()]
    warnings = [e for e in events if e["event"] == "warning"]
    assert [w["item"] for w in warnings] == ["DJI_0001.SRT"]
    assert warnings[0]["message"].startswith("No GPS positions found")
    # The file is still written, so it still counts as converted.
    assert events[-1]["summary"]["converted"] == 2


@pytest.mark.parametrize("fmt", ["gpx", "csv"])
@pytest.mark.parametrize("redact", ["none", "drop"])
def test_convert_is_quiet_when_the_file_has_positions(tmp_path, fmt, redact):
    srt = _srt(tmp_path, NO_FIX, P4_RTK)
    res = CliRunner().invoke(main, ["convert", fmt, str(srt), "--redact", redact, "-q"])
    assert res.exit_code == 0, res.output
    assert "No GPS positions" not in res.stderr


@pytest.mark.parametrize(
    "convert", [extract_telemetry_to_gpx, extract_telemetry_to_csv]
)
def test_library_callers_get_a_log_warning(tmp_path, caplog, convert):
    convert(_srt(tmp_path, NO_POSITION))
    assert "DJI_0001.SRT: No GPS positions found" in caplog.text
