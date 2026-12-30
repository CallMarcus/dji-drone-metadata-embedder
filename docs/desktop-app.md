# Desktop App

The **DJI Metadata Embedder** desktop app is a Windows and macOS
front-end for the `dji-embed` command line: drop a folder of footage
anywhere in the window, pick what to make from the tabs along the top,
and watch the exact CLI command it runs in the strip under the action
button. Everything the app does, the terminal can do too.
The app follows your system's light or dark theme.

![The workspace](assets/gui/workspace-home.png)

![The same workspace under a dark system theme](assets/gui/workspace-home-dark.png)

## Install

**Windows:** download the installer
(`dji-metadata-embedder-setup-<version>.exe`) from the
[latest release](https://github.com/CallMarcus/dji-drone-metadata-embedder/releases/latest)
and run it — no admin rights needed. You get the desktop app in the Start
menu plus the full `dji-embed` command line in any terminal, with FFmpeg
and ExifTool bundled.

Already using winget? `winget install CallMarcus.DJIMetadataEmbedder`
installs the portable command line only — the desktop app ships with the
installer.

**macOS** (Apple Silicon, macOS 14+): download the signed, notarized DMG
(`dji-metadata-embedder-<version>-macos-arm64.dmg`) from the same page
and drag the app to Applications. FFmpeg and ExifTool come from Homebrew
(`brew install ffmpeg exiftool`); the Tools button at the top right
confirms the app found them. Full details in [Installation](installation.md#macos).

## The six modes

Drop a folder (or a single `.SRT`/`.MP4` file) anywhere in the window, or
pick one from the source button at the top left (it also lists your recent
folders), and the likely mode is picked for you. The tabs along the top
offer:

- **Flight map** — one interactive map of every flight in the folder,
  with playback. Needs your flight logs, your drone videos, or both.
  Some drones write the telemetry inside the video instead of a
  `.SRT` (Parrot Anafi, and DJI models such as the Air 3S, Mini 5 Pro
  and Neo). Those clips are read with ExifTool, which is slower than
  reading a `.SRT`. GoPro footage that recorded GPS maps the same way
  (Hero 5–11, 13 and Max, including `.360` and `.lrv` files; Hero 12
  has no GPS), and so does an Autel EVO `.ass` flight log, which is
  provisional until checked against a real recording. Insta360 `.insv`
  files are accepted but untested. A **3D terrain map** toggle renders the flights
  draped over real terrain instead (writes `flightmap-3d.html`, so
  the flat map is never overwritten). An **Airspace zones** option
  overlays official zone data on either map (US FAA, plus ED-269
  feeds where a country publishes one), fetched from the official
  sources and cached beside the map for reuse; on the 3D map,
  published ceilings become translucent volumes.
- **Photo map** — your still photos pinned on a map, including a full
  360° panorama viewer for drone panoramas.
- **Embed telemetry** — writes each flight log's GPS track into the video
  files themselves (as copies — originals are never touched).
- **Convert telemetry** — one flight log or video into GPX, KML, CSV,
  GeoJSON, CoT or a standalone web map, for Google Earth and mapping
  tools. Takes the same files as Flight map, GoPro and Autel included.
- **Verify** — checks embedded metadata, video/log pairing drift, or
  cross-checks the recorded time and place against the sun's position.
- **360° views** — opens the panorama opening-view editor
  (`dji-embed panoedit`) on the folder: drag each 360° panorama to the
  view it should open with, and Save writes the GPano tags the photo
  map and Google Photos honour. By default oversized panoramas are
  shown downscaled so older graphics cards can display them (the files
  and the saved view are identical either way); an **Edit at full
  resolution** option turns that off for machines with a capable
  graphics card. Each edited panorama keeps its original beside it as
  `<name>_original`; the app has no control for removing those copies,
  so once the views are right run `dji-embed panoedit --clean-backups`
  on the folder (see [Setting the opening view](geospatial.md#setting-the-opening-view)).

![Photo map options](assets/gui/workspace-photo-options.png)

Each mode shows a small set of curated options — the full flag surface
stays on the [command line](user_guide.md). When the options don't fit,
they scroll, and the Run button stays in view below them. The strip under
the button always shows the exact `dji-embed` command those options build.

## What's in the folder

Once you pick a folder, the right side lists what the selected mode will
use from it: the flight logs that go on the map, the videos that get their
flight data embedded and the ones skipped because they have no log, the
photos on the map, and so on. Switch tabs or turn **Include subfolders**
on or off and the list follows straight away. Anything only a run can
tell, such as whether a video without a `.SRT` carries telemetry inside,
is marked *Checked at run*. Maps the folder already has sit above the
list, with **Open** and **Show in folder**.

![What's in the folder](assets/gui/workspace-summary.png)

## Maps preview inside the app

Finished maps open right in the app, panoramas included:

![Inline map preview](assets/gui/workspace-preview.png)

Inline preview uses Microsoft Edge WebView2 on Windows (preinstalled from
Windows 11 on) and the system WKWebView on macOS (always present).
Without a usable WebView the app quietly opens results in your browser
instead — nothing is lost.

## Tools

The button at the top right says whether the app has what it needs:
*Tools ready*, or which tool is missing. Click it to see each tool and
its version. When ExifTool is missing, **Install ExifTool** downloads the
pinned, checksum-verified version for you (the same as
`dji-embed doctor --install exiftool`). **Full report** shows the complete
setup check in the preview pane.

![Setup check](assets/gui/workspace-setup-done.png)

## Privacy and stored state

Everything runs on your computer; nothing is uploaded, and there is no
telemetry. The app stores exactly three things locally in
`%APPDATA%\DjiEmbed\state.json` on Windows
(`~/Library/Application Support/DjiEmbed/state.json` on macOS): your
recent folders, the window size/position, and when it last looked for a
newer version (below). Delete that file to reset all three.

### Looking for new versions

The one thing the app may do online is ask whether a newer version
exists, and only if you said yes. The first time it is due, a small dot
appears on the Tools button, and its panel asks: *Look for new versions
when the app starts?* That is the same question `dji-embed doctor` asks
once in a terminal, and the answer is shared: Yes in the app is
`dji-embed doctor --online`, No is `dji-embed doctor --offline`, and
either command changes your mind later (there is no settings screen). With
a yes, at most once a day the app makes one request to pypi.org (the same
index `pip` uses) for the latest version number, nothing else; nothing
about you or your files is sent. If a newer version exists, one line
appears in the same panel, *Version X.Y.Z is available*, with a link to the
release page. The app never downloads or installs a new version itself. No
network, or pypi.org unreachable, means no line at all, never an error.
Setting `DJIEMBED_NO_UPDATE_CHECK=1` in the environment switches the
whole thing off regardless of the stored answer.

Beside it, `helper.log` keeps what the app's map and editor helpers
printed — the same lines the command line shows in its terminal, such as
how long each 360° view save took. It is capped at about half a megabyte
(one older rotation is kept as `helper.log.1`), never leaves your
machine, and exists so a problem report can quote real numbers — see
[Troubleshooting](troubleshooting.md#saving-a-360-view-hangs-and-the-save-button-stops-responding).
Delete it freely.
