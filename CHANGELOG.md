# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

> **Project Status: Production Ready** ✅
>
> All major milestones (M1-M4) have been completed. The project features comprehensive 
> documentation, automated testing, professional CLI, and streamlined release processes.
> Future releases will focus on new DJI model support and community enhancements.

## [Unreleased]

**If you fly a Mavic Pro, Phantom 4 Pro, Phantom 4 RTK, Mavic Mini, Mini SE or Matrice 300, make your maps and exports again from the original files.** Earlier versions could put these flights in the wrong place, show the wrong height or leave the positions out. The entries under Fixed say what was wrong for which drone.

### Added

- **Mavic 2 Pro and Mavic 2 Zoom**: their SRT files spell "longitude" as "longtitude", so no position was read. `embed`, `flightmap`, `convert` and `validate` now read them. The Mavic 2 logs its height above sea level, but the figure can be tens of metres off, so don't read it as an exact height above ground. It logs no height above takeoff, so 3D maps draw its path flat on the ground. Thanks to @Lord-Memester for the report and the sample (#693) (#694) (f1f3c6d)
- **Flight maps for Mavic Air 2 and Air 2S**: `flightmap` skipped these flights because they log only one height. It now draws them and reads that height as metres above takeoff. For the Air 2S that reading is likely, not confirmed (#694) (f1f3c6d)

### Changed

- **3D maps show the flight at once**: with a slow terrain server the page stayed blank until everything had loaded. The flights now appear straight away on a flat map, with a "Loading terrain…" notice, and the heights are corrected once the terrain is in. After 15 seconds the notice says that the terrain has not finished loading (#692) (6bb66bb)
- **`embed --overwrite --container mkv` is refused**: it failed on every clip and still ended with "Processing complete". The command now stops before it touches a clip and says to leave out `--overwrite` (#691) (e69270b)
- **A warning when there are no positions**: `convert gpx` and `convert csv` still write the file, but now say when it holds no GPS positions (#700) (3170df1)
- **ExifTool installs keep working**: `dji-embed doctor --install exiftool`, the app's Install ExifTool button and the one-line Windows install now download ExifTool from a copy this project keeps, checked against the same fixed checksum as before. SourceForge removes older versions, so 2.22.1 and older will lose this download at some point: update if it fails. An ExifTool that is already installed keeps working (#640) (#715) (ba77960)

### Fixed

- **Swapped positions**: Mavic Pro, Phantom 4 Pro, Phantom 4 RTK, Mavic Mini and Mini SE write the longitude first, but it was read as the latitude. Maps, GeoJSON, KML, CoT, the takeoff point from `--extract-home`, and the location tag and JSON file from `embed` were wrong. Thanks to @zlixas, who fixed it (#696) (#697) (1b8307a)
- **Empty GPX and CSV files**: `convert gpx`, `convert csv` and `verify-sun` found no positions in files that write them as `GPS(...)`: the drones above, the Matrice 300 and the Avata 2 layout (#699) (#700) (3170df1)
- **Satellite count shown as height**: maps, GeoJSON, KML and CoT used the number of satellites as the altitude for the five drones above. Flight maps and CSV now show the logged height above takeoff, also for the Matrice 300, which was shown at 0 m. These drones log no height above sea level, so GPX, KML, GeoJSON and CoT write 0 (#701) (#703) (49ce20e)
- **Wrong flight date**: when an SRT had been unzipped or copied, `flightmap`, `map` and the printable flight record could show the date the file was saved as the start of the flight, labelled UTC. They now show the date and time in the log, marked "local time". In GeoJSON, `start` can therefore end in `local time` instead of `UTC`. Add `--tz-offset` to get UTC. Thanks to @cankaragoz11, who fixed it for the maps (#695) (#713) (def8c42) (#718) (63afb42)
- **Dates from Mavic Pro and Matrice 300**: the date in their SRT files is now read, so `verify-sun` can work out the sun's position, and GPX, CoT and maps use the time of the flight (#702) (#704) (be03782)
- **Airspace data for Belgium**: a few Belgian zones now mix areas with stray lines, which the program refused, so maps and flight records said that no airspace data was available for the whole country. It now reads the areas and notes on the zone that a line was left out (#710) (#712) (b3a28e0)
- **"403 Access blocked" on saved maps**: OpenStreetMap refuses its map images to a page opened from disk. Such maps now get their background from OpenFreeMap, which uses the same map data. If no background loads, the flights stay visible on a plain one, with a note. Maps opened from the desktop app, through `dji-embed serve` or on a website still use OpenStreetMap. Make old maps again, or open them with `dji-embed serve` (#686) (4b5ce99)
- **Airspace periods on copied flights**: when an SRT had been unzipped or copied, `--airspace` and the flight record checked temporary zones against the date the file was saved. A zone in force on the real flight day could be listed as not applicable, or for Belgium be missing. They now use the date in the log, allowing for any timezone, so a zone in force up to about a day before or after can count too. Add `--tz-offset` for an exact check (#716) (27260a6)
- **False spikes on 3D maps**: when terrain loaded late, parts of the flight path could be drawn hundreds of metres too high (#688) (19c9704)
- **`embed --container mkv` writes a file for newer drones**: it wrote nothing for clips with DJI's own data tracks, such as Neo 2 footage. FFmpeg can't store those tracks in an MKV, so they are left out with a warning, as in an MP4. The help, docs and desktop app no longer say that MKV keeps them: keep the original file if you want that data (#690) (1876a86)
- **Airspace data for Denmark**: the Danish authority moved its download page, so maps and flight records said that no airspace data was available. The program now uses the new address (#709) (#711) (e1106fa)
- **Silent Windows install no longer waits**: `bootstrap.ps1 -Silent` stopped at the question about online update checks, so an install without anyone at the keyboard never finished. It now leaves out that last system check (#719) (23c6b42)

### Documentation

- **Sharing a sample without your position**: two pages said to clean an `.SRT` with `--redact drop` before posting it, but that never changes the `.SRT` itself. They now show how to copy one or two blocks with the decimals of the coordinates set to 0. The guide to adding a drone model matches the current code (#705) (41e0189)

### Removed

- The unused pre-commit configuration. If you ran `pre-commit install` in your clone, run `pre-commit uninstall` (#706) (fec5125)

## [2.23.0] - 2026-12-30

### Added

- **parser**: Support Mavic 2, and map Mavic Air 2 and Air 2S (#694) (f1f3c6d)

### Fixed

- **3d**: Stop false altitude spikes when terrain tiles load late (#688) (19c9704)
- **bootstrap**: Don't ask a question in a silent install (#719) (23c6b42)
- **convert**: Read GPS(...) positions in GPX, CSV and verify-sun (#700) (3170df1)
- **embed**: Refuse --overwrite with --container mkv (#691) (e69270b)
- **embed**: Write MKV files for clips with DJI data tracks (#690) (1876a86)
- **geo**: Check airspace periods against the logged date (#716) (27260a6)
- **geo**: Read Belgian zones that mix areas and lines (#712) (b3a28e0)
- **geo**: Show 3D flights at once while terrain is slow (#692) (6bb66bb)
- **geo**: Use the new address of the Danish drone zone download (#711) (e1106fa)
- **maps**: Show the logged start when the timezone is unknown (#713) (def8c42)
- **maps**: Use OpenFreeMap when a saved map is opened from disk (#686) (4b5ce99)
- **parser**: Don't read the satellite count as an altitude (#703) (49ce20e)
- **parser**: Read longitude-first GPS and HOME positions (#697) (1b8307a)
- **parser**: Read the dotted date of Mavic Pro and Matrice 300 (#704) (be03782)
- **provision**: Download ExifTool from our own copy first (#715) (ba77960)
- **record**: Show the logged time when the timezone is unknown (#718) (63afb42)

### Documentation

- **changelog**: Add the flight date fix from #713 (#717) (802bf91)
- **changelog**: Describe the changes since 2.22.1 (#707) (7c8fed3)
- **roadmap**: Remove issues that are now closed (#714) (b297585)
- Changelog for 2.22.1 (#689) (75eb3f8)
- Fix sample sharing and drone model advice for contributors (#705) (41e0189)

### CI/CD

- Add a preview option to the Windows and macOS builds (#708) (ca3c1e1)

### Maintenance

- Remove the unused pre-commit config (#706) (fec5125)

### Other

- Prepare version 2.23.0 (#720) (f8953ef)


## [2.22.1] - 2026-12-28

### Security

- **`embed --redact` now redacts the video's telemetry track**: up to 2.22.0, `drop` and `fuzz` cleaned the JSON file and the location tag, but the track inside the video kept every exact position. The desktop app's Privacy choice for Embed was affected too. The source file's own location tags, data tracks and subtitle tracks are now left out as well, because they can hold exact positions. **Copies made with an earlier version still contain the exact positions: make them again from the original videos and replace any you have shared.** `convert --redact` was not affected (#687) (cfc9162)

### Changed

- **A guessed timezone that doesn't exist is refused**: without `--tz-offset`, the timezone of an SRT is guessed from the time the file was saved. A file saved late could get an offset no country uses, such as -06:30, and wrong UTC times without a warning. The guess is now dropped with the existing "Timezone auto-detection failed" warning. GPX points then carry the time within the clip, so give `--tz-offset` for real times (#670) (98f2638)
- **Desktop app uses less processor time**: hidden progress bars kept redrawing the window after a run. With a finished map on screen, that took about 14 % of one core on an M2 Mac and now takes about 1.4 % (#674) (be54f92)

### Fixed

- **Slow-motion MP4s keep real time**: maps, GPX, CSV and `verify-sun` stretched the flight to the playback length, so a 10-second shot saved as 8x slow motion took 80 seconds. This is fixed for models whose video holds its own clock: Air 3, Air 3S, Mavic 4 Pro, Avata 2, Neo, Neo 2 and Lito X1. Mini 4 Pro, Mini 5 Pro, Mavic 3 and Matrice 30 have none that ExifTool reads, so their slow-motion times stay stretched (#672) (e13b180)
- **`timeline` places clips more reliably**: a clock correction during a flight no longer counts as slow motion (#671) (718c789). Timecode tracks are read, so clips with one start in the right place (#673) (ec1be4d). MOV files made with FFmpeg keep the sound in their last track, and video-only ones are no longer left out (#679) (50b46d3)
- **`timeline` fails early and skips macOS leftovers**: a missing output folder is reported before any clip is read, and `._` files on exFAT cards are ignored (#673) (ec1be4d)
- **Spanish airspace**: one ENAIRE zone without a GUID no longer discards the whole feed. The zone is kept and labelled (#666) (3b63dc5)
- **Downloads on a new Windows install**: airspace, terrain, flight-log and update-check downloads are now verified by Windows itself, as the ExifTool download already was. A missing root certificate no longer has to stop them (#667) (1149cad)
- **One-line Windows install**: the script now needs Python 3.11, like the package. It used to accept 3.10, and the install then stopped (#664) (0d39e34)
- **Desktop app: no more "Tools missing" right after installing**: an app started from the installer's last page did not find the FFmpeg and ExifTool that came with it until it was reopened (#685) (2454c1a)
- **Desktop app: title bar stays on screen**: on a small screen with high scaling, such as 1920 × 1080 at 150 %, the window could open with its title bar above the top edge. It now shrinks to fit (#675) (175854a)
- **Hover previews stay inside the map**: near the edge of a photo map they were cut off (#677) (e319dde)
- **Desktop app: button outlines follow the theme**: a hovered or open button no longer keeps its old blue after the system switches between light and dark (#676) (bc7998b)
- **Quieter `--verbose`**: Pillow's own debug lines no longer mix with ours (#668) (bc2147f)

### Removed

- The outdated `validation_tests` suite and its docs page. Run `dji-embed doctor` to check an installation (#680) (55d52ad)

### Testing

- **GUI tests on Linux**: the tests no longer fail at random with "Text file busy". Thanks to @Beehtrix (#659) (ceba45f)

## [2.22.0] - 2026-12-28

### Added

- **Desktop app: dark mode**: the app follows the system's light or dark theme, also when it changes while the app is open. 2.21.0 had pinned it to light because dark left labels unreadable (#646) (#654) (7797e1c)

### Changed

- **Desktop app: easier to read**: secondary text, placeholders and the summary pills are darker, and small text is set in a heavier weight (#651) (62c2eb3). Empty checkboxes, radio buttons, switched-off toggles and slider tracks have a visible outline in both themes (#655) (f3be996). The ✕ beside the source button is larger and darker, and its tooltip and the one on *Process another* say what they do (#658) (2b624bf)

### Fixed

- **Desktop app: recent folders open from the source menu again**: picking one only closed the menu (#658) (2b624bf)
- **Desktop app on macOS**: making a map again for the same folder no longer leaves the preview blank, and the menu bar shows the app's own name instead of "Avalonia Application" (#658) (2b624bf)
- **Desktop app: steadier layout**: the "Suggested for this folder" line no longer pushes the panes down, and Flight map fits the default window at 150 % scaling (#651) (62c2eb3). A long path on a recent folder card ends in "…" instead of being cut off, and screen readers no longer read out internal names for dropdown arrows and the *Advanced* toggle (#652) (1f947af)
- **Panorama errors name the actual cause**: a 360° photo that won't open from a map is no longer always blamed on the graphics card; the message now tells apart a missing or damaged file, a picture too large for the card, a server that blocks access, and a browser without WebGL (#658) (2b624bf)

### Security

- **One-line Windows install**: the bootstrap script checks FFmpeg and ExifTool against pinned SHA-256 values before unpacking them, and skips a download that doesn't match. It now installs FFmpeg 9.0.2, the version the installer ships, instead of whatever is newest (#640) (#656) (523a03a)

## [2.21.0] - 2026-12-21

### Added

- **DJI Neo 2 video telemetry**: a Neo 2 MP4 now maps, converts and verifies without its SRT, read from the video with ExifTool 13.60 or later (the installer and `doctor --install exiftool` ship 13.69). `doctor` and the too-old-ExifTool messages name the Neo 2. Its clock comes from the file's creation time, so timestamps can run up to a second early (#635) (#639) (8a78cda)
- **Desktop app: see what's in a folder before running**: once a folder or file is picked, the right side lists what the selected mode will use from it: the flight logs and videos that go on the map, the videos Embed will copy and the ones it skips for lack of a log, the photos on the map, and what Convert and Verify will read. Switching modes or turning *Include subfolders* on or off updates it straight away. Maps the folder already has sit above the list, and the source button counts what the folder holds (#642) (#645) (540389b)

### Changed

- **Desktop app layout**: source, modes and tools move into a top bar. The source button holds recent folders and both pickers, the six modes become tabs, and a folder or file can be dropped anywhere in the window. Setup is no longer a mode: a Tools button shows each tool's status, installs ExifTool in one click when it is missing, and holds the new-version check (#642) (#644) (9ff09b2)

### Fixed

- **Desktop app under dark mode**: the app now keeps its light theme. Following a dark system theme had turned many labels white on the light window, including dropdown values, checkbox labels and the selected tab (#646) (#647) (ba83b92)

## [2.20.1] - 2026-12-15

### Fixed

- **ExifTool installs again**: `dji-embed doctor --install exiftool`, the one-line Windows bootstrap and the installer build now fetch ExifTool 13.69. The pinned 13.59 disappeared from both download mirrors (SourceForge now keeps only the latest releases), so the download failed everywhere. Video telemetry from Mavic 4 Pro, Air 3S, Mini 4 Pro and Parrot Anafi clips reads identically under the new version (#633) (#634) (098019b)
- **ExifTool download on a new Windows install**: `doctor --install exiftool` no longer fails with `CERTIFICATE_VERIFY_FAILED` on a fresh Windows. The download is now checked by Windows itself, which fetches a missing root certificate when it needs one, instead of by Python, which can't. This adds the small `truststore` package on Windows. Thanks to @Bhaveshmeghwal21 (#616) (#632) (1216b70)
- **GPX files from SRTs with `&` in the name**: the file name is now escaped in the GPX metadata, so such files open in other tools again. Thanks to @Bhaveshmeghwal21 (#631) (32e37d5)
- Release builds: the Windows installer builds again on GitHub's new `windows-2025-vs2026` runner image, whose Git Bash dropped `unzip` (#637) (7c0073b)

## [2.20.0] - 2026-12-05

### Added

- **Phone photos**: `photomap` and `map` now treat phone shots as first-class companions to the drone photos. Portrait and front-camera JPEGs preview the right way up (the photo's orientation is carried into the thumbnail copy, mirrored selfies included), and an iPhone front-camera thumbnail that was stored squeezed into a square is shown in the photo's own shape (#623) (#625) (1126738)
- **HEIC/HEIF**: iPhone's default format maps like a JPEG, with pin, time, altitude and camera line. The desktop app recognises HEIC folders as photo folders (#624) (#626) (0d1dd2a)
- **HEIC previews**: a HEIC popup shows a real preview, decoded with FFmpeg and shrunk with Pillow. The Windows installer ships both; elsewhere it needs a current FFmpeg (9.0 is tested) and Pillow, and without them the popup says there is no preview (#624) (#628) (fb39689)
- **Previews for photos without a thumbnail**: many Android cameras embed no thumbnail in their JPEGs, which left those pins without a picture. The map now makes a small upright preview from the photo itself when Pillow is available. Photos that bring their own thumbnail are not decoded, and originals are only read (#624) (#627) (6119cb0)

### Changed

- Dependency refresh: click 8.5.1, plus coverage 7.17.5, ruff 0.17.6 and playwright 1.65.2 for development (#622) (7b9c2e3)

### Fixed

- Release builds: the macOS leg builds on `macos-15` after GitHub retired the `macos-14` runner (#620) (ad68a96), and Windows code signing works again after the SimplySign login redesign (#621) (4b10a58)

## [2.19.0] - 2026-11-21

### Added

- **timeline**: new `dji-embed timeline` command builds one FCPXML timeline from a folder of clips, laid end to end in recording order, with the moments worth cutting to (steady stretches, gimbal reveals, tilts and pans, altitude rises) already marked on each clip. Slow-motion clips get their own time scale so markers stay on the move. Import it in DaVinci Resolve or another FCPXML editor; the clips are only read (#604) (f469f9f)
- **GoPro GPS**: `convert`, `flightmap`, `check` and `verify-sun` read the GPS track inside GoPro footage (`.MP4`, `.360`, and the `.LRV` proxy) through the same ExifTool path as sidecar-less DJI clips. A low-resolution proxy sitting beside its full clip is skipped so a ride isn't drawn twice. The same path maps Insta360 and DJI Osmo Action tags, but those two are untested on real files (#276) (#612) (f3e6f09)
- **Autel EVO**: Autel's `.ass` telemetry sidecars are read wherever an `.SRT` is: `embed`, `convert` (including `--extract-home`), `flightmap` and `check`. Ordinary caption `.ass` files are left alone. Support is provisional: it follows published format descriptions, not a real Autel file, and the telemetry track inside an Autel MP4 is refused with a pointer to the sidecar because its clock and gimbal axes can't be trusted yet (#324) (#613) (f489f2c)
- **gui**: the desktop app recognises action-camera files (`.360`, `.insv`, `.lrv`) and Autel `.ass` sidecars as sources for Flight map, Convert and Verify, in folders and as single files. Embed still asks for an `.MP4` (#614) (#615) (8328449)

### Changed

🚨 - Python 3.10 is no longer supported; the package now needs Python 3.11 or newer and is tested on 3.11, 3.12 and 3.14. The Windows and macOS apps bundle their own Python and are unaffected (#609) (fdc4b6d) **[BREAKING]**
- README is now a short landing page; the option reference moved to `docs/cli-reference.md` (#605) (a774c55) (#606) (2e40084)
- Dependency refresh: certifi 2026.10.19 (#607) (1e65cc0), hatchling 1.33.0 (#611) (b5e6538), and ruff 0.17.3, mypy 2.4.1, pytest 9.2, coverage 7.17, playwright 1.64.1 (#610) (c4c7a1d)

### Security

- Pillow moves to 13.0.0 for the October 2026 security fixes, which were not backported to 12.x. The Windows and macOS apps bundle Pillow, so this is the first release whose apps carry the fixed version (#608) (a8d94e9)

## [2.18.0] - 2026-10-02

### Added

- **airspace**: Latvia is the twelfth covered country: `-f record` and `--airspace` fetch LGS's daily ED-269 export of UAS geographical zones. LGS's English zone notes ride in the popup and the record, the file's own edition date appears in the source line, and ED-269 activation schedules are now shown as published text for every ED-269 country (free use under Cabinet Regulation No. 248 §45, confirmed in writing by LGS AIS) (#594) (#597) (fb93871)
- **airspace**: Spain is the thirteenth: ENAIRE's documented ZGUAS service is queried per flight for the padded flight box (aerodromes and infrastructure protection), pieces that share an identifier and attributes merge into one zone, and ENAIRE's territory-wide "check whether this is an urban environment" reminder rides as the feed note instead of being drawn. ENAIRE is credited as rights holder, as its Aviso Legal asks (#451) (#598) (3db32b4)
- **airspace**: Germany is the fourteenth: dipul's anonymous WFS (Bundesministerium für Verkehr, operated by DFS) is queried per flight box across its 31 category layers, with attributes and geometry carried verbatim as CC BY-ND 4.0 requires. Temporary no-fly areas are prohibited for their published window, § 17 LuftVO areas need authorisation, and every § 21h category and the control zones are shown as conditional (#593) (#599) (494ce9a)

### Fixed

- **airspace**: a zone made of many parts with holes (dipul publishes one residential-plot feature per municipality) kept every hole on every part, which inflated dense maps and under-reported islands inside holes; holes now stay with their own part. The evaluator also skips rings whose bounding box the track never enters, so a dense Berlin box evaluates in about a second instead of twenty (#593) (#599) (494ce9a)
- Python 3.10 rejected ED-269 activation windows written with two-digit fractional seconds (#594) (#597) (fb93871)

### Changed

- Dependency refresh: ruff 0.16.9, coverage 7.16.2, playwright 1.63, build 1.6.1 (#595) (9f4f193) and hatchling 1.32.4 (#596) (9e34018); urllib3 moves to 2.8.0 in the lock for three advisories published 2026-10-02 (HTTPS proxy TLS settings, unbounded chunk-size line, chunked-deflate loop)

## [2.17.0] - 2026-09-27

### Added

- **flightmap --3d**: a clip that starts and ends airborne no longer falls back to an "estimated" ground reference. The flight GeoJSON now carries a per-flight `datum_m` (DJI's takeoff altitude, `abs_alt - rel_alt`), and the 3D page lends the ground-contact DEM elevation of a sibling clip from the same power cycle (datum within 0.5 m); the HUD says which clip it borrowed from. The "estimated" badge remains for clips with no qualifying sibling, and `--redact fuzz` leaves altitudes alone so borrowing survives it (#550) (#589) (2a4eb51)
- **map --3d**: the combined map renders over 3D terrain. Photo and 360° pins are clustered MapLibre circle layers over the flight tracks, clicking a pin opens the same popup the 2D map builds, pano thumbnails open the existing 360° overlay, and tracks keep everything `flightmap --3d` has (cockpit view, sculpture, gaze, playback, video crossfade with `--serve`). Photos at one point, bursts and brackets included, open together in one popup; a photo pin sitting on its own flight path opens the photo, not the flight. The page stays keyless with pinned, integrity-checked assets (#514) (#590) (571478f)

## [2.16.1] - 2026-09-22

### Fixed

- **doctor**: reports the FFmpeg version and the path it resolved to, not just "FOUND", so a stale copy first on PATH is visible at a glance (#579) (#580) (fef50d3)
- **GPX**: the `<metadata><time>` fallback stamped the machine's local time with a literal `Z`; it is now genuine UTC. The validator report's timestamp now carries its UTC offset (#561) (#583) (71ec78c)

### Changed

- **installer**: the bundled FFmpeg moves from 8.1.2 to 9.0.2 (checksum-pinned; 9.0.1 was superseded before it shipped) (#577) (9d00479) (#578) (b5bcc0d)
- Lint and formatting: ruff 0.16's default rule set adopted deliberately (431 rules, two real bugs above found on the way), `ruff format` replaces black as the formatter and is a fourth CI gate; a whole-tree reformat is listed in `.git-blame-ignore-revs` so blame stays useful (#561) (#582) (3d94e8f) (#584) (756f5e9) (#585) (1bdd98f) (#586) (852405c)

## [2.16.0] - 2026-09-19

### Added

- **airspace**: Belgium is the eleventh covered country: `-f record` and `--airspace` fetch the BCAA's UAS geographical zones from the Droneguide WFS for the flight's own time window, join in the NOTAM zones with their dates, and carry the BCAA's four notices in the source note (letter G26-187). For every country, a zone the publisher marks as not active during the flight is now listed as not applicable with the publisher's own reason, and the not-applicable list only names zones the flight was inside (#562) (#569) (f02f9de)
- **mp4**: Parrot Anafi telemetry is read straight from the video's `mett` track, so `convert`, `check`, `verify-sun`, `flightmap` and `map` get position, altitude and camera pose without a sidecar. `flightmap` and `map` now also scan videos that carry telemetry but have no `.SRT` beside them, which DJI models that write telemetry into the MP4 (Air 3S, Mini 5 Pro, Neo) benefit from too (#323) (#570) (78f0671)

### Fixed

- **mp4**: GPS times synthesised from a video's QuickTime dates were shifted by the machine's local zone; they are now read as UTC. Only Parrot files were affected (#323) (#570) (78f0671)
- **gui**: Flight map accepts folders whose telemetry lives inside the videos rather than in `.SRT` files: the folder scan recognises them, the mode fits and is suggested, and the pre-flight guard says what it looked for. A run that fails because ExifTool is missing now points at Setup, and Setup tells Mac users to install a missing tool with Homebrew instead of reinstalling the app (#572) (#573) (cb17d75)

### Changed

- `fetch-log --yes` help and the JSONL contract no longer claim the desktop app asks for upload consent in its own UI (the app does not offer `fetch-log`); the 360° views panel and the desktop-app doc explain the `<name>_original` backups and how `panoedit --clean-backups` removes them (#574) (4ae31a2)

## [2.15.0] - 2026-09-06

### Added

- **airspace**: Slovenia is the tenth covered country — `-f record` and `--airspace` fetch the CAA's published UAS geo-zones KMZ (137 zones), with the CAA's own caveats (no Open-category populated-area limits; restricted and danger areas defer to NOTAM) and each zone's published exceptions, contacts and reasons carried as text, labelled published, not evaluated (#565) (#566) (4a03952)
- **airspace**: the Irish and Swedish ED-318 files' own edition date (`validFrom`) now appears in the record's source line, the map popup and the cache sidecar, alongside the fetch time — the version shown is stated, as promised to the IAA (#563) (#564) (3c627c5)

### Changed

- Dependency refresh: click 8.5, ruff 0.16 (lint rule set pinned to `E4/E7/E9/F`, wider adoption tracked in #561), mypy 2.3, PyInstaller 6.22, hatchling 1.32 and friends (#559) (0109b99) (#560) (98eb8d9)
- Model survey marks the Mini 5 Pro, Air 3S and Avata 360 as shipped with fixtures (#558) (e83f04c)

### Other

- Prepare version 2.15.0 (#567) (75e2281)

## [2.14.0] - 2026-08-28

### Added

- **Mavic 4 Pro**: format confirmed on sample footage from DJI Stockholm; `samples/mavic4pro/clip.SRT` fixture, docs rows, and the `[ct: N, tint: N]` token parsed as `ct` + a new CSV `tint` column (#554) (6fe5ef4)
- **flightmap**: `--gimbal-from-video` now works on Mavic 4 Pro footage via a bundled ExifTool user config that maps the stream's undecoded gimbal block (`dvtm_Mavic4_3-4-3`) to `GimbalInfo`; passed with `-config` on every ExifTool call (#554) (6fe5ef4)
- **flightmap --3d**: the playback marker now flies at the drone's true altitude, with the ground dot kept underneath as its shadow (#553) (#555) (a36775f)

### Fixed

- **SRT/CSV**: `ct` no longer swallows the trailing `tint` on Mavic 4 Pro files (`"5574, tint: 8"` → `5574`) (#554) (6fe5ef4)
- **flightmap --3d**: the `--gimbal-from-video` hint only appears when the video's djmd schema actually carries gimbal attitude (Mini 5 Pro streams hold position only) (#554) (6fe5ef4)

### Other

- Prepare version 2.14.0 (#556) (8654c03)

## [2.13.0] - 2026-08-25

### Added

- **flightmap**: Read gimbal attitude from the MP4 djmd stream when the SRT has none, via `--gimbal-from-video` (Air 3S and newer; opt-in, needs ExifTool) (#546) (#547) (c2b4b6e)

### Fixed

- **mp4**: Treat a protobuf default omission as 0, not unknown: a level gimbal has no pitch tag and an aircraft on the ground no relative altitude (#546) (#547) (c2b4b6e)
- **geo**: Take the 3D map's ground reference from a sample on the ground, not sample 0, so clips that start airborne keep the right altitude (#548) (#549) (b9c1489)

### Other

- Prepare version 2.13.0 (#551) (3f44f93)


## [2.12.1] - 2026-08-24

### Fixed

- **geo**: Cap the 3D flight map's layer panel and let it fold to one button (#542) (#543) (6a95183)

### Other

- Prepare version 2.12.1 (#544) (b2e11ef)


## [2.12.0] - 2026-08-22

### Added

- **geo**: Render UK activation status and schedule text in zone popups (#503) (#537) (c83e0ef)
- **geo**: State the AIRAC cycle date in the UK airspace source line (#502) (#536) (b4c195c)
- **gui**: Launch update note reusing doctor's opt-in online check (#319) (#539) (e4f0a13)

### Fixed

- **gui**: Let --airspace through with the 3D toggle (#530) (#533) (0decc63)
- **panoedit/gui**: Stop discarding the save-timeout evidence (#531) (#534) (b0da0ed)

### Documentation

- Catch the overview docs up with v2.11 (airspace, map, panoedit, 360° views) (#529) (ac68d3e)

### Other

- **geo**: Collapse the combined map's legend at scale, drop the hover toggle on photo-less maps (#515) (#538) (1c5c2c8)
- **gui/panoedit/photomap**: The v2.9.0 field-tester round (#532) (#535) (b932968)
- Prepare version 2.12.0 (#540) (90c9861)

## [2.11.0] - 2026-08-20

### Added

- **geo**: Denmark UAS drone zones via Trafikstyrelsen's Dronezoner dataset (#508) (9d08e49)
- **geo**: Estonia UAS geographical zones via EANS's uas.geojson (#511) (#522) (9413bdc)
- **geo**: Sweden UAS geographical zones via LFV's ED-318 file (#510) (#517) (d86095b)
- `dji-embed map` — combined photos/panos/flights map (#322) (#513) (414263d)

### Fixed

- **geo**: Denmark zone windows become naive UTC so evaluate never mixes awareness (#520) (#523) (cabad92)
- **geo**: Downscale or embed real DJI DNG previews instead of dropping them (#509) (#512) (c35a8c2)
- **geo**: Never cache an airspace body that didn't parse (#518) (#525) (b098714)
- **geo**: Recover the Kõpu/Ristna and Lahemaa salients into the EE cores (#521) (#526) (369faa2)

### Testing

- **gui**: Capture the 360° views mode default, and Setup actually selected (#506) (bd93828)

### Maintenance

- **types**: Drop types-click 7.1.8 and match click 8's resolve_command signature (#519) (#524) (356ac58)

### Other

- Prepare version 2.11.0 (#527) (77180b6)


## [2.10.0] - 2026-08-15

### Added

- **geo**: Ireland UAS geographical zones via the IAA's published ED-318 file (#452) (#500) (6a92e5f)
- **geo**: UK UAS flight restrictions via the NATS AIS AIXM 5.1 dataset (#499) (#501) (3a75ac2)

### Other

- Prepare version 2.10.0 (#504) (0a38c9e)


## [2.9.0] - 2026-08-14

### Added

- **panoedit**: Make the _original backups optional (#492) (#496) (e2f559b)
- **panoedit**: Show the saved opening values beside the live readout (#493) (#495) (52832dc)

### Fixed

- **panoedit**: Saves froze behind an undrained stderr pipe (#490) (#491) (c0d5649)
- **photomap**: Declare thumbnail pixel size on popup/tooltip images (#472) (#494) (8aed8fc)

### Documentation

- Auto-generate changelog for v2.8.0 (#489) (7ff3aa0)

### Other

- Prepare version 2.9.0 (#497) (8922478)


## [2.8.0] - 2026-08-10

### Added

- **embed**: Warn when MP4 output cannot carry DJI djmd/dbgi telemetry (#478) (#480) (8fb99fd)
- **geo**: Provenance stamp — every emitted page names its generator (#474) (73e3c9b)
- **panoedit**: Reset and saved-vs-composed comparison (#473) (#487) (910c597)

### Fixed

- **gui**: A folder scan no longer overrides an explicit mode choice (#476) (#486) (1f11723)
- **gui**: Field-report polish — photo picking, drop-zone hit-test, caption legibility (#469) (a0bbf90)
- **panoedit**: Bound the save chain so a stalled write cannot dead-end (#475) (#485) (65db3f0)
- **panoedit**: Serve oversized panoramas downscaled (#471) (#483) (671a4fd)
- **provision**: SourceForge first + retry — exiftool.org stopped hosting zips (#481) (#482) (abfa0fa)
- **validate**: Text report crashed on legacy Windows consoles (#477) (#479) (c257472)

### Documentation

- Auto-generate changelog for v2.7.1 (#468) (bbdbd55)

### Other

- Prepare version 2.8.0 (#488) (ba3f166)


## [2.7.1] - 2026-08-08

### Fixed

- **cli**: Base install broke — panorender imported Pillow at CLI load (#466) (3a30caa)

### Documentation

- Auto-generate changelog for v2.7.0 (#465) (0b1ab80)

### Other

- Prepare version 2.7.1 (#467) (6dfa60c)


## [2.7.0] - 2026-08-08

### Added

- 360° opening-view editor + view thumbnails (#440, #441) (#462) (5a04d8e)

### Fixed

- **tools**: Mtp-copy.ps1 finds RC 2 flight records — new path and prefix (#463) (ce3a21c)

### Documentation

- Auto-generate changelog for v2.6.0 (#461) (e5cd187)

### Other

- Prepare version 2.7.0 (#464) (e42acbf)


## [2.6.0] - 2026-08-07

### Added

- **airspace**: 3D zone volumes + zoom-gated 2D ceiling labels (#424) (#459) (4e4526d)
- **airspace**: Switzerland via BAZL's ED-269 feed (#456) (#457) (dc3f760)

### Fixed

- **cli**: Platform-aware upgrade hint, and upgrade docs (#448) (#449) (50b7640)
- **gui**: Surface a denied macOS Terminal automation consent (#443) (#453) (ba4f60b)
- **gui**: The --help fallback names a command the platform can run (#454) (#455) (ef1be19)

### Documentation

- Auto-generate changelog for v2.5.0 (#447) (bacbeff)

### CI/CD

- Bump the actions group across 1 directory with 5 updates (#434) (76daf8b)

### Maintenance

- **deps**: Bump cryptography 48.0.1 -> 50.0.0 (Dependabot alert 4) (#458) (d720151)
- **deps-dev**: Bump hatchling from 1.30.1 to 1.31.0 in the development-deps group (#436) (d76228d)

### Other

- Prepare version 2.6.0 (#460) (668d61f)


## [2.5.0] - 2026-08-01

### Added

- **gui**: Committed icon generator + 1024px master (#438) (#439) (77b9a85)
- **gui**: Expose the compliance package in Flight map mode (#427) (#431) (4b8725a)
- **release**: Notarized macOS .app + DMG (#414 Stage D) (#437) (ff59fcf)
- **release**: Notarized macOS arm64 CLI binary (#414 Stage C) (#430) (6333902)

### Fixed

- **geo**: Airspace refetch + FAA identifier fallback (#424 fold-ins) (#433) (fcb89fb)
- **geo**: Flight-record follow-ups (#422) (#432) (56e6dca)
- **gui**: Platform-honest CLI discovery intro + bundled-CLI proof command (#442) (#444) (73dc159)

### Documentation

- Auto-generate changelog for v2.4.0 (#426) (01175c0)
- Make macOS a first-class platform across README and docs (#445) (31ee6d5)

### Other

- Prepare version 2.5.0 (#446) (6194167)


## [2.4.0] - 2026-07-30

### Added

- **geo**: Flight-record export + airspace core (#413, PR 1 of 2) (#421) (887e41b)
- **geo**: Flightmap --airspace zone overlay (#413, PR 2 of 2) (#423) (7250c44)

### Documentation

- Auto-generate changelog for v2.3.0 (#420) (3185e53)

### Other

- Prepare version 2.4.0 (#425) (49885b3)


## [2.3.0] - 2026-07-30

### Added

- **cli**: Fetch-log — opt-in Flight Reader API decode (#390) (63e3794)
- **geo**: --flight-log CSV ingestion — true gimbal attitude for SRT-only drones (#374) (ccc3281)
- **geo**: Fetch_log with cache-as-politeness and field preselection (#390) (dfdfa8b)
- **geo**: Logfetch field selection and cache naming (#390) (d47c7d4)
- **gui**: Flight map Link original videos option, 3D-only (#392) (3abcc1a)
- **tools**: Mtp-copy.ps1 — bulk-copy flight records off an RC (#390) (5dbc304)

### Changed

- **geo**: Single _COLUMN_SPEC feeds flightlog and logfetch (#410) (63f08b1)

### Fixed

- **cli**: Keep fetch-log's jsonl stream pure and terminal (#390) (9c13add)
- **cli,docs**: Teach the jsonl contract about fetch-log (#390) (231366b)
- **geo**: Live Flight Reader API E2E findings — real envelope, per-field parts, UTC pair, epoch (#390) (#417) (fd6b50c)
- **geo**: Mirror parse_flight_log's exclude sets in select_fields (#390) (a105019)
- **geo**: Rebuild a flight-global clock from per-segment cues (#386) (26231d3)
- **tools**: Mtp-copy.ps1 probes only WPD portable devices (#411) (2e79203)
- **tools**: Mtp-copy.ps1 survives non-portable This PC entries, honors -Filter (#390) (f2c72c2)

### Documentation

- RC retrieval walkthrough + fetch-log how-to (#390) (c3dff58)
- Auto-generate changelog for v2.2.1 (9a2b8ac)
- Correct env-var syntax per shell in the fetch-log example (#390) (bf9006e)
- Retire the two Experimental banners #393 missed (24f5256)
- Stage the #390 decoder-API fetcher as a five-stage roadmap (41df614)

### Testing

- **geo**: Lock fetch_log's error contract (#390) (e5ddb90)

### CI/CD

- Early-exit + 2-way shard for the required browser leg (86ff754)
- Keep the browser leg serial — sharding starves SwiftShader on 4 vCPUs (1b5d532)

### Maintenance

- Design specs go local-only, matching plans/ (23d2c30)

### Other

- **geo,tools**: Pin the over-request hedge, surface skipped probe items (#410, #411) (473d6bd)
- Prepare version 2.3.0 (#418) (1633072)


## [2.2.1] - 2026-07-28

### Changed

- **3d**: Split the gaze/playback JS out of flightmap3d_html.py (#383) (ba81310)

### Fixed

- **3d**: End the gaze pass label at the end of coverage (#389) (bfb56f3)
- **3d**: Five silent-degradation and rendering follow-ups (#384) (7568adc)
- **serve**: Quiet aborted transfers, add Last-Modified/If-Range to 206 (#385) (bec5202)

### Performance

- **3d**: Wall-clock throttle on beam rebuilds while playing (#382) (d484e67)

### Documentation

- Auto-generate changelog for v2.2.0 (fc26764)
- Give the 3D features their due in the README (545305a)
- Retire the "experimental" label on flightmap (107c30d)

### Testing

- **3d**: Accept pause-at-end in the pass-button seek test (061805d)

### Maintenance

- Bump pymdown-extensions to 11.0.1 (Dependabot alert 3) (78e0741)

### Other

- Prepare version 2.2.1 (17f62ce)


## [2.2.0] - 2026-07-27

### Added

- **gui**: 3D terrain toggle in the Flight map panel (#366) (06f40ad)
- **gui**: ThreeD flight map option with conflict-suppressing argv (#366) (15080df)
- **gui**: List an existing flightmap-3d.html in the folder panel (#366) (d5ea8d4)
- --link-originals on flightmap and the media GeoJSON props (#380) (0dcbc99)
- AGL curtain and true-altitude ribbon in the 3D map (#375) (07bc3d9)
- Ghost Camera cockpit view in the 3D flightmap (#372) (a515bb1)
- HTTP Range support in the local map server (#380) (3a4d2f9)
- Click a spot for every second that filmed it (#378) (9d54957)
- Crossfade playback sync and redaction gate (#380) (90d2dce)
- Crossfade seeks per sample and switches source files (#380) (b08a74b)
- Draped gaze patch riding the playback cursor (#378) (5e2fdfd)
- Gaze honesty gate and panel wiring (#378) (501e05f)
- Ghost-view HUD with honesty badges and controls (#372) (4bce2c1)
- Hfov_deg and the browser-side footprint projection (#378) (cf9fe4f)
- Hide the sculpture during ghost mode (#375) (df355bd)
- Per-point pose arrays + vfov_deg in flight GeoJSON (#372) (18ca2e9)
- Playback clock, control and cursor in the 3D map (#378) (be62c16)
- Playback rides the ghost camera (#378) (e770e1b)
- Resolve each flight segment's video file (#380) (19e0395)
- Sculpture panel toggle with per-flight state (#375) (d140ae2)
- Staircased corner-ray beam from camera to footprint (#378) (8cbe287)
- Stamp each track point with its source recording (#380) (0063cf2)
- Thread redaction mode into flight GeoJSON as 'redacted' (#372) (8a345a1)
- Video overlay and blend slider in the cockpit (#380) (a64bcef)
- Zoom-adaptive sculpture plank width (#375) (99192c8)

### Fixed

- Anchor the sculpture to true altitude, not local ground (#375) (30dcb17)
- Arrow-stepping keeps its ease while syncing the clock (#378) (08dd43e)
- Beam must not aim above the camera; harden the cliff test (#378) (f01c886)
- Defer sculpture restore to end of ghost-exit ease, fix keydown-first order (8326a82)
- Drop negative-AGL sculpture segments, pin paint wiring in tests (#375) (14bf7ed)
- Exact-hostname match for the terrain-stub route (CodeQL) (#372) (ceed253)
- Ghost takeoff elevation on cold DEM cache + enter/exit hardening (#372) (694a73c)
- Guard stale exit restore across rapid ghost re-entry (#372) (fcf756b)
- Honest miss message, accurate estimate cause, run-change visibility (#378) (3d2a997)
- Ignore a reversed byte range instead of emitting a negative length (#380) (24bf3f3)
- Keep the broken-video posture until the file changes (#380) (b8c9da4)
- Keep the cockpit and the clock in agreement; harden task 5 tests (#378) (83cf4c3)
- Mode-verify capture must not show host temp path (3006f90)
- Recoverable sculpture settle, resilient source gate (#375 review) (a50f80d)
- Say only what the overlay can prove (#380) (effdcc7)
- The estimated warning must cover every matched sample (#378) (b0ae82a)
- Timer-based takeoff re-sample — 'idle' parks under eased transitions (#372) (24b3668)

### Documentation

- Camera's Gaze design spec (#378) (4cf67d9)
- Camera's gaze in the geospatial guide and README (#378) (9e17231)
- Ghost Camera cockpit-view design spec (#372) (6183e11)
- Align spec paint table with the hgt rename (#375) (58f13d6)
- Amend ghost spec — MapLibre camera-placement API, not free camera (#372) (8895160)
- Beam elevation must be sampled per step, not interpolated (#378) (9a93c6e)
- Crossfade in the geospatial guide and README (#380) (d49cff0)
- Flight sculpture design spec (#375) (e42fea9)
- Flight sculpture section and template guards (#375) (6dea5e3)
- Ghost camera section in the geospatial guide (#372) (d8e1c13)
- Media crossfade design spec (#380) (56d2bf2)
- Mention the Flight map 3D terrain toggle (#366) (4eb7d8b)
- Spec amendment - sculpture heights convert to true altitude (#375) (0bea387)
- Spec for GUI flightmap 3D toggle (#366) (504cb8c)
- Spec layer names and height property match the shipped code (#375) (9fadadc)
- Spec says where hrefs actually resolve from (#380) (b892d19)

### Testing

- Assert the segment-boundary seek lands on its own file's cue (#380) (bbf0c9d)
- Cover the sculpture settle retry loop (#375 follow-up) (79b42db)
- Empty-build resilience and rapid ghost cycle (#375 follow-up) (dc947fd)
- Headless mode-default captures for the site's mode pages (4c6a99e)
- Make the cliff test prove the beam stops at the wall (#378) (5eb4dc4)
- Opt-in terrain stub for the browser harness (#372) (3fb40a0)
- Pin addSculpture's empty-build gate directly, close ghost-cycle timing window (#375 follow-up) (1d5378a)
- Pin cue_s restarting at a segment boundary (#380) (5779d80)
- Pin ghost cold-DEM re-sample branch + enter hardening (#372) (eec774f)
- Pin the empty load-time build through buildPanel, tighten settle budget (#375 follow-up) (d238ac3)
- Say what the wasMoving assertion actually guards (#375 follow-up) (343d556)
- Split segment-stamp coverage per review (#380) (d9b7655)
- Spy on setData instead of reading MapLibre's private _data (#378) (e891918)
- Stepped-DEM fixture and terrain-occlusion probe (#375) (441b71b)
- Wait for the beam rebuild instead of sampling it (#378) (9c58092)

### Other

- ASCII-safe comment in ghost exit guard (#372) (1c11176)
- Ease ghost-view transitions (#372) (f93e9af)
- Final-review minors — FOV-order comment, test guard, scrub wording (#372) (9917585)
- Final-review minors — HELP rewrap, full 3D golden, spec styling fact (#366) (9f5f92b)
- Prepare version 2.2.0 (5ace64f)


## [2.1.0] - 2026-07-24

### Added

- **cli**: Flightmap --3d writes a MapLibre terrain map (#268) (6c73614)
- **geo**: 3D terrain flight map writer — MapLibre + Mapterhorn (#268) (b013ea4)

### Changed

- **geo**: Extract shared flight-popup JS for the 3D map (#268) (d190b1e)

### Documentation

- **spec**: 3D flightmap — draped tracks + MapLibre 5.24.0 UMD pin (amendments) (b0b0844)
- **spec**: Flightmap 3D terrain view design (#268) (469ecfb)
- Auto-generate changelog for v2.0.0 (1334442)
- Flightmap --3d terrain view (#268) (af6061e)
- Post-2.0 sweep — hover-preview toggle, roadmap refresh, index links (5dc7033)

### Testing

- Durable browser coverage for the 3D flightmap (#268) (2dc283b)

### CI/CD

- Auto-changelog opens a PR on tag pushes too (master push is ruleset-blocked) (4806707)
- Harden workflows per CodeQL findings (#367) (2cdaa7c)
- Trigger required checks on the bot-created changelog PR (99cbd70)

### Maintenance

- **deps**: Bump cryptography from 46.0.7 to 48.0.1 (#364) (0b22e91)
- **deps**: Bump setuptools from 82.0.1 to 83.0.0 (#363) (87354de)

### Other

- Prepare version 2.1.0 (#368) (e08e18f)


## [2.0.0] - 2026-07-22

### Added

- **cli**: Check expands directory args to top-level media (M4b) (b2fd611)
- **cli**: Extend --progress jsonl to convert, validate, and verify-sun (3b69f36)
- **geo**: Photomap hover previews become a viewer-side toggle (#345) (9aa9e74)
- **gui**: Convert joins the mode strip with typed options (M4a) (2f914a1)
- **gui**: Convert options panel with conditional sections (M4a) (6b4fdf5)
- **gui**: Convert runs single files and batch folders, guarded (M4a) (4d2ab5b)
- **gui**: ConvertTelemetryOptions + CommandBuilder.Convert (M4a) (d48ff81)
- **gui**: GuiState record — load/save/WithRecent/RestorableOn (M5a) (2f9ebbf)
- **gui**: GuiStateStore owns state.json at runtime (M5a) (7bf90d5)
- **gui**: MRU push on run + hero recents view-model (M5a) (6b9f038)
- **gui**: SOURCE accepts a single file — SelectedFile, ClearSource, SetFile (M4a) (40c1ba8)
- **gui**: Verify mode — catalogue, guards, sub-action runs, report state (M4b) (0003647)
- **gui**: Verify options panel + done-pane report cards (M4b) (07b165a)
- **gui**: VerifyReport parsers — check/validate/sun summaries to cards (M4b) (1076bee)
- **gui**: VerifyTelemetryOptions + CommandBuilder.Verify (M4b) (6146724)
- **gui**: Accessible names on every interactive control, pinned by contract test (M5b) (1d75242)
- **gui**: Drop or browse a single telemetry file into SOURCE (M4a) (7d38c16)
- **gui**: Enter-only fade/rise animations on the workspace state swaps (M5b) (d32a08c)
- **gui**: Hero recents list + picker starts in the last folder (M5a) (816589b)
- **gui**: Idle preview pane becomes the welcome hero (M5b) (7908e93)
- **gui**: Window remembers bounds; state.json wired at startup (M5a) (4822c39)
🚨 - Remove the deprecated 'dji-embed ui' local web UI (v2.0.0 prep) (0099ac4) **[BREAKING]**

### Changed

- **gui**: EmbedPrivacy becomes the shared TelemetryPrivacy (M4a) (e2c3985)
- **gui**: WorkspaceMode.NeedsFolder becomes SourceKinds (M4a) (e927311)
- **gui**: One ResetDerivedSourceState shared by the three source doors (M4a) (0960a93)
- **gui**: Tighten the folder-only guard per review (M4a) (5d8502e)

### Fixed

- **cli**: Check expansion survives a traversal-denied is_dir probe (M5b) (b4df7cb)
- **cli**: Check/validate globs match the GUI's media reach (M4b) (d0fe167)
🚨 - **cli**: Unreadable check directory is a warning, not a stream-breaking crash (M4b) (8110cc2) **[BREAKING]**
- **embed**: A missing DAT log now warns instead of silently no-opping (20f04cd)
- **gui**: CoT interval becomes a slider — culture-proof input (M4a) (177781c)
- **gui**: FolderInspector reports per-kind top-level presence (#333/#338) (d976c9b)
- **gui**: M5a review riding minors — .tmp cleanup, no-churn recents, bare-root leaf names (M5b) (4dd5c40)
- **gui**: A run is busy from its first line and owns its captured inputs (#340) (b1e9ae3)
- **gui**: Clicking a stale recent drops it instead of crashing (M5a) (4012bcc)
- **gui**: Inject the folder inspector into WorkspaceViewModel (#340) (d92a46f)
- **gui**: Keep the embed panel's per-mode control name (M4a) (3dc5a43)
- **gui**: Pre-flight guards match each command's reach (#333, #338) (e62458a)
- **gui**: Run on a vanished folder fails calmly instead of crashing (#354, M5b) (b9c898e)
- **gui**: The left column freezes while a run is in flight (#340) (b5a8e05)

### Documentation

- **gui**: M4a design — single-file sources + Convert mode (a9bf042)
- **gui**: Verify capture + HELP/AGENTS entries (M4b) (6a1e671)
- **gui**: Spec for recursion-mismatch guards and busy gating (#333/#338/#340) (3d3da42)
- **outreach**: Add FlipPilots.com sample-request post draft (fedbf82)
- **spec**: GUI M5a persisted state — state.json MRU + window bounds (fab884f)
- **spec**: GUI M5b visual polish + queued cleanup design (ab909d3)
- Convert mode lists all six export formats (M5b final-review minor) (314cc38)
- GUI M4b Verify-mode design spec (c31e0a9)
- Auto-generate changelog for v1.27.0 (3b3cca9)
- Decision table says SRT/video — validate pairs MOV too now (M4b) (082c31b)
- Desktop-app guide + workspace screenshots in README (M5b) (5193c5f)
- Spec for the durable browser-test suite (Track B) (80f0846)
- Spec for the photomap hover-preview toggle (#345) (5afe4c5)

### Testing

- **gui**: Convert panel tests match the house conventions (M4a) (21a0e2e)
- **gui**: T6 review fixes — CoT label, strip-order dedupe, parity tests (M4a) (6cd2cb5)
- **gui**: A11y contract also scans inside SukiUI expander content (M5b) (7fbf43d)
- **gui**: A11y contract covers running/preview/footprint/cot/sun states (M5b) (e804fc3)
- **gui**: Cover the file-clears-folder direction too (M4a) (df85269)
- **gui**: Existing-map Open falls back to the browser, via the server (69b6aa4)
- **gui**: Name every options control and pin its binding (#336) (977c00b)
- **gui**: Pin the CLI strip to the executed argv, per mode (#334) (a6282cd)
- **gui**: Run map option combos through the real CLI end to end (2f54c3f)
- **gui**: Seam the Choose… pickers and pin each button's routing (#335) (5eb48a1)
- **gui**: Three uncovered corners from the coverage map (390c8eb)
- **gui**: Tighten Convert builder coverage; fix "rejects" wording (M4a) (5f770b0)
- Durable browser suite for generated maps (Track B) (0dd1b74)

### Other

- Prepare version 2.0.0 (d66310f)


## [1.27.0] - 2026-07-20

### Added

- **gui**: Already-in-this-folder panel for existing maps (#328) (a0cc2fb)
- **gui**: CLI transparency strip under the action button (M3a) (c7b9268)
- **gui**: CommandBuilder — one source of truth for per-mode argv (M3a) (043bc1c)
- **gui**: CommandLine.Format renders argv as a copy-pasteable command (M3a) (d43b9e9)
- **gui**: CommandPreview exposes the live equivalent command (M3a) (a6b360a)
- **gui**: Embed options panel + Advanced expander (M3d) (9deb946)
- **gui**: EmbedTelemetryOptions + CommandBuilder.Embed argv (M3d) (2a5ee01)
- **gui**: EmbedTelemetryOptionsViewModel — typed control state (M3d) (dd7c4b4)
- **gui**: ExistingMapFinder — probe default map paths on pick (#328) (bf8a31e)
- **gui**: Flight map options panel + Advanced expander (M3b) (fecd0e9)
- **gui**: FlightMapOptions + CommandBuilder.FlightMap argv (M3b) (c0efd1e)
- **gui**: FlightMapOptionsViewModel — typed control state (M3b) (35f146b)
- **gui**: Photo map options panel + Advanced expander (M3c) (640320e)
- **gui**: PhotoMapOptions + CommandBuilder.PhotoMap argv (M3c) (c6f5fa5)
- **gui**: RelativeTime — clock-free ages in words (#328) (6fdd47f)
- **gui**: Clear-output affordance for the Flight map Save-map override (M3b) (3d43745)
- **gui**: List and preview maps the folder already has (#328) (a0af80d)
- **gui**: Per-kind newest-media timestamps in FolderInspector (#328) (293c1d6)
- **gui**: Route Embed run + strip through EmbedOptions (M3d) (9f6e76d)
- **gui**: Route Flight map run + strip through FlightOptions (M3b) (1ad8d89)
- **gui**: Route Photo map run + strip through PhotoOptions (M3c) (de32239)

### Changed

- **gui**: RunAsync/RunSetupAsync build argv via CommandBuilder (M3a) (6a261c3)
- **gui**: One shared tile-style list for both map modes (M3c) (5035c47)
- **gui**: Total privacy switch + test cleanups from review (M3d) (b347349)

### Fixed

- **flightmap**: Play one flight at a time, with a selector (#327) (#329) (1821045)
- **gui**: A new folder clears the save-map override (M3c) (b722cb7)
- **gui**: A run whose folder was replaced mid-scan stops (M3d) (0462c34)
- **gui**: Clearing the folder clears every save override (M3d) (73e7f9f)
- **gui**: Clearing the folder returns to idle and is inert mid-run (M3d) (0b69f2c)
- **gui**: Close three gaps found in the #328 branch review (42fe4b4)
- **gui**: Correct the ExifTool hint and the reset tooltip (M3d) (ec76676)
- **gui**: The DAT checkbox promised more than --dat-auto delivers (M3d) (00af690)
- **gui**: Warn that ExifTool can't write MKV, and sharpen the launch-point note (M3d) (4fc8c22)
- **gui**: Warn when a redirected map can't reach the originals (M3c) (9ce85f7)

### Documentation

- **gui**: M3b spec — Flight map curated options + Advanced expander (55fa6a4)
- **gui**: Align the M3d spec with the shipped type names (f3dd94f)
- **gui**: Correct the DAT doc comments from re-review (M3d) (77d6d0c)
- **gui**: Correct the M3d spec's DAT claim and flag-order note (705516c)
- **gui**: Correct the reset-path comments from review (M3d) (b962277)
- **gui**: Point the M3d out-of-scope note at the filed issue (#338) (50bede6)
- **gui**: Spec for Embed telemetry curated options (M3d) (1693871)
- **gui**: Spec for Photo map curated options (M3c) (546d968)
- **gui**: Spec for surfacing existing maps on folder pick (#328) (52651c3)
- **gui**: Sync the M3d spec with the shipped panel text (62befc5)
- Auto-generate changelog for v1.26.0 (39a0da8)

### Testing

- **gui**: Opt-in capture of the Embed options panel (M3d) (295f1a1)
- **gui**: Opt-in capture of the Photo map options panel (M3c) (92a765b)
- **gui**: Pin --dat as CLI-only alongside --overwrite (M3d) (2521884)
- **gui**: Pin PhotoMap's fixed flag order with a composite golden (M3c) (66ee3da)
- **gui**: Pin the container list and fix an inherited test name (M3d) (9ab4687)
- **gui**: Pin the fuzz caveat and link-originals bindings (M3c) (3937ddd)
- **gui**: Round-trip both Embed combo boxes into the argv (M3d) (a0f8c95)

### Maintenance

- Keep .claude/ permission settings local-only (a889ffb)

### Other

- **gui**: Distinct copyLink class + harden footerLink tests; correct CommandLine doc (M3a review) (264b64d)
- Prepare version 1.27.0 (ad5d754)


## [1.26.0] - 2026-07-19

### Added

- **gui**: NativeWebView renders the map inline, degrading to a calm note (249c379)
- **gui**: Show-in-folder for the previewed map (4516eac)
- **gui**: WebView package + IMapServer seam for the inline preview (M2 groundwork) (525692a)
- **gui**: Done pane splits into card and inline-map states (62371f5)
- **gui**: Prime the inline map preview after map runs, with calm degradation (7ffd5e0)

### Changed

- **gui**: Pure PSI seam for Reveal so the /select quoting is asserted (a539cf8)

### Fixed

- **gui**: Cancelable preview priming + coverage for photomap/failed-run/exception paths (2556ffb)
- **gui**: Gate WebView attach on the probe — adapter failures surface async, not in the ctor (3d8594e)
- **gui**: Probe for the WebView2 runtime, not just Windows (ac627b2)
- **gui**: Recreated workspace view re-syncs the live preview; test hardening (5558680)
- **gui**: Visibility-asserting screen tests, capped warnings list, review polish (4f534a7)

### Documentation

- **gui**: Inline map preview + WebView2 fallback note (c8075aa)
- Auto-generate changelog for v1.25.0 (412c587)
- Inline the README badges — kramdown-safe, and fixes the case-colliding link targets (f3777bc)

### Testing

- **gui**: Deterministic map-server fakes across the whole suite (6eef53e)
- **gui**: Screenshot matrix covers the inline-preview states (41e8bca)

### Maintenance

- Ignore the local .superpowers/ brainstorm scratch dir (c491117)

### Other

- **gui**: Final-review nits — reset timing, server dispose, cancel test, converter idiom (d61b5af)
- Prepare version 1.26.0 (8160b58)


## [1.25.0] - 2026-07-19

### Added

- **gui**: WorkspaceMode catalogue for the M1 mode strip (26e6610)
- **gui**: Adopt SukiUI theme and resizable workspace window (M1) (9559cef)
- **gui**: Workspace becomes the root page; CLI discovery round-trip (50a97cf)
- **gui**: Workspace run dispatch for the four M1 modes (9a49bac)
- **gui**: Workspace source selection, mode suggestion, CanRun (ad801bc)
- **gui**: Workspace split layout with four preview-pane states (439da49)

### Changed

- **gui**: Extract DoctorReport parser from CheckSetupViewModel (a0c07b7)
🚨 - **gui**: Retire the 3-card pages; workspace covers all four tasks (e0f49d3) **[BREAKING]**
- **gui**: Virtual GoHomeCore seam on FlowViewModel (e570ba2)

### Documentation

- **gui**: AGENTS.md constraints point at the GUI 2.0 spec; dragover style fix + Fluent resource sweep (0a10155)
- GUI 2.0 full-feature workspace design spec (amends #264 design) (2d90490)
- Auto-generate changelog for v1.24.0 (0f4e141)

### Other

- **gui**: Setup verdict + checklist glyphs; docs point at the workspace (2bd04cc)
- Prepare version 1.25.0 (8cc3a6b)


## [1.24.0] - 2026-07-18

### Added

- **flightmap**: Flight playback animation in the HTML viewer (#267) (#320) (8361d57)
- **geo**: Oblique view-frustum camera footprints from gimbal attitude (#265) (#321) (a49dc13)
- **sign**: CDP diagnostics for SimplySign login failures (2b1176b)
- **sign**: Drive the SimplySign login via the WebKit inspector (c6376b2)

### Fixed

- **sign**: Close the two flakes the first production signing run exposed (8ad0c52)
- **sign**: Gate on the authenticated keystore path, not public PKCS#11 objects (6f45bdb)
- **sign**: Retry the whole SimplySign login until the certificate appears (afef944)

### Documentation

- 360° action-cam photo exports already work in photomap (#276 cheap win) (e4fb63d)
- Auto-generate changelog for v1.23.0 (e3067f4)

### Maintenance

- **sign**: Strip the dead WebKit-inspector drive and its diagnostics (c45ebe4)

### Other

- **installer-local**: Find ISCC in per-user + versioned install dirs (decef59)
- Local installer assemble+verify for when CI signing is down (7a05f3f)
- Prepare version 1.24.0 (9586375)


## [1.23.0] - 2026-07-17

### Added

- **gui**: 360° panoramas open in the real viewer from Make a map (#314) (a9a60bc)
- **gui**: CLI discovery screen — a soft landing into the command line (#293) (#316) (4e213a0)
- **maps**: --tile-style option for photomap and flightmap basemaps (#313) (13bdbfd)
- **photomap**: Pano initial view from GPano tags + EXIF attribution line (#312) (6833043)
- **winget**: Manifest set + workflow support for the desktop installer package (#315) (ba9b882)

### Documentation

- Auto-generate changelog for v1.22.0 (752cc63)
- Pre-v1.23.0 release pass (#317) (56395a7)

### CI/CD

- Attest build provenance for the EXE and installer (Sigstore) (#306) (3d263a0)
- Sign Windows binaries with Certum SimplySign (Authenticode) (#308) (00e880a)

### Other

- Prepare version 1.23.0 (4131ffb)


## [1.22.0] - 2026-07-16

### Added

- **gui**: Failure screen shows stderr tail with a Copy-details button (#292) (#303) (85716a2)
- **gui**: Home-screen background image + headless screenshot capture (#294) (7990581)
- **gui**: Live per-file progress and warning surfacing on the Done screen (#292) (#304) (d9374a9)
- **gui**: Visual polish round 1 — step layout, spacing, drop-zone affordance (#292) (#301) (1f4e40c)
- **photomap**: --popup-fields controls what EXIF info the map displays (#298) (dad2276)

### Fixed

- **photomap**: Touch-friendly pins — no hover tooltips, larger tap targets (#297) (0575425)

### Documentation

- Auto-generate changelog for v1.21.0 (6320289)
- Untrack CLAUDE.md; add AGENTS.md (contributor/agent guide) and HELP.md (AI priming doc for users) (#299) (452ee9d)

### Maintenance

- Remove orphaned scripts, refresh CI baseline, deprecate the ui command (#300) (70a4a10)

### Other

- Prepare version 1.22.0 (f080c84)


## [1.21.0] - 2026-07-15

### Added

- **gui**: Avalonia skeleton with home screen and headless tests (#264 stage 3a) (#286) (aa85e3b)
- **gui**: CLI runner parsing the --progress jsonl contract (#264 stage 3b) (#287) (88ad07d)
- **gui**: Make a map flow wired to the CLI runner (#264 stage 3c) (#288) (03ed164)
- **gui**: Embed-telemetry and check-my-setup flows (#264 stage 3d) (#289) (09a9ed3)
- **gui**: Real app icon replacing the Avalonia placeholder (#264) (#291) (f0596dd)
- **installer**: One Windows installer for GUI + CLI + bundled tools (#264 stage 3e) (#290) (e91adf0)
- **logging**: Route all logs to stderr unconditionally (#285) (35c60f9)
- **photomap**: Distinct marker colors and toggles per media type (#284) (db2ced0)

### Documentation

- Auto-generate changelog for v1.20.0 (189fc2b)

### CI/CD

- **installer**: Absolute ISCC output dir (relative /O resolves against the .iss) (14d1041)
- **installer**: Bump upload-artifact v4 -> v7 (Node 20 deprecation warning) (da1710d)

### Other

- Prepare version 1.21.0 (6a15c89)


## [1.20.0] - 2026-07-15

### Added

- **cli**: --progress jsonl machine-readable progress contract (#264 stage 2) (#281) (fa378d6)
- **cli**: Drag a folder onto dji-embed to open its maps (#264 stage 1) (#280) (7a72bcc)

### Documentation

- Auto-generate changelog for v1.19.0 (a4bdd0c)

### Other

- Prepare version 1.20.0 (f3a655c)


## [1.19.0] - 2026-07-14

### Added

- **doctor**: Opt-in online update check with environment-aware upgrade hints (#279) (13e561e)
- **photomap**: Thumbnail preview on marker hover (#278) (1e07356)

### Documentation

- Auto-generate changelog for v1.18.0 (791134c)
- Desktop GUI design spec (issue #264 stage 3) (43e92aa)
- Troubleshoot pip upgrade hitting the wrong Python (ab27df6)

### Other

- Prepare version 1.19.0 (c3dbd52)


## [1.18.0] - 2026-07-14

### Added

- **photomap**: --serve local map server; clear error for file:// pano viewing (#275) (3fea23f)
- **photomap**: 360° panorama viewer and --redact fuzz (#272) (90c92c0)

### Documentation

- Auto-generate changelog for v1.17.0 (418311f)

### Other

- Prepare version 1.18.0 (179aaa2)


## [1.17.0] - 2026-07-12

### Added

- **photomap**: Link map pins to original photos (#269) (6107ead)

### Fixed

- **bootstrap**: FFmpeg download no longer hangs — GitHub mirror, progress, stall timeouts (#270) (07a33f8)

### Documentation

- **roadmap**: Mapping follow-ups now tracked as issues #265-#268; DAT not needed for oblique footprints (ef63813)
- Auto-generate changelog for v1.16.1 (1713c9e)

### Other

- Prepare version 1.17.0 (bba6c45)


## [1.16.1] - 2026-07-10

### Fixed

- **flightmap**: Popup accuracy, 1 Hz display thinning, truncated-block guard (#263) (018b2c0)

### Documentation

- Auto-generate changelog for v1.16.0 (075e322)

### Other

- Prepare version 1.16.1 (647f341)


## [1.16.0] - 2026-07-10

### Added

- **flightmap**: Combined map of every flight in a folder of SRT logs (#262) (724fdc7)

### Documentation

- Auto-generate changelog for v1.15.0 (55922a3)

### Other

- Prepare version 1.16.0 (038a3b9)


## [1.15.0] - 2026-07-08

### Added

- **convert**: Redact the per-frame track in gpx/csv exports (#255) (5d85826)
- **deps**: Cross-platform, version-aware ExifTool provisioning (#254) (e518b84)

### Fixed

- **cli**: Accept a directory for convert -o, writing <stem>.<ext> into it (#260) (32798a1)
- **convert**: Clamp estimate_utc_offset to plausible timezones and warn on failure (#261) (8c7c654)
- **convert**: Exclude pre-GPS-lock (0,0) frames from GPX tracks (#258) (41da1b4)

### Documentation

- Add winget install instructions and badge (now live on winget) (89a69e8)
- Auto-generate changelog for v1.14.0 (7f37fba)

### Other

- Prepare version 1.15.0 (6fd5f65)


## [1.14.0] - 2026-07-06

### Added

- **photomap**: #245 follow-ups — recursive names, clampToGround, DNG previews + Windows CI (#250) (45f3e46)

### Fixed

- **embed**: Loosen --audio-sidecar duration-mismatch tolerance (#251) (fbdec3b)

### Documentation

- Auto-generate changelog for v1.13.0 (0fd2fc9)

### Other

- Prepare version 1.14.0 (1527c40)


## [1.13.0] - 2026-07-06

### Added

- **embed**: --audio-sidecar to mux Neo 2's separate .m4a audio (#247) (05c94c4)

### Documentation

- Auto-generate changelog for v1.12.0 (f0e7361)
- Replace stale model table with pointer to the canonical list (620b289)

### Other

- Prepare version 1.13.0 (0ec77aa)


## [1.12.0] - 2026-07-05

### Added

- **cli**: Photomap — map still-photo locations to HTML/KML/GeoJSON (#244) (b085a63)

### Fixed

- **winget**: Submit a staged manifest directory, not file args (4dd7fe9)

### Documentation

- Auto-generate changelog for v1.11.0 (4bea54b)
- Sync documentation with v1.11.0 reality (+ version-stamp auto-sync) (#240) (0a75ff2)

### CI/CD

- Bump actions/checkout from 6 to 7 in the actions group (#241) (b2b8b85)

### Maintenance

- **deps**: Bump the production-deps group with 5 updates (#242) (5049593)
- **winget**: Bump manifests to schema 1.12.0; drop invalid InstallModes (#239) (974f001)
- **winget**: Fix manifests + flow for first-time submission (#238) (463eca9)

### Other

- Prepare version 1.12.0 (47c9e72)


## [1.11.0] - 2026-06-21

### Added

- Opt-in HOME-point (launch location) extraction (#237) (2fea995)

### Documentation

- Auto-generate changelog for v1.10.0 (7797746)

### Other

- Prepare version 1.11.0 (c0ce4bb)


## [1.10.0] - 2026-06-20

### Added

- ExifTool-backed MP4 timed-metadata extractor for sidecar-less footage (#206) (#236) (4e5bd00)

### Documentation

- **readme**: Document v1.9.0 Map tab and footprint flags (e40e27c)
- Auto-generate changelog for v1.9.0 (1215392)

### Other

- Prepare version 1.10.0 (17da414)


## [1.9.0] - 2026-06-20

### Added

- **geo**: Camera-footprint polygons for GeoJSON/KML export (#215) (#233) (29cb2c4)
- **ui**: Interactive flight-path map panel in the web UI (#222) (#234) (18280b6)

### Documentation

🚨 - **geo**: Fix spec README link breaking mkdocs --strict (6b5c363) **[BREAKING]**
- Auto-generate changelog for v1.8.0 (ff15bdd)

### CI/CD

- **release**: Fix PowerShell parser error in EXE wheel-download retry (1d8a548)

### Other

- Prepare version 1.9.0 (ef75aa8)


## [1.8.0] - 2026-06-13

### Added

- **geo**: CoT (Cursor-on-Target) export (#217) (#232) (68c2182)
- **geo**: Sun-position (shadow) check for footage verification (#231) (98ad849)

### Documentation

- Auto-generate changelog for v1.7.0 (53d46aa)

### CI/CD

- **release**: Retry PyPI wheel download to ride out simple-index lag (e768b4f)

### Maintenance

- **deps**: Bump the production-deps group across 1 directory with 5 updates (#226) (d7d5138)
- **deps**: Sync uv.lock with hatchling 1.30.1 (41469da)
- **deps-dev**: Bump hatchling from 1.29.0 to 1.30.1 in the development-deps group (#227) (4513f8c)


## [1.7.0] - 2026-06-06

### Added

- **geo**: Standalone HTML flight-path viewer (Phase 2, #221) (#228) (1d2e17e)

### Documentation

- **housekeeping**: Log 2026-06 file sweep, refresh to v1.6.0 (25f6f22)
- **roadmap**: Note gui/ Tk skeleton removed in cleanup pass (7601826)
- Auto-generate changelog for v1.6.0 (9c45b6c)
🚨 - Fix broken README link breaking strict mkdocs build (474976e) **[BREAKING]**

### Maintenance

- **repo**: Prune stale artifacts and untrack local-only plans (832bbf1)

### Other

- Prepare version 1.7.0 (ddac3e9)


## [1.6.0] - 2026-06-05

### Added

- **geo**: GeoJSON + KML track export (Phase 1, #215) (#223) (90bf00a)
- **samples**: Formalize DJI Air 3S support (#220) (f23f46f)

### Documentation

- **release**: Correct winget submission as a manual step (347c2f2)
- **research**: Add 2026-05-20 ChatGPT + Gemini DJI telemetry reports (#225) (bc51691)
- Auto-generate changelog for v1.5.1 (5a42633)
- Refresh version stamps to v1.5.1 and mark mapping Phase 1 shipped (167a368)

### Maintenance

- **deps**: Bump urllib3, idna, pymdown-extensions for security advisories (155068b)
- **deps**: Regenerate uv.lock and switch Dependabot to uv ecosystem (53f8467)
- Ignore Windows .lnk shortcuts (cf89206)

### Other

- Prepare version 1.6.0 (220d537)


## [1.5.1] - 2026-06-03

### Added

- **samples**: Formalize DJI Neo 2 support (950e303)

### Fixed

- **parser**: Ignore pre-GPS-lock 0,0 frames in geotagging (2469d9b)

### Documentation

- Auto-generate changelog for v1.5.0 (345d754)
- State intended use & scope (transparency/verification focus) (e6b6856)

### Maintenance

- **deps-dev**: Bump the development-deps group with 4 updates (#219) (8fa7831)

### Other

- Prepare version 1.5.1 (8000cd4)


## [1.5.0] - 2026-05-30

### Added

- **embedder**: Add --container mkv to preserve djmd/dbgi data streams (6c4d512)
- **gpx**: UTC timestamps with timezone auto-detection (11a3419)
- **parser**: Capture FrameCnt counter and BAROMETER value (dfaf124)

### Fixed

- **gpx**: Annotate gps_points for mypy (482f746)

### Documentation

- Auto-generate changelog for v1.4.0 (d8765b2)

### Maintenance

- **release**: Bump version to 1.5.0 (122f813)


## [1.4.0] - 2026-05-30

### Added

- **parser**: Add Avata 360 + Mini 5 Pro support (b121b76)

### Fixed

- **changelog**: Skip the tag being published when finding the previous one (e16d8e9)

### Documentation

- **changelog**: Backfill v1.1.1 through v1.3.1 release notes (5edd48a)
- **spec**: Design for Avata 360 + Mini 5 Pro support (f79e24e)

### Maintenance

- **release**: Bump version to 1.4.0 (71b9ecb)


## [1.3.1] - 2026-05-17

Regression-fix release for v1.3.0.

### Fixed

- **embed**: Skip untaggable DJI data streams and switch validator from file-size to ffprobe duration check (#198). The v1.3.0 `-map 0 -map 1` change exposed an ffmpeg limitation on real Air 3S / Neo 2 footage — the proprietary `djmd` / `dbgi` data streams have valid FOURCC tags in the source but resolve to `codec=none`, which the MP4 muxer refuses to write. v1.3.1 keeps every video/audio stream plus the SRT, drops the unwritable data tracks, and validates output by comparing media durations.

### Documentation

- Invite sample SRT submissions for new model support (af67846)

### Acknowledgements

- Thanks to **David** for contributing Air 3S sample footage that exposed the data-stream issue while testing v1.3.0 end-to-end.

### Known follow-ups

- [#197](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/197) — preserving the dropped `djmd` / `dbgi` streams (likely via opt-in MKV output).

## [1.3.0] - 2026-05-16

### Added

- **parser**: M300 legacy-with-unit and P4 RTK compact SRT formats (#190)
- **chore**: `.gitattributes` to enforce LF line endings repo-wide (#194), preventing CRLF drift on Windows clones

### Fixed

- **embed**: Preserve all input streams with `-map 0 -map 1` (#193). Without explicit `-map`, ffmpeg silently picks one stream per type and drops the rest — losing proxy / data tracks on newer DJI models (Neo 2, Air 3S). Surfaced via [discussion #192](https://github.com/CallMarcus/dji-drone-metadata-embedder/discussions/192).
- **docs**: Exclude archival research dir from mkdocs strict build (#186)

### Documentation

- Model survey, raw research reports, and comparator analysis (#184)
- Deep-research brief for DJI model survey (#182)
- Roadmap and CI baseline refreshed against open issues (#183)
- Archive Reddit / MavicPilots sample-request post drafts (#191)
- Demote winget from install options until manifest is published (66414b1)

### CI

- Auto-create GitHub release from the EXE workflow, removing the manual "Draft release" step (#177)
- Stop auto-firing the winget workflow until [#175](https://github.com/CallMarcus/dji-drone-metadata-embedder/issues/175) is resolved (c97314f)
- Add Dependabot configuration (d23919c)
- Group GitHub Actions bumps via Dependabot (#180)

### Maintenance

- Dependabot dev-deps bumps (#181, #187) and aligned pre-commit pins (#185, #189)

### Acknowledgements

- Thanks to **Steve** for the original Neo 2 bug report on [discussion #192](https://github.com/CallMarcus/dji-drone-metadata-embedder/discussions/192) that drove #193.

## [1.2.0] - 2026-04-19

### Added

- **ui**: New `dji-embed ui` web UI built on Flask, with tabs for Embed, Check, Validate, Convert, and Doctor; SSE-based job progress; PWA manifest, service worker, and icons (#164 family — d9d0a7e, 59c1680, fa7c6c6, 0af4103, ce00e10, 4b58714, 517ba66)
- **embed**: `--overwrite` flag to embed metadata in place (#163, 2975718)
- **embed**: Atomic write + interruption-safe fallback — output is only written to the final path after validation passes (#162, 02d5dd9)

### Changed

- **deps**: Migrate from `pip` + `requirements.lock` to `uv` with `pyproject.toml` extras (#164)

### Fixed

- **embed**: Place `.tmp` before the file extension so ffmpeg picks the correct output muxer (b153202)
- **validator**: Parse real SRT timestamps in speed calculation instead of assuming a fixed frame rate (c1d89a1)
- **ui**: Drop unused json import and narrow job types for mypy (f97fe57)
- **ci**: Restore green baseline for lint, types, and tests (57808c7)

### Documentation

- Document `dji-embed ui` and the `[ui]` extra (61b253e)
- Fold FAQ and metadata-checker into existing docs; add UI to installation and decision table (b220007)
- Replace `agents.md` with Claude Code-specific `CLAUDE.md` (999bc67)
- Add PR description template for housekeeping changes (a9fb2a8)
- Comprehensive repository housekeeping analysis + cleanup scripts (62d48ec)

### Maintenance

- Remove unnecessary development scripts from root directory (871d9bf)

## [1.1.2] - 2025-08-14

### Fixed

- **build**: Remove invalid syntax line from `build_exe.py` that was blocking the Windows EXE build (1862e06)

## [1.1.1] - 2025-08-14

### Added

- **ci**: Auto-changelog generation from conventional commits (6e84081)
- **winget**: Manifest sync from `pyproject.toml` via `sync_version.py` (296f3f8)
- Public tiny sample MP4 / SRT fixtures for testing (3c1604d)
- Manual trigger to the Windows EXE build workflow (a2885dd)

### Fixed

- **build**: Simplify `build_exe.py` output and resolve Windows EXE encoding (2833e54, 6094088, 0465663)
- **bootstrap**: Update ExifTool URL and replace deprecated wizard command (4f13d31)
- **winget**: Submission-workflow chain — correct secret name, `wingetcreate` install method, manifest preparation, manual triggers, and README exclusion (30fe79d, 5597f79, d484ed1, fd2c713, 4778204)

### Documentation

- Decision table for user guidance (#144)
- End-to-end recipes for common workflows (#145)
- Enhanced troubleshooting guide with comprehensive solutions (3af8471)
- Update root documents to reflect production-ready status (eae30c6)

## [1.1.0] - 2025-01-13

### Added - M3 Parser Hardening & CLI UX
- Golden fixtures for comprehensive testing across 4 DJI model families (Issue #137)
  - Mini 3/4 Pro square bracket format
  - Air 3 HTML-formatted SRT with extended telemetry
  - Avata 2 legacy GPS format with BAROMETER data
  - Mavic 3 Enterprise format with RTK and extended data
- Lenient parser mode with structured warnings for malformed SRT files (Issue #138)
- Unit normalization and sanity checks for altitude/speed validation (Issue #139)
- CLI time-offset and resample strategy options for SRT↔MP4 alignment (Issue #140)
- CLI validate command with comprehensive drift analysis reports (Issue #141)
- Professional CLI structure with subcommands (embed, validate, export, probe, doctor) (Issue #142)
- Consistent exit codes across all CLI commands for automation (Issue #142)
- JSON logging option (--log-json) for machine-readable warnings/errors (Issue #143)

### Added - M2 CI/Build Reliability
- CI test matrix for Windows + Linux across Python 3.10-3.12 (Issue #133)
- Comprehensive smoke tests for CLI commands after package build (Issue #134)
- Enhanced --version command showing FFmpeg/ExifTool versions (Issue #135)
- requirements.lock file for reproducible builds across environments (Issue #136)
- Documentation for requirements lock policy and external tool versions

### Fixed
- YAML formatting in CI workflows and pre-commit configuration
- Updated CLI documentation to reflect current command structure
- Cross-platform pip caching in GitHub Actions workflows
- Ruff validation errors including unused imports and boolean comparisons
- Duplicate function definitions and naming conflicts

### Changed  
- Restructured CLI from flat commands to professional subcommand hierarchy
- Standardized quote usage in YAML files for consistency
- Enhanced pre-commit hooks with proper arguments and dependencies
- Improved README with comprehensive CLI reference and troubleshooting
- Updated all examples to use correct subcommand syntax
- CI now uses exact locked dependency versions for consistency
- Updated agents.md to align with GitHub Issues and Milestones

### Documentation
- Added complete CLI reference section with all commands and options
- Enhanced troubleshooting guide with common issues and solutions
- Updated installation instructions and command examples
- Fixed outdated command syntax throughout documentation
- Added external tool version specifications and compatibility matrix

## [1.0.7] - 2025-07-24

### Removed
- Winget packaging workflow and manifests

## [1.0.6] - 2025-07-23

### Fixed
- ExifTool extraction now copies bundled libraries correctly
- `dji-embed embed` processes all videos instead of stopping early

## [1.0.5] - 2025-07-22

### Fixed
- Bootstrap script now handles pre-release versions properly
- Pre-release tags (like `1.0.4-test1`) install from GitHub instead of PyPI
- Better error messages when version format issues occur
- Fallback to stable version if pre-release installation fails

### Added
- Support for installing directly from GitHub tags in bootstrap script
- Improved version detection and handling in Windows installer

## [1.0.4] - 2025-07-20

### Changed
- Tools and diagnostic scripts moved to the `tools` directory for clarity
- Build and packaging steps cleaned up to produce reproducible releases
- Documentation now notes the project is unstable while testing continues

### Added
- First signed package published to PyPI

### Removed
- Winget packaging postponed until the build is confirmed stable

## [1.0.3] - 2025-07-18

### Fixed
- Release workflow repaired for PyPI publishing
- Updated bootstrap installer fallback version

## [1.0.2] - 2025-07-17

### Added
- PowerShell bootstrap script for one-click setup on Windows
- Winget package `CallMarcus.DJI-Embed` with bundled dependencies
- Release workflow builds a signed `dji-embed.exe` via PyInstaller
- CI smoke test validates the bootstrap installer

### Changed
- README and docs reorganised for novice Windows users

### Fixed
- Reliable winget publish workflow

## [1.0.1] - 2025-07-16

### Fixed
- Packaging now includes the `src` package so the CLI works when installed from a wheel

## [1.0.0] - 2025-07-16

### Added
- Initial release
- Support for DJI Mini 3 Pro SRT format
- Batch processing of MP4/SRT file pairs
- GPS metadata embedding using FFmpeg
- Optional ExifTool support for additional metadata
- Telemetry export to JSON format
- GPX track export functionality
- CSV telemetry export
- Automatic dependency checking
- Cross-platform support (Windows, macOS, Linux)
- Batch CSV conversion via `telemetry_converter.py csv --batch`
- Metadata presence checker via `metadata_check.py`
- Support for HTML-based SRT logs with extended camera info
- Pytest test suite for parsing and FFmpeg command generation
- Optional DAT flight log merging and parser
- GitHub Action to publish signed wheels to PyPI on semver tags
- Release documentation in `docs/RELEASE.md`
- Dockerfile providing FFmpeg and ExifTool for container use

### Changed
- Improved metadata checker output with clearer status icons
- Improved MP4 deduplication when scanning directories
- Clarified Windows `PATH` instructions
- Documented using `py` when `python` is unavailable
- Minor documentation improvements
- Switched to Rich-based logging with verbose/quiet modes

### Supported Formats
- DJI Mini 3 Pro: `[latitude: xx.xxx] [longitude: xx.xxx]` format
- Legacy format: `GPS(lat,lon,alt)` format
- Camera settings extraction (ISO, shutter speed, f-number)
- Altitude data (relative and absolute)

### Features
- No video re-encoding (fast processing)
- Preserves original video quality
- Embeds SRT as subtitle track
- Creates JSON summaries with flight statistics
- Handles case-insensitive file extensions
- Progress feedback during batch processing

