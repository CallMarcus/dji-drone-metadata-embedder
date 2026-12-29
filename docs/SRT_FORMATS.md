# DJI SRT Telemetry Formats

This document describes the different SRT telemetry formats used by different DJI drone models.

## Format Types

### Format 1: Bracketed Key-Value Pairs

Used by: DJI Mini 3 Pro, DJI Mini 4 Pro, some newer models

```
[latitude: 59.302335] [longitude: 18.203059] [rel_alt: 1.300 abs_alt: 132.860] [iso : 2700] [shutter : 1/30.0] [fnum : 170]
```

**Fields:**
- `latitude`: GPS latitude in decimal degrees
- `longitude`: GPS longitude in decimal degrees
- `rel_alt`: Relative altitude from takeoff point (meters)
- `abs_alt`: Absolute altitude above sea level (meters)
- `iso`: Camera ISO value
- `shutter`: Shutter speed (e.g., 1/30.0)
- `fnum`: F-number × 100 (170 = f/1.7)

### Format 2: GPS Function Format

Used by: DJI Mavic Pro, DJI Phantom 4, older models

```
GPS(39.906217,116.391305,69.800) BAROMETER(91.2) 
HOME(39.906206,116.391400) D=5.2m H=1.5m
```

**Fields:**
- `GPS(lat,lon,alt)`: GPS coordinates and altitude (some models write the
  longitude first, see below)
- `BAROMETER(value)`: Barometric pressure reading
- `HOME(lat,lon)`: Home point coordinates, in the same order as `GPS`
- `D`: Distance from home point
- `H`: Height above home point

> The HOME point is parsed only when `--extract-home` is passed (it is the
> operator's launch location). When extracted it is subject to `--redact`.

**Date.** The Mavic Pro and Matrice 300 write the drone's local time with dots
and without milliseconds: `2017.08.05 14:11:51`, or `2017.8.5 14:11:51` on older
Mavic Pro firmware. The public Phantom 4 and Mavic Mini samples have no date, so
`verify-sun` can't compute the sun for them.

**Coordinate order.** The Mavic Pro writes the longitude first, in `GPS` and
in `HOME`:

```
HOME(149.0251,-20.2532) 2017.08.05 14:11:51
GPS(149.0251,-20.2533,16) BAROMETER:1.9
ISO:100 Shutter:60 EV: Fnum:2.2
```

The parser picks the order for each cue:

1. A number past ±90 can only be the longitude.
2. Otherwise the longitude is first when `HOME(...)` is followed by a dotted
   date, as above, or when the cue is in the compact layout (Format 2c).
3. Anything else is read latitude first, like the Matrice 300. For the Avata 2
   this has not been checked against a real file.

**Third number.** With decimals or a unit (`69.800`, `0.0M`) it is an altitude.
The Mavic Pro, Phantom 4 and Mavic Mini write a bare whole number instead, which
is the number of satellites. It is never exported as an altitude.

**Height.** These models log the height above takeoff in a field of its own,
which the parser reads as `rel_alt`:

| Model | Field |
|-------|-------|
| Mavic Pro | `BAROMETER:1.9`, or `Hb:1.9` on older firmware |
| Matrice 300 | `BAROMETER:0.3M` |
| Phantom 4, Mavic Mini | `H 45.60m` |

High confidence: in the public samples the value is back at 0 when a flight ends
with a landing. `BAROMETER(91.2)` with parentheses is not used as a height,
because no real file has shown what it is measured from.

Without an altitude above sea level, exports that need one (GPX, KML, GeoJSON,
CoT) write 0. The CSV leaves `abs_altitude` empty and fills `rel_altitude`.

### Format 2b: Legacy-with-Unit (Matrice 300 lineage)

Used by: DJI Matrice 300 RTK and adjacent enterprise models.

```
GPS(36.6146,-6.1120,0.0M) BAROMETER:0.3M
```

Identical to Format 2 except the altitude inside the GPS tuple carries a
unit suffix (`M`) and BAROMETER uses a colon notation rather than
parentheses. The parser tolerates the suffix via an optional
`[A-Za-z]*` group on the altitude capture; latitude and longitude are
extracted as for Format 2.

### Format 2c: P4 RTK Compact Single-Line

Used by: DJI Phantom 4 RTK, Phantom 4 Pro, Mavic Mini, and likely the Matrice
350 RTK / Matrice 30 enterprise lineage.

```
F/5.6, SS 400, ISO 100, EV 0, GPS (-58.851745, -34.237922, 15),
HOME (-58.847509, -34.232707, -57.98m), D 698.70m, H 85.80m,
H.S 0.00m/s, V.S 0.00m/s, F.PRY (2.7°, -7.0°, 110.1°),
G.PRY (-24.4°, 0.0°, 110.4°)
```

**Fields parsed today:**
- `GPS (lon, lat, satellites)` — longitude first; note the space before `(`. The whole number is the satellite count (see Format 2)
- `F/N` → camera fnum (free-standing, not `[fnum:…]`)
- `SS N` → camera shutter
- `ISO N` → camera iso
- `EV N` → camera ev
- `H Nm` → height above takeoff
- `HOME (…)`, with `--extract-home` only

**Fields recognised but not yet decoded** (open follow-up):
`D Nm`, `H.S Nm/s`, `V.S Nm/s`, `F.PRY (p, r, y)`,
`G.PRY (p, r, y)`. These tokens are documented for future work; the
parser ignores them.

### Autel EVO `.ass` sidecar

Used by: Autel EVO, EVO II, and (reported, not checked here) Nano+ and EVO Max 4T, when **subtitle .ASS file** is enabled. The file sits next to the MP4 under the same basename, the same pairing rule as a DJI `.SRT`.

This is **not verified against a real recording**. No public raw `.ass` was available. The two shapes below are the 2019 record pasted in the autelpilots write-up and the 2023 EVO II record quoted in ExifTool's source. Treat both as provisional; a sample file is welcome (#324).

2019, signed, longitude first, four decimal places (~10 m), and a firmware bug that inserts a minus after the decimal:

```
HOME(-117.9606, 33.6324) 2019.9.8 16:49:24
GPS(W: -117.-9605, N: 33.6323, -37) ReH:0
ISO:100 SHUTTER:1000 EV:0 F-NUM:2.8
```

Later letter style (published as the text of the embedded subtitle track; a sidecar of this shape is accepted too):

```
HOME(W: 109.318642, N: 40.769371) 2023-09-12 10:28:07
GPS(W: 109.339287, N: 40.768574, 2371.76m)
G.PRY (-51.1°, 0.0°, -58.9°)
```

**Fields parsed:**

- `HOME` and `GPS` are **longitude, then latitude**. Hemisphere letters set the sign (`W`/`S` negative); a leading minus is kept when there is no letter. `W: -117.-9605` normalises to `-117.9605`.
- `GPS` altitude is metres, with or without an `m` suffix. It can be negative.
- `ReH` is height above the home point (relative altitude).
- `G.PRY (pitch, roll, yaw)` feeds the camera footprint (pitch negative = down, yaw = heading). Roll is ignored. `F.PRY` is the aircraft and is not stored.
- The date is a wall clock, `YYYY.M.D HH:MM:SS` or `YYYY-MM-DD HH:MM:SS`, local time, not UTC. `--tz-offset` and the file-mtime estimate apply, as they do for a DJI SRT.
- ASS `Dialogue` lines under `[Events]` are the samples. `\\N` is a line break. Cue times (`H:MM:SS.cs`) are converted to SRT cues.

`embed` does not mux the `.ass` file. It converts the cues to an SRT text track (the payload text is unchanged) and reads coordinates from the Autel parser, so the longitude-first HOME line is not swapped by the DJI regex.

`.ass` is also an ordinary subtitle format. A file with no `GPS(` token in its cues is treated as captions: `flightmap`, `map` and `embed` pass over it, and it does not count as the sidecar of the video beside it.

A signed `HOME(lon, lat)` whose longitude is within ±90 and whose cue has none of the Autel markers (`GPS(W:)`, `ReH`, a broken decimal) goes through the DJI rules under Format 2: it is read longitude first when a dotted date follows it, and latitude first otherwise. The published 2019 sample is not in that overlap: its longitude is past 90, and the GPS line carries hemisphere letters.

Some Autel firmware also writes this text into the MP4 as a subtitle track. That track is **not read**, and a video carrying it is refused with an error that says so: its clock is local time and ExifTool labels its gimbal angles in a different order, so reading it as an ordinary telemetry track would give wrong UTC times and camera directions. Use the `.ass` sidecar.

### Format 3: Comprehensive Format

Used by: DJI Mavic 3

```
<font size="36">SrtCnt : 1, DiffTime : 33ms
2024-01-15 14:30:22,123
[iso : 100] [shutter : 1/1000] [fnum : 280] [ev : 0] [ct : 5500] [color_md : default] [focal_len : 240] [latitude: 59.302335] [longitude: 18.203059] [rel_alt: 10.200 abs_alt: 142.760]</font>
```

**Additional Fields:**
- `SrtCnt`: Frame counter
- `DiffTime`: Time difference from previous frame
- `ev`: Exposure compensation
- `ct`: Color temperature
- `color_md`: Color mode
- `focal_len`: Focal length × 10 (240 = 24mm)

### Format 3a: HTML Bracket with One Altitude

Used by: DJI Mavic 2 Pro, DJI Mavic 2 Zoom, DJI Mavic Air 2, DJI Air 2S

These models log a single `[altitude: N]` instead of `rel_alt` and `abs_alt`.

Mavic 2 also puts a space before the colon and misspells the longitude field:

```
<font size="36">FrameCnt : 1, DiffTime : 41ms
2026-06-01 12:00:00,000,000
[iso : 100] [shutter : 1/4000.0] [fnum : 560] [ev : -1.7] [ct : 5502] [color_md : d_log] [latitude : 59.329400] [longtitude : 18.068600] [altitude: 52.617004] </font>
```

Mavic Air 2 and Air 2S spell the fields correctly:

```
<font size="36">SrtCnt : 1, DiffTime : 33ms
2026-06-01 12:00:00,000,000
[iso : 100] [shutter : 1/80.0] [fnum : 280] [ev : 0] [ct : 5744] [color_md : default] [focal_len : 240] [latitude: 59.329400] [longitude: 18.068600] [altitude: 27.300000] </font>
```

**What the altitude means:**

| Model | `altitude` | Read as | How sure |
|-------|------------|---------|----------|
| Mavic 2 Pro, Mavic 2 Zoom | Above sea level, but it can be far off (see below) | `abs_alt` | High confidence that it isn't height above takeoff. A public Zoom clip starts at 214.0 m where the terrain is 214.3 m |
| Mavic Air 2 | Height above takeoff | `rel_alt` | High confidence. A public clip logs 27 m where the terrain is 197 m |
| Air 2S | Height above takeoff | `rel_alt` | Likely. It shares the Mavic Air 2 layout; the public clip fits either reading |

**Notes:**
- Don't read the Mavic 2 figure as an exact height above sea level, and don't
  subtract the terrain from it to get the height above ground. Pilots report
  that the Mavic 2's absolute altitude in photos comes from air pressure and a
  standard atmosphere, and
  [one measured it about 120 m low](https://mavicpilots.com/threads/firmware-v01-00-0510-exif-altitude-changes.73556/).
  We assume the SRT figure has the same weakness. Differences within one
  flight, such as a climb, are far more reliable.
- Early Mavic 2 Pro firmware (seen on a 2019 clip) logs no altitude at all.
  Maps and exports work, with the altitude written as 0.
- Mavic Air 2 and Air 2S don't log an altitude above sea level. Exports that
  need one (GPX, KML, GeoJSON, CoT) write 0. The CSV leaves `abs_altitude`
  empty and fills `rel_altitude`.
- The Mavic 2 Pro clip we tested logs no `focal_len`. The Zoom's changes as
  it zooms (`240` to `480`).
- The same clip's MP4 holds no GPS, so keep the `.SRT` next to the video.
- Detected as the `html_extended` format family.

### Format 3b: Modern HTML Bracket (FrameCnt + decimal units)

Used by: DJI Mini 5 Pro, DJI Avata 360, DJI Neo 2, DJI Air 3S, DJI Mavic 4 Pro

Current models keep the HTML-wrapped bracket structure of Format 3 but change
two things: the counter is `FrameCnt` (not `SrtCnt`), and the aperture and
focal length are written as **literal decimals** rather than the legacy
×100 / ×10 integer encodings.

```
<font size="28">FrameCnt: 1, DiffTime: 40ms
2026-05-27 13:14:22.911
[iso: 200] [shutter: 1/6400.0] [fnum: 1.8] [ev: -0.7] [color_md: dlog_m] [focal_len: 24.00] [latitude: 53.365108] [longitude: 6.460719] [rel_alt: 6.000 abs_alt: -122.769] [ct: 5263] </font>
```

**Notes:**
- `fnum: 1.8` is the literal f-number (f/1.8), not `180`.
- `focal_len: 24.00` is the literal focal length in mm, not `240`.
- The Avata 360 variant adds a `FrameId`, a `dzoom_ratio`, gimbal
  (`gb_yaw`/`gb_pitch`/`gb_roll`), and a block of stabilization /
  post-processing fields (`eis`, `shift x/y`, `pp_*`). These are ignored by
  the parser but are valid telemetry-line content.
- Avata 360 footage is delivered as `.OSV` (360 video) plus a `.LRF` low-res
  proxy instead of `.MP4`; both are MP4-family containers and are processed
  like any other video. See [troubleshooting](troubleshooting.md).
- The Air 3S variant omits the `pp_*` stabilization block but is the first
  observed fixture to report `color_md: hlg` (HLG color mode, alongside the
  usual `default`/`dlog_m`). Its MP4 also carries DJI's proprietary
  `djmd`/`dbgi` data streams, which `embed` leaves out of its copy.
- The Mavic 4 Pro variant appends a tint to the colour-temperature token,
  `[ct: 5562, tint: 0]`, parsed as `ct` and `tint` (CSV gets a `tint` column
  next to `ct`). It logs at 60 fps with no gimbal fields; the MP4 and the
  `.LRF` proxy both carry the `djmd`/`dbgi` streams, and the gimbal angles
  in them are readable via `--gimbal-from-video` (see
  [MP4_TIMED_METADATA.md](MP4_TIMED_METADATA.md)).
- Detected as the `html_extended` format family.

## Camera Settings Interpretation

### ISO Values
- Direct value (e.g., 100, 200, 400, 800, 1600, 3200)

### Shutter Speed
- Fractional format: `1/1000`, `1/500`, `1/250`
- Decimal format: `1/1000.0`
- Long exposure: `2.0` (2 seconds)

### F-Number (Aperture)
- Legacy encoding: integer × 100 (`170` = f/1.7, `280` = f/2.8, `400` = f/4.0)
- Modern encoding (Format 3b): literal decimal (`1.8` = f/1.8, `1.9` = f/1.9)
- The parser stores the value verbatim and does not convert between the two.

### Focal Length
- Legacy encoding: integer × 10 (`240` = 24mm, `350` = 35mm, `500` = 50mm)
- Modern encoding (Format 3b): literal decimal mm (`24.00` = 24mm)

## Camera Footprint Export — Relevant Fields

The `convert geojson/kml --footprint` command uses three SRT fields to project
ground-footprint polygons. Not all formats carry all three:

| Field | Formats that carry it | Role in footprint export |
|-------|-----------------------|--------------------------|
| `rel_alt` | Format 1, Format 2 (`BAROMETER:` or `Hb:`), Format 2b, Format 2c (`H`), Format 3, Format 3a (Mavic Air 2 and Air 2S only), Format 3b | Height above ground (AGL). Preferred over `abs_alt` subtraction. |
| `focal_len` | Format 3, Format 3a (not on every Mavic 2), Format 3b | 35mm-equivalent focal length. Determines field of view. Written as integer × 10 in Format 3 (`240` = 24 mm) or literal decimal in Format 3b (`24.00` = 24 mm). Overrides the `--model` table when present. |
| `gb_yaw`, `gb_pitch` | Format 3b — **Avata 360 variant only** | Gimbal yaw rotates the footprint rectangle to match where the lens points; gimbal pitch gates out strongly oblique frames (>~30° off nadir). Other Format 3b models and all earlier formats do not carry these fields — nadir is assumed and heading falls back to course over ground. |

When `rel_alt` is missing, footprints are still generated using `abs_alt` for AGL
estimation. Formats without `focal_len`, `gb_yaw` and `gb_pitch` (e.g. Format 2 /
2b / 2c) use the `--model` FOV table (or the generic wide fallback), and course-over-ground for orientation.

## GPS Coordinate Formats

### Decimal Degrees
- Standard format: `59.302335`
- Range: -90 to 90 for latitude, -180 to 180 for longitude
- Precision: Usually 6-7 decimal places

### Altitude
- Relative altitude: Height from takeoff point
- Absolute altitude: Height above sea level
- Units: Meters
- Can be negative (below takeoff point or sea level)

## Timestamp Formats

### SRT Standard
```
00:00:00,000 --> 00:00:00,033
```
- Hours:Minutes:Seconds,Milliseconds
- Arrow indicates duration of subtitle display

### Extended Format
```
2024-01-15 14:30:22,123
```
- Full date and time for precise temporal reference

## Adding Support for New Formats

Positions are read by shared functions in
`src/dji_metadata_embedder/utilities.py`, so every command understands the same
files. To add a model:

1. **Compare the layout** with the formats above. Check the order of the
   coordinates and what each altitude is measured from.
2. **If it is a variation**, extend `parse_bracket_position()` or
   `parse_paren_position()`. Every command then reads the new position.
3. **If it is a completely new layout**, add a function beside those two and
   connect it as shown below.
4. **Cover privacy.** `redact_telemetry_text()` has its own patterns, which clean
   the telemetry track inside the video. A layout they don't know keeps its exact
   positions there, even with `--redact`. Add the pattern, and a case in
   `tests/test_redact_telemetry_text.py`.
5. **Test** `embed`, a map and `convert` with the new layout, and check that the
   existing formats still work.

### Example: A Completely New Layout

This made-up layout writes `|LAT:59.302335|LON:18.203059|ALT:132.86|`:

```python
# |LAT:N|LON:N|ALT:N|, altitude above sea level
_PIPE_RE = re.compile(
    r"\|LAT:([+-]?\d+\.?\d*)\|LON:([+-]?\d+\.?\d*)\|ALT:([+-]?\d+\.?\d*)\|"
)


def parse_pipe_position(text: str) -> BracketPosition | None:
    """Read the ``|LAT:N|LON:N|ALT:N|`` position in cue *text*."""
    m = _PIPE_RE.search(text)
    if not m:
        return None
    return BracketPosition(
        lat=float(m.group(1)),
        lon=float(m.group(2)),
        abs_alt=float(m.group(3)),
        rel_alt=None,  # not logged, so not guessed
    )
```

Then call it in these four places:

| Function | File | Used by |
|----------|------|---------|
| `parse_position()` | `utilities.py` | `convert gpx`, `convert csv`, `verify-sun` |
| `parse_telemetry_samples()` | `utilities.py` | Maps and the other `convert` formats |
| `parse_dji_srt()` | `embedder.py` | `embed` |
| `validate_srt_format()` | `core/validator.py` | `validate` |

Add the layout's pattern to `redact_telemetry_text()` in `utilities.py` as well
(step 4).

## Known Model-Format Mappings

| Model | Format Type | Notes |
|-------|------------|-------|
| DJI Mini 3 Pro | Format 1 | Bracketed key-value pairs |
| DJI Mini 4 Pro | Format 1 | Bracketed key-value pairs |
| DJI Mavic 3 | Format 3 | Comprehensive with HTML tags |
| DJI Mavic 2 Pro | Format 3a | `longtitude` spelling; altitude above sea level, missing in early firmware |
| DJI Mavic 2 Zoom | Format 3a | Same as the Mavic 2 Pro, plus `focal_len` |
| DJI Air 2S | Format 3a | One altitude, read as height above takeoff |
| DJI Air 3 | Format 3 | Comprehensive with HTML tags |
| DJI Mini 5 Pro | Format 3b | FrameCnt + decimal fnum/focal_len |
| DJI Avata 360 | Format 3b | FrameCnt + decimal units; `.OSV`/`.LRF` video, `pp_*` stabilization fields |
| DJI Neo 2 | Format 3b | FrameCnt + decimal units; `pp_*` stabilization fields; MP4 carries `djmd`/`dbgi` streams (GPS + altitude decode with ExifTool ≥ 13.60, so the MP4 works without its SRT); audio recorded to a **separate same-basename `.m4a`** (see `--audio-sidecar`) |
| DJI Air 3S | Format 3b | FrameCnt + decimal units; `color_md: hlg`; MP4 carries `djmd`/`dbgi` streams |
| DJI Mavic 3 Enterprise | Format 3 (variant) | `FrameCnt` counter with `rtk_flag` RTK precision data |
| DJI Mavic 4 Pro | Format 3b | FrameCnt + decimal units; `[ct: N, tint: N]`; MP4 and `.LRF` carry `djmd`/`dbgi` streams (gimbal via bundled ExifTool config) |
| DJI Mavic Pro | Format 2 | GPS function format, longitude first |
| DJI Phantom 4 | Format 2 | GPS function format |
| DJI Avata 2 | Format 2 | GPS function format with BAROMETER data |
| DJI Matrice 300 RTK | Format 2b | Legacy-with-unit (`0.0M` altitude) |
| DJI Phantom 4 RTK / P4P | Format 2c | P4 RTK compact single-line, longitude first |
| DJI Mavic Air 2 | Format 3a | One altitude, height above takeoff |
| DJI FPV | Format 1 | May include additional flight data |
| Autel EVO / EVO II | `.ass` sidecar | Longitude-first `HOME`/`GPS`; 2019 signed values and later hemisphere letters. Not yet checked against a real file |

Footage with no `.SRT` sidecar (Air 3S, Mini 5 Pro, Mavic 4 Pro, the
Parrot Anafi, and GoPro Hero 5–11 / 13 / Max) is read from the video's own
telemetry track. Hero 12 has no GPS; Insta360 and DJI Osmo Action are
untested. See
[MP4 Timed Metadata](MP4_TIMED_METADATA.md).

## Special Considerations

### Frame Rate
- SRT timestamps typically match video frame rate
- Common rates: 23.976, 24, 25, 29.97, 30, 50, 59.94, 60 fps

### Coordinate Systems
- Most DJI drones use WGS84 datum
- Coordinates are typically in decimal degrees
- Altitude reference may vary (MSL vs AGL)

### Missing Data
- GPS may not be available immediately after takeoff
- Indoor flights won't have GPS data
- Some fields may be empty or zero
