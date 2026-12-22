using System;
using System.IO;
using Avalonia.Data.Converters;
using Avalonia.Media;
using DjiEmbed.Gui.Services;
using DjiEmbed.Gui.ViewModels;

namespace DjiEmbed.Gui.Views;

/// <summary>Value converters for <see cref="WorkspaceView"/>'s bindings.</summary>
public static class WorkspaceConverters
{
    /// <summary>
    /// Formats the mode-strip hint in one step so the binding never walks a
    /// null <see cref="WorkspaceViewModel.SuggestedMode"/> via a nested
    /// "SuggestedMode.Title" path — that shape logs a spurious Avalonia
    /// binding warning whenever no mode is suggested yet.
    /// </summary>
    public static readonly IValueConverter SuggestedModeHint =
        new FuncValueConverter<WorkspaceMode?, string?>(
            mode => mode is null ? null : $"Suggested for this folder: {mode.Title}");

    /// <summary>Renders a setup-row's presence as a checkmark or cross glyph.</summary>
    /// <summary>Folder-summary pill fills (#642): Will = accent, Neutral =
    /// grey, Skipped = amber. Nothing in the summary is red.</summary>
    public static readonly FuncValueConverter<PillTone, IBrush> PillBackground =
        new(tone => tone switch
        {
            PillTone.Will => new SolidColorBrush(Color.Parse("#266366F1")),
            PillTone.Skipped => new SolidColorBrush(Color.Parse("#33F59E0B")),
            _ => new SolidColorBrush(Color.Parse("#22808080")),
        });

    public static readonly FuncValueConverter<PillTone, IBrush> PillForeground =
        new(tone => tone switch
        {
            PillTone.Will => new SolidColorBrush(Color.Parse("#4F46E5")),
            PillTone.Skipped => new SolidColorBrush(Color.Parse("#92400E")),
            _ => new SolidColorBrush(Color.Parse("#4B5563")),
        });

    public static readonly FuncValueConverter<bool, string> PresentGlyph =
        new(present => present ? "✓" : "✗");

    /// <summary>Toolbar label: just the map's file name.</summary>
    public static readonly FuncValueConverter<string?, string?> FileNameOnly =
        new(static p => p is null ? null : Path.GetFileName(p));

    /// <summary>A recent folder's leaf name. Manual separator split: on
    /// Linux <c>Path.GetFileName</c> does not split '\', and stored paths
    /// are wire-format text (the VerifyReport.FileName lesson). A bare
    /// root ("/", "\") has no leaf and falls back to the path itself.</summary>
    public static readonly FuncValueConverter<string?, string?> FolderLeafName =
        new(static p => p is null ? null : DisplayPath.Leaf(p));

    /// <summary>A recent folder's parent path, the second line of its card
    /// (#642). A root or a bare name has no parent and shows nothing.</summary>
    public static readonly FuncValueConverter<string?, string?> ParentFolder =
        new(static p => p is null ? null : DisplayPath.Parent(p));

    /// <summary>
    /// An existing map's age in words ("2 days ago"). The clock is read here
    /// so <see cref="RelativeTime"/> itself stays pure. It is read once per
    /// bind and never ticks afterwards — deliberately: the list is rebuilt
    /// from disk on every folder pick, and the buckets are coarse enough
    /// (minutes, hours, days) that a stale string is only ever wrong for a
    /// window nobody stares at the panel through.
    /// </summary>
    public static readonly FuncValueConverter<DateTime, string> AgeInWords =
        new(static utc => RelativeTime.Describe(utc, DateTime.UtcNow));

    /// <summary>Label for the preview header's GoHome button: nothing has
    /// been processed when the map on screen was already in the folder.</summary>
    public static readonly FuncValueConverter<FlowStep, string> PreviewGoHomeLabel =
        new(static step => step == FlowStep.Done ? "Process another" : "Close map");

    /// <summary>A Verify report row's at-a-glance glyph.</summary>
    public static readonly IValueConverter VerifyGlyph =
        new FuncValueConverter<VerifyStatus, string>(status => status switch
        {
            VerifyStatus.Ok => "✅",
            VerifyStatus.Attention => "⚠️",
            _ => "❌",
        });
}
