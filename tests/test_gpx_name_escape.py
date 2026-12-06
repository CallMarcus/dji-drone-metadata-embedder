"""The GPX <name> comes from the SRT filename, so it must be XML-escaped."""

import xml.etree.ElementTree as ET
from pathlib import Path

from dji_metadata_embedder.telemetry_converter import extract_telemetry_to_gpx

_SRT = (
    "1\n00:00:00,000 --> 00:00:00,033\n"
    "[latitude: 39.123456] [longitude: 116.654321] "
    "[rel_alt: 1.5 abs_alt: 100.0] [iso : 100] [shutter : 1/1000]\n"
)


def test_gpx_is_well_formed_when_filename_has_ampersand(tmp_path: Path) -> None:
    # "&" is a legal filename character on every platform.
    srt = tmp_path / "Tom & Jerry.SRT"
    srt.write_text(_SRT, encoding="utf-8")

    out = extract_telemetry_to_gpx(srt, tmp_path / "out.gpx")

    root = ET.parse(out).getroot()  # raises ParseError on an unescaped "&"
    ns = {"gpx": "http://www.topografix.com/GPX/1/1"}
    assert root.findtext("gpx:metadata/gpx:name", namespaces=ns) == "Tom & Jerry"
