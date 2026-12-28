"""``embed`` end to end with a real FFmpeg, on a clip generated on the spot.

The other embedding tests replace FFmpeg with a stand-in, so they can't notice
a command line that FFmpeg itself refuses or that changes the footage.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from dji_metadata_embedder.embedder import DJIMetadataEmbedder

SAMPLE_SRT = Path(__file__).resolve().parents[1] / "samples" / "mini4pro" / "clip.SRT"

pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="FFmpeg not installed",
)


def _run(*args: str | Path) -> str:
    return subprocess.run(
        [str(a) for a in args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
        timeout=60,
    ).stdout


@pytest.fixture
def footage(tmp_path: Path) -> Path:
    """A folder with a one-second video (picture and sound) and its SRT."""
    folder = tmp_path / "footage"
    folder.mkdir()
    # MPEG-4 and AAC encoders are built into every FFmpeg, unlike libx264.
    _run(
        *("ffmpeg", "-v", "error"),
        *("-f", "lavfi", "-i", "testsrc=duration=1:size=160x120:rate=30"),
        *("-f", "lavfi", "-i", "sine=duration=1"),
        *("-c:v", "mpeg4", "-c:a", "aac", folder / "DJI_0001.MP4"),
    )
    shutil.copy(SAMPLE_SRT, folder / "DJI_0001.SRT")
    return folder


def _embed(folder: Path, **options: str) -> Path:
    """Embed *folder* and return the one video written."""
    out_dir = folder.parent / "out"
    result = DJIMetadataEmbedder(folder, out_dir, **options).process_directory()
    assert result["errors"] == []
    assert result["processed"] == 1
    (video,) = (p for p in out_dir.iterdir() if p.suffix.lower() in {".mp4", ".mkv"})
    return video


def _packet_hashes(video: Path) -> list[str]:
    """A hash of the compressed picture and of the compressed sound."""
    args = ("-map", "0:v", "-map", "0:a", "-c", "copy", "-f", "streamhash", "-")
    return _run("ffmpeg", "-v", "error", "-i", video, *args).splitlines()


def _subtitles(video: Path) -> str:
    return _run("ffmpeg", "-v", "error", "-i", video, "-map", "0:s:0", "-f", "srt", "-")


def _probe(video: Path) -> dict:
    args = ("-show_streams", "-show_format", "-of", "json")
    return json.loads(_run("ffprobe", "-v", "error", *args, video))


@pytest.mark.parametrize(
    ("container", "subtitle_codec"), [("mp4", "mov_text"), ("mkv", "subrip")]
)
def test_embed_adds_telemetry_and_leaves_the_footage_alone(
    footage: Path, container: str, subtitle_codec: str
) -> None:
    source = footage / "DJI_0001.MP4"
    before = source.read_bytes()

    video = _embed(footage, container=container)

    assert source.read_bytes() == before
    # Same compressed packets in and out: copied, not re-encoded.
    assert len(_packet_hashes(source)) == 2
    assert _packet_hashes(video) == _packet_hashes(source)

    codecs = {s["codec_type"]: s["codec_name"] for s in _probe(video)["streams"]}
    assert codecs == {
        "video": "mpeg4",
        "audio": "aac",
        "subtitle": subtitle_codec,
    }
    subtitles = _subtitles(video)
    assert "[latitude: 59.0000] [longitude: 18.0000]" in subtitles
    assert "[latitude: 59.0001] [longitude: 18.0001]" in subtitles


def test_embed_to_mkv_leaves_out_data_tracks(footage: Path) -> None:
    """FFmpeg writes no MKV at all when a data track is asked to come along.

    A timecode track stands in for DJI's own, because FFmpeg can generate one.
    """
    plain = footage / "DJI_0001.MP4"
    with_data = footage.parent / "with_data.MP4"
    _run(
        *("ffmpeg", "-v", "error", "-i", plain, "-c", "copy"),
        *("-timecode", "01:00:00:00", with_data),
    )
    os.replace(with_data, plain)
    assert "data" in [s["codec_type"] for s in _probe(plain)["streams"]]

    video = _embed(footage, container="mkv")

    kinds = [s["codec_type"] for s in _probe(video)["streams"]]
    assert sorted(kinds) == ["audio", "subtitle", "video"]
    assert _packet_hashes(video) == _packet_hashes(plain)


def test_embed_writes_the_start_position(footage: Path) -> None:
    tags = _probe(_embed(footage))["format"]["tags"]
    assert tags["location"].startswith("+59.0000+018.0000")


@pytest.mark.parametrize("container", ["mp4", "mkv"])
@pytest.mark.parametrize("mode", ["drop", "fuzz"])
def test_embed_redact_leaves_no_exact_position(
    footage: Path, mode: str, container: str
) -> None:
    """Not in the subtitles, the tags, or tracks the source brought along."""
    plain = footage / "DJI_0001.MP4"
    tagged = footage.parent / "tagged.MP4"
    _run(
        *("ffmpeg", "-v", "error", "-i", plain, "-i", SAMPLE_SRT),
        *("-map", "0", "-map", "1", "-c", "copy", "-c:s", "mov_text"),
        *("-metadata", "location=+59.0001+018.0001/", tagged),
    )
    os.replace(tagged, plain)

    video = _embed(footage, redact=mode, container=container)

    probe = _probe(video)
    kinds = [s["codec_type"] for s in probe["streams"]]
    assert sorted(kinds) == ["audio", "subtitle", "video"]
    everything = _subtitles(video) + json.dumps(probe)
    assert "59.0001" not in everything
    assert "18.0001" not in everything
    assert "rel_alt: 2.0" in everything  # the rest of the telemetry survives
    if mode == "drop":
        assert "59.0" not in everything
        assert not any("location" in tag.lower() for tag in probe["format"]["tags"])
    else:
        assert "[latitude: 59.000] [longitude: 18.000]" in everything
