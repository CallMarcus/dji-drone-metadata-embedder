"""``embed`` refuses ``--overwrite`` together with ``--container mkv``.

Overwriting keeps each video's own name, so the MKV would have to be written
to a ``.MP4``. FFmpeg refused that for every clip and the run still ended with
"Processing complete".
"""

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

import dji_metadata_embedder.cli as cli_module


@pytest.fixture
def clip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(cli_module, "check_dependencies", lambda: (True, []))
    video = tmp_path / "DJI_0001.MP4"
    video.write_bytes(b"original footage")
    return video


@pytest.mark.parametrize("container", ["mkv", "MKV"])
def test_refused_with_a_clear_message(clip: Path, container: str) -> None:
    result = CliRunner().invoke(
        cli_module.main,
        ["embed", str(clip.parent), "--overwrite", "--container", container],
    )
    assert result.exit_code == 2
    assert "--overwrite can't be combined with --container mkv" in result.output
    assert "Processing complete" not in result.output
    assert clip.read_bytes() == b"original footage"


def test_refusal_reaches_the_jsonl_output(clip: Path) -> None:
    result = CliRunner().invoke(
        cli_module.main,
        ["embed", str(clip.parent), "--overwrite", "--container", "mkv"]
        + ["--progress", "jsonl"],
    )
    assert result.exit_code == 2
    events = [json.loads(x) for x in result.stdout.splitlines() if x.startswith("{")]
    assert "--container mkv" in json.dumps(events[-1])
