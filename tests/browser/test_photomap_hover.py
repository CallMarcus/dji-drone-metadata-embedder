"""Hover-previews toggle behaviour (#345) in a real headless Chromium.

Waits go through Playwright's polling ``expect`` — Leaflet closes tooltips
with a fade animation, so immediate DOM checks race the removal.
"""

import base64
import io
import re
from dataclasses import replace

import pytest
from PIL import Image

pytest.importorskip("playwright")

from playwright.sync_api import expect

from dji_metadata_embedder.geo.photomap import PhotoPoint
from dji_metadata_embedder.geo.photomap_html import photos_to_html

pytestmark = pytest.mark.browser

POINTS = [
    PhotoPoint(lat=34.0567, lon=-84.1234, alt=95.3, name="DJI_0042.JPG"),
    PhotoPoint(lat=34.0592, lon=-84.1201, alt=88.1, name="DJI_0043.JPG"),
]

HTML = photos_to_html(POINTS, title="hover e2e")

PIN = ".leaflet-marker-icon"
TOOLTIP = ".leaflet-tooltip"


def test_hover_shows_nothing_until_opted_in(serve_map, page):
    serve_map(HTML)
    expect(page.locator("#hover-toggle")).not_to_be_checked()
    page.locator(PIN).first.hover()
    page.wait_for_timeout(200)  # give a wrong binding time to show
    expect(page.locator(TOOLTIP)).to_have_count(0)

    page.check("#hover-toggle")
    page.mouse.move(10, 10)  # leave and re-enter the pin
    page.locator(PIN).first.hover()
    expect(page.locator(TOOLTIP)).to_have_count(1)
    expect(page.locator(TOOLTIP)).to_contain_text(".JPG")


def test_choice_is_remembered_across_reload(serve_map, page):
    url = serve_map(HTML)
    page.check("#hover-toggle")
    page.goto(url)  # fresh load, same browser context
    expect(page.locator("#hover-toggle")).to_be_checked()
    page.locator(PIN).first.hover()
    expect(page.locator(TOOLTIP)).to_have_count(1)

    page.uncheck("#hover-toggle")
    page.goto(url)
    expect(page.locator("#hover-toggle")).not_to_be_checked()


def test_tooltip_never_lingers_under_the_click_popup(serve_map, page):
    # #532, reproduced on a field tester's hosted map: with hover previews
    # on, clicking a pin opened the popup but the sticky tooltip stayed
    # visible beneath it until the pointer moved. The popup must have the
    # stage to itself — and the tooltip must come back afterwards.
    serve_map(HTML)
    page.check("#hover-toggle")
    pin = page.locator(PIN).first
    pin.hover()
    expect(page.locator(TOOLTIP)).to_have_count(1)

    pin.click()
    expect(page.locator(".leaflet-popup")).to_be_visible()
    expect(page.locator(TOOLTIP)).to_have_count(0)
    # The pointer is still on the pin: a close without the unbind would
    # reopen the tooltip on the next mousemove.
    box = pin.bounding_box()
    page.mouse.move(box["x"] + 2, box["y"] + 2)
    page.wait_for_timeout(200)
    expect(page.locator(TOOLTIP)).to_have_count(0)

    page.locator(".leaflet-popup-close-button").click()
    page.mouse.move(10, 10)  # leave and re-enter the pin
    pin.hover()
    expect(page.locator(TOOLTIP)).to_have_count(1)


def test_touch_devices_get_no_toggle_at_all(serve_map, browser, playwright):
    # #295 parity: touch never had hover tooltips and must not gain a dead
    # toggle. A mobile descriptor flips the (hover/pointer) media queries
    # the map's TOUCH capability check reads.
    context = browser.new_context(**playwright.devices["iPhone 12"])
    touch_page = context.new_page()
    try:
        serve_map(HTML, on=touch_page)
        assert touch_page.evaluate(
            "() => matchMedia('(hover: none), (pointer: coarse)').matches"
        )
        expect(touch_page.locator("#hover-toggle")).to_have_count(0)
        # The pins themselves are still there for tapping.
        expect(touch_page.locator(PIN).first).to_be_visible()
    finally:
        context.close()


def _jpeg_b64(width: int, height: int) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), (30, 90, 160)).save(buf, format="JPEG")
    return base64.b64encode(buf.getvalue()).decode("ascii")


# A preview at the usual 160 x 120 EXIF thumbnail size.
THUMB_HTML = photos_to_html(
    [replace(p, thumbnail_b64=_jpeg_b64(160, 120)) for p in POINTS],
    title="hover edge",
)


def _hover_pin_at(page, x: int, y: int) -> None:
    """Move the map (800 x 600) so the first pin sits at (x, y) and hover it,
    zoomed in far enough that the pin stands alone."""
    page.evaluate(
        """([x, y]) => {
            map.setView(photoLatLngs[0], 18, {animate: false});
            map.panBy([400 - x, 300 - y], {animate: false});
        }""",
        [x, y],
    )
    # The clusters redraw after the move; hover only once the pin is there.
    page.wait_for_function(
        "([x, y]) => document.elementFromPoint(x, y).closest('.photo-pin')", arg=[x, y]
    )
    page.mouse.move(x, y)


@pytest.mark.parametrize(
    ("x", "y", "side"),
    [
        (400, 300, "top"),
        (400, 30, "bottom"),
        (12, 300, "top"),
        (788, 300, "top"),
        (12, 100, "bottom"),
        (400, 590, "top"),
    ],
)
def test_preview_stays_on_the_map_near_an_edge(serve_map, page, x, y, side):
    page.set_viewport_size({"width": 800, "height": 600})
    serve_map(THUMB_HTML)
    page.check("#hover-toggle")
    _hover_pin_at(page, x, y)
    tooltip = page.locator(TOOLTIP)
    expect(tooltip).to_have_count(1)
    expect(tooltip).to_have_class(re.compile(rf"\bleaflet-tooltip-{side}\b"))
    box = tooltip.bounding_box()
    assert box["height"] > 120
    assert box["x"] >= 0 and box["x"] + box["width"] <= 800
    assert box["y"] >= 0 and box["y"] + box["height"] <= 600
    # The arrow still points at the pin, as far as the box's round corner lets it.
    arrow = tooltip.evaluate(
        "el => parseFloat(getComputedStyle(el, '::before').left)"
        " + parseFloat(getComputedStyle(el, '::before').marginLeft) + 6"
    )
    assert abs(box["x"] + arrow - x) <= 2


def test_preview_changes_side_as_the_pointer_moves(serve_map, page):
    # One tooltip object is reused, so an earlier side must not stick.
    page.set_viewport_size({"width": 800, "height": 600})
    serve_map(THUMB_HTML)
    page.check("#hover-toggle")
    for y, side in ((30, "bottom"), (300, "top")):
        page.mouse.move(10, 500)
        _hover_pin_at(page, 400, y)
        expect(page.locator(TOOLTIP)).to_have_class(
            re.compile(rf"\bleaflet-tooltip-{side}\b")
        )
