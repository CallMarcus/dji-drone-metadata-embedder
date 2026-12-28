# Development Roadmap

_Last updated: 2026-12-28 · Current version: **v2.22.0** · Status: **Production Ready**_

Where **DJI Drone Metadata Embedder** stands, and what may come next. The
[changelog](https://github.com/CallMarcus/dji-drone-metadata-embedder/blob/master/CHANGELOG.md)
has the full history, and
[GitHub issues](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues)
hold the current detail on open work. An item on this page is not a promise, and
nothing here has a date.

## What works today

### Command line

- **Embed** flight data from `.SRT` files into copies of your videos, without
  re-encoding them.
- **Convert** telemetry to GPX, CSV, GeoJSON, KML, CoT or a standalone web map.
- **Map** flights, photos and 360° panoramas, together or separately, with
  playback and an optional 3D terrain view.
- **Airspace zones** from official sources on the map, and a **flight record**
  export.
- **Check and verify**: embedded metadata, drift between video and log, and the
  sun's position against the recorded time and place.
- **Edit the opening view** of 360° panoramas.
- **Build an editing timeline** (FCPXML) from a folder of clips.
- **Protect privacy** by removing or coarsening GPS positions in what you share.

The [CLI reference](cli-reference.md) lists every command and option.

### Drones and cameras

- DJI `.SRT` files, and telemetry stored inside the video on newer models. See
  [SRT formats](SRT_FORMATS.md).
- Parrot Anafi and GoPro footage with GPS.
- Autel EVO `.ass` files, provisional until checked against a real recording.
- Geotagged photos from drones and phones, HEIC included.

### Desktop app

A Windows and macOS app with six modes: Flight map, Photo map, Embed, Convert,
Verify and 360° views. It runs the same command line underneath and shows you
the exact command. See [Desktop app](desktop-app.md).

### Install and release

- Windows installer, macOS app (Apple Silicon), PyPI and winget. The Windows
  and macOS builds are signed.
- A version tag starts the release builds. The winget update is a separate
  manual step, described in the [release process](RELEASE.md).
- Every pull request runs the Python tests on Linux and Windows, the desktop
  app's tests on both, and browser tests of the generated maps.

## In progress

- **Desktop app redesign**
  ([#642](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/642)).
  The top bar, the mode tabs and the folder summary have shipped. More steps
  are listed in the issue.
- **HEIC phone photos**
  ([#624](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/624)).
  Pins and previews have shipped. The issue tracks what is left.

## Waiting for sample footage

These need a short, unedited recording. If you own one, a clip
attached to the issue is the best help you can give.

- **Autel EVO**: check the `.ass` support against a real file
  ([#324](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/324)).
- **DJI Mini 4K** and similar models that keep telemetry in a subtitle track
  inside the video
  ([#205](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/205)).
- **DJI Neo 2**: confirm where the video stores the gimbal angles. This needs a
  clip with the camera pointed at a known landmark
  ([#641](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/641)).
- **Parrot Anafi Ai**: check its variant of the video telemetry
  ([#571](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/571)).

Another model that doesn't work?
[Open an issue](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/new)
with a sample. The [model survey](MODEL_SURVEY.md) lists what is known about
models without one.

## Ideas

Open for discussion and not scheduled. Comments on the issues are welcome.

- A desktop mode for the combined map of photos and flights
  ([#516](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/516)).
- Export for OpenDroneMap
  ([#470](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/470)).
- Local land managers' drone rules as their own map layer, starting with
  Australia
  ([#450](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/450)).
- A waypoint mission made from a flight you have already flown
  ([#419](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/419)).

## Maintenance

- Keep the pinned ExifTool download available as old versions disappear
  ([#640](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/640)).
- Check the Python installer that the one-line Windows install falls back to
  ([#657](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/657)).
- Tidy up the airspace code
  ([#600](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/600),
  [#601](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/601)).

## Out of scope

- **Re-encoding video.** Your footage is copied, never transcoded.
- **A desktop app for Linux, and packages for each Linux distribution.** The
  command line works on Linux through `pipx`. Real demand can reopen this
  ([#360](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/360),
  [#361](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/361)).
- **An in-browser interface.** The earlier web interface was removed in v2.0.0
  in favour of the desktop app.
- **A self-upgrade command.** `dji-embed doctor` can tell you about a new
  version, and you install it the way you installed the first one
  ([#581](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/581)).

## Milestones

| When | What |
|------|------|
| August 2025 | Single version source, tag-driven releases, CI on Windows and Linux, tested parsers and the command-line structure used today |
| June and July 2026 (v1.x) | Photo and flight maps, the 360° viewer, GPS privacy options, winget, signed Windows builds |
| July 2026 (v2.0 to v2.4) | The desktop app replaces the web interface, 3D terrain maps, flight records and airspace zones |
| August 2026 (v2.5 to v2.14) | macOS app, the 360° opening-view editor, one combined map of photos and flights, Mavic 4 Pro |
| September to November 2026 (v2.15 to v2.19) | Parrot Anafi, GoPro and Autel EVO telemetry, more airspace countries, 3D combined map, editing timeline |
| December 2026 (v2.20 to v2.22) | Phone photos with HEIC, Neo 2 video telemetry, new desktop layout, dark mode |
