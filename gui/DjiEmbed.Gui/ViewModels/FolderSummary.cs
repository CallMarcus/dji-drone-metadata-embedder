using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Text.RegularExpressions;
using DjiEmbed.Gui.Services;

namespace DjiEmbed.Gui.ViewModels;

public enum PillTone { Will, Neutral, Skipped }

public sealed record SummaryPill(string Text, PillTone Tone);

/// <summary>One table row: <paramref name="Name"/> is the path relative to
/// the picked folder, <paramref name="Tooltip"/> the full path.</summary>
public sealed record SummaryRow(
    string Name, string Tooltip, string Info, string Size, SummaryPill? Pill);

/// <summary>The options that change which files a mode reads.</summary>
public sealed record SummaryOptions(
    bool FlightRecursive, bool PhotoRecursive, VerifySubAction VerifySubAction);

/// <summary>What the right pane shows for a picked source (#642). When
/// <paramref name="Message"/> is set it replaces the table; a null
/// <paramref name="PillHeader"/> means the mode has no pill column.</summary>
public sealed record FolderSummaryView(
    string Heading, string CountLine, string NameHeader, string InfoHeader,
    string? PillHeader, IReadOnlyList<SummaryRow> Rows, string? Footnote,
    string? Message);

/// <summary>
/// Projects the folder scan's file list onto what one mode will read
/// (#642). Pure: mode and option changes re-project from memory. Which
/// extensions each command reads comes from <see cref="FileRules"/>,
/// pinned to the CLI; the structural rules below (top level vs <c>-r</c>,
/// processed copies, proxy dropping, which log a command pairs with)
/// mirror <c>cli.py</c> as of 2026-12-21. Nothing here claims what only
/// the CLI can know (GPS present, panorama or not, flight length).
/// </summary>
public static partial class FolderSummary
{
    private const string Sep = " · ";

    private const string EmptyFolder =
        "No footage found in this folder. The app reads photos (JPG, DNG, HEIC), drone videos and .SRT flight logs.";

    private static readonly SummaryPill CheckedAtRun = new("Checked at run", PillTone.Neutral);

    public static FolderSummaryView Project(
        IReadOnlyList<FolderFile> files, WorkspaceModeKind mode, SummaryOptions options)
    {
        if (files.Count == 0)
        {
            return Message(HeadingOf(mode), EmptyFolder);
        }
        var rules = FileRules.Current;
        var usable = files.Where(f => !f.InProcessed).ToList();
        FolderSummaryView view = mode switch
        {
            WorkspaceModeKind.FlightMap => FlightMap(usable, options.FlightRecursive),
            WorkspaceModeKind.PhotoMap => PhotoMap(usable, options.PhotoRecursive),
            WorkspaceModeKind.Embed => Embed(
                Top(usable).Where(f => rules.EmbedVideos.Contains(f.Extension))),
            WorkspaceModeKind.Convert => Convert(Top(usable)),
            WorkspaceModeKind.Verify when options.VerifySubAction == VerifySubAction.Validate
                => Validate(Top(usable).Where(f => rules.ValidateVideos.Contains(f.Extension))),
            WorkspaceModeKind.Verify => Check(
                Top(usable).Where(f => rules.CheckMedia.Contains(f.Extension))),
            WorkspaceModeKind.PanoEdit => PanoEdit(Top(usable)),
            _ => throw new ArgumentOutOfRangeException(nameof(mode), mode, null),
        };
        if (view.Rows.Count == 0 && view.Message is null)
        {
            view = view with
            {
                Message = $"Nothing in this folder for {WorkspaceMode.Of(mode).Title}."
                          + $" It has {ChipCounts(files)}.",
                Footnote = null,
            };
        }
        return view;
    }

    /// <summary>A single-file source: the CLI takes any file it is given,
    /// so no folder filter applies; one row, no pill, no footnote.</summary>
    public static FolderSummaryView ForFile(FolderFile file, WorkspaceModeKind mode)
    {
        var convert = mode == WorkspaceModeKind.Convert;
        var info = convert || file.Kind == FileKind.FlightLog
            ? TelemetryInfo(file) : TypeInfo(file);
        return new FolderSummaryView(
            HeadingOf(mode), "1 file",
            convert ? "Source" : "File", convert ? "Telemetry" : "Type", null,
            [Row(file, info, null)], null, null);
    }

    /// <summary>The source chip's second line: counts over the whole tree.</summary>
    public static string ChipCounts(IReadOnlyList<FolderFile> files)
    {
        var logs = files.Count(f => f.Kind == FileKind.FlightLog);
        var photos = files.Count(f => f.Kind == FileKind.Photo);
        // Proxies are copies, not clips: a DJI .LRF never counts, and a GoPro
        // .LRV only when it has no full-res file beside it.
        var videos = DropProxyDuplicates(files.Where(f =>
                f.Kind is FileKind.Video or FileKind.ActionCam or FileKind.EmbedOnly
                && !f.InProcessed && f.Extension != ".lrf"))
            .Count();
        var parts = new[]
            {
                logs > 0 ? Count(logs, "flight log", "flight logs") : null,
                photos > 0 ? Count(photos, "photo", "photos") : null,
                videos > 0 ? Count(videos, "video", "videos") : null,
            }
            .OfType<string>()
            .ToList();
        return parts.Count == 0 ? "No footage found" : string.Join(Sep, parts);
    }

    /// <summary>Base-1024 sizes as the table shows them: whole KB below a
    /// megabyte (rounded up, so a small file never reads "0 KB" unless it
    /// is empty), one decimal for MB and GB.</summary>
    public static string FormatSize(long bytes)
    {
        const double kb = 1024, mb = kb * 1024, gb = mb * 1024;
        var c = CultureInfo.InvariantCulture;
        return bytes < mb ? ((long)Math.Ceiling(bytes / kb)).ToString(c) + " KB"
            : bytes < gb ? (bytes / mb).ToString("0.0", c) + " MB"
            : (bytes / gb).ToString("0.0", c) + " GB";
    }

    private static FolderSummaryView FlightMap(List<FolderFile> usable, bool recursive)
    {
        // flightmap reads logs, plus videos without a log after dropping
        // proxies of those videos (_sidecarless_videos).
        var matching = usable.Where(f => f.Kind == FileKind.FlightLog)
            .Concat(DropProxyDuplicates(usable.Where(f =>
                f.Kind is FileKind.Video or FileKind.ActionCam && f.LogExtension is null)))
            .ToList();
        var (shown, hidden) = Split(matching, recursive);
        if (shown.Count == 0 && hidden > 0)
        {
            return OnlyInSubfolders("Flight map", "What goes on the map", hidden);
        }
        var rows = shown.Select(f => Row(f, TelemetryInfo(f),
                f.Kind == FileKind.FlightLog ? new SummaryPill("Will map", PillTone.Will)
                    : CheckedAtRun))
            .ToList();
        var logs = shown.Count(f => f.Kind == FileKind.FlightLog);
        return new FolderSummaryView(
            "What goes on the map",
            Line(Count(logs, "flight log", "flight logs"),
                Count(shown.Count - logs, "video to check", "videos to check")),
            "Source", "Telemetry", "", rows,
            "Videos without a flight log are read for telemetry inside them; any without it are left off the map."
            + SubfolderNote(hidden),
            null);
    }

    private static FolderSummaryView PhotoMap(List<FolderFile> usable, bool recursive)
    {
        var (shown, hidden) = Split(usable.Where(f => f.Kind == FileKind.Photo).ToList(),
            recursive);
        if (shown.Count == 0 && hidden > 0)
        {
            return OnlyInSubfolders("Photo map", "Photos on the map", hidden);
        }
        return new FolderSummaryView(
            "Photos on the map", Count(shown.Count, "photo", "photos"),
            "Photo", "Type", null,
            shown.Select(f => Row(f, TypeInfo(f), null)).ToList(),
            "Photos without a GPS position are left off; the finished map says how many."
            + SubfolderNote(hidden),
            null);
    }

    private static FolderSummaryView Embed(IEnumerable<FolderFile> videos)
    {
        var shown = Sorted(videos);
        var rows = shown.Select(f => f.LogExtension is { } log
                ? Row(f, log == ".srt" ? ".SRT found" : ".ass found",
                    new SummaryPill("Will embed", PillTone.Will))
                : Row(f, "none", new SummaryPill("Skipped: no log", PillTone.Skipped)))
            .ToList();
        var paired = shown.Count(f => f.LogExtension is not null);
        return new FolderSummaryView(
            "What's in this folder",
            Line(Count(shown.Count, "video", "videos"),
                paired > 0 ? $"{paired} with flight logs" : null,
                shown.Count - paired > 0 ? $"{shown.Count - paired} skipped" : null),
            "Video", "Flight log", "What happens", rows,
            "Copies go to processed\\ beside the originals; nothing is changed in place. Videos without a log may still carry telemetry inside; Flight map reads it.",
            null);
    }

    private static FolderSummaryView Convert(IEnumerable<FolderFile> top)
    {
        var rules = FileRules.Current;
        // convert -b runs drop_proxy_duplicates over logs and videos alike.
        var shown = Sorted(DropProxyDuplicates(top.Where(f =>
            f.Kind == FileKind.FlightLog || rules.TelemetryVideos.Contains(f.Extension))));
        var logs = shown.Count(f => f.Kind == FileKind.FlightLog);
        return new FolderSummaryView(
            "What will be converted",
            Line(Count(logs, "flight log", "flight logs"),
                Count(shown.Count - logs, "video", "videos")),
            "Source", "Telemetry", "",
            shown.Select(f => Row(f, TelemetryInfo(f),
                    f.Kind == FileKind.FlightLog
                        ? new SummaryPill("Will convert", PillTone.Will) : CheckedAtRun))
                .ToList(),
            "Each file is saved beside its source.",
            null);
    }

    private static FolderSummaryView Check(IEnumerable<FolderFile> media)
    {
        var shown = Sorted(media);
        return new FolderSummaryView(
            "What gets checked", Count(shown.Count, "file", "files"), "File", "Type", null,
            shown.Select(f => Row(f, f.Kind == FileKind.Photo ? "Photo" : "Video", null))
                .ToList(),
            null, null);
    }

    private static FolderSummaryView Validate(IEnumerable<FolderFile> videos)
    {
        // validate pairs with a same-stem .SRT only, never an Autel .ass.
        var rules = FileRules.Current;
        var shown = Sorted(videos);
        bool Paired(FolderFile f) =>
            f.LogExtension is { } log && rules.ValidateLogs.Contains(log);
        var paired = shown.Count(Paired);
        return new FolderSummaryView(
            "What gets checked",
            Line(Count(shown.Count, "video", "videos"),
                paired > 0 ? $"{paired} with .SRT logs" : null),
            "Video", "Flight log", null,
            shown.Select(f => Row(f, Paired(f) ? ".SRT found" : "none", null)).ToList(),
            "Videos without a .SRT are listed as issues in the report.",
            null);
    }

    private static FolderSummaryView PanoEdit(IEnumerable<FolderFile> top)
    {
        var photos = top.Count(f => f.Kind == FileKind.Photo);
        return photos == 0
            ? Message("360° views", null)
            : Message("360° views",
                $"{Count(photos, "photo", "photos")} at the top level. The editor finds the 360° panoramas among them.");
    }

    private static FolderSummaryView Message(string heading, string? message) =>
        new(heading, "", "", "", null, [], null, message);

    private static string HeadingOf(WorkspaceModeKind mode) => mode switch
    {
        WorkspaceModeKind.FlightMap => "What goes on the map",
        WorkspaceModeKind.PhotoMap => "Photos on the map",
        WorkspaceModeKind.Embed => "What's in this folder",
        WorkspaceModeKind.Convert => "What will be converted",
        WorkspaceModeKind.Verify => "What gets checked",
        WorkspaceModeKind.PanoEdit => "360° views",
        _ => throw new ArgumentOutOfRangeException(nameof(mode), mode, null),
    };

    private static IEnumerable<FolderFile> Top(IEnumerable<FolderFile> files) =>
        files.Where(f => f.TopLevel);

    private static (List<FolderFile> Shown, int Hidden) Split(
        List<FolderFile> matching, bool recursive) =>
        recursive
            ? (Sorted(matching), 0)
            : (Sorted(matching.Where(f => f.TopLevel)), matching.Count(f => !f.TopLevel));

    private static string SubfolderNote(int hidden) =>
        hidden == 0 ? ""
            : $"\n{hidden} more in subfolders. Turn on Include subfolders to map them.";

    private static List<FolderFile> Sorted(IEnumerable<FolderFile> files) =>
        files.OrderBy(f => f.RelativePath, StringComparer.OrdinalIgnoreCase).ToList();

    private static SummaryRow Row(FolderFile f, string info, SummaryPill? pill) =>
        new(f.RelativePath, f.FullPath, info, FormatSize(f.SizeBytes), pill);

    private static string TelemetryInfo(FolderFile f) => f.Kind == FileKind.FlightLog
        ? f.Extension == ".ass" ? ".ass log" : ".SRT log"
        : "Read from the video";

    private static string TypeInfo(FolderFile f) => f.Extension switch
    {
        ".jpg" or ".jpeg" => "JPEG",
        ".dng" => "DNG",
        ".heic" or ".heif" => "HEIC",
        ".srt" => ".SRT log",
        ".ass" => ".ass log",
        _ => "Video",
    };

    /// <summary>Mirrors <c>mp4_telemetry.drop_proxy_duplicates</c>: a proxy
    /// (.lrv) goes when a non-proxy file in the same list shares its stem,
    /// or, for a GoPro <c>GL</c> + six digits proxy, when a <c>GH</c>/<c>GX</c>/
    /// <c>GS</c> clip with those digits is there. A lone proxy stays: it
    /// carries the track of the missing clip. Order is kept.</summary>
    internal static IEnumerable<FolderFile> DropProxyDuplicates(IEnumerable<FolderFile> files)
    {
        var rules = FileRules.Current;
        var list = files.ToList();
        var primaries = list.Where(f => !rules.ProxyVideos.Contains(f.Extension))
            .Select(StemKey)
            .ToHashSet(StringComparer.OrdinalIgnoreCase);
        bool HasFullRes(FolderFile proxy)
        {
            var dir = Path.GetDirectoryName(proxy.FullPath);
            var stem = Path.GetFileNameWithoutExtension(proxy.FullPath);
            if (primaries.Contains(dir + "|" + stem))
            {
                return true;
            }
            // GoPro Hero 6+: GL + chapter (2) + clip (4) digits.
            var m = GoProProxyStem().Match(stem);
            return m.Success && rules.GoProFullResPrefixes.Any(prefix =>
                primaries.Contains(dir + "|" + prefix + m.Groups[1].Value));
        }
        return list.Where(f => !rules.ProxyVideos.Contains(f.Extension) || !HasFullRes(f));
    }

    // GoPro proxy stem: "GL" then six digits (chapter + clip), any case;
    // mirrors mp4_telemetry._GOPRO_PROXY_STEM_RE.
    [GeneratedRegex(@"^GL(\d{6})$", RegexOptions.IgnoreCase)]
    private static partial Regex GoProProxyStem();

    private static FolderSummaryView OnlyInSubfolders(string title, string heading, int hidden) =>
        Message(heading,
            $"Nothing at the top level of this folder for {title}. "
            + $"{hidden} more in subfolders. Turn on Include subfolders to map them.");

    private static string StemKey(FolderFile f) =>
        Path.GetDirectoryName(f.FullPath) + "|" + Path.GetFileNameWithoutExtension(f.FullPath);

    private static string Count(int n, string singular, string plural) =>
        $"{n} {(n == 1 ? singular : plural)}";

    /// <summary>Count-line parts: the first always, later ones only when
    /// they say something (null or a zero count is left out).</summary>
    private static string Line(string first, params string?[] rest) =>
        string.Join(Sep, new[] { first }.Concat(
            rest.Where(p => p is not null && !p.StartsWith("0 ", StringComparison.Ordinal)))!);
}
