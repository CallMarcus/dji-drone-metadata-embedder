"""A preview must never reach users as a normal release, or the other way round."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

from dji_metadata_embedder.utils.update_check import is_newer

_ROOT = Path(__file__).resolve().parents[1]


def _load(folder: str, name: str):
    spec = importlib.util.spec_from_file_location(name, _ROOT / folder / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rc = _load("tools", "release_channel")


def test_normal_release_keeps_the_release_action_defaults() -> None:
    assert rc.release_channel("2.23.0", preview=False, current="2.23.0") == {
        "version": "2.23.0",
        "tag": "v2.23.0",
        "title": "v2.23.0",
        "prerelease": "",
        "notes": "",
    }


def test_preview_is_a_prerelease_under_its_own_tag() -> None:
    settings = rc.release_channel("2.22.90", preview=True, current="2.22.1")
    assert settings["prerelease"] == "true"
    assert settings["tag"] == "preview-2.22.90"
    assert "preview" in settings["notes"]
    # One output line each: a line break would cut the value short.
    assert all("\n" not in value for value in settings.values())


def test_forgotten_preview_option_is_refused() -> None:
    with pytest.raises(ValueError, match="turn on the preview option"):
        rc.release_channel("2.22.90", preview=False, current="2.22.1")


@pytest.mark.parametrize(
    "version", ["2.22.2", "2.22.100", "2.23.0", "2.23.90", "3.22.90"]
)
def test_preview_number_must_follow_the_current_version(version: str) -> None:
    with pytest.raises(ValueError, match=r"use 2\.22\.90 to 2\.22\.99"):
        rc.release_channel(version, preview=True, current="2.22.1")


@pytest.mark.parametrize("version", ["2.23.0-beta.1", "2.22", "2.22.90\n", "$(id)"])
@pytest.mark.parametrize("preview", [True, False])
def test_only_plain_numbers_are_accepted(version: str, preview: bool) -> None:
    with pytest.raises(ValueError, match="unexpected version"):
        rc.release_channel(version, preview=preview, current="2.22.1")


def test_testers_are_told_about_the_next_release() -> None:
    assert is_newer("2.23.0", "2.22.90")
    assert not is_newer("2.22.1", "2.22.90")


def test_preview_tag_is_not_taken_for_the_previous_release(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    changelog = _load("scripts", "generate_changelog")
    monkeypatch.setattr(
        changelog, "run_git_command", lambda args: "preview-2.22.90\nv2.22.1"
    )
    assert changelog.get_latest_release_tag() == "v2.22.1"


def test_command_line(capsys: pytest.CaptureFixture[str]) -> None:
    major, minor, _ = rc.current_version().split(".")
    rc.main([f"{major}.{minor}.90", "--preview", "true"])
    assert f"tag=preview-{major}.{minor}.90\n" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        rc.main([f"{major}.{minor}.90", "--preview", ""])
    assert "::error::" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["release-installer.yml", "release-macos.yml"])
def test_both_workflows_publish_through_the_channel(name: str) -> None:
    text = (_ROOT / ".github" / "workflows" / name).read_text(encoding="utf-8")
    assert "tools/release_channel.py" in text
    release_step = text[text.index("softprops/action-gh-release") :]
    for key, output in {
        "tag_name": "tag",
        "name": "title",
        "body": "notes",
        "prerelease": "prerelease",
    }.items():
        assert re.search(
            rf"^ +{key}: \$\{{\{{ needs\.build\.outputs\.{output} \}}\}}$",
            release_step,
            re.MULTILINE,
        ), key
    assert "target_commitish: ${{ inputs.preview && github.sha || '' }}" in release_step
