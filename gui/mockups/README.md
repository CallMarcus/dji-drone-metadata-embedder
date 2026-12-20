# Desktop app redesign mockups

Static mockups of a proposed layout for the desktop app: source and mode move
into a top bar, the left column holds only the current mode's options with the
action button pinned at its foot, and the right pane follows the job (drop
zone, draft preview, folder summary, live progress, result). Discussion and
open questions live in the GitHub issue that links here.

The screens are real Avalonia views using the app's own theme (SukiUI), not
drawings, rendered headless at the app's default window size of 1140×720.
They contain no logic: every value on screen is hard-coded.

| Screen | What it shows |
| --- | --- |
| `1-idle` | Nothing picked yet: the right pane is the drop zone, recents are cards |
| `2-flight-map-preview` | Folder picked: a draft flight map appears before anything is saved |
| `3-photo-map-advanced` | Worst case for length: only the options scroll, Save stays visible |
| `4-embed-folder-summary` | Non-map modes show what's in the folder and what will happen to each file |
| `5-embed-running` | The same table updates per file; options and tabs are locked |
| `6-tools-chip-open` | Setup becomes a status chip; it only asks for attention when a tool is missing |
| `7-convert` | Each flight and the file it will save as |
| `8-verify` | Read-only, so it runs on pick; drift explained in plain words |
| `9-360-views-editor` | The panorama editor hosted in the pane instead of the browser |
| `10-flight-map-saved` | Saved state: green tag, Show in folder, button rests until an option changes |
| `11-embed-done` | Results in place, with a link on to the next step |
| `12-embed-partial-failure` | Only the failed row is red; plain-language reason, raw output behind a fold |

## Re-rendering

```bash
dotnet test gui/mockups/Mockups.csproj
```

PNGs are written to `png/` beside this file (set `MOCKUP_DIR` to write them
elsewhere). The project is deliberately not part of `DjiEmbed.Gui.sln`, so CI
never builds or runs it.

## Where the pictures come from

All data is synthetic or an existing repo fixture. The flight map in
`Assets/demo-flight.png` is real `dji-embed flightmap` output from made-up
flight logs drawn around a public landmark; the photo map is `dji-embed
photomap` over `samples/photos`; the 360° editor is the real `dji-embed
panoedit` page showing a generated panorama. File names, folder names and
sizes in the tables are invented.
