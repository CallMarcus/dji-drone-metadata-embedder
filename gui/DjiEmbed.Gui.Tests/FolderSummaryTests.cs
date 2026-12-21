using DjiEmbed.Gui.Services;
using DjiEmbed.Gui.ViewModels;

namespace DjiEmbed.Gui.Tests;

public class FolderSummaryTests
{
    private static readonly SummaryOptions Flat =
        new(FlightRecursive: false, PhotoRecursive: false, VerifySubAction.Check);

    private static readonly SummaryOptions Deep =
        new(FlightRecursive: true, PhotoRecursive: true, VerifySubAction.Check);

    /// <summary>A scanned file without touching disk: kind from the same
    /// classifier the scan uses, top level unless the name has a folder.</summary>
    private static FolderFile F(string relative, string? log = null, long size = 1024,
        bool processed = false)
    {
        var ext = Path.GetExtension(relative).ToLowerInvariant();
        var kind = FolderInspector.KindOf(ext)
                   ?? throw new ArgumentException($"no kind for {ext}");
        var topLevel = !relative.Contains('/') && !processed;
        return new FolderFile(
            "/footage/" + relative, relative, kind, ext, size,
            new DateTime(2026, 6, 14, 0, 0, 0, DateTimeKind.Utc),
            topLevel, processed, log);
    }

    private static string[] Names(FolderSummaryView v) =>
        v.Rows.Select(r => r.Name).ToArray();

    [Fact]
    public void Flight_map_lists_logs_and_videos_without_a_log()
    {
        var v = FolderSummary.Project(
            [F("A.SRT"), F("A.MP4", log: ".srt"), F("B.MP4"), F("C.ass"), F("P.JPG")],
            WorkspaceModeKind.FlightMap, Flat);
        Assert.Equal("What goes on the map", v.Heading);
        Assert.Equal(("Source", "Telemetry", ""), (v.NameHeader, v.InfoHeader, v.PillHeader));
        Assert.Equal(["A.SRT", "B.MP4", "C.ass"], Names(v));
        var log = v.Rows[0];
        Assert.Equal(".SRT log", log.Info);
        Assert.Equal(new SummaryPill("Will map", PillTone.Will), log.Pill);
        Assert.Equal("/footage/A.SRT", log.Tooltip);
        Assert.Equal("Read from the video", v.Rows[1].Info);
        Assert.Equal(new SummaryPill("Checked at run", PillTone.Neutral), v.Rows[1].Pill);
        Assert.Equal(".ass log", v.Rows[2].Info);
        Assert.Equal("2 flight logs · 1 video to check", v.CountLine);
        Assert.Equal(
            "Videos without a flight log are read for telemetry inside them; any without it are left off the map.",
            v.Footnote);
        Assert.Null(v.Message);
    }

    [Fact]
    public void Flight_recursive_off_hides_subfolder_logs_and_says_how_many()
    {
        var v = FolderSummary.Project(
            [F("A.SRT"), F("day2/B.SRT"), F("day2/C.SRT")],
            WorkspaceModeKind.FlightMap, Flat);
        Assert.Equal(["A.SRT"], Names(v));
        Assert.EndsWith(
            "\n2 more in subfolders. Turn on Include subfolders to map them.",
            v.Footnote);
    }

    [Fact]
    public void Flight_recursive_on_lists_them()
    {
        var v = FolderSummary.Project(
            [F("A.SRT"), F("day2/B.SRT")], WorkspaceModeKind.FlightMap, Deep);
        Assert.Equal(["A.SRT", "day2/B.SRT"], Names(v));
        Assert.DoesNotContain("subfolders", v.Footnote);
    }

    [Fact]
    public void Photo_map_lists_photos_with_their_type()
    {
        var v = FolderSummary.Project(
            [F("a.jpg"), F("b.JPEG"), F("c.dng"), F("d.heic"), F("e.heif"), F("A.SRT"),
             F("sub/f.jpg")],
            WorkspaceModeKind.PhotoMap, Flat);
        Assert.Equal("Photos on the map", v.Heading);
        Assert.Equal(("Photo", "Type"), (v.NameHeader, v.InfoHeader));
        Assert.Null(v.PillHeader);
        Assert.Equal(["JPEG", "JPEG", "DNG", "HEIC", "HEIC"], v.Rows.Select(r => r.Info));
        Assert.All(v.Rows, r => Assert.Null(r.Pill));
        Assert.Equal("5 photos", v.CountLine);
        Assert.StartsWith(
            "Photos without a GPS position are left off; the finished map says how many.",
            v.Footnote);
        Assert.EndsWith("\n1 more in subfolders. Turn on Include subfolders to map them.",
            v.Footnote);
    }

    [Fact]
    public void Embed_marks_what_will_be_embedded_and_what_is_skipped()
    {
        var v = FolderSummary.Project(
            [F("A.MP4", log: ".srt"), F("B.MP4", log: ".ass"), F("C.MP4"), F("A.SRT")],
            WorkspaceModeKind.Embed, Flat);
        Assert.Equal("What's in this folder", v.Heading);
        Assert.Equal(("Video", "Flight log", "What happens"),
            (v.NameHeader, v.InfoHeader, v.PillHeader));
        Assert.Equal(["A.MP4", "B.MP4", "C.MP4"], Names(v));
        Assert.Equal([".SRT found", ".ass found", "none"], v.Rows.Select(r => r.Info));
        Assert.Equal(new SummaryPill("Will embed", PillTone.Will), v.Rows[0].Pill);
        Assert.Equal(new SummaryPill("Skipped: no log", PillTone.Skipped), v.Rows[2].Pill);
        Assert.Equal("3 videos · 2 with flight logs · 1 skipped", v.CountLine);
        Assert.Equal(
            "Copies go to processed\\ beside the originals; nothing is changed in place. Videos without a log may still carry telemetry inside; Flight map reads it.",
            v.Footnote);
    }

    [Fact]
    public void Embed_skips_mov_files()
    {
        var v = FolderSummary.Project(
            [F("A.MOV", log: ".srt"), F("B.osv"), F("C.lrf", log: ".srt")],
            WorkspaceModeKind.Embed, Flat);
        Assert.Equal(["B.osv", "C.lrf"], Names(v));
    }

    [Fact]
    public void Embed_count_line_omits_zero_parts()
    {
        var v = FolderSummary.Project(
            [F("A.MP4", log: ".srt")], WorkspaceModeKind.Embed, Flat);
        Assert.Equal("1 video · 1 with flight logs", v.CountLine);
    }

    [Fact]
    public void Convert_lists_paired_videos_too()
    {
        var v = FolderSummary.Project(
            [F("A.SRT"), F("A.MP4", log: ".srt"), F("sub/B.SRT")],
            WorkspaceModeKind.Convert, Flat);
        Assert.Equal("What will be converted", v.Heading);
        Assert.Equal(["A.MP4", "A.SRT"], Names(v));
        Assert.Equal(new SummaryPill("Will convert", PillTone.Will), v.Rows[1].Pill);
        Assert.Equal(new SummaryPill("Checked at run", PillTone.Neutral), v.Rows[0].Pill);
        Assert.Equal("1 flight log · 1 video", v.CountLine);
        Assert.Equal("Each file is saved beside its source.", v.Footnote);
    }

    [Fact]
    public void Convert_drops_same_stem_lrv_proxy()
    {
        var v = FolderSummary.Project(
            [F("GX010042.MP4"), F("GX010042.LRV"), F("GL020042.LRV")],
            WorkspaceModeKind.Convert, Flat);
        // A lone proxy stays: it carries the track the missing clip had.
        Assert.Equal(["GL020042.LRV", "GX010042.MP4"], Names(v));
    }

    [Fact]
    public void Check_lists_top_level_videos_and_photos()
    {
        var v = FolderSummary.Project(
            [F("A.MP4"), F("b.jpg"), F("A.SRT"), F("sub/c.jpg")],
            WorkspaceModeKind.Verify, Flat);
        Assert.Equal("What gets checked", v.Heading);
        Assert.Equal(("File", "Type"), (v.NameHeader, v.InfoHeader));
        Assert.Null(v.PillHeader);
        Assert.Equal(["A.MP4", "b.jpg"], Names(v));
        Assert.Equal(["Video", "Photo"], v.Rows.Select(r => r.Info));
        Assert.Equal("2 files", v.CountLine);
        Assert.Null(v.Footnote);
    }

    [Fact]
    public void Check_leaves_out_heic()
    {
        var v = FolderSummary.Project(
            [F("a.heic"), F("b.jpg")], WorkspaceModeKind.Verify, Flat);
        Assert.Equal(["b.jpg"], Names(v));
    }

    [Fact]
    public void Validate_ignores_ass_logs()
    {
        var opts = Flat with { VerifySubAction = VerifySubAction.Validate };
        var v = FolderSummary.Project(
            [F("A.MP4", log: ".srt"), F("B.MOV", log: ".ass"), F("c.jpg")],
            WorkspaceModeKind.Verify, opts);
        Assert.Equal(("Video", "Flight log"), (v.NameHeader, v.InfoHeader));
        Assert.Equal(["A.MP4", "B.MOV"], Names(v));
        Assert.Equal([".SRT found", "none"], v.Rows.Select(r => r.Info));
        Assert.Equal("2 videos · 1 with .SRT logs", v.CountLine);
        Assert.Equal("Videos without a .SRT are listed as issues in the report.", v.Footnote);
    }

    [Fact]
    public void Pano_edit_shows_a_message_not_a_table()
    {
        var v = FolderSummary.Project(
            [F("a.jpg"), F("b.jpg"), F("sub/c.jpg")], WorkspaceModeKind.PanoEdit, Flat);
        Assert.Equal("360° views", v.Heading);
        Assert.Empty(v.Rows);
        Assert.Equal(
            "2 photos at the top level. The editor finds the 360° panoramas among them.",
            v.Message);
    }

    [Theory]
    [InlineData(WorkspaceModeKind.FlightMap)]
    [InlineData(WorkspaceModeKind.PhotoMap)]
    [InlineData(WorkspaceModeKind.Embed)]
    [InlineData(WorkspaceModeKind.Convert)]
    [InlineData(WorkspaceModeKind.Verify)]
    public void Processed_copies_never_appear(WorkspaceModeKind mode)
    {
        var v = FolderSummary.Project(
            [F("processed/A_metadata.mp4", processed: true), F("x.jpg"), F("A.SRT")],
            mode, Deep);
        Assert.DoesNotContain(v.Rows, r => r.Name.StartsWith("processed"));
    }

    [Fact]
    public void Empty_projection_names_what_the_folder_has()
    {
        var v = FolderSummary.Project(
            [F("a.jpg"), F("b.jpg")], WorkspaceModeKind.Embed, Flat);
        Assert.Empty(v.Rows);
        Assert.Equal("Nothing in this folder for Embed telemetry. It has 2 photos.", v.Message);
    }

    [Fact]
    public void Empty_folder_message()
    {
        var v = FolderSummary.Project([], WorkspaceModeKind.FlightMap, Flat);
        Assert.Equal(
            "No footage found in this folder. The app reads photos (JPG, DNG, HEIC), drone videos and .SRT flight logs.",
            v.Message);
    }

    [Fact]
    public void ForFile_shows_one_row_without_filters()
    {
        var srt = FolderSummary.ForFile(F("A.SRT"), WorkspaceModeKind.Verify);
        Assert.Equal("What gets checked", srt.Heading);
        Assert.Equal(("File", "Type"), (srt.NameHeader, srt.InfoHeader));
        Assert.Equal(["A.SRT"], Names(srt));
        Assert.Equal(".SRT log", srt.Rows[0].Info);
        Assert.Null(srt.Rows[0].Pill);
        Assert.Equal("1 file", srt.CountLine);
        Assert.Null(srt.Footnote);

        var heic = FolderSummary.ForFile(F("d.heic"), WorkspaceModeKind.Verify);
        Assert.Equal(["d.heic"], Names(heic));

        var convert = FolderSummary.ForFile(F("B.MP4"), WorkspaceModeKind.Convert);
        Assert.Equal("What will be converted", convert.Heading);
        Assert.Equal(("Source", "Telemetry"), (convert.NameHeader, convert.InfoHeader));
        Assert.Equal("Read from the video", convert.Rows[0].Info);
    }

    [Fact]
    public void ChipCounts_omits_zero_parts()
    {
        Assert.Equal("3 flight logs · 12 photos · 5 videos", FolderSummary.ChipCounts(
            [.. Enumerable.Range(0, 3).Select(i => F($"{i}.SRT")),
             .. Enumerable.Range(0, 12).Select(i => F($"{i}.jpg")),
             .. Enumerable.Range(0, 4).Select(i => F($"{i}.MP4")),
             F("x.osv"),
             F("processed/0_metadata.mp4", processed: true)]));
        Assert.Equal("1 photo", FolderSummary.ChipCounts([F("sub/a.jpg")]));
        Assert.Equal("No footage found", FolderSummary.ChipCounts([]));
    }

    [Theory]
    [InlineData(0L, "0 KB")]
    [InlineData(1500L, "2 KB")]
    [InlineData(3_328_599L, "3.2 MB")]
    [InlineData(3_328_599_000L, "3.1 GB")]
    public void FormatSize(long bytes, string expected) =>
        Assert.Equal(expected, FolderSummary.FormatSize(bytes));

    // ---- final-review fixes ----

    [Fact]
    public void Flight_map_drops_gopro_proxies_like_the_cli()
    {
        // drop_proxy_duplicates: GL<6 digits> beside GH/GX/GS, or same stem.
        var v = FolderSummary.Project(
            [F("GX010042.MP4"), F("GL010042.LRV"), F("GOPR0001.MP4"), F("GOPR0001.LRV")],
            WorkspaceModeKind.FlightMap, Flat);
        Assert.Equal(["GOPR0001.MP4", "GX010042.MP4"], Names(v));
        Assert.Equal("0 flight logs · 2 videos to check", v.CountLine);
    }

    [Fact]
    public void Convert_drops_a_gl_proxy_beside_its_gx_clip()
    {
        var v = FolderSummary.Project(
            [F("GX010042.MP4"), F("GL010042.LRV"), F("GL030042.LRV")],
            WorkspaceModeKind.Convert, Flat);
        Assert.Equal(["GL030042.LRV", "GX010042.MP4"], Names(v));
    }

    [Fact]
    public void Empty_projection_keeps_the_subfolder_hint()
    {
        var v = FolderSummary.Project(
            [F("day2/A.SRT"), F("day2/B.SRT")], WorkspaceModeKind.FlightMap, Flat);
        Assert.Empty(v.Rows);
        Assert.Equal(
            "Nothing at the top level of this folder for Flight map. 2 more in subfolders. Turn on Include subfolders to map them.",
            v.Message);
    }

    [Fact]
    public void ChipCounts_leaves_out_proxies()
    {
        // DJI .LRF and a GoPro proxy beside its clip are copies, not clips;
        // an Osmo 360 .osv is a real video.
        Assert.Equal("3 videos", FolderSummary.ChipCounts(
            [F("A.MP4"), F("A.LRF"), F("B.osv"), F("GX010042.MP4"), F("GL010042.LRV")]));
    }
}
