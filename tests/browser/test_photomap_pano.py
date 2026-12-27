"""The 360° viewer in a real headless Chromium: the shipped sample panorama
opens, and a picture that cannot be shown gets an explanation that fits.

The old sample was a truncated 1x1 JPEG. Clicking it on a Mac said the
browser lacked WebGL and blamed the graphics card (2026-12-27).
"""

import base64
from pathlib import Path

import pytest

pytest.importorskip("playwright")
from PIL import Image
from playwright.sync_api import expect

from dji_metadata_embedder.geo.photomap import PhotoPoint
from dji_metadata_embedder.geo.photomap_html import photos_to_html

pytestmark = pytest.mark.browser

# The old sample's picture data: browsers decode it as 1x1, WebGL refuses it.
BROKEN_JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////"
    "////////////////////////////////////////////////////////////wgALCAAB"
    "AAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA="
)

SAMPLE = Path(__file__).resolve().parents[2] / "samples" / "photos" / "pano.jpg"

HTML = photos_to_html(
    [PhotoPoint(lat=60.1686, lon=24.9539, alt=12.0, name="pano.jpg", is_pano=True)],
    title="pano e2e",
    link_base="",
)


def _open_pano(serve_map, page, picture: bytes):
    serve_map(HTML, extra_files={"pano.jpg": picture})
    page.locator(".leaflet-marker-icon").first.click()
    page.locator(".leaflet-popup-content a.pano-open").first.click()


def test_sample_panorama_is_a_real_2_to_1_picture():
    with Image.open(SAMPLE) as im:
        im.load()  # raises on a truncated file
        assert im.width == 2 * im.height
        assert im.width >= 512


def test_sample_panorama_opens_in_the_viewer(serve_map, page):
    _open_pano(serve_map, page, SAMPLE.read_bytes())
    expect(page.locator("#pano-viewer .pnlm-render-container canvas")).to_be_visible()
    page.wait_for_function("() => panoViewer && panoViewer.isLoaded()")
    expect(page.locator(".pano-blocked")).to_have_count(0)


def test_damaged_panorama_is_not_blamed_on_the_graphics_card(serve_map, page):
    _open_pano(serve_map, page, BROKEN_JPEG)
    note = page.locator(".pano-blocked")
    expect(note).to_contain_text("damaged")
    expect(note).to_contain_text("open original")
    expect(note).not_to_contain_text("graphics card")
