"""Upright phone thumbnails (#623) in a real headless Chromium.

Phones store portrait and mirrored front-camera photos in sensor orientation
and flag them with EXIF ``Orientation``; the EXIF thumbnail is stored the
same way with no tag of its own, so popups showed it sideways. The scan now
writes the photo's Orientation into the embedded thumbnail copy. These tests
prove the part no unit test can: that the browser honours that injected tag,
and that a squashed thumbnail is stretched back to the photo's shape.
"""

import base64
import io

import pytest

pytest.importorskip("playwright")
from PIL import Image
from playwright.sync_api import expect

from dji_metadata_embedder.geo.photomap import points_from_exiftool_json
from dji_metadata_embedder.geo.photomap_html import photos_to_html

pytestmark = pytest.mark.browser

PIN = ".leaflet-marker-icon"
POPUP_IMG = ".leaflet-popup-content img"

# Reads the popup image the way the browser displays it: natural size and
# the colour at the centre of each half, taken from a canvas copy (drawImage
# applies the image's EXIF orientation exactly as the <img> does).
_PROBE_JS = """() => {
  const i = document.querySelector('.leaflet-popup-content img');
  const c = document.createElement('canvas');
  c.width = i.naturalWidth; c.height = i.naturalHeight;
  const g = c.getContext('2d');
  g.drawImage(i, 0, 0);
  const at = (x, y) => Array.from(g.getImageData(x, y, 1, 1).data.slice(0, 3));
  const w = c.width, h = c.height, r = i.getBoundingClientRect();
  return { nw: w, nh: h, cw: r.width, ch: r.height,
    top: at(w / 2, h / 4), bottom: at(w / 2, 3 * h / 4),
    left: at(w / 4, h / 2), right: at(3 * w / 4, h / 2) };
}"""


def _two_tone_b64(width: int, height: int) -> str:
    """A thumbnail as stored: left half red, right half blue."""
    im = Image.new("RGB", (width, height), (220, 30, 30))
    im.paste((30, 30, 220), (width // 2, 0, width, height))
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=95)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _entry(**overrides) -> dict:
    entry = {
        "SourceFile": "a.jpg",
        "GPSLatitude": 34.0567,
        "GPSLongitude": -84.1234,
        "Make": "Apple",
        "Orientation": 1,
        "ExifImageWidth": 4032,
        "ExifImageHeight": 3024,
        "ThumbnailImage": "base64:" + _two_tone_b64(160, 120),
    }
    entry.update(overrides)
    return entry


def _open_popup(serve_map, page, entry: dict) -> dict:
    points, _ = points_from_exiftool_json([entry])
    serve_map(photos_to_html(points, title="orientation e2e"))
    page.locator(PIN).first.click()
    expect(page.locator(POPUP_IMG)).to_be_visible()
    page.wait_for_function(
        "() => { const i = document.querySelector('.leaflet-popup-content img');"
        " return i && i.complete && i.naturalWidth > 0; }"
    )
    return page.evaluate(_PROBE_JS)


def _is_red(rgb: list[int]) -> bool:
    return rgb[0] > 150 and rgb[2] < 100


def _is_blue(rgb: list[int]) -> bool:
    return rgb[2] > 150 and rgb[0] < 100


def test_portrait_thumbnail_displays_upright(serve_map, page):
    # Orientation 6 = "rotate 90 degrees clockwise to display": the stored
    # left edge (red) becomes the top.
    seen = _open_popup(serve_map, page, _entry(Orientation=6))
    assert (seen["nw"], seen["nh"]) == (120, 160)
    assert _is_red(seen["top"]) and _is_blue(seen["bottom"])
    img = page.locator(POPUP_IMG)
    assert img.get_attribute("width") == "120"
    assert img.get_attribute("height") == "160"
    assert seen["ch"] > seen["cw"]  # rendered portrait, not sideways


def test_mirrored_front_camera_thumbnail_is_flipped(serve_map, page):
    # Orientation 2 = mirrored left-to-right: red moves from left to right.
    seen = _open_popup(serve_map, page, _entry(Orientation=2))
    assert (seen["nw"], seen["nh"]) == (160, 120)
    assert _is_blue(seen["left"]) and _is_red(seen["right"])


def test_unflagged_thumbnail_is_untouched(serve_map, page):
    seen = _open_popup(serve_map, page, _entry())
    assert (seen["nw"], seen["nh"]) == (160, 120)
    assert _is_red(seen["left"]) and _is_blue(seen["right"])


def test_squashed_thumbnail_is_stretched_to_the_photos_shape(serve_map, page):
    # A 3:4 photo whose thumbnail is the whole frame squeezed into a square
    # (real iPhone front camera): the popup shows it 3:4 again.
    seen = _open_popup(
        serve_map,
        page,
        _entry(
            ExifImageWidth=2316,
            ExifImageHeight=3088,
            ThumbnailImage="base64:" + _two_tone_b64(160, 160),
        ),
    )
    assert (seen["nw"], seen["nh"]) == (160, 160)  # the pixels stay square
    assert seen["cw"] == pytest.approx(120, abs=1)
    assert seen["ch"] == pytest.approx(160, abs=1)
