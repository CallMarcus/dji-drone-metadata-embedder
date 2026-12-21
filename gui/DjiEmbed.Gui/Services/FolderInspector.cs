using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;

namespace DjiEmbed.Gui.Services;

public sealed record FolderContents(
    bool HasFlightLogs, bool HasPhotos, bool HasVideos,
    bool HasTopLevelFlightLogs, bool HasTopLevelPhotos, bool HasTopLevelVideos,
    DateTime? NewestFlightLogUtc, DateTime? NewestPhotoUtc,
    bool HasTelemetryVideos, bool HasTopLevelTelemetryVideos)
{
    /// <summary>Every media file the walk saw (#642), for the folder
    /// summary. An init property so callers that build contents by hand
    /// (tests, the flags-only paths) need not supply it.</summary>
    public IReadOnlyList<FolderFile> Files { get; init; } = [];
}

/// <summary>The app's own taxonomy of the files a command may read.
/// <see cref="Video"/> is MP4/MOV (what embed, check and validate gate on);
/// <see cref="ActionCam"/> the action-camera containers flightmap and
/// convert read but those three don't; <see cref="EmbedOnly"/> what only
/// embed takes (DJI .osv/.lrf), which feeds no existing flag.</summary>
public enum FileKind { FlightLog, Photo, Video, ActionCam, EmbedOnly }

/// <summary>One media file in a picked folder, as the app's scan sees it:
/// facts the walk holds, never what the CLI decides about the contents.
/// <paramref name="LogExtension"/> is ".srt" or ".ass" for a video-like
/// file with a same-stem log beside it (".srt" wins), else null.</summary>
public sealed record FolderFile(
    string FullPath, string RelativePath, FileKind Kind, string Extension,
    long SizeBytes, DateTime LastWriteUtc, bool TopLevel, bool InProcessed,
    string? LogExtension);

/// <summary>
/// Decides which commands apply to a dropped folder. Extension-only and
/// recursive, mirroring the CLI dragdrop semantics: the CLI itself is the
/// authority on whether files actually contain telemetry/GPS.
/// A <em>telemetry video</em> (#572) is an MP4/MOV with no .SRT of the
/// same stem in the same directory; the CLI's flightmap reads such
/// videos for the telemetry track inside them (Parrot Anafi, sidecar-less
/// DJI), so they count as flight sources. Whether one really carries
/// telemetry is again the CLI's call at run time.
/// Action-camera containers (#614: GoPro <c>.360</c>/<c>.lrv</c>, Insta360
/// <c>.insv</c>) are telemetry videos too, but never <em>videos</em>:
/// flightmap and convert read their GPS, while embed, check and validate
/// (the modes HasVideos gates) do not take them. An Autel <c>.ass</c>
/// sidecar is a flight log exactly like an .SRT.
/// Also records the newest write time per media kind, which is what tells
/// an existing map it has been outrun by new footage (#328). Paired videos
/// contribute no timestamp (their SRT carries it); telemetry videos do.
/// </summary>
public static class FolderInspector
{
    /// <summary>The kind a file of this extension (".jpg", case ignored)
    /// is recorded as, or null when no command reads it. Extension lists
    /// come from <see cref="FileRules"/>, so a CLI change reaches the scan
    /// through the pinned JSON.</summary>
    public static FileKind? KindOf(string extension)
    {
        var rules = FileRules.Current;
        if (rules.FlightLogs.Contains(extension))
        {
            return FileKind.FlightLog;
        }
        if (rules.Photos.Contains(extension))
        {
            return FileKind.Photo;
        }
        if (extension.Equals(".mp4", StringComparison.OrdinalIgnoreCase)
            || extension.Equals(".mov", StringComparison.OrdinalIgnoreCase))
        {
            return FileKind.Video;
        }
        if (rules.TelemetryVideos.Contains(extension))
        {
            return FileKind.ActionCam;
        }
        if (rules.EmbedVideos.Contains(extension))
        {
            return FileKind.EmbedOnly;
        }
        return null;
    }

    public static FolderContents Inspect(string directory)
    {
        var hasFlightLogs = false;
        var hasVideos = false;
        DateTime? newestFlightLog = null;
        DateTime? newestPhoto = null;
        // Per-kind top-level presence: embed reads one directory level and
        // the map commands recurse only with -r, so the pre-flight guards
        // need "is it where this command will look", not just "is it
        // anywhere" (#333, #338). The walk echoes the directory argument as
        // each file's prefix, so a plain string compare against the
        // trimmed root is exact.
        var root = Path.TrimEndingDirectorySeparator(directory);
        var topFlightLogs = false;
        var topPhotos = false;
        var topVideos = false;
        // Pairing needs every log of a directory before its videos can be
        // classified, and the walk order is undefined, so videos are held
        // back and resolved after the single pass. Keys are
        // "<directory>|<stem>", compared case-insensitively: DJI_0001.MP4
        // beside dji_0001.srt is a pair. This is a deliberate divergence
        // from the CLI's own _sidecarless_videos
        // (src/dji_metadata_embedder/geo/flightmap.py), which compares
        // exact paths: this is a Windows-shaped heuristic (case-insensitive
        // filesystem), and the CLI remains the authority on what actually
        // gets read at run time. The value is the log's extension, ".srt"
        // winning over ".ass" as it does in the embedder.
        var logStems = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        var files = new List<FolderFile>();
        // Video-like files (index into files) go through the pairing pass.
        // Action-camera containers leave hasVideos alone (see the class
        // remarks). A GoPro .lrv proxy beside its full-res clip needs no
        // special case here: the full-res file already sets the same flags,
        // and the CLI drops the proxy.
        var videos = new List<(int Index, string Key)>();
        // Embed never receives -o (CommandBuilder.cs), so its output always
        // lands at <root>/processed/<stem>_metadata.mp4 with no .SRT beside
        // it. Left uncorrected, every Embed run would make its own copies
        // look like fresh telemetry videos and mark every existing flight
        // map as outrun (#328) on the very next folder pick.
        var processedDir = Path.Combine(root, "processed");
        // No early exit: the newest write time is only known once every
        // file has been seen. IgnoreInaccessible keeps an unreadable
        // subfolder from throwing out of the (async void) folder pick.
        // DirectoryInfo enumeration carries size and write time with each
        // entry, so the per-file list costs no extra stat.
        foreach (var info in new DirectoryInfo(directory).EnumerateFiles("*",
                     new EnumerationOptions
                     {
                         RecurseSubdirectories = true,
                         IgnoreInaccessible = true,
                         // The SearchOption overload this replaces skipped
                         // nothing by attribute; EnumerationOptions would
                         // default to skipping Hidden and System files.
                         AttributesToSkip = FileAttributes.None,
                     }))
        {
            var ext = info.Extension.ToLowerInvariant();
            if (KindOf(ext) is not { } kind)
            {
                continue;
            }
            var file = info.FullName;
            var dir = Path.GetDirectoryName(file);
            var topLevel = string.Equals(dir, root, StringComparison.OrdinalIgnoreCase);
            var inProcessed = string.Equals(dir, processedDir,
                StringComparison.OrdinalIgnoreCase);
            var written = info.LastWriteTimeUtc;
            switch (kind)
            {
                case FileKind.FlightLog:
                    hasFlightLogs = true;
                    newestFlightLog = Newer(newestFlightLog, written);
                    topFlightLogs |= topLevel;
                    var key = StemKey(file);
                    if (!logStems.TryGetValue(key, out var have) || have != ".srt")
                    {
                        logStems[key] = ext;
                    }
                    break;
                case FileKind.Photo:
                    newestPhoto = Newer(newestPhoto, written);
                    topPhotos |= topLevel;
                    break;
                case FileKind.Video:
                    hasVideos = true;
                    topVideos |= topLevel;
                    videos.Add((files.Count, StemKey(file)));
                    break;
                case FileKind.ActionCam:
                    videos.Add((files.Count, StemKey(file)));
                    break;
                case FileKind.EmbedOnly:
                    // Embed alone reads these; record the log beside them,
                    // but they feed no flag (unchanged behaviour).
                    videos.Add((files.Count, StemKey(file)));
                    break;
            }
            files.Add(new FolderFile(
                file, Path.GetRelativePath(root, file), kind, ext,
                info.Length, written, topLevel, inProcessed, null));
        }
        var hasTelemetryVideos = false;
        var topTelemetryVideos = false;
        foreach (var (index, key) in videos)
        {
            var video = files[index];
            if (logStems.TryGetValue(key, out var log))
            {
                files[index] = video with { LogExtension = log };
                continue;
            }
            if (video.Kind == FileKind.EmbedOnly || video.InProcessed)
            {
                continue;
            }
            hasTelemetryVideos = true;
            topTelemetryVideos |= video.TopLevel;
            newestFlightLog = Newer(newestFlightLog, video.LastWriteUtc);
        }
        return new FolderContents(
            hasFlightLogs, newestPhoto is not null, hasVideos,
            topFlightLogs, topPhotos, topVideos,
            newestFlightLog, newestPhoto,
            hasTelemetryVideos, topTelemetryVideos)
        {
            Files = files,
        };
    }

    /// <summary>The single-file source's row (M4a picks): no walk, the
    /// same facts the scan records, with a same-stem log probed beside it.</summary>
    public static FolderFile Describe(string path)
    {
        var info = new FileInfo(path);
        var ext = info.Extension.ToLowerInvariant();
        var kind = KindOf(ext) ?? FileKind.Video;
        string? log = null;
        if (kind is not (FileKind.FlightLog or FileKind.Photo)
            && info.DirectoryName is { } dir && Directory.Exists(dir))
        {
            var stem = Path.GetFileNameWithoutExtension(path);
            foreach (var candidate in new[] { ".srt", ".ass" })
            {
                // Directory.EnumerateFiles matches case-insensitively on
                // Windows only; compare names ourselves for every OS.
                if (Directory.EnumerateFiles(dir).Any(f =>
                        string.Equals(Path.GetFileName(f), stem + candidate,
                            StringComparison.OrdinalIgnoreCase)))
                {
                    log = candidate;
                    break;
                }
            }
        }
        return new FolderFile(
            // A file gone since the pick (a pulled card) still gets a row;
            // the run reports what is wrong with it.
            info.FullName, info.Name, kind, ext, info.Exists ? info.Length : 0,
            info.LastWriteTimeUtc, TopLevel: true, InProcessed: false, log);
    }

    // "|" cannot appear in a Windows path component, and the key is only
    // ever compared for equality (never parsed back apart), so it cannot
    // collide with a real directory-plus-stem combination.
    private static string StemKey(string file) =>
        Path.GetDirectoryName(file) + "|" + Path.GetFileNameWithoutExtension(file);

    private static DateTime Newer(DateTime? running, DateTime candidate) =>
        running is { } previous && previous >= candidate ? previous : candidate;
}
