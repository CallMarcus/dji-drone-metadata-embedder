import base64
import io
import json as jsonlib
import os
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PIL import Image

from dji_metadata_embedder.geo.photomap import (
    PhotomapError,
    PhotoPoint,
    camera_summary,
    format_exposure,
    photos_to_geojson,
    photos_to_kml,
    points_from_exiftool_json,
    scan_photos,
    write_photos_geojson,
    write_photos_kml,
)

# Shape verified against a real `exiftool -json -n -b` run.
CANNED = [
    {
        "SourceFile": "photos/church2.jpg",
        "GPSLatitude": 60.173047,
        "GPSLongitude": 24.92515,
        "GPSAltitude": 88.1,
        "DateTimeOriginal": "2026:06:15 13:05:10",
        "Model": "FC8482",
        "ISO": 100,
        "ExposureTime": 0.0005,
        "FNumber": 1.7,
        "ThumbnailImage": "base64:/9j/THUMB2",
    },
    {
        "SourceFile": "photos/church1.jpg",
        "GPSLatitude": 60.170278,
        "GPSLongitude": 24.952222,
        "GPSAltitude": 95.3,
        "DateTimeOriginal": "2026:06:15 12:30:45",
        "Model": "FC8482",
        "ISO": 100,
        "ExposureTime": 0.001,
        "FNumber": 1.7,
        # no ThumbnailImage -> pin without preview
    },
    {"SourceFile": "photos/no_gps.jpg", "DateTimeOriginal": "2026:06:15 12:31:00"},
    {"SourceFile": "photos/zero_fix.jpg", "GPSLatitude": 0.0, "GPSLongitude": 0.0},
]


def test_parses_gps_photos_and_skips_the_rest():
    points, skipped = points_from_exiftool_json(CANNED)
    assert [p.name for p in points] == ["church1.jpg", "church2.jpg"]  # sorted
    assert skipped == ["no_gps.jpg", "zero_fix.jpg"]  # sorted
    p = points[0]
    assert p.lat == 60.170278 and p.lon == 24.952222 and p.alt == 95.3
    assert p.timestamp == "2026-06-15 12:30:45"  # EXIF colons -> display dashes
    assert p.model == "FC8482" and p.iso == 100
    assert p.exposure == 0.001 and p.fnum == 1.7


# DJI restarts file numbering per card/session, so a recursive per-location
# archive scan collides on basenames unless names carry their subdirectory.
_RECURSIVE = [
    {
        "SourceFile": "/scan/root/north/DJI_0001.JPG",
        "GPSLatitude": 1.0,
        "GPSLongitude": 2.0,
    },
    {
        "SourceFile": "/scan/root/south/DJI_0001.JPG",
        "GPSLatitude": 3.0,
        "GPSLongitude": 4.0,
    },
]


def test_recursive_root_yields_relative_display_names():
    points, _ = points_from_exiftool_json(_RECURSIVE, root=Path("/scan/root"))
    assert [p.name for p in points] == ["north/DJI_0001.JPG", "south/DJI_0001.JPG"]


def test_no_root_yields_basenames():
    points, _ = points_from_exiftool_json(_RECURSIVE)
    assert [p.name for p in points] == ["DJI_0001.JPG", "DJI_0001.JPG"]


def test_relative_name_falls_back_to_basename_when_outside_root():
    # SourceFile not under the given root (unexpected) -> safe basename.
    points, _ = points_from_exiftool_json(
        [{"SourceFile": "/elsewhere/x.jpg", "GPSLatitude": 1.0, "GPSLongitude": 2.0}],
        root=Path("/scan/root"),
    )
    assert points[0].name == "x.jpg"


def test_relative_name_normalises_backslash_separators():
    # ExifTool echoes the directory arg's separators; a Windows root uses "\".
    points, _ = points_from_exiftool_json(
        [
            {
                "SourceFile": r"C:\scan\root/sub/DJI_0001.JPG",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
            }
        ],
        root=Path(r"C:\scan\root"),
    )
    assert points[0].name == "sub/DJI_0001.JPG"


def test_scan_photos_recursive_uses_relative_names(monkeypatch, tmp_path):
    src = [
        {
            "SourceFile": f"{tmp_path}/a/DJI_0001.JPG",
            "GPSLatitude": 1.0,
            "GPSLongitude": 2.0,
        }
    ]
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **k: _Proc(stdout=jsonlib.dumps(src))
    )
    points, _ = scan_photos(tmp_path, recursive=True)
    assert points[0].name == "a/DJI_0001.JPG"


def test_thumbnail_base64_prefix_is_stripped():
    points, _ = points_from_exiftool_json(CANNED)
    by_name = {p.name: p for p in points}
    assert by_name["church2.jpg"].thumbnail_b64 == "/9j/THUMB2"
    assert by_name["church1.jpg"].thumbnail_b64 is None


def test_dng_previewimage_used_when_no_thumbnail():
    # DJI DNGs expose their preview as PreviewImage, not EXIF:ThumbnailImage.
    points, _ = points_from_exiftool_json(
        [
            {
                "SourceFile": "a.dng",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
                "PreviewImage": "base64:/9j/PREVIEW",
            }
        ]
    )
    assert points[0].thumbnail_b64 == "/9j/PREVIEW"


def test_thumbnail_preferred_over_preview():
    # The small EXIF thumbnail wins over the (potentially large) preview.
    points, _ = points_from_exiftool_json(
        [
            {
                "SourceFile": "a.jpg",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
                "ThumbnailImage": "base64:/9j/THUMB",
                "PreviewImage": "base64:/9j/PREVIEW",
            }
        ]
    )
    assert points[0].thumbnail_b64 == "/9j/THUMB"


def test_oversized_preview_is_dropped_to_protect_budget():
    from dji_metadata_embedder.geo import photomap as pm

    big = "A" * (pm._MAX_PREVIEW_B64_CHARS + 4)  # valid base64, over the cap
    points, _ = points_from_exiftool_json(
        [
            {
                "SourceFile": "a.dng",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
                "PreviewImage": "base64:" + big,
            }
        ]
    )
    assert points[0].thumbnail_b64 is None


def _noise_jpeg_b64(width: int, height: int) -> str:
    """A real JPEG big enough to overflow the preview cap (noise defeats compression)."""
    im = Image.frombytes("RGB", (width, height), os.urandom(width * height * 3))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=95)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def test_oversized_preview_is_downscaled_when_pillow_available():
    # Real Air 3S DNG previews (~527k b64 chars, #509) must still yield a popup
    # image: with Pillow present they are downscaled into the embed budget.
    from dji_metadata_embedder.geo import photomap as pm

    big = _noise_jpeg_b64(2400, 1200)
    assert len(big) > pm._MAX_PREVIEW_B64_CHARS
    points, _ = points_from_exiftool_json(
        [
            {
                "SourceFile": "a.dng",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
                "PreviewImage": "base64:" + big,
            }
        ]
    )
    thumb = points[0].thumbnail_b64
    assert thumb is not None and len(thumb) < len(big)
    dims = pm._thumb_dimensions(thumb)
    assert dims is not None and max(dims) <= pm._PREVIEW_MAX_EDGE_PX
    assert dims[0] / dims[1] == pytest.approx(2.0, abs=0.02)  # aspect preserved


def test_oversized_preview_embeds_raw_when_pillow_missing(monkeypatch):
    # Plain pip installs have no Pillow: a real-world-sized preview embeds
    # as-is under the raised cap rather than silently vanishing.
    from dji_metadata_embedder.geo import photomap as pm

    monkeypatch.setattr(pm, "_pil_image", lambda: None)
    big = "A" * 400_000  # over the old 300k cap, under the raised one
    points, _ = points_from_exiftool_json(
        [
            {
                "SourceFile": "a.dng",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
                "PreviewImage": "base64:" + big,
            }
        ]
    )
    assert points[0].thumbnail_b64 == big


def test_undecodable_oversized_preview_falls_back_to_raw_embed():
    # Valid base64 that is not a decodable image: the downscale fails, and the
    # raw bytes still embed as long as they fit the cap.
    big = "A" * 400_000
    points, _ = points_from_exiftool_json(
        [
            {
                "SourceFile": "a.dng",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
                "PreviewImage": "base64:" + big,
            }
        ]
    )
    assert points[0].thumbnail_b64 == big


def test_scan_photos_requests_preview_tag(monkeypatch, tmp_path):
    seen: dict = {}

    def fake_run(args, **kwargs):
        seen["args"] = args
        return _Proc(stdout="[]")

    monkeypatch.setattr(subprocess, "run", fake_run)
    scan_photos(tmp_path)
    assert "-PreviewImage" in seen["args"]


def test_non_base64_thumbnail_is_dropped():
    points, _ = points_from_exiftool_json(
        [
            {
                "SourceFile": "a.jpg",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
                "ThumbnailImage": 'base64:]]><img src="x">',
            }
        ]
    )
    assert points[0].thumbnail_b64 is None


def test_missing_altitude_is_none():
    points, _ = points_from_exiftool_json(
        [{"SourceFile": "a.jpg", "GPSLatitude": 1.0, "GPSLongitude": 2.0}]
    )
    assert points[0].alt is None  # distinct from a real 0 m fix
    assert points[0].timestamp is None


def test_real_zero_altitude_is_preserved_distinct_from_missing():
    points, _ = points_from_exiftool_json(
        [
            {
                "SourceFile": "z.jpg",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
                "GPSAltitude": 0.0,
            }
        ]
    )
    assert points[0].alt == 0.0


def test_unparseable_numeric_fields_become_none():
    points, _ = points_from_exiftool_json(
        [
            {
                "SourceFile": "a.jpg",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
                "ISO": "100, 100",
                "ExposureTime": "n/a",
                "FNumber": None,
            }
        ]
    )
    assert points[0].iso is None
    assert points[0].exposure is None
    assert points[0].fnum is None


def test_format_exposure():
    assert format_exposure(0.001) == "1/1000 s"
    assert format_exposure(0.0005) == "1/2000 s"
    assert format_exposure(2.5) == "2.5 s"
    assert format_exposure(None) is None
    assert format_exposure(0) is None
    assert format_exposure(0.7) == "0.7 s"
    assert format_exposure(0.5) == "1/2 s"
    assert format_exposure(0.6) == "0.6 s"


def test_missing_sourcefile_falls_back_to_question_mark():
    points, _ = points_from_exiftool_json([{"GPSLatitude": 1.0, "GPSLongitude": 2.0}])
    assert points[0].name == "?"


def test_camera_summary_joins_available_parts():
    p = PhotoPoint(
        lat=0,
        lon=0,
        alt=0,
        name="a.jpg",
        model="FC8482",
        iso=100,
        exposure=0.001,
        fnum=1.7,
    )
    assert camera_summary(p) == "FC8482 · ISO 100 · 1/1000 s · f/1.7"
    bare = PhotoPoint(lat=0, lon=0, alt=0, name="a.jpg")
    assert camera_summary(bare) == ""


class _Proc:
    def __init__(self, stdout: str = "", stderr: str = "", returncode: int = 0):
        self.stdout = stdout
        self.stderr = stderr
        self.returncode = returncode


def test_scan_photos_builds_command_and_parses(monkeypatch, tmp_path):
    seen: dict = {}

    def fake_run(args, **kwargs):
        seen["args"] = args
        seen["kwargs"] = kwargs
        import json as _json

        return _Proc(stdout=_json.dumps(CANNED))

    monkeypatch.setattr(subprocess, "run", fake_run)
    points, skipped = scan_photos(tmp_path)
    assert [p.name for p in points] == ["church1.jpg", "church2.jpg"]
    assert skipped == ["no_gps.jpg", "zero_fix.jpg"]
    args = seen["args"]
    assert args[1:4] == ["-json", "-n", "-b"]
    assert "-r" not in args
    assert "-Composite:GPSLatitude" in args
    assert "-EXIF:ThumbnailImage" in args
    for ext in ("jpg", "jpeg", "dng"):
        i = args.index(ext)
        assert args[i - 1] == "-ext"
    assert args[-1] == str(tmp_path)
    assert seen["kwargs"].get("encoding") == "utf-8"


def test_scan_photos_recursive_adds_r(monkeypatch, tmp_path):
    seen: dict = {}

    def fake_run(args, **kwargs):
        seen["args"] = args
        return _Proc(stdout="[]")

    monkeypatch.setattr(subprocess, "run", fake_run)
    scan_photos(tmp_path, recursive=True)
    assert "-r" in seen["args"]


def test_scan_photos_empty_stdout_means_no_photos(monkeypatch, tmp_path):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _Proc(stdout=""))
    assert scan_photos(tmp_path) == ([], [])


def test_scan_photos_missing_exiftool_raises_hint(monkeypatch, tmp_path):
    def raise_fnf(*a, **k):
        raise FileNotFoundError()

    monkeypatch.setattr(subprocess, "run", raise_fnf)
    with pytest.raises(PhotomapError, match="doctor"):
        scan_photos(tmp_path)


def test_scan_photos_hard_failure_raises_stderr(monkeypatch, tmp_path):
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: _Proc(stdout="", stderr="boom", returncode=1),
    )
    with pytest.raises(PhotomapError, match="boom"):
        scan_photos(tmp_path)


def test_scan_photos_bad_json_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _Proc(stdout="{nope"))
    with pytest.raises(PhotomapError, match="JSON"):
        scan_photos(tmp_path)


def test_scan_photos_partial_failure_still_parses(monkeypatch, tmp_path):
    import json as _json

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **k: _Proc(
            stdout=_json.dumps(CANNED), stderr="Error: bad.jpg", returncode=1
        ),
    )
    points, _skipped = scan_photos(tmp_path)
    assert [p.name for p in points] == ["church1.jpg", "church2.jpg"]


def test_scan_photos_non_list_json_raises(monkeypatch, tmp_path):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: _Proc(stdout="{}"))
    with pytest.raises(PhotomapError, match="shape"):
        scan_photos(tmp_path)


def _two_points() -> list[PhotoPoint]:
    points, _ = points_from_exiftool_json(CANNED)
    return points


def test_geojson_structure_and_no_thumbnails_by_default():
    data = photos_to_geojson(_two_points())
    assert data["type"] == "FeatureCollection"
    assert len(data["features"]) == 2
    f = data["features"][0]
    assert f["geometry"]["type"] == "Point"
    assert f["geometry"]["coordinates"] == [24.952222, 60.170278, 95.3]  # lon,lat,alt
    assert f["properties"]["name"] == "church1.jpg"
    assert f["properties"]["timestamp"] == "2026-06-15 12:30:45"
    assert f["properties"]["camera"] == "FC8482 · ISO 100 · 1/1000 s · f/1.7"
    assert "thumb" not in f["properties"]
    assert "thumb" not in data["features"][1]["properties"]


def test_geojson_include_thumbnails_opt_in():
    data = photos_to_geojson(_two_points(), include_thumbnails=True)
    by_name = {f["properties"]["name"]: f for f in data["features"]}
    assert by_name["church2.jpg"]["properties"]["thumb"] == "/9j/THUMB2"
    assert "thumb" not in by_name["church1.jpg"]["properties"]  # none available


def test_geojson_empty_points():
    assert photos_to_geojson([]) == {"type": "FeatureCollection", "features": []}


# One photo with EXIF altitude, one without — exercises the alt: float | None split.
_MIXED_ALT = [
    PhotoPoint(lat=1.0, lon=2.0, alt=100.0, name="has_alt.jpg"),
    PhotoPoint(lat=3.0, lon=4.0, alt=None, name="no_alt.jpg"),
]


def test_geojson_omits_altitude_when_missing():
    by_name = {
        f["properties"]["name"]: f for f in photos_to_geojson(_MIXED_ALT)["features"]
    }
    has = by_name["has_alt.jpg"]
    assert has["geometry"]["coordinates"] == [2.0, 1.0, 100.0]
    assert has["properties"]["alt"] == 100.0
    missing = by_name["no_alt.jpg"]
    assert missing["geometry"]["coordinates"] == [4.0, 3.0]  # 2D — no altitude
    assert "alt" not in missing["properties"]


def test_kml_clamps_to_ground_when_altitude_missing():
    root = ET.fromstring(photos_to_kml(_MIXED_ALT, title="t"))
    pms = {
        pm.find(f"{_KML_NS}name").text: pm for pm in root.iter(f"{_KML_NS}Placemark")
    }
    has = pms["has_alt.jpg"].find(f"{_KML_NS}Point")
    assert has.find(f"{_KML_NS}altitudeMode").text == "absolute"
    assert has.find(f"{_KML_NS}coordinates").text == "2.0,1.0,100.0"
    missing = pms["no_alt.jpg"].find(f"{_KML_NS}Point")
    assert missing.find(f"{_KML_NS}altitudeMode").text == "clampToGround"
    # altitude is ignored under clampToGround; emit a placeholder 0
    assert missing.find(f"{_KML_NS}coordinates").text == "4.0,3.0,0"


def test_write_photos_geojson(tmp_path):
    out = tmp_path / "photomap.geojson"
    result = write_photos_geojson(_two_points(), out)
    assert result == out
    data = jsonlib.loads(out.read_text(encoding="utf-8"))
    assert data["type"] == "FeatureCollection"


_KML_NS = "{http://www.opengis.net/kml/2.2}"


def test_kml_is_wellformed_with_placemark_per_photo():
    kml = photos_to_kml(_two_points(), title="Churches & chapels")
    root = ET.fromstring(kml)  # raises on malformed XML
    doc = root.find(f"{_KML_NS}Document")
    assert doc.find(f"{_KML_NS}name").text == "Churches & chapels"
    placemarks = doc.findall(f"{_KML_NS}Placemark")
    assert [pm.find(f"{_KML_NS}name").text for pm in placemarks] == [
        "church1.jpg",
        "church2.jpg",
    ]
    coords = placemarks[0].find(f"{_KML_NS}Point/{_KML_NS}coordinates").text
    assert coords == "24.952222,60.170278,95.3"


def test_kml_description_embeds_thumbnail_data_uri():
    kml = photos_to_kml(_two_points(), title="t")
    assert "data:image/jpeg;base64,/9j/THUMB2" in kml
    root = ET.fromstring(kml)
    descs = [
        pm.find(f"{_KML_NS}description").text for pm in root.iter(f"{_KML_NS}Placemark")
    ]
    # church1 has no thumbnail: metadata only, no img tag
    assert "<img" not in descs[0] and "2026-06-15 12:30:45" in descs[0]
    assert "<img" in descs[1]


def test_kml_empty_points():
    root = ET.fromstring(photos_to_kml([], title="empty"))
    assert not list(root.iter(f"{_KML_NS}Placemark"))


def test_write_photos_kml(tmp_path):
    out = tmp_path / "photomap.kml"
    result = write_photos_kml(_two_points(), out, title="t")
    assert result == out
    assert "<kml" in out.read_text(encoding="utf-8")


def test_photomap_install_hint_names_the_doctor_command():
    from dji_metadata_embedder.geo.photomap import _EXIFTOOL_INSTALL_HINT

    assert "dji-embed doctor --install exiftool" in _EXIFTOOL_INSTALL_HINT


# ---------------------------------------------------------------------------
# Original-photo links (#253): the `link` property is opt-in via link_base.
# link_base=None (the default) must leave every output byte-identical, so the
# shareable GeoJSON/HTML never gains fragile file references by accident.


def test_geojson_no_link_property_by_default():
    for f in photos_to_geojson(_two_points())["features"]:
        assert "link" not in f["properties"]


def test_geojson_link_base_empty_links_to_relative_name():
    data = photos_to_geojson(_two_points(), link_base="")
    by_name = {f["properties"]["name"]: f for f in data["features"]}
    assert by_name["church1.jpg"]["properties"]["link"] == "church1.jpg"


def test_geojson_link_preserves_subdirectories_from_recursive_scans():
    pts = [PhotoPoint(lat=1.0, lon=2.0, alt=None, name="card1/DJI_0001.JPG")]
    data = photos_to_geojson(pts, link_base="")
    assert data["features"][0]["properties"]["link"] == "card1/DJI_0001.JPG"


def test_geojson_link_base_relative_folder_prefixes_href():
    pts = [PhotoPoint(lat=1.0, lon=2.0, alt=None, name="a.jpg")]
    # Trailing slash and Windows separators are normalised before joining.
    for base in ("photos/", "photos", "..\\DCIM"):
        data = photos_to_geojson(pts, link_base=base)
        link = data["features"][0]["properties"]["link"]
        assert link == base.replace("\\", "/").rstrip("/") + "/a.jpg"


def test_geojson_link_base_absolute_url():
    pts = [PhotoPoint(lat=1.0, lon=2.0, alt=None, name="a.jpg")]
    data = photos_to_geojson(pts, link_base="https://example.com/photos/")
    assert (
        data["features"][0]["properties"]["link"] == "https://example.com/photos/a.jpg"
    )


def test_geojson_link_percent_encodes_name_but_keeps_separators():
    pts = [PhotoPoint(lat=1.0, lon=2.0, alt=None, name='sub dir/a#b"c.jpg')]
    data = photos_to_geojson(pts, link_base="")
    # Each path segment is percent-encoded (space, #, ") but "/" survives so
    # relative subdirectory links still resolve.
    assert data["features"][0]["properties"]["link"] == "sub%20dir/a%23b%22c.jpg"


# ---------------------------------------------------------------------------
# GPano detection (#271): equirectangular panoramas are flagged for a later
# 360 viewer. Detection is opt-in metadata only — it never affects GPS/skip
# logic above.


def test_gpano_equirectangular_sets_is_pano():
    points, _ = points_from_exiftool_json(
        [
            {
                "SourceFile": "p.jpg",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
                "ProjectionType": "equirectangular",
            }
        ]
    )
    assert points[0].is_pano is True


def test_gpano_is_case_insensitive():
    points, _ = points_from_exiftool_json(
        [
            {
                "SourceFile": "p.jpg",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
                "ProjectionType": "Equirectangular",
            }
        ]
    )
    assert points[0].is_pano is True


def test_missing_or_other_projection_is_not_pano():
    points, _ = points_from_exiftool_json(
        [
            {"SourceFile": "a.jpg", "GPSLatitude": 1.0, "GPSLongitude": 2.0},
            {
                "SourceFile": "b.jpg",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
                "ProjectionType": "cylindrical",
            },
            {
                "SourceFile": "c.jpg",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
                "ProjectionType": 7,
            },
        ]
    )
    assert [p.is_pano for p in points] == [False, False, False]


def test_scan_requests_gpano_projection_tag(monkeypatch, tmp_path):
    seen: dict = {}

    def fake_run(args, **kwargs):
        seen["args"] = args
        return _Proc(stdout="[]")

    monkeypatch.setattr(subprocess, "run", fake_run)
    scan_photos(tmp_path)
    assert "-XMP-GPano:ProjectionType" in seen["args"]


_PANO_POINT = PhotoPoint(lat=1.0, lon=2.0, alt=None, name="pano.jpg", is_pano=True)
_FLAT_POINT = PhotoPoint(lat=1.0, lon=2.0, alt=None, name="flat.jpg")


def test_geojson_pano_property_without_link_base():
    # #283: the pano flag is type metadata, not viewer plumbing — emitted even
    # without links so maps (and GIS consumers) can tell panoramas apart.
    data = photos_to_geojson([_PANO_POINT, _FLAT_POINT])
    by_name = {f["properties"]["name"]: f["properties"] for f in data["features"]}
    assert by_name["pano.jpg"]["pano"] is True
    assert "pano" not in by_name["flat.jpg"]
    assert all("link" not in f["properties"] for f in data["features"])


def test_geojson_pano_property_with_link_base_only_on_panos():
    data = photos_to_geojson([_PANO_POINT, _FLAT_POINT], link_base="")
    by_name = {f["properties"]["name"]: f["properties"] for f in data["features"]}
    assert by_name["pano.jpg"]["pano"] is True
    assert "pano" not in by_name["flat.jpg"]


# ---------------------------------------------------------------------------
# Pano initial view (#309): GPano InitialView* tags are compass-frame; the
# viewer wants yaw relative to the image center (whose heading is
# PoseHeadingDegrees). Attribution (#310): Artist/Copyright become one line.


def _pano_entry(**extra) -> dict:
    e = {
        "SourceFile": "p.jpg",
        "GPSLatitude": 1.0,
        "GPSLongitude": 2.0,
        "ProjectionType": "equirectangular",
    }
    e.update(extra)
    return e


def test_scan_requests_view_and_authorship_tags(monkeypatch, tmp_path):
    seen: dict = {}

    def fake_run(args, **kwargs):
        seen["args"] = args
        return _Proc(stdout="[]")

    monkeypatch.setattr(subprocess, "run", fake_run)
    scan_photos(tmp_path)
    for tag in (
        "-XMP-GPano:PoseHeadingDegrees",
        "-XMP-GPano:InitialViewHeadingDegrees",
        "-XMP-GPano:InitialViewPitchDegrees",
        "-XMP-GPano:InitialHorizontalFOVDegrees",
        "-EXIF:Artist",
        "-EXIF:Copyright",
        "-XMP-dc:Creator",
        "-XMP-dc:Rights",
    ):
        assert tag in seen["args"]


def test_initial_view_heading_maps_to_yaw_relative_to_pose():
    points, _ = points_from_exiftool_json(
        [_pano_entry(InitialViewHeadingDegrees=200.0, PoseHeadingDegrees=180.0)]
    )
    assert points[0].pano_yaw == 20.0


def test_initial_view_yaw_wraps_to_signed_half_turn():
    # 350° vs pose 20° is 30° to the *left*, not 330° to the right.
    points, _ = points_from_exiftool_json(
        [_pano_entry(InitialViewHeadingDegrees=350.0, PoseHeadingDegrees=20.0)]
    )
    assert points[0].pano_yaw == -30.0


def test_initial_view_without_pose_assumes_center_is_north():
    points, _ = points_from_exiftool_json(
        [_pano_entry(InitialViewHeadingDegrees=270.0)]
    )
    assert points[0].pano_yaw == -90.0


def test_initial_view_pitch_clamped_and_fov_sanity_checked():
    points, _ = points_from_exiftool_json(
        [
            _pano_entry(InitialViewPitchDegrees=120.0),
            _pano_entry(SourceFile="q.jpg", InitialHorizontalFOVDegrees=500.0),
            _pano_entry(SourceFile="r.jpg", InitialHorizontalFOVDegrees=90.0),
        ]
    )
    by_name = {p.name: p for p in points}
    assert by_name["p.jpg"].pano_pitch == 90.0
    assert by_name["q.jpg"].pano_hfov is None  # nonsense value dropped
    assert by_name["r.jpg"].pano_hfov == 90.0


def test_view_tags_ignored_on_non_panos():
    points, _ = points_from_exiftool_json(
        [
            {
                "SourceFile": "a.jpg",
                "GPSLatitude": 1.0,
                "GPSLongitude": 2.0,
                "InitialViewHeadingDegrees": 90.0,
            }
        ]
    )
    assert points[0].pano_yaw is None


def test_pano_without_view_tags_has_no_view():
    points, _ = points_from_exiftool_json([_pano_entry()])
    p = points[0]
    assert (p.pano_yaw, p.pano_pitch, p.pano_hfov) == (None, None, None)


def _credit_of(**tags) -> str | None:
    entry = {"SourceFile": "a.jpg", "GPSLatitude": 1.0, "GPSLongitude": 2.0}
    entry.update(tags)
    points, _ = points_from_exiftool_json([entry])
    return points[0].credit


def test_credit_copyright_containing_artist_is_not_repeated():
    assert (
        _credit_of(Artist="Jane Doe", Copyright="© 2026 Jane Doe") == "© 2026 Jane Doe"
    )


def test_credit_joins_distinct_copyright_and_artist():
    assert (
        _credit_of(Artist="Jane Doe", Copyright="All rights reserved")
        == "All rights reserved · Jane Doe"
    )


def test_credit_single_tags_pass_through():
    assert _credit_of(Artist="Jane Doe") == "Jane Doe"
    assert _credit_of(Copyright="© 2026") == "© 2026"
    assert _credit_of() is None


def test_credit_falls_back_to_xmp_dublin_core():
    # ExifTool returns XMP-dc:Creator as a list.
    assert _credit_of(Creator=["Jane", "Joe"], Rights="© 2026") == "© 2026 · Jane, Joe"


def test_geojson_carries_view_and_credit_props():
    pts = [
        PhotoPoint(
            lat=1.0,
            lon=2.0,
            alt=None,
            name="pano.jpg",
            is_pano=True,
            pano_yaw=-30.0,
            pano_pitch=10.0,
            pano_hfov=90.0,
            credit="© 2026 Jane",
        ),
        PhotoPoint(lat=3.0, lon=4.0, alt=None, name="flat.jpg", credit="© 2026 Jane"),
    ]
    by_name = {
        f["properties"]["name"]: f["properties"]
        for f in photos_to_geojson(pts)["features"]
    }
    pano = by_name["pano.jpg"]
    assert (pano["yaw"], pano["pitch"], pano["hfov"]) == (-30.0, 10.0, 90.0)
    assert pano["credit"] == "© 2026 Jane"
    flat = by_name["flat.jpg"]
    assert flat["credit"] == "© 2026 Jane"
    assert "yaw" not in flat and "pitch" not in flat and "hfov" not in flat


def test_geojson_omits_view_props_when_unset():
    props = photos_to_geojson([_PANO_POINT])["features"][0]["properties"]
    assert props["pano"] is True
    for key in ("yaw", "pitch", "hfov", "credit"):
        assert key not in props


def test_kml_description_includes_credit():
    pts = [PhotoPoint(lat=1.0, lon=2.0, alt=None, name="a.jpg", credit="© 2026 <Jane>")]
    kml = photos_to_kml(pts, title="t")
    root = ET.fromstring(kml)  # escaped credit keeps the XML well-formed
    desc = next(root.iter(f"{_KML_NS}Placemark")).find(f"{_KML_NS}description")
    # Balloons render CDATA as HTML, so the angle brackets must arrive escaped.
    assert "© 2026 &lt;Jane&gt;" in desc.text


def test_redact_photo_points_fuzz_rounds_to_3_decimals():
    from dji_metadata_embedder.geo.photomap import redact_photo_points

    pts = [PhotoPoint(lat=60.170278, lon=24.952222, alt=95.3, name="a.jpg")]
    out = redact_photo_points(pts, "fuzz")
    assert (out[0].lat, out[0].lon) == (60.170, 24.952)
    assert out[0].alt == 95.3 and out[0].name == "a.jpg"
    assert pts[0].lat == 60.170278  # input not mutated


def test_redact_photo_points_none_is_identity():
    from dji_metadata_embedder.geo.photomap import redact_photo_points

    pts = [PhotoPoint(lat=60.170278, lon=24.952222, alt=None, name="a.jpg")]
    assert redact_photo_points(pts, "none") == pts


# --- #472: thumbnail pixel dimensions ride into the GeoJSON properties ------
# The popup <img> needs explicit width/height so Leaflet's pre-decode layout
# is correct; the dimensions are parsed from the JPEG bytes at build time
# (pure Python — Pillow is an optional extra the CLI cannot rely on).


def _tiny_jpeg_b64(width: int, height: int) -> str:
    import base64
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (width, height), (10, 20, 30)).save(buf, format="JPEG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


def test_jpeg_dimensions_reads_a_real_jpeg():
    import base64

    from dji_metadata_embedder.geo.photomap import _jpeg_dimensions

    data = base64.b64decode(_tiny_jpeg_b64(160, 90))
    assert _jpeg_dimensions(data) == (160, 90)


def test_jpeg_dimensions_reads_progressive_sof2():
    import base64
    import io

    from PIL import Image

    from dji_metadata_embedder.geo.photomap import _jpeg_dimensions

    buf = io.BytesIO()
    Image.new("RGB", (64, 32)).save(buf, format="JPEG", progressive=True)
    data = buf.getvalue()
    assert _jpeg_dimensions(data) == (64, 32)
    assert base64.b64encode(data)  # sanity: same shape the pipeline carries


def test_jpeg_dimensions_rejects_non_jpeg_bytes():
    from dji_metadata_embedder.geo.photomap import _jpeg_dimensions

    assert _jpeg_dimensions(b"") is None
    assert _jpeg_dimensions(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32) is None
    assert _jpeg_dimensions(b"\xff\xd8\xff") is None  # truncated after SOI


def test_geojson_thumbnails_carry_pixel_dimensions():
    pts = [
        PhotoPoint(
            lat=1.0,
            lon=2.0,
            alt=None,
            name="a.jpg",
            thumbnail_b64=_tiny_jpeg_b64(240, 120),
        )
    ]
    props = photos_to_geojson(pts, include_thumbnails=True)["features"][0]["properties"]
    assert props["tw"] == 240
    assert props["th"] == 120


def test_geojson_omits_dimensions_for_unparseable_thumb():
    # A blob that is valid base64 but not a JPEG (or not decodable at all)
    # degrades to the old behaviour: thumb present, no tw/th.
    pts = [PhotoPoint(lat=1.0, lon=2.0, alt=None, name="a.jpg", thumbnail_b64="QUJD")]
    props = photos_to_geojson(pts, include_thumbnails=True)["features"][0]["properties"]
    assert props["thumb"] == "QUJD"
    assert "tw" not in props and "th" not in props


# --- #623: phone JPEGs — upright thumbnails, squash fix, f-number ---------


def _phone_entry(**overrides) -> dict:
    """Canned ExifTool entry shaped like a real iPhone JPEG scan."""
    entry = {
        "SourceFile": "phone/IMG_0001.jpg",
        "GPSLatitude": 60.17,
        "GPSLongitude": 24.95,
        "Make": "Apple",
        "Model": "iPhone 15 Pro",
        "Orientation": 1,
        "ExifImageWidth": 4032,
        "ExifImageHeight": 3024,
        "ThumbnailImage": "base64:" + _tiny_jpeg_b64(160, 120),
    }
    entry.update(overrides)
    return entry


def _decoded(point: PhotoPoint) -> Image.Image:
    return Image.open(io.BytesIO(base64.b64decode(point.thumbnail_b64)))


@pytest.mark.parametrize("orientation", [2, 3, 4, 5, 6, 7, 8])
def test_thumbnail_carries_the_photos_orientation_tag(orientation):
    # The EXIF thumbnail is stored like the photo (sensor orientation) but
    # has no tag of its own; the embedded copy gains one so every viewer
    # rotates and mirrors it exactly like the original.
    points, _ = points_from_exiftool_json([_phone_entry(Orientation=orientation)])
    im = _decoded(points[0])
    assert im.getexif()[0x0112] == orientation
    assert im.size == (160, 120)  # pixels untouched, only tagged


@pytest.mark.parametrize(
    ("orientation", "box"),
    [(3, (160, 120)), (2, (160, 120)), (6, (120, 160)), (5, (120, 160))],
)
def test_oriented_thumbnail_declares_its_upright_size(orientation, box):
    points, _ = points_from_exiftool_json([_phone_entry(Orientation=orientation)])
    props = photos_to_geojson(points, include_thumbnails=True)["features"][0][
        "properties"
    ]
    assert (props["tw"], props["th"]) == box
    assert "tfix" not in props


def test_normal_orientation_leaves_the_thumbnail_bytes_alone():
    entry = _phone_entry()
    points, _ = points_from_exiftool_json([entry])
    assert points[0].thumbnail_b64 == entry["ThumbnailImage"][len("base64:") :]
    assert points[0].thumb_box is None


@pytest.mark.parametrize("bad", [0, 9, "sideways", None])
def test_nonsense_orientation_is_treated_as_normal(bad):
    entry = _phone_entry(Orientation=bad)
    points, _ = points_from_exiftool_json([entry])
    assert points[0].thumbnail_b64 == entry["ThumbnailImage"][len("base64:") :]


def test_thumbnail_with_its_own_exif_is_not_retagged():
    # A thumbnail that already carries EXIF speaks for itself.
    buf = io.BytesIO()
    exif = Image.Exif()
    exif[0x0112] = 3
    Image.new("RGB", (160, 120)).save(buf, format="JPEG", exif=exif)
    own = base64.b64encode(buf.getvalue()).decode("ascii")
    points, _ = points_from_exiftool_json(
        [_phone_entry(Orientation=6, ThumbnailImage="base64:" + own)]
    )
    assert points[0].thumbnail_b64 == own


def test_unparseable_thumbnail_is_not_retagged():
    points, _ = points_from_exiftool_json(
        [_phone_entry(Orientation=6, ThumbnailImage="base64:QUJD")]
    )
    assert points[0].thumbnail_b64 == "QUJD"
    assert points[0].thumb_box is None


def test_orientation_is_not_applied_to_a_preview_image():
    # Only the EXIF thumbnail is verified to share the photo's orientation;
    # a DNG PreviewImage is left exactly as it was.
    preview = _tiny_jpeg_b64(160, 120)
    entry = _phone_entry(Orientation=6, PreviewImage="base64:" + preview)
    del entry["ThumbnailImage"]
    points, _ = points_from_exiftool_json([entry])
    assert points[0].thumbnail_b64 == preview
    assert points[0].thumb_box is None


def test_apple_square_thumbnail_is_unsquashed_to_the_photos_shape():
    # Real iPhone 17 front-camera JPEG: a 3:4 photo whose EXIF thumbnail is
    # the whole frame squeezed into 160x160.
    points, _ = points_from_exiftool_json(
        [
            _phone_entry(
                Orientation=2,
                ExifImageWidth=2316,
                ExifImageHeight=3088,
                ThumbnailImage="base64:" + _tiny_jpeg_b64(160, 160),
            )
        ]
    )
    props = photos_to_geojson(points, include_thumbnails=True)["features"][0][
        "properties"
    ]
    # Long edge stays at the thumbnail's own size: no upscaling.
    assert (props["tw"], props["th"]) == (120, 160)
    assert props["tfix"] is True


def test_unsquash_and_rotation_combine():
    points, _ = points_from_exiftool_json(
        [
            _phone_entry(
                Orientation=5,
                ExifImageWidth=3088,
                ExifImageHeight=2316,
                ThumbnailImage="base64:" + _tiny_jpeg_b64(160, 160),
            )
        ]
    )
    # Stored landscape 4:3 (160x120), shown rotated: 120x160.
    assert points[0].thumb_box == (120, 160)
    assert points[0].thumb_stretch is True


@pytest.mark.parametrize(
    "overrides",
    [
        {"Make": "samsung"},  # square thumb of unknown meaning: crop or squash
        {"Make": None},
        {"ExifImageWidth": 3024, "ExifImageHeight": 3024},  # truly square photo
        {"ExifImageWidth": None},
    ],
)
def test_square_thumbnail_is_left_alone_outside_the_verified_case(overrides):
    entry = _phone_entry(
        ExifImageWidth=2316,
        ExifImageHeight=3088,
        ThumbnailImage="base64:" + _tiny_jpeg_b64(160, 160),
    )
    entry.update(overrides)
    points, _ = points_from_exiftool_json([entry])
    assert points[0].thumb_box is None
    assert points[0].thumb_stretch is False


def test_letterboxed_thumbnail_is_never_stretched():
    # Many cameras pad a 3:2 photo into a 4:3 thumbnail with black bars;
    # stretching that to the photo's shape would distort it.
    points, _ = points_from_exiftool_json(
        [_phone_entry(ExifImageWidth=6000, ExifImageHeight=4000)]
    )
    assert points[0].thumb_box is None


def test_scan_requests_orientation_and_shape_tags(monkeypatch, tmp_path):
    from dji_metadata_embedder.geo import photomap as pm

    seen = {}

    def fake_run(args, **kwargs):
        seen["args"] = args
        return _Proc(stdout="[]")

    monkeypatch.setattr(pm.subprocess, "run", fake_run)
    scan_photos(tmp_path)
    for tag in (
        "-EXIF:Orientation",
        "-EXIF:Make",
        "-EXIF:ExifImageWidth",
        "-EXIF:ExifImageHeight",
    ):
        assert tag in seen["args"]


def test_view_thumbnail_ignores_a_stale_box():
    # An opening-view crop replaces the EXIF thumbnail; the box computed for
    # the old thumbnail must not be applied to it.
    p = PhotoPoint(
        lat=1.0,
        lon=2.0,
        alt=None,
        name="a.jpg",
        thumbnail_b64=_tiny_jpeg_b64(200, 200),
        thumb_box=(120, 160),
        thumb_stretch=True,
        thumb_is_view=True,
    )
    props = photos_to_geojson([p], include_thumbnails=True)["features"][0]["properties"]
    assert (props["tw"], props["th"]) == (200, 200)
    assert "tfix" not in props


def test_kml_sizes_an_unsquashed_thumbnail():
    p = PhotoPoint(
        lat=1.0,
        lon=2.0,
        alt=None,
        name="a.jpg",
        thumbnail_b64=_tiny_jpeg_b64(160, 160),
        thumb_box=(160, 213),
        thumb_stretch=True,
    )
    assert 'width="160" height="213"' in photos_to_kml([p], "t")
    plain = PhotoPoint(
        lat=1.0, lon=2.0, alt=None, name="a.jpg", thumbnail_b64=_tiny_jpeg_b64(160, 120)
    )
    assert "width=" not in photos_to_kml([plain], "t")


def test_camera_summary_rounds_the_f_number():
    # iPhone front camera reports FNumber 1.899414062.
    p = PhotoPoint(lat=0, lon=0, alt=0, name="a.jpg", fnum=1.899414062)
    assert camera_summary(p) == "f/1.9"
    p = PhotoPoint(lat=0, lon=0, alt=0, name="a.jpg", fnum=1.779999971)
    assert camera_summary(p) == "f/1.78"
    p = PhotoPoint(lat=0, lon=0, alt=0, name="a.jpg", fnum=11.0)
    assert camera_summary(p) == "f/11"


# --- #624 stage 1: HEIC/HEIF photos map as pins without a preview ---------

# Shape verified against real iPhone HEIC files (iOS 17 and iOS 27) read by
# ExifTool 13.59: GPS and capture tags like a JPEG, but no ThumbnailImage or
# PreviewImage, because the embedded thumbnail is HEVC-coded.
HEIC_ENTRY = {
    "SourceFile": "trip/IMG_0042.HEIC",
    "GPSLatitude": 60.1454,
    "GPSLongitude": 24.9881,
    "GPSAltitude": 11.2,
    "DateTimeOriginal": "2026:06:15 12:34:00",
    "Make": "Apple",
    "Model": "iPhone 17 Pro Max",
    "ISO": 125,
    "ExposureTime": 0.005154639175,
    "FNumber": 1.779999971,
    "Orientation": 6,
    "ExifImageWidth": 5712,
    "ExifImageHeight": 4284,
}


def test_scan_includes_heic_and_heif(monkeypatch, tmp_path):
    from dji_metadata_embedder.geo import photomap as pm

    seen = {}

    def fake_run(args, **kwargs):
        seen["args"] = args
        return _Proc(stdout="[]")

    monkeypatch.setattr(pm.subprocess, "run", fake_run)
    scan_photos(tmp_path)
    exts = [seen["args"][i + 1] for i, a in enumerate(seen["args"]) if a == "-ext"]
    assert exts == ["jpg", "jpeg", "dng", "heic", "heif"]


@pytest.mark.parametrize("name", ["IMG_0042.HEIC", "img.heic", "shot.heif"])
def test_folder_with_only_heic_counts_as_having_photos(tmp_path, name):
    from dji_metadata_embedder.geo.photomap import folder_has_photos

    assert folder_has_photos(tmp_path) is False
    (tmp_path / name).write_bytes(b"")
    assert folder_has_photos(tmp_path) is True


def test_heic_maps_as_a_pin_without_thumbnail():
    points, skipped = points_from_exiftool_json([HEIC_ENTRY])
    assert skipped == []
    p = points[0]
    assert (p.lat, p.lon, p.alt) == (60.1454, 24.9881, 11.2)
    assert p.thumbnail_b64 is None
    assert p.thumb_box is None  # orientation has nothing to act on
    assert camera_summary(p) == "iPhone 17 Pro Max · ISO 125 · 1/194 s · f/1.78"


def test_heic_without_gps_is_skipped():
    entry = {k: v for k, v in HEIC_ENTRY.items() if not k.startswith("GPS")}
    points, skipped = points_from_exiftool_json([entry])
    assert points == [] and skipped == ["IMG_0042.HEIC"]


def test_heic_popup_data_says_why_there_is_no_preview():
    points, _ = points_from_exiftool_json([HEIC_ENTRY])
    props = photos_to_geojson(points, include_thumbnails=True)["features"][0][
        "properties"
    ]
    assert "thumb" not in props
    assert "HEIC" in props["noprev"]
    # The interchange GeoJSON carries no viewer notes.
    plain = photos_to_geojson(points)["features"][0]["properties"]
    assert "noprev" not in plain


def test_jpeg_without_thumbnail_gets_no_note():
    # Only formats that can never yield a preview are explained; a JPEG
    # that happens to lack a thumbnail stays a plain pin.
    p = PhotoPoint(lat=1.0, lon=2.0, alt=None, name="a.jpg")
    props = photos_to_geojson([p], include_thumbnails=True)["features"][0]["properties"]
    assert "noprev" not in props


def test_heic_kml_balloon_says_why_there_is_no_preview():
    points, _ = points_from_exiftool_json([HEIC_ENTRY])
    kml = photos_to_kml(points, "t")
    ET.fromstring(kml)
    assert "No preview" in kml and "HEIC" in kml
    assert "<img" not in kml


# --- #624 stage 2: previews generated from the photo itself -----------------

from dji_metadata_embedder.geo import photomap  # noqa: E402  # section-local import
from dji_metadata_embedder.geo.photomap import no_preview_note  # noqa: E402  # section-local import


def _thumbless_jpeg(path, *, size=(640, 480), orientation=None):
    """A JPEG with no embedded thumbnail: left half red, right half blue."""
    im = Image.new("RGB", size, (255, 0, 0))
    im.paste((0, 0, 255), (size[0] // 2, 0, size[0], size[1]))
    exif = Image.Exif()
    if orientation is not None:
        exif[274] = orientation
    im.save(path, format="JPEG", quality=90, exif=exif)
    return path


def _entry_for(path, **extra):
    return {
        "SourceFile": str(path),
        "GPSLatitude": 60.1454,
        "GPSLongitude": 24.9881,
        **extra,
    }


def _preview_image(thumb_b64):
    return Image.open(io.BytesIO(base64.b64decode(thumb_b64))).convert("RGB")


def _is_red(px):
    return px[0] > 180 and px[2] < 80


def _is_blue(px):
    return px[2] > 180 and px[0] < 80


def test_thumbnail_less_jpeg_gets_a_generated_preview(tmp_path):
    photo = _thumbless_jpeg(tmp_path / "IMG_20260615_123300.jpg")
    points, _ = points_from_exiftool_json([_entry_for(photo)])
    p = points[0]
    assert p.thumbnail_b64
    im = _preview_image(p.thumbnail_b64)
    assert im.size == (320, 240)
    assert _is_red(im.getpixel((40, 120))) and _is_blue(im.getpixel((280, 120)))
    # Fresh pixels only: nothing of the original's metadata rides along.
    assert not im.getexif()
    # No stored-vs-display correction applies to a generated preview.
    assert p.thumb_box is None and p.thumb_stretch is False


def test_generated_preview_is_upright_for_a_portrait_shot(tmp_path):
    photo = _thumbless_jpeg(tmp_path / "portrait.jpg", orientation=6)
    points, _ = points_from_exiftool_json([_entry_for(photo, Orientation=6)])
    im = _preview_image(points[0].thumbnail_b64)
    assert im.size == (240, 320)
    # Orientation 6 turns the stored left edge to the top.
    assert _is_red(im.getpixel((120, 40))) and _is_blue(im.getpixel((120, 280)))


def test_generated_preview_honours_a_mirrored_orientation(tmp_path):
    photo = _thumbless_jpeg(tmp_path / "selfie.jpg", orientation=2)
    points, _ = points_from_exiftool_json([_entry_for(photo, Orientation=2)])
    im = _preview_image(points[0].thumbnail_b64)
    assert im.size == (320, 240)
    assert _is_blue(im.getpixel((40, 120))) and _is_red(im.getpixel((280, 120)))


def test_small_photo_is_not_upscaled(tmp_path):
    photo = _thumbless_jpeg(tmp_path / "tiny.jpg", size=(64, 48))
    points, _ = points_from_exiftool_json([_entry_for(photo)])
    assert _preview_image(points[0].thumbnail_b64).size == (64, 48)


def test_embedded_thumbnail_wins_over_generation(tmp_path, monkeypatch):
    photo = _thumbless_jpeg(tmp_path / "has_thumb.jpg")

    def boom(path, entry):
        raise AssertionError("must not decode a photo that has a thumbnail")

    monkeypatch.setattr(photomap, "_generate_preview", boom)
    points, _ = points_from_exiftool_json(
        [_entry_for(photo, ThumbnailImage="base64:/9j/THUMB")]
    )
    assert points[0].thumbnail_b64


def test_photo_without_gps_is_never_decoded(tmp_path, monkeypatch):
    photo = _thumbless_jpeg(tmp_path / "no_gps.jpg")

    def boom(path, entry):
        raise AssertionError("skipped photos must not cost a decode")

    monkeypatch.setattr(photomap, "_generate_preview", boom)
    points, skipped = points_from_exiftool_json([{"SourceFile": str(photo)}])
    assert points == [] and skipped == ["no_gps.jpg"]


def test_no_generated_preview_without_pillow(tmp_path, monkeypatch):
    photo = _thumbless_jpeg(tmp_path / "bare_install.jpg")
    monkeypatch.setattr(photomap, "_pil_image", lambda: None)
    points, _ = points_from_exiftool_json([_entry_for(photo)])
    assert points[0].thumbnail_b64 is None


@pytest.mark.parametrize("name", ["missing.jpg", "corrupt.jpg", "raw.dng"])
def test_undecodable_photo_just_has_no_preview(tmp_path, name):
    path = tmp_path / name
    if name != "missing.jpg":
        path.write_bytes(b"\xff\xd8 not really a photo")
    points, _ = points_from_exiftool_json([_entry_for(path)])
    assert len(points) == 1 and points[0].thumbnail_b64 is None


def _fake_ffmpeg(monkeypatch, *, size=(640, 480), returncode=0, raises=None):
    """Stand in for FFmpeg: 'decodes' any HEIC to a red/blue JPEG of *size*."""
    calls = []

    def run(args, **kwargs):
        calls.append(args)
        if raises is not None:
            raise raises
        buf = io.BytesIO()
        im = Image.new("RGB", size, (255, 0, 0))
        im.paste((0, 0, 255), (size[0] // 2, 0, size[0], size[1]))
        im.save(buf, format="JPEG")
        return subprocess.CompletedProcess(args, returncode, buf.getvalue(), b"")

    monkeypatch.setattr(photomap, "ffmpeg_exe", lambda: "ffmpeg")
    monkeypatch.setattr(photomap.subprocess, "run", run)
    return calls


def _heic_entry(tmp_path, **extra):
    photo = tmp_path / "IMG_0042.HEIC"
    photo.write_bytes(b"not decoded by the test")
    return _entry_for(photo, **extra)


def test_heic_preview_is_decoded_through_ffmpeg(tmp_path, monkeypatch):
    calls = _fake_ffmpeg(monkeypatch, size=(480, 640))
    # Stored landscape, shown portrait: FFmpeg hands back the upright frame.
    entry = _heic_entry(tmp_path, ExifImageWidth=640, ExifImageHeight=480)
    points, _ = points_from_exiftool_json([entry])
    assert _preview_image(points[0].thumbnail_b64).size == (240, 320)
    assert no_preview_note(points[0]) is None
    (args,) = calls
    assert args[0] == "ffmpeg" and args[-1] == "pipe:1"
    assert "-nostdin" in args
    # Untrusted input: demuxer and protocol are pinned before the input.
    i = args.index("-i")
    assert args[i + 1] == "file:" + entry["SourceFile"]
    assert args[i - 4 : i] == ["-protocol_whitelist", "file", "-f", "mov"]


def test_heic_without_stated_size_is_accepted(tmp_path, monkeypatch):
    _fake_ffmpeg(monkeypatch)
    points, _ = points_from_exiftool_json([_heic_entry(tmp_path)])
    assert _preview_image(points[0].thumbnail_b64).size == (320, 240)


def test_single_tile_from_an_old_ffmpeg_is_discarded(tmp_path, monkeypatch):
    _fake_ffmpeg(monkeypatch, size=(512, 512))
    entry = _heic_entry(tmp_path, ExifImageWidth=5712, ExifImageHeight=4284)
    points, _ = points_from_exiftool_json([entry])
    assert points[0].thumbnail_b64 is None
    assert no_preview_note(points[0]) is not None


@pytest.mark.parametrize(
    "failure",
    [
        {"returncode": 1},
        {"raises": subprocess.TimeoutExpired("ffmpeg", 60)},
        {"raises": OSError("cannot execute")},
    ],
)
def test_ffmpeg_failure_leaves_the_heic_without_preview(tmp_path, monkeypatch, failure):
    _fake_ffmpeg(monkeypatch, **failure)
    points, _ = points_from_exiftool_json([_heic_entry(tmp_path)])
    assert points[0].thumbnail_b64 is None


def test_heic_without_ffmpeg_keeps_the_note(tmp_path, monkeypatch):
    monkeypatch.setattr(photomap, "ffmpeg_exe", lambda: None)
    # JPEG bytes under a .HEIC name would decode; Pillow must not be tried.
    photo = _thumbless_jpeg(tmp_path / "IMG_0042.HEIC")
    points, _ = points_from_exiftool_json([_entry_for(photo)])
    assert points[0].thumbnail_b64 is None
    assert no_preview_note(points[0]) is not None


def test_many_missing_previews_keep_their_own_photo(tmp_path):
    # Generated in worker threads: each result must land on its own pin.
    entries = []
    for i, size in enumerate([(640, 480), (480, 640), (600, 600), (640, 320)] * 3):
        entries.append(
            _entry_for(_thumbless_jpeg(tmp_path / f"p{i:02}.jpg", size=size))
        )
    points, _ = points_from_exiftool_json(entries)
    sizes = [_preview_image(p.thumbnail_b64).size for p in points]
    assert sizes == [(320, 240), (240, 320), (320, 320), (320, 160)] * 3
