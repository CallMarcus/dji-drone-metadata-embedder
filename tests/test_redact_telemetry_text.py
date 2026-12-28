"""The subtitle track must follow ``--redact`` in every telemetry format."""

import re
from pathlib import Path

import pytest

from dji_metadata_embedder.utilities import redact_telemetry_text

SAMPLES = sorted((Path(__file__).resolve().parents[1] / "samples").glob("*/clip*.SRT"))

# (cue text, what ``drop`` leaves, what ``fuzz`` leaves)
CASES = [
    (
        "[iso: 100] [latitude: 59.302335] [longitude: -18.203059] [rel_alt: 1.300]",
        "[iso: 100] [rel_alt: 1.300]",
        "[iso: 100] [latitude: 59.302] [longitude: -18.203] [rel_alt: 1.300]",
    ),
    (
        "[latitude : 59.302335] [longtitude : 18.203059] [iso : 100]",
        "[iso : 100]",
        "[latitude : 59.302] [longtitude : 18.203] [iso : 100]",
    ),
    (
        "GPS(39.906217,116.391305,69.800) BAROMETER(91.2) HOME(39.906206,116.391400) D=5.2m",
        "BAROMETER(91.2) D=5.2m",
        "GPS(39.906,116.391,69.800) BAROMETER(91.2) HOME(39.906,116.391) D=5.2m",
    ),
    (
        "GPS(36.6146,-6.1120,0.0M) BAROMETER:0.3M",
        "BAROMETER:0.3M",
        "GPS(36.614,-6.112,0.0M) BAROMETER:0.3M",
    ),
    (
        "EV 0, GPS (-58.851745, -34.237922, 15), HOME (-58.847509, -34.232707, -57.98m), D 698.70m",
        "EV 0, D 698.70m",
        "EV 0, GPS (-58.851, -34.237, 15), HOME (-58.847, -34.232, -57.98m), D 698.70m",
    ),
    (
        "HOME(-117.9606, 33.6324) 2019.9.8\nGPS(W: -117.-9605, N: 33.6323, -37) ReH:0",
        "2019.9.8\nReH:0",
        "HOME(-117.960, 33.632) 2019.9.8\nGPS(W: -117.-960, N: 33.632, -37) ReH:0",
    ),
]


@pytest.mark.parametrize(("cue", "dropped", "fuzzed"), CASES)
def test_every_format(cue: str, dropped: str, fuzzed: str) -> None:
    assert redact_telemetry_text(cue, "none") == cue
    assert redact_telemetry_text(cue, "drop") == dropped
    assert redact_telemetry_text(cue, "fuzz") == fuzzed


@pytest.mark.parametrize("path", SAMPLES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_real_samples_keep_no_position(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    dropped = redact_telemetry_text(text, "drop")
    assert not re.search(r"latitude|long?titude|GPS|HOME", dropped, re.IGNORECASE)
    assert dropped.count("-->") == text.count("-->")
    for position in re.findall(
        r"(?:latitude|longt?itude)[^\]]*|GPS[^)]*|HOME[^)]*",
        redact_telemetry_text(text, "fuzz"),
    ):
        assert not re.search(r"\.\d{4}", position)
