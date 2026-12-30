# User Guide

This guide shows the basics of processing DJI footage with `dji-embed`.

## Quick start

Process a directory of videos and matching SRT files:

```bash
dji-embed embed /path/to/footage
```

A `processed` folder will be created containing new videos with embedded metadata and telemetry summary files.

## Just want a map? Drag and drop

Passing a bare folder — no command — maps it instead: every `.SRT` flight
log (and geotagged photos, subfolders included) is drawn and the map opens
in your browser. On Windows this means you can simply **drag your footage
folder onto `dji-embed.exe`**:

```bash
dji-embed /path/to/footage    # -> flightmap.html (and photomap.html) open in the browser
```

For one combined map instead — photos, panoramas and flight tracks
together — use `dji-embed map <folder>` (add `--3d` for the terrain view);
airspace overlays, flight records and the panorama tools are covered in
[Maps & Panoramas](geospatial.md).

## 3D terrain view

`dji-embed flightmap <folder> --3d` writes a second map, `flightmap-3d.html`,
next to (never instead of) the regular `flightmap.html` — `-o` still picks
the output path:

```bash
dji-embed flightmap /path/to/footage --3d    # -> footage/flightmap-3d.html
```

Instead of a flat basemap, tracks are draped on the terrain surface: tilt
the camera and they follow the ground below, with altitude available from
the track popups. Terrain tiles come from Mapterhorn (Copernicus elevation
data) over the network — like every map here, it needs a connection to
render — and if the terrain tiles can't load, the map falls back to a flat
view with an on-map notice. `--tile-style` doesn't apply in 3D (it's
ignored, with a warning).

## Common options

- `-o DIR` – choose an output directory
- `--exiftool` – also write metadata via ExifTool (requires ExifTool)
- `--dat FILE` – merge a DAT flight log with the video
- `--audio-sidecar` – auto-pair a same-basename `.m4a` audio file and mux it in
  (see [Drones with separate audio](#drones-with-separate-audio-neo-2))

Run `dji-embed --help` to see all available options.

## Drones with separate audio (Neo 2)

Some DJI drones — notably the **Neo 2** — record video and audio as **two
files**: a silent `DJI_0001.MP4` plus a `DJI_0001.m4a` alongside it. Pass
`--audio-sidecar` to have `embed` find the matching `.m4a` and mux it into the
output automatically:

```bash
dji-embed embed /path/to/footage --audio-sidecar
```

- Audio is stream-copied (no re-encode), consistent with the rest of the tool.
- The telemetry subtitle track is preserved.
- Clips without a matching `.m4a` are processed as usual (a warning is logged).
- A large video/audio length mismatch is flagged as a warning but still muxed.

## Converting telemetry

Use `dji-embed convert` to export telemetry to GPX, CSV, GeoJSON, KML, HTML,
or CoT:

```bash
dji-embed convert gpx DJI_0001.SRT
```

Swap `gpx` for `csv`, `geojson`, `kml`, `html`, or `cot` to pick the format.

For detailed how-to guides such as creating Windows bundles or redacting location data, see the files in `docs/how-to`.

## Editor timeline (DaVinci Resolve, FCPXML)

`dji-embed timeline` turns a folder of clips into one FCPXML timeline for
your editor. The clips sit end to end in the order they were recorded, and
markers flag the moments worth cutting to.

```bash
dji-embed timeline D:\Drone\2026-08-15
```

This writes `2026-08-15.fcpxml` into the folder. In DaVinci Resolve, use
File > Import > Timeline and pick it. Your clips are only read; if you move
the folder later, relink the media in your editor.

### What gets marked

| Marker | Example label | Meaning |
| --- | --- | --- |
| Steady stretch | `Steady 6.2 s · hover at 45 m` | Aircraft and gimbal hold smooth for at least 4 s: usable b-roll. Hover (with height), glide (with its speed), or "at takeoff height" (usually on the ground before takeoff or after landing). |
| Reveal | `Reveal · tilt up 62°` | Gimbal tilts from looking down to near the horizon. |
| Tilt | `Tilt down 40°` | Any other gimbal tilt of 25° or more. |
| Pan | `Pan right 90°` | Camera heading sweeps 45° or more. An orbit shows as one long pan. |
| Rise | `Rise 14 m` | Climb of 10 m or more with the camera level or unknown. |

Durations in labels are what you see in the editor, so a slow-motion clip
shows its slowed-down length. Each marker's note has the real-world
duration and speed, and says when a clip was slow motion.

### How moments are detected

Positions are smoothed over one second and speeds measured over one-second
spans, because DJI writes positions to about 0.1 m and raw differences
would read that rounding as movement. Speeds carry "≈" for that reason.

A tilt or pan marker covers the part of the move turning at least 3 °/s;
a slow creep before or after it counts as still, but its angle is included
in the label.

| Rule | Value |
| --- | --- |
| Steady: acceleration below | 0.5 m/s² |
| Steady: gimbal turning slower than | 3 °/s |
| Steady: minimum length | 4 s |
| Tilt / pan: minimum sweep | 25° / 45° |
| Tilt / pan: minimum mean rate | 3 °/s |
| Tilt / pan: minimum duration | 1 s (shorter snaps are gimbal recentres) |
| Reveal: starts at or below / ends at or above | -40° / -15° |
| Rise: minimum climb and rate | 10 m at 1 m/s, within one stretch of climbing at 0.5 m/s or more |
| Rise: camera at or above | -20° |

Camera moves need gimbal angles. The Avata 360 writes them into the SRT.
The Air 3, Air 3S, Mini 4 Pro, Mavic 3 family and Mavic 4 Pro carry them in
the video's own telemetry, which `timeline` reads when the SRT lacks them
(roughly 15 seconds per gigabyte; `--no-video-gimbal` skips it). The Lito X1
and Mavic 3 Cine should work the same way, but are
[untested](MP4_TIMED_METADATA.md#lito-x1-and-mavic-3-cine-untested). The Mini 5
Pro, Neo and Avata 2 don't record gimbal angles at all, and the Neo 2's video
telemetry decodes without them, so those clips get steady and rise markers
only.

The `.fcpxml` contains no coordinates, but it does contain the full paths to
your clips, which can reveal a user or folder name if you share the file.

## Scripting and frontends

`map`, `photomap`, `flightmap`, `embed`, `check`, `doctor`, `convert`,
`validate`, `verify-sun`, `fetch-log`, and `timeline` accept `--progress jsonl`,
which switches stdout to machine-readable progress events (one JSON object
per line) for scripts and GUI frontends. The event contract is documented
in [Progress Events (JSONL)](PROGRESS_JSONL.md).

Log messages always go to stderr, so redirecting stdout (`dji-embed convert
gpx flight.SRT > out.gpx` style pipelines) captures only real output, never
log lines.

### Sidecar-less footage (MP4 with embedded telemetry)

Newer DJI models record telemetry inside the MP4 instead of a `.SRT`, and
GoPro cameras do the same (Hero 5–11, 13 and Max; Hero 12 has no GPS).
Insta360 `.insv` and Osmo Action clips take the same route but are untested
on real files. Pass the video directly — `convert` and `verify-sun`
auto-detect it:

    dji-embed convert gpx DJI_0001.MP4
    dji-embed verify-sun  DJI_0001.MP4

DJI models need a recent ExifTool; GoPro GPMF does not (see
`docs/MP4_TIMED_METADATA.md`). `--tz-offset` is ignored for video input
because its embedded time is already UTC.

## Mapping still photos

`dji-embed photomap` plots GPS-tagged still photos (JPG/JPEG/DNG/HEIC) on a map —
useful when you've been shooting stills rather than (or alongside) video and
want to see where each shot was taken.

```bash
dji-embed photomap /path/to/photos                                    # -> photos/photomap.html
dji-embed photomap /path/to/photos -f kml                             # -> photos/photomap.kml
dji-embed photomap /path/to/photos -f geojson                         # -> photos/photomap.geojson
dji-embed photomap /path/to/photos -f all -o archive/photomap         # -> archive/photomap.{html,kml,geojson}
dji-embed photomap /path/to/photos -r --title "Churches of Finland"   # scan subdirectories too
dji-embed photomap /path/to/photos --link-originals                   # popups open the original photos
dji-embed photomap /path/to/photos --redact fuzz                      # ~100 m coarsened pins
```

The command scans the whole directory in one pass, so even large archives
scan quickly (ExifTool must be installed — `dji-embed doctor` checks this).
The HTML map clusters nearby shots into an expandable numbered marker so a
dense session doesn't turn into a wall of overlapping pins; clicking a photo
shows its EXIF thumbnail, filename, timestamp, altitude, and camera settings.
A **Hover previews** toggle in the map's top-right corner (off by default)
adds a thumbnail-and-filename preview on mouse-over for skimming large maps;
the browser remembers your choice. On phones and tablets there is no hover,
so the map skips the toggle and previews entirely and gives every pin a
larger tap target instead — one tap opens the photo popup.
Sharing the map? `--popup-fields` chooses what the popups disclose (`none`,
or a comma list of `name`, `timestamp`, `camera`, `altitude`); excluded
details are left out of the HTML file entirely.
KML opens the same thumbnails in Google Earth Pro (Google My Maps import may
drop the images but keeps the placemarks). GeoJSON is interchange-only — no
thumbnails, just `name`/`timestamp`/`alt`/`camera` properties (plus
`"pano": true` on 360° panoramas) — for use in GIS tools.

With `--link-originals`, the HTML popups' thumbnail and filename become a
click-through to the full-resolution original in a new browser tab (JPGs
render inline; browsers download DNGs instead). The links are relative, so
they work while the map file sits next to the photos and break if it's moved
or shared without them — the popup still identifies the file by name and date
either way. If the originals live elsewhere, point at them with
`--link-base ../DCIM` (relative folder) or `--link-base https://example.com/photos/`
(absolute URL).

360° panoramas (GPano photos from DJI, Insta360, Google Camera, …) are
detected automatically and drawn as orange markers (regular photos are blue);
when a folder mixes both, a checkbox control on the map lets you show or hide
each type independently. With `--link-originals`, clicking a panorama opens an
embedded interactive 360° viewer instead of a flat, distorted JPEG — an
"open original" link stays in the popup as a fallback.

This is not DJI-specific: any camera whose software exports GPS-tagged
equirectangular JPEGs — including 360° action cameras like the GoPro Max and
Insta360 — produces files `photomap` can place and open in the viewer today.
(GPS *video* telemetry from action cameras is a separate exploration, tracked
in [issue #276](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/276).)

```bash
dji-embed photomap /path/to/photos --serve
```

Writes the map, then serves it at a private local address and opens your
browser — required for the built-in 360° panorama viewer, which browsers
block when the map is opened straight from disk.

Photos without GPS coordinates are skipped and counted in a summary, e.g.
`Mapped 412 of 430 photos; 18 had no GPS data (use -v to list them)`; add
`-v` to list the skipped filenames.

Like the other HTML maps, Leaflet and the OpenStreetMap basemap tiles load
from the internet; the photo thumbnails themselves are embedded in the file.

A photo map publishes your shooting locations — share it deliberately, or
pass `--redact fuzz` to coarsen every pin to ~100 m first. Note that linked
originals (`--link-originals`) still carry exact GPS in their EXIF.

## Footage verification (sun / shadow check)

For chronolocation and footage verification you can cross-check the **shadows** in a clip against where the sun actually was. Given each GPS point's position and UTC time, `dji-embed` computes the sun's **azimuth** (compass bearing) and **elevation** (height above the horizon).

```bash
# Summarise the sun track over a clip
dji-embed verify-sun DJI_0001.SRT

# Force a known UTC offset instead of auto-detecting from the file mtime
dji-embed verify-sun DJI_0001.SRT --tz-offset +02:00

# Machine-readable summary
dji-embed verify-sun DJI_0001.SRT --format json
```

The CSV export also gains `datetime_utc`, `sun_azimuth`, and `sun_elevation` columns:

```bash
dji-embed convert csv DJI_0001.SRT
```

Notes:
- Accuracy is within ~0.5 deg, ample for shadow direction/length checks.
- The tool gives the *expected* sun geometry; comparing it to the footage is the analyst's step.
- SRT formats without an absolute wall-clock datetime can't be resolved to UTC, so the sun columns stay blank and `verify-sun` reports `sun_not_computable`.
- UTC auto-detection relies on the file's modification time still reflecting the recording; if the file was copied or edited, pass `--tz-offset` explicitly for reliable results.

## Extracting the HOME (launch) point

`--extract-home` is opt-in because the HOME point reveals the operator's launch location. It never touches the MP4 and always respects `--redact`:

```bash
dji-embed embed FOOTAGE/ --extract-home              # HOME in the .json sidecar
dji-embed convert gpx flight.SRT --extract-home      # HOME waypoint in the GPX
dji-embed convert geojson flight.SRT --extract-home --redact fuzz   # HOME coarsened ~100 m
```
