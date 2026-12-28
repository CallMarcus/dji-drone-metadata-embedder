"""A slow terrain server must not hide the flights or pass off their heights.

The flights are drawn at once. Until every terrain tile in view has settled
their heights are plain height above takeoff, and a note says so.
"""

import json
import math

import pytest

pytest.importorskip("playwright")

from playwright.sync_api import expect

from dji_metadata_embedder.geo.flightmap3d_html import flights_to_3d_html

from .conftest import _dem_png
from .test_flightmap_sculpture import _DRAWN_JS, _flight

pytestmark = pytest.mark.browser

_LOADING = "Loading terrain"
_SLOW = "Terrain has not finished loading"
_FAILED = "Terrain tiles unavailable"
_GROUND_M = 600.0
_AGL_M = 50.0
_TILEJSON = json.dumps(
    {
        "tilejson": "2.2.0",
        "tiles": ["https://tiles.mapterhorn.com/dem/{z}/{x}/{y}.png"],
        "minzoom": 0,
        "maxzoom": 12,
    }
)


class _HeldTerrain:
    """Holds terrain requests back until told what to answer."""

    def __init__(self, hold, dem):
        self._hold = hold
        self._dem = dem
        self.held: list = []

    def __call__(self, route):
        if self._hold(route.request.url):
            self.held.append(route)
        else:
            self._answer(route)

    def _answer(self, route):
        if route.request.url.endswith("tilejson.json"):
            route.fulfill(body=_TILEJSON, content_type="application/json")
        else:
            route.fulfill(body=self._dem, content_type="image/png")

    def release(self):
        self._hold = lambda url: False
        held, self.held = self.held, []
        for route in held:
            self._answer(route)

    def fail(self):
        held, self.held = self.held, []
        for route in held:
            route.abort()


def _open(serve_map, page, hold, slow_ms=15000, lon=20.0, dem=None) -> _HeldTerrain:
    html = flights_to_3d_html([_flight("DJI_0001", 10.0, lon, [_AGL_M] * 5)], "trip")
    declared = "const TERRAIN_SLOW_MS = 15000;"
    assert declared in html
    html = html.replace(declared, f"const TERRAIN_SLOW_MS = {slow_ms};")
    terrain = _HeldTerrain(hold, dem or _dem_png(_GROUND_M))
    serve_map(html, terrain_handler=terrain)
    page.wait_for_function(
        "() => typeof map !== 'undefined' && map && map.getLayer('sculpt-0-curtain')",
        polling=100,
        timeout=20000,
    )
    return terrain


def _tilejson_only(url: str) -> bool:
    return url.endswith("tilejson.json")


def _tiles_only(url: str) -> bool:
    return not url.endswith("tilejson.json")


def _ground_drawn(page) -> float:
    """Highest ground the renderer uses under the flight, at any zoom."""
    return page.evaluate(
        "() => Math.max(...flights[0].pts.flatMap(p => [8, 10, 12, 14, 16].map("
        "z => map.terrain.getElevationForLngLatZoom("
        "maplibregl.LngLat.convert([p[0], p[1]]), z))))"
    )


_VIEW_JS = """() => {
  const box = map.getCanvas().getBoundingClientRect();
  return {
    zoom: map.getZoom(), pitch: map.getPitch(),
    onScreen: flights[0].pts.every(p => {
      const at = map.project([p[0], p[1]]);
      return at.x >= 0 && at.y >= 0 && at.x <= box.width && at.y <= box.height;
    }),
  };
}"""


def _assert_level(page) -> None:
    heights = page.evaluate(_DRAWN_JS)
    assert len(heights) == 4
    assert all(abs(h - _AGL_M) < 2 for h in heights), heights


def test_flights_and_a_notice_show_before_the_terrain_answers(serve_map, page):
    terrain = _open(serve_map, page, _tilejson_only)
    assert terrain.held
    assert page.evaluate("() => !!map.getLayer('flight-0')")
    expect(page.locator("#flights-panel")).to_be_visible()
    expect(page.locator(".map-note")).to_contain_text(_LOADING)
    assert page.evaluate("() => terrainElevAt([20.0, 10.0])") is None
    _assert_level(page)

    terrain.release()
    expect(page.locator(".map-note")).to_have_count(0, timeout=20000)
    assert abs(page.evaluate("() => terrainElevAt([20.0, 10.0])") - _GROUND_M) < 2
    _assert_level(page)


def test_heights_stay_provisional_until_every_tile_has_settled(serve_map, page):
    first: list[str] = []

    def all_but_one(url: str) -> bool:
        if not _tiles_only(url):
            return False
        first.append(url)
        return url != first[0]

    terrain = _open(serve_map, page, all_but_one)
    page.wait_for_function(
        "() => map.isSourceLoaded('terrain') === false", polling=100, timeout=20000
    )
    page.wait_for_timeout(1500)
    assert terrain.held
    expect(page.locator(".map-note")).to_contain_text(_LOADING)
    assert page.evaluate("() => terrainElevAt([20.0, 10.0])") is None
    _assert_level(page)
    # The renderer stands the sculpture on the ground it draws, so the tile
    # that did arrive must not lift part of the path.
    assert _ground_drawn(page) == 0

    terrain.release()
    expect(page.locator(".map-note")).to_have_count(0, timeout=20000)
    assert abs(_ground_drawn(page) - _GROUND_M) < 2


def test_terrain_that_never_arrives_says_so_and_still_recovers(serve_map, page):
    terrain = _open(serve_map, page, _tiles_only, slow_ms=1000)
    note = page.locator(".map-note")
    expect(note).to_contain_text(_SLOW, timeout=20000)
    expect(note).to_have_count(1)
    _assert_level(page)

    terrain.release()
    expect(note).to_have_count(0, timeout=20000)
    assert page.evaluate("() => terrainReady")


def test_failing_terrain_replaces_the_loading_notice(serve_map, page):
    terrain = _open(serve_map, page, _tilejson_only)
    note = page.locator(".map-note")
    expect(note).to_contain_text(_LOADING)
    terrain.fail()
    expect(note).to_contain_text(_FAILED, timeout=20000)
    expect(note).to_have_count(1)
    _assert_level(page)


def test_ghost_view_entered_early_moves_onto_the_terrain(serve_map, page):
    terrain = _open(serve_map, page, _tilejson_only)
    page.evaluate("() => ghostEnter(0, 2)")
    # Logged absolute altitude: 100 m base plus 50 m.
    assert page.evaluate("() => ghost.applied.altitude") == 100 + _AGL_M
    terrain.release()
    page.wait_for_function(
        f"() => Math.abs(ghost.applied.altitude - {_GROUND_M + _AGL_M}) < 2",
        polling=100,
        timeout=20000,
    )


def test_ghost_view_entered_early_ends_up_like_one_entered_late(serve_map, page):
    """The view looks at much higher ground than the takeoff's.

    Raising the terrain lifts the point the camera looks at, and the camera
    with it, so the pose has to be applied to the camera again.
    """
    tile = 360 / 2**12
    cliff = tile * (math.floor((20.0 + 180) / tile) + 0.5) - 180
    # Every sample is on the low side; sample 2 looks past the cliff.
    terrain = _open(
        serve_map,
        page,
        _tilejson_only,
        lon=cliff - 0.003,
        dem=_dem_png(200.0, 900.0),
    )
    before = page.evaluate(_VIEW_JS)
    page.evaluate("() => ghostEnter(0, 2)")
    page.wait_for_function("() => !map.isMoving()", polling=100, timeout=10000)
    terrain.release()
    expect(page.locator(".map-note")).to_have_count(0, timeout=20000)
    page.wait_for_timeout(1000)
    height = page.evaluate("() => map.transform.getCameraAltitude()")
    assert abs(height - (200.0 + _AGL_M)) < 3, height
    # What the camera looks at counts too: MapLibre picks its tiles by it,
    # and a point far below ground leaves holes in the view.
    assert abs(page.evaluate("() => map.transform.elevation") - 200.0) < 3

    page.evaluate("() => ghostExit()")
    page.wait_for_function("() => ghost.saved === null", polling=100, timeout=10000)
    after = page.evaluate(_VIEW_JS)
    assert after["onScreen"], after
    assert abs(after["zoom"] - before["zoom"]) < 0.1, (before, after)
    assert abs(after["pitch"] - before["pitch"]) < 1, (before, after)


def test_path_is_hidden_until_it_fits_the_raised_terrain(serve_map, page):
    """New heights reach the screen later than the new ground does."""
    terrain = _open(serve_map, page, _tilejson_only)
    page.evaluate(
        """() => {
      window.frames = [];
      map.on('render', () => window.frames.push({
        raised: map.getTerrain().exaggeration === 1,
        shown: map.getPaintProperty('sculpt-0-ribbon', 'fill-extrusion-opacity') > 0,
        built: map.isSourceLoaded('sculpt-0'),
      }));
    }"""
    )
    terrain.release()
    page.wait_for_function(
        "() => window.frames.some(f => f.raised)"
        " && map.getPaintProperty('sculpt-0-ribbon', 'fill-extrusion-opacity') === 1"
        " && map.getPaintProperty('sculpt-0-curtain', 'fill-extrusion-opacity')"
        " === 0.35",
        polling=100,
        timeout=20000,
    )
    page.wait_for_timeout(300)
    raised = [f for f in page.evaluate("() => window.frames") if f["raised"]]
    assert not raised[0]["shown"]
    first_shown = next(i for i, f in enumerate(raised) if f["shown"])
    # Not just that frame: a late terrain tile may already have started the
    # next rebuild by then.
    assert any(f["built"] for f in raised[: first_shown + 1]), raised
