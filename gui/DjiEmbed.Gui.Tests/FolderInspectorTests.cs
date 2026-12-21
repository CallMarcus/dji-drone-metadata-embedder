using DjiEmbed.Gui.Services;

namespace DjiEmbed.Gui.Tests;

public class FolderInspectorTests : IDisposable
{
    private readonly string _dir =
        Directory.CreateTempSubdirectory("djiembed-inspector-tests").FullName;

    public void Dispose() => Directory.Delete(_dir, recursive: true);

    private void Touch(params string[] parts)
    {
        var path = Path.Combine([_dir, .. parts]);
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllText(path, "");
    }

    private void Stamp(DateTime utc, params string[] parts) =>
        File.SetLastWriteTimeUtc(Path.Combine([_dir, .. parts]), utc);

    [Fact]
    public void Detects_flight_logs_only()
    {
        Touch("DJI_0001.SRT");
        var c = FolderInspector.Inspect(_dir);
        Assert.True(c.HasFlightLogs);
        Assert.False(c.HasPhotos);
    }

    [Fact]
    public void Detects_photos_only_case_insensitive_and_nested()
    {
        Touch("sub", "IMG_1.JPG");
        Touch("sub", "deeper", "raw.dng");
        var c = FolderInspector.Inspect(_dir);
        Assert.False(c.HasFlightLogs);
        Assert.True(c.HasPhotos);
    }

    [Theory]
    [InlineData("IMG_0042.HEIC")]
    [InlineData("img_0042.heic")]
    [InlineData("shot.heif")]
    public void Detects_phone_heic_photos(string name)
    {
        // #624: iPhones save HEIC by default; the CLI maps them as pins, so
        // a HEIC-only folder must not look empty to the app.
        Touch(name);
        var c = FolderInspector.Inspect(_dir);
        Assert.True(c.HasPhotos);
        Assert.True(c.HasTopLevelPhotos);
        Assert.False(c.HasVideos);
    }

    [Fact]
    public void Detects_mixed_content()
    {
        Touch("DJI_0001.srt");
        Touch("photos", "a.jpeg");
        var c = FolderInspector.Inspect(_dir);
        Assert.True(c.HasFlightLogs);
        Assert.True(c.HasPhotos);
    }

    [Fact]
    public void Empty_or_unrelated_folder_detects_nothing()
    {
        Touch("notes.txt");
        var c = FolderInspector.Inspect(_dir);
        Assert.False(c.HasFlightLogs);
        Assert.False(c.HasPhotos);
        Assert.False(c.HasVideos);
    }

    [Fact]
    public void Detects_videos_for_the_embed_flow()
    {
        Touch("clips", "DJI_0001.MP4");
        Touch("clips", "extra.mov");
        var c = FolderInspector.Inspect(_dir);
        Assert.True(c.HasVideos);
        Assert.False(c.HasPhotos);
    }

    [Fact]
    public void Records_the_newest_flight_log_time_across_subfolders()
    {
        var older = new DateTime(2026, 1, 1, 0, 0, 0, DateTimeKind.Utc);
        var newer = new DateTime(2026, 6, 1, 0, 0, 0, DateTimeKind.Utc);
        Touch("DJI_0001.SRT");
        Touch("sub", "DJI_0002.SRT");
        Stamp(older, "DJI_0001.SRT");
        Stamp(newer, "sub", "DJI_0002.SRT");

        var c = FolderInspector.Inspect(_dir);

        Assert.Equal(newer, c.NewestFlightLogUtc);
    }

    [Fact]
    public void Flight_log_and_photo_times_are_tracked_separately()
    {
        var srtTime = new DateTime(2026, 2, 2, 0, 0, 0, DateTimeKind.Utc);
        var photoTime = new DateTime(2026, 5, 5, 0, 0, 0, DateTimeKind.Utc);
        Touch("DJI_0001.SRT");
        Touch("IMG_1.JPG");
        Stamp(srtTime, "DJI_0001.SRT");
        Stamp(photoTime, "IMG_1.JPG");

        var c = FolderInspector.Inspect(_dir);

        Assert.Equal(srtTime, c.NewestFlightLogUtc);
        Assert.Equal(photoTime, c.NewestPhotoUtc);
    }

    [Fact]
    public void A_hidden_file_is_still_classified()
    {
        // The walk asks EnumerationOptions to skip nothing by attribute:
        // its default (Hidden | System) would quietly lose media the
        // SearchOption overload used to find.
        // A leading dot is what hidden means on Unix; on Windows it is the
        // attribute bit, which only sticks there.
        Touch(".IMG_1.JPG");
        var path = Path.Combine(_dir, ".IMG_1.JPG");
        if (OperatingSystem.IsWindows())
        {
            File.SetAttributes(path, FileAttributes.Hidden);
        }
        Assert.SkipUnless(File.GetAttributes(path).HasFlag(FileAttributes.Hidden),
            "This filesystem does not carry the Hidden attribute.");

        var c = FolderInspector.Inspect(_dir);

        Assert.True(c.HasPhotos);
    }

    [Fact]
    public void An_unreadable_subfolder_is_skipped_not_thrown()
    {
        // The folder pick runs from an async void handler, so anything the
        // walk throws reaches the dispatcher unobserved.
        Assert.SkipWhen(OperatingSystem.IsWindows(),
            "Permissions are modelled with ACLs on Windows, not file modes.");
        // The Skip above has already ended the test on Windows; the platform
        // analyzer only reads the explicit guard.
        if (!OperatingSystem.IsWindows())
        {
            Touch("IMG_1.JPG");
            Touch("locked", "DJI_0001.SRT");
            var locked = Path.Combine(_dir, "locked");
            File.SetUnixFileMode(locked, UnixFileMode.None);
            try
            {
                Assert.SkipWhen(CanRead(locked),
                    "This user can read the directory anyway (root?).");

                var c = FolderInspector.Inspect(_dir);

                Assert.True(c.HasPhotos);
            }
            finally
            {
                // Dispose deletes the tree recursively; let it back in.
                File.SetUnixFileMode(locked,
                    UnixFileMode.UserRead | UnixFileMode.UserWrite
                    | UnixFileMode.UserExecute);
            }
        }
    }

    private static bool CanRead(string directory)
    {
        try
        {
            foreach (var _ in Directory.EnumerateFiles(directory))
            {
            }
            return true;
        }
        catch (UnauthorizedAccessException)
        {
            return false;
        }
    }

    [Fact]
    public void Distinguishes_top_level_media_from_nested_only()
    {
        Touch("DJI_0001.SRT");
        Touch("sub", "IMG_0001.JPG");
        Touch("sub", "DJI_0001.MP4");

        var c = FolderInspector.Inspect(_dir);

        Assert.True(c.HasTopLevelFlightLogs);
        Assert.True(c.HasPhotos);
        Assert.False(c.HasTopLevelPhotos);
        Assert.True(c.HasVideos);
        Assert.False(c.HasTopLevelVideos);
    }

    [Fact]
    public void Trailing_separator_on_the_picked_folder_does_not_break_top_level()
    {
        Touch("IMG_0001.JPG");

        var c = FolderInspector.Inspect(_dir + Path.DirectorySeparatorChar);

        Assert.True(c.HasTopLevelPhotos);
    }

    [Fact]
    public void A_kind_that_is_absent_has_no_timestamp()
    {
        Touch("IMG_1.JPG");

        var c = FolderInspector.Inspect(_dir);

        Assert.Null(c.NewestFlightLogUtc);
        Assert.NotNull(c.NewestPhotoUtc);
    }

    // #572: a video with no .SRT of its own stem beside it may carry
    // telemetry inside (Parrot Anafi, sidecar-less DJI); the CLI's
    // flightmap reads those, so the GUI must count them as sources.
    [Fact]
    public void A_video_with_its_srt_is_not_a_telemetry_video()
    {
        Touch("DJI_0001.MP4");
        Touch("DJI_0001.SRT");
        var c = FolderInspector.Inspect(_dir);
        Assert.True(c.HasVideos);
        Assert.True(c.HasFlightLogs);
        Assert.False(c.HasTelemetryVideos);
        Assert.False(c.HasTopLevelTelemetryVideos);
    }

    [Fact]
    public void Videos_without_an_srt_are_telemetry_videos()
    {
        Touch("P2690514.MP4");
        Touch("clip.mov");
        var c = FolderInspector.Inspect(_dir);
        Assert.True(c.HasTelemetryVideos);
        Assert.True(c.HasTopLevelTelemetryVideos);
        Assert.False(c.HasFlightLogs);
    }

    [Fact]
    public void Stem_pairing_is_case_insensitive()
    {
        Touch("DJI_0001.MP4");
        Touch("dji_0001.srt");
        var c = FolderInspector.Inspect(_dir);
        Assert.False(c.HasTelemetryVideos);
    }

    [Fact]
    public void An_srt_in_another_directory_does_not_pair()
    {
        Touch("clips", "DJI_0001.MP4");
        Touch("logs", "DJI_0001.SRT");
        var c = FolderInspector.Inspect(_dir);
        Assert.True(c.HasTelemetryVideos);
        Assert.True(c.HasFlightLogs);
    }

    [Fact]
    public void Telemetry_videos_carry_top_level_and_nested_flags()
    {
        Touch("sub", "P2690514.MP4");
        var c = FolderInspector.Inspect(_dir);
        Assert.True(c.HasTelemetryVideos);
        Assert.False(c.HasTopLevelTelemetryVideos);
    }

    [Fact]
    public void Telemetry_videos_feed_the_newest_flight_log_time_but_paired_videos_do_not()
    {
        var srtTime = new DateTime(2026, 1, 1, 0, 0, 0, DateTimeKind.Utc);
        var pairedVideoTime = new DateTime(2026, 9, 9, 0, 0, 0, DateTimeKind.Utc);
        var anafiTime = new DateTime(2026, 6, 1, 0, 0, 0, DateTimeKind.Utc);
        Touch("DJI_0001.SRT");
        Touch("DJI_0001.MP4");
        Touch("P2690514.MP4");
        Stamp(srtTime, "DJI_0001.SRT");
        Stamp(pairedVideoTime, "DJI_0001.MP4");
        Stamp(anafiTime, "P2690514.MP4");

        var c = FolderInspector.Inspect(_dir);

        // The paired video's newer time is ignored: its SRT carries the time.
        Assert.Equal(anafiTime, c.NewestFlightLogUtc);
    }

    // #572 fix: the GUI never passes -o to embed, so its copies land at
    // <folder>/processed/<stem>_metadata.mp4 with no .SRT beside them.
    // Counting those as telemetry videos would mark every flight map as
    // outrun after each Embed run (#328).
    [Fact]
    public void Embeds_processed_copies_are_not_telemetry_videos()
    {
        var srtTime = new DateTime(2026, 1, 1, 0, 0, 0, DateTimeKind.Utc);
        var processedTime = new DateTime(2026, 9, 9, 0, 0, 0, DateTimeKind.Utc);
        Touch("DJI_0001.SRT");
        Touch("DJI_0001.MP4");
        Touch("processed", "DJI_0001_metadata.MP4");
        Stamp(srtTime, "DJI_0001.SRT");
        Stamp(processedTime, "processed", "DJI_0001_metadata.MP4");

        var c = FolderInspector.Inspect(_dir);

        Assert.False(c.HasTelemetryVideos);
        Assert.True(c.HasVideos);
        Assert.Equal(srtTime, c.NewestFlightLogUtc);
    }

    // --- #614: action-camera containers and Autel .ass sidecars ---

    [Theory]
    [InlineData("GS010001.360")]   // GoPro Max
    [InlineData("VID_0001.insv")]  // Insta360
    [InlineData("GL010001.LRV")]   // GoPro proxy on its own
    public void An_action_camera_file_is_a_flight_source_but_not_an_embed_video(
        string name)
    {
        // The CLI's flightmap and convert read these for the GPS inside
        // them; embed and validate do not take them, so HasVideos (which
        // gates those modes) stays false.
        Touch(name);
        var c = FolderInspector.Inspect(_dir);
        Assert.True(c.HasTelemetryVideos);
        Assert.True(c.HasTopLevelTelemetryVideos);
        Assert.False(c.HasVideos);
        Assert.False(c.HasTopLevelVideos);
        Assert.False(c.HasFlightLogs);
    }

    [Fact]
    public void A_nested_action_camera_file_is_not_top_level()
    {
        Touch("day1", "GS010001.360");
        var c = FolderInspector.Inspect(_dir);
        Assert.True(c.HasTelemetryVideos);
        Assert.False(c.HasTopLevelTelemetryVideos);
    }

    [Fact]
    public void An_action_camera_file_dates_the_flight_sources()
    {
        Touch("GS010001.360");
        var when = new DateTime(2026, 11, 20, 10, 0, 0, DateTimeKind.Utc);
        Stamp(when, "GS010001.360");
        Assert.Equal(when, FolderInspector.Inspect(_dir).NewestFlightLogUtc);
    }

    [Theory]
    [InlineData("EVO_0001.ass")]
    [InlineData("EVO_0001.ASS")]
    public void An_autel_ass_sidecar_is_a_flight_log(string name)
    {
        Touch(name);
        var c = FolderInspector.Inspect(_dir);
        Assert.True(c.HasFlightLogs);
        Assert.True(c.HasTopLevelFlightLogs);
        Assert.NotNull(c.NewestFlightLogUtc);
    }

    [Fact]
    public void A_video_beside_its_ass_sidecar_is_paired_not_a_telemetry_video()
    {
        Touch("EVO_0001.ass");
        Touch("EVO_0001.MP4");
        var c = FolderInspector.Inspect(_dir);
        Assert.True(c.HasFlightLogs);
        Assert.True(c.HasVideos);
        Assert.False(c.HasTelemetryVideos);
    }

    private FolderFile File1(string relative) =>
        FolderInspector.Inspect(_dir).Files.Single(f => f.RelativePath == relative);

    [Fact]
    public void Files_lists_every_media_file_with_kind_and_relative_path()
    {
        Touch("DJI_0001.SRT");
        Touch("DJI_0001.MP4");
        Touch("sub", "IMG_1.JPG");
        Touch("GX0101.360");
        Touch("PANO.osv");
        Touch("notes.txt");
        var files = FolderInspector.Inspect(_dir).Files;
        Assert.Equal(5, files.Count);
        Assert.Equal(FileKind.FlightLog, File1("DJI_0001.SRT").Kind);
        Assert.Equal(FileKind.Video, File1("DJI_0001.MP4").Kind);
        Assert.Equal(FileKind.ActionCam, File1("GX0101.360").Kind);
        Assert.Equal(FileKind.EmbedOnly, File1("PANO.osv").Kind);
        var photo = File1(Path.Combine("sub", "IMG_1.JPG"));
        Assert.Equal(FileKind.Photo, photo.Kind);
        Assert.False(photo.TopLevel);
        Assert.Equal(".jpg", photo.Extension);
        Assert.Equal(Path.Combine(_dir, "sub", "IMG_1.JPG"), photo.FullPath);
    }

    [Fact]
    public void Files_pairs_logs_case_insensitively()
    {
        Touch("DJI_0001.MP4");
        Touch("dji_0001.srt");
        Touch("A.MP4");
        Touch("A.ass");
        Touch("B.MP4");
        Touch("B.srt");
        Touch("B.ass");
        Touch("C.MP4");
        Assert.Equal(".srt", File1("DJI_0001.MP4").LogExtension);
        Assert.Equal(".ass", File1("A.MP4").LogExtension);
        Assert.Equal(".srt", File1("B.MP4").LogExtension);
        Assert.Null(File1("C.MP4").LogExtension);
        Assert.Null(File1("B.srt").LogExtension);
    }

    [Fact]
    public void Files_marks_processed_copies()
    {
        Touch("processed", "DJI_0001_metadata.mp4");
        var copy = File1(Path.Combine("processed", "DJI_0001_metadata.mp4"));
        Assert.True(copy.InProcessed);
        Assert.False(copy.TopLevel);
    }

    [Fact]
    public void Files_carry_size_and_write_time()
    {
        var path = Path.Combine(_dir, "DJI_0001.MP4");
        File.WriteAllBytes(path, new byte[1234]);
        var when = new DateTime(2026, 6, 14, 10, 12, 3, DateTimeKind.Utc);
        Stamp(when, "DJI_0001.MP4");
        var f = File1("DJI_0001.MP4");
        Assert.Equal(1234, f.SizeBytes);
        Assert.Equal(when, f.LastWriteUtc);
    }

    [Fact]
    public void Flags_are_unchanged_by_the_file_list()
    {
        Touch("DJI_0001.srt");
        Touch("photos", "a.jpeg");
        var c = FolderInspector.Inspect(_dir);
        Assert.True(c.HasFlightLogs);
        Assert.True(c.HasPhotos);
        Assert.False(c.HasVideos);
        Assert.True(c.HasTopLevelFlightLogs);
        Assert.False(c.HasTopLevelPhotos);
        Assert.Equal(2, c.Files.Count);
    }

    [Fact]
    public void Every_rules_extension_maps_to_a_kind()
    {
        // A CLI extension added to file-rules.json must be recorded by the
        // scan, or the folder summary would silently leave those files out.
        var r = FileRules.Current;
        foreach (var ext in r.FlightLogs.Concat(r.Photos).Concat(r.TelemetryVideos)
                     .Concat(r.ProxyVideos).Concat(r.EmbedVideos).Concat(r.CheckMedia)
                     .Concat(r.ValidateVideos).Concat(r.ValidateLogs))
        {
            Assert.True(FolderInspector.KindOf(ext) is not null, $"{ext} has no FileKind");
        }
        Assert.Null(FolderInspector.KindOf(".txt"));
    }

    [Fact]
    public void Describe_builds_a_single_file_row()
    {
        Touch("DJI_0002.MP4");
        Touch("DJI_0002.SRT");
        var f = FolderInspector.Describe(Path.Combine(_dir, "DJI_0002.MP4"));
        Assert.Equal(FileKind.Video, f.Kind);
        Assert.Equal(".srt", f.LogExtension);
        Assert.Equal("DJI_0002.MP4", f.RelativePath);
        Assert.True(f.TopLevel);
        Assert.False(f.InProcessed);
    }
}
