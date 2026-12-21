using System;
using System.Collections.ObjectModel;
using System.Diagnostics;
using System.IO;
using System.Text.Json;
using System.Threading.Tasks;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using DjiEmbed.Gui.Services;

namespace DjiEmbed.Gui.ViewModels;

public enum ToolsState
{
    /// <summary>The launch probe hasn't answered yet.</summary>
    Checking,
    Ready,
    Missing,
    /// <summary>No CLI, or doctor didn't produce a result: we don't know,
    /// and saying "missing" would be a false alarm.</summary>
    Unknown,
}

/// <summary>
/// The top bar's Tools chip (#642): tool health from one plain
/// <c>doctor</c> run per launch, the pinned ExifTool install, and the
/// launch update question (#319), which reads its consent from that
/// same run. Nothing here blocks the window: the chip says "Checking
/// tools…" until the run answers, and every failure is a neutral
/// "not checked", never red.
/// </summary>
public partial class ToolsViewModel : ViewModelBase
{
    private readonly DjiEmbedRunner _runner;
    private readonly Func<string?> _cli;
    private readonly GuiStateStore _store;
    private readonly Func<bool> _workspaceBusy;

    public ToolsViewModel(DjiEmbedRunner runner, Func<string?> cli,
        GuiStateStore store, Func<bool> workspaceBusy)
    {
        _runner = runner;
        _cli = cli;
        _store = store;
        _workspaceBusy = workspaceBusy;
    }

    /// <summary>Opens a URL with the OS default handler; a test seam.</summary>
    internal Action<string> UrlLauncher { get; set; } = static url =>
        Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ChipText), nameof(NeedsAttention))]
    public partial ToolsState State { get; private set; } = ToolsState.Checking;

    /// <summary>One row per tool doctor reported, novice-worded.</summary>
    public ObservableCollection<SetupItem> Items { get; } = [];

    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(ChipText))]
    [NotifyCanExecuteChangedFor(nameof(InstallExifToolCommand))]
    public partial bool ExifToolMissing { get; private set; }

    private bool _ffmpegMissing;

    public string ChipText => State switch
    {
        ToolsState.Checking => "Checking tools…",
        ToolsState.Ready => "Tools ready",
        ToolsState.Missing => (_ffmpegMissing, ExifToolMissing) switch
        {
            (true, true) => "Tools missing",
            (true, false) => "FFmpeg missing",
            _ => "ExifTool missing",
        },
        _ => "Tools: not checked",
    };

    /// <summary>The chip's small dot: something here wants a look.</summary>
    public bool NeedsAttention =>
        State == ToolsState.Missing || ShowUpdateQuestion || UpdateNote is not null;

    /// <summary>Refreshes health from any doctor result summary — the
    /// launch probe, a recheck, or the workspace's full report. A null
    /// or tool-less summary means "unknown", not "missing".</summary>
    private const string ExifToolLabel = "Photo tools (ExifTool)";

    public void Apply(JsonElement? doctorSummary)
    {
        var ffmpeg = DoctorReport.ToolPresence(doctorSummary, "ffmpeg");
        var exiftool = DoctorReport.ToolPresence(doctorSummary, "exiftool");
        Items.Clear();
        foreach (var item in DoctorReport.Parse(doctorSummary))
        {
            // A missing ExifTool has the Install button beneath it, which
            // says what to do; the reinstall advice would only repeat it.
            // FFmpeg has no installer and keeps its advice.
            Items.Add(exiftool == false && item.Label == ExifToolLabel
                ? item with { Detail = "Missing" }
                : item);
        }
        _ffmpegMissing = ffmpeg == false;
        ExifToolMissing = exiftool == false;
        State = ffmpeg is null && exiftool is null ? ToolsState.Unknown
            : _ffmpegMissing || ExifToolMissing ? ToolsState.Missing
            : ToolsState.Ready;
        OnPropertyChanged(nameof(ChipText));
    }

    private void MarkUnknown()
    {
        Items.Clear();
        _ffmpegMissing = false;
        ExifToolMissing = false;
        State = ToolsState.Unknown;
    }

    /// <summary>The launch entry point: one plain doctor run for health
    /// and consent; the online check (or the question) at most once per
    /// <see cref="UpdateCheck.MinInterval"/>. <paramref name="now"/> is
    /// injectable so the daily gate is assertable.</summary>
    public async Task StartAsync(DateTimeOffset? now = null)
    {
        var at = now ?? DateTimeOffset.UtcNow;
        var summary = await RunDoctorAsync([]);
        if (summary is null)
        {
            MarkUnknown();
            return;
        }
        Apply(summary);
        await ConsiderUpdateCheckAsync(UpdateCheck.Parse(summary), at);
    }

    [RelayCommand]
    private async Task CheckAgain()
    {
        State = ToolsState.Checking;
        var summary = await RunDoctorAsync([]);
        if (summary is null)
        {
            MarkUnknown();
            return;
        }
        Apply(summary);
    }

    // ----- ExifTool install ----------------------------------------------

    [ObservableProperty]
    [NotifyCanExecuteChangedFor(nameof(InstallExifToolCommand))]
    public partial bool IsInstalling { get; private set; }

    [ObservableProperty]
    public partial string? InstallError { get; private set; }

    [ObservableProperty]
    public partial string? InstallErrorDetails { get; private set; }

    private bool CanInstallExifTool() =>
        ExifToolMissing && !IsInstalling && !_workspaceBusy();

    /// <summary>The pinned, checksum-verified ExifTool the CLI provisions
    /// (<c>doctor --install exiftool</c>), then a fresh health check.</summary>
    [RelayCommand(CanExecute = nameof(CanInstallExifTool))]
    private async Task InstallExifTool()
    {
        if (_cli() is not { } cli)
        {
            MarkUnknown();
            return;
        }
        IsInstalling = true;
        InstallError = null;
        InstallErrorDetails = null;
        try
        {
            CliRunResult? result = null;
            try
            {
                result = await _runner.RunAsync(cli, ["doctor", "--install", "exiftool"]);
            }
            catch (Exception e) when (IsSpawnFailure(e))
            {
                InstallErrorDetails = e.Message;
            }
            // Success is ExifTool present afterwards. Doctor's own `ok` is
            // overall tool health, so it stays false while FFmpeg is
            // missing even though the install worked (sandbox, #642).
            if (result is { ExitCode: 0, Terminal: { Kind: ProgressEventKind.Result } t }
                && DoctorReport.ToolPresence(t.Summary, "exiftool") == true)
            {
                var summary = await RunDoctorAsync([]);
                if (summary is null)
                {
                    MarkUnknown();
                }
                else
                {
                    Apply(summary);
                }
                return;
            }
            InstallError =
                "ExifTool couldn't be installed. Check the internet connection and try again.";
            InstallErrorDetails ??= result?.StderrText;
        }
        finally
        {
            IsInstalling = false;
        }
    }

    // ----- launch update note (#319) -------------------------------------
    //
    // Doctor's opt-in online check, reused: the app never has a consent of
    // its own. The launch probe's result says whether the user ever
    // answered; unknown → doctor's one-time question shows in the Tools
    // popup, and the answer goes back as `doctor --online` / `--offline`
    // (the flag persists it, CLI and app agree from then on); yes →
    // `doctor --online` and, if PyPI knows a newer version, a one-line
    // note linking to the release page. At most once per day, nothing is
    // downloaded, nothing blocks, and every failure is silence.

    /// <summary>Doctor's one-time question, shown only while the remembered
    /// choice is unknown and this launch was due to ask.</summary>
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(NeedsAttention))]
    public partial bool ShowUpdateQuestion { get; set; }

    /// <summary>"Version X.Y.Z is available", or null when there is nothing
    /// to say (current, offline, declined, not due).</summary>
    [ObservableProperty]
    [NotifyPropertyChangedFor(nameof(NeedsAttention))]
    public partial string? UpdateNote { get; set; }

    /// <summary>The quiet "Look for new versions: on/off" line; empty while
    /// the choice is unknown (the question speaks then) or unreadable.</summary>
    [ObservableProperty]
    public partial string UpdateLine { get; private set; } = "";

    private string _releasesUrl =
        "https://github.com/CallMarcus/dji-drone-metadata-embedder/releases/latest";

    private async Task ConsiderUpdateCheckAsync(UpdateStatus? status, DateTimeOffset at)
    {
        if (status is null)
        {
            return;
        }
        SetUpdateLine(status.HardDisabled ? false : status.Consent);
        if (!UpdateCheck.IsDue(_store.State.LastUpdateCheck, at))
        {
            return;
        }
        if (status.HardDisabled)
        {
            // DJIEMBED_NO_UPDATE_CHECK=1: settled for today, no question.
            _store.MarkUpdateCheck(at);
            return;
        }
        switch (status.Consent)
        {
            case null:
                ShowUpdateQuestion = true;
                break;
            case false:
                _store.MarkUpdateCheck(at);
                break;
            case true:
                await RunOnlineCheckAsync(at);
                break;
        }
    }

    private void SetUpdateLine(bool? consent) => UpdateLine = consent switch
    {
        true => "Look for new versions: on",
        false => "Look for new versions: off",
        null => "",
    };

    [RelayCommand]
    private async Task AllowUpdateChecks()
    {
        ShowUpdateQuestion = false;
        SetUpdateLine(true);
        await RunOnlineCheckAsync(DateTimeOffset.UtcNow);
    }

    [RelayCommand]
    private async Task DeclineUpdateChecks()
    {
        ShowUpdateQuestion = false;
        SetUpdateLine(false);
        await RunDoctorAsync(["--offline"]);
        _store.MarkUpdateCheck(DateTimeOffset.UtcNow);
    }

    [RelayCommand]
    private void OpenReleasePage() => UrlLauncher(_releasesUrl);

    private async Task RunOnlineCheckAsync(DateTimeOffset at)
    {
        var status = UpdateCheck.Parse(await RunDoctorAsync(["--online"]));
        _store.MarkUpdateCheck(at);
        if (status is { Newer: true, Latest: { } latest })
        {
            _releasesUrl = status.ReleasesUrl ?? _releasesUrl;
            UpdateNote = $"Version {latest} is available";
        }
    }

    /// <summary>One doctor run; its result summary, or null when there is
    /// no CLI, it crashed, or it produced no result event.</summary>
    private async Task<JsonElement?> RunDoctorAsync(string[] flags)
    {
        if (_cli() is not { } cli)
        {
            return null;
        }
        try
        {
            var result = await _runner.RunAsync(cli, ["doctor", .. flags]);
            return result.Terminal is { Kind: ProgressEventKind.Result } t
                ? t.Summary
                : null;
        }
        catch (Exception e) when (IsSpawnFailure(e))
        {
            return null;
        }
    }

    private static bool IsSpawnFailure(Exception e) =>
        e is System.ComponentModel.Win32Exception
            or InvalidOperationException or IOException;
}
