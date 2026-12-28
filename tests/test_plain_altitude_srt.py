"""SRTs that log one plain ``[altitude: N]`` instead of ``rel_alt``/``abs_alt``.

Mavic 2 (issue #693) writes ``[latitude : N] [longtitude : N] [altitude: N]``:
a space before the colon and a misspelt longitude. Its altitude is above sea
level, and early firmware leaves it out. Mavic Air 2 and Air 2S spell the
fields correctly, and their number is the height above takeoff.

The fixtures keep the layout of real files with synthetic positions.
"""

import csv
import re
from pathlib import Path

import pytest

from dji_metadata_embedder import DJIMetadataEmbedder
from dji_metadata_embedder.core.validator import validate_srt_format
from dji_metadata_embedder.geo.flightmap import flights_to_geojson
from dji_metadata_embedder.geo.track import build_track
from dji_metadata_embedder.telemetry_converter import (
    extract_telemetry_to_csv,
    extract_telemetry_to_gpx,
)
from dji_metadata_embedder.utilities import parse_telemetry_samples

SAMPLES = Path(__file__).resolve().parents[1] / "samples"
MAVIC2 = SAMPLES / "mavic2pro" / "clip.SRT"
AIR2S = SAMPLES / "air2s" / "clip.SRT"


def _without_altitude(path: Path) -> str:
    return re.sub(r" \[altitude: [^\]]*\]", "", path.read_text(encoding="utf-8"))


@pytest.mark.parametrize("srt", [MAVIC2, AIR2S])
def test_embed_parser_reads_positions(tmp_path, srt):
    t = DJIMetadataEmbedder(tmp_path).parse_dji_srt(srt)
    assert len(t["gps_coords"]) == 5
    assert t["first_gps"] == (59.3294, 18.0686)
    assert t["srt_counts"] == [1, 2, 3, 4, 5]


def test_mavic2_altitude_is_above_sea_level(tmp_path):
    t = DJIMetadataEmbedder(tmp_path).parse_dji_srt(MAVIC2)
    assert t["max_altitude"] == 53.017004
    assert t["rel_altitudes"] == []
    first = parse_telemetry_samples(MAVIC2)[0]
    assert (first.alt, first.rel_alt) == (52.617004, None)
    assert first.dt is not None


def test_air2_altitude_is_height_above_takeoff(tmp_path):
    t = DJIMetadataEmbedder(tmp_path).parse_dji_srt(AIR2S)
    assert t["max_rel_altitude"] == 27.7
    assert t["max_altitude"] is None
    first = parse_telemetry_samples(AIR2S)[0]
    # 0.0 is this field's "not recorded" value, as in the video readers.
    assert (first.alt, first.rel_alt) == (0.0, 27.3)


@pytest.mark.parametrize("srt", [MAVIC2, AIR2S])
def test_flight_map_has_the_flight(srt):
    features = flights_to_geojson([build_track(srt)])["features"]
    lines = [f for f in features if f["geometry"]["type"] == "LineString"]
    assert len(lines[0]["geometry"]["coordinates"]) == 5


@pytest.mark.parametrize("srt", [MAVIC2, AIR2S])
def test_gpx_has_the_track(tmp_path, srt):
    out = extract_telemetry_to_gpx(srt, tmp_path / "out.gpx")
    text = Path(out).read_text(encoding="utf-8")
    assert text.count("<trkpt") == 5
    assert ("<ele>52.617004</ele>" in text) == (srt == MAVIC2)


@pytest.mark.parametrize(
    "srt, absolute, relative",
    [(MAVIC2, "52.617004", ""), (AIR2S, "", "27.3")],
)
def test_csv_puts_altitude_in_the_right_column(tmp_path, srt, absolute, relative):
    out = extract_telemetry_to_csv(srt, tmp_path / "out.csv")
    with open(out, encoding="utf-8", newline="") as f:
        row = next(csv.DictReader(f))
    assert (row["latitude"], row["longitude"]) == ("59.3294", "18.0686")
    assert (row["abs_altitude"], row["rel_altitude"]) == (absolute, relative)


def test_csv_redaction_covers_the_misspelt_field(tmp_path):
    out = extract_telemetry_to_csv(MAVIC2, tmp_path / "out.csv", redact="drop")
    assert "18.06" not in Path(out).read_text(encoding="utf-8")


@pytest.mark.parametrize("srt", [MAVIC2, AIR2S])
def test_format_detected(srt):
    result = validate_srt_format(srt, lenient=False)
    assert result["valid"]
    assert result["format_detected"] == "html_extended"


def test_early_mavic2_firmware_without_altitude(tmp_path):
    srt = tmp_path / "early.SRT"
    # This firmware also starts the file with a byte order mark.
    srt.write_text(_without_altitude(MAVIC2), encoding="utf-8-sig")
    samples = parse_telemetry_samples(srt)
    assert len(samples) == 5
    assert (samples[0].alt, samples[0].rel_alt) == (0.0, None)


@pytest.mark.parametrize("srt", [MAVIC2, AIR2S])
@pytest.mark.parametrize("cut_at", [" [altitude:", " </font>"])
def test_last_cue_cut_mid_write(tmp_path, srt, cut_at):
    text = srt.read_text(encoding="utf-8")
    cut = tmp_path / "cut.SRT"
    cut.write_text(text[: text.rindex(cut_at)], encoding="utf-8")
    # Cut before the altitude: drop it. Cut after: nothing is missing.
    expected = 4 if "altitude" in cut_at else 5
    assert len(parse_telemetry_samples(cut)) == expected


def test_cue_cut_inside_an_altitude_pair_is_still_dropped(tmp_path):
    text = (SAMPLES / "mini4pro" / "clip.SRT").read_text(encoding="utf-8")
    whole = len(parse_telemetry_samples(SAMPLES / "mini4pro" / "clip.SRT"))
    cut = tmp_path / "cut.SRT"
    cut.write_text(text[: text.rindex(" abs_alt:")], encoding="utf-8")
    assert len(parse_telemetry_samples(cut)) == whole - 1


def test_no_fix_frames_are_still_skipped(tmp_path):
    srt = tmp_path / "nofix.SRT"
    text = MAVIC2.read_text(encoding="utf-8")
    text = re.sub(r"(l(?:at|ongt)itude) : [\d.]+", r"\1 : 0.000000", text)
    srt.write_text(text, encoding="utf-8")
    assert parse_telemetry_samples(srt) == []
