import pytest

from dji_metadata_embedder.utils.exiftool import (
    EXIFTOOL_BASELINE,
    decode_floor,
    describe_decode_capability,
    exiftool_exe,
    exiftool_source,
    exiftool_version,
    version_key,
)
from dji_metadata_embedder.utils.provision import EXIFTOOL_VERSION


def test_defaults_to_path_exiftool(monkeypatch):
    monkeypatch.delenv("DJIEMBED_EXIFTOOL_PATH", raising=False)
    assert exiftool_exe() == "exiftool"


def test_env_override_used_when_it_exists(monkeypatch, tmp_path):
    exe = tmp_path / "exiftool.exe"
    exe.write_text("stub")
    monkeypatch.setenv("DJIEMBED_EXIFTOOL_PATH", str(exe))
    assert exiftool_exe() == str(exe)


def test_env_override_ignored_when_missing(monkeypatch, tmp_path):
    monkeypatch.setenv("DJIEMBED_EXIFTOOL_PATH", str(tmp_path / "nope"))
    assert exiftool_exe() == "exiftool"


def test_mp4_telemetry_and_photomap_share_the_resolver():
    # The two ExifTool call sites resolve through the one public helper.
    from dji_metadata_embedder import mp4_telemetry
    from dji_metadata_embedder.geo import photomap

    assert mp4_telemetry._exiftool_exe is exiftool_exe
    assert photomap.exiftool_exe is exiftool_exe


def test_version_key_orders_numerically():
    # "13.5" is older than "13.39" — numeric, not lexicographic.
    assert version_key("13.5") < version_key("13.39")
    assert version_key("12.76") < version_key("13.05")
    assert version_key("13.59") > version_key("13.52")
    assert version_key("garbage") == (0, 0)


def test_decode_floor_baseline_for_unknown_schema():
    assert decode_floor(None) == EXIFTOOL_BASELINE
    assert decode_floor("djmd") == EXIFTOOL_BASELINE
    assert decode_floor("dvtm_SomeFutureModel.proto") == EXIFTOOL_BASELINE


def test_decode_floor_matches_known_schemas():
    # probe() returns e.g. "dvtm_Air3s.proto;model_name:FC9113;..."
    assert decode_floor("dvtm_Air3s.proto;model_name:FC9113") == "13.39"
    assert decode_floor("dvtm_Mini5Pro.proto") == "13.52"
    # The original Neo, by the name ExifTool lists (not "dvtm_NEO.proto").
    assert decode_floor("dvtm_dji_neo.proto") == "13.35"
    # Mavic 4 Pro: verified on real footage at 13.59 (the pin); earlier
    # releases that may already decode it are untested.
    assert decode_floor("dvtm_Mavic4.proto;model_name:L3D-100c") == "13.59"
    # Neo 2: verified on real footage at 13.60 and 13.69 (#635). The original
    # Neo's key must not swallow it.
    assert decode_floor("dvtm_NEO2.proto;model_name:FC9470") == "13.60"


@pytest.mark.parametrize("schema", ["dvtm_Lito_X1.proto", "dvtm_wm260.proto"])
def test_decode_floor_for_models_known_from_exiftool_only(schema):
    # Lito X1 and Mavic 3 Cine: added in 13.60's DJI.pm, no footage checked.
    assert decode_floor(schema) == "13.60"


def test_describe_decode_capability_unavailable_below_baseline():
    text = describe_decode_capability("12.76")
    assert text.startswith("UNAVAILABLE")
    assert "12.76" in text and "13.05" in text
    assert "dji-embed doctor --install exiftool" in text


def test_describe_decode_capability_limited_between_floors():
    text = describe_decode_capability("13.20")
    assert text.startswith("LIMITED")
    assert "Air 3S" in text and "13.39" in text
    assert "dji-embed doctor --install exiftool" in text


def test_describe_decode_capability_ok_at_pin():
    text = describe_decode_capability(EXIFTOOL_VERSION)
    assert text.startswith("OK")
    assert "covers all supported models" in text


def test_describe_decode_capability_names_neo2_below_its_floor():
    # 13.59 decodes the Mavic 4 Pro but not the Neo 2 (#635).
    text = describe_decode_capability("13.59")
    assert text.startswith("LIMITED")
    assert "Neo 2 needs >= 13.60" in text
    assert "Mavic 4 Pro" not in text


def _provision_stub(tmp_path, monkeypatch):
    """Create a fake provisioned install and point DJIEMBED_TOOLS_DIR at it."""
    import platform as _platform

    exe_name = "exiftool.exe" if _platform.system() == "Windows" else "exiftool"
    exe = tmp_path / f"exiftool-{EXIFTOOL_VERSION}" / exe_name
    exe.parent.mkdir(parents=True)
    exe.write_text("stub")
    monkeypatch.setenv("DJIEMBED_TOOLS_DIR", str(tmp_path))
    return exe


def test_provisioned_copy_beats_path(monkeypatch, tmp_path):
    monkeypatch.delenv("DJIEMBED_EXIFTOOL_PATH", raising=False)
    exe = _provision_stub(tmp_path, monkeypatch)
    assert exiftool_exe() == str(exe)
    assert exiftool_source() == "provisioned"


def test_env_override_beats_provisioned(monkeypatch, tmp_path):
    _provision_stub(tmp_path, monkeypatch)
    override = tmp_path / "custom-exiftool"
    override.write_text("stub")
    monkeypatch.setenv("DJIEMBED_EXIFTOOL_PATH", str(override))
    assert exiftool_exe() == str(override)
    assert exiftool_source() == "env"


def test_path_fallback_source(monkeypatch, tmp_path):
    monkeypatch.delenv("DJIEMBED_EXIFTOOL_PATH", raising=False)
    monkeypatch.setenv("DJIEMBED_TOOLS_DIR", str(tmp_path))  # empty → no provisioned
    assert exiftool_exe() == "exiftool"
    assert exiftool_source() == "PATH"


def test_exiftool_version_none_when_missing(monkeypatch, tmp_path):
    assert exiftool_version(str(tmp_path / "does-not-exist")) is None
