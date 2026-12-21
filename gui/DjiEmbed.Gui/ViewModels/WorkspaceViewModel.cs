using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using CommunityToolkit.Mvvm.ComponentModel;
using CommunityToolkit.Mvvm.Input;
using DjiEmbed.Gui.Services;

namespace DjiEmbed.Gui.ViewModels;

/// <summary>
/// The single-window workspace (GUI 2.0 spec 2026-07-18): source + mode
/// strip + action on the left; the right pane's idle/running/done/failed
/// states are driven by the inherited <see cref="FlowStep"/>.
/// </summary>
public partial class WorkspaceViewModel : FlowViewModel
{
    private readonly IMapServer _mapServer;
    private readonly Action _openCliDiscovery;
    private readonly Func<string?>? _cliResolver;
    private readonly Func<bool> _previewAvailable;
    private readonly Func<string, FolderContents> _inspectFolder;
    private readonly GuiStateStore _stateStore;

    public WorkspaceViewModel(string? cli, DjiEmbedRunner runner,
        IMapServer mapServer, Action openCliDiscovery,
        Func<string?>? cliResolver = null,
        Func<bool>? previewAvailable = null,
        Func<string, FolderContents>? folderInspector = null,
        GuiStateStore? stateStore = null)
        : base(cli, runner, static () => { })
    {
        _mapServer = mapServer;
        _openCliDiscovery = openCliDiscovery;
        _cliResolver = cliResolver;
        _previewAvailable = previewAvailable
            ?? (static () => WebViewSupport.IsLikelyAvailable);
        // The folder scan is injectable (#340): FolderInspector is static
        // and deliberately has no early exit, so only a seam lets a test
        // hold a scan open and prove the busy window is closed.
        _inspectFolder = folderInspector ?? FolderInspector.Inspect;
        FlightOptions.PropertyChanged += (_, e) =>
        {
            OnPropertyChanged(nameof(CommandPreview));
            if (e.PropertyName == nameof(FlightMapOptionsViewModel.Recursive))
            {
                Reproject();
            }
        };
        PhotoOptions.PropertyChanged += (_, e) =>
        {
            OnPropertyChanged(nameof(CommandPreview));
            OnPropertyChanged(nameof(PhotoLinksCannotReachOriginals));
            if (e.PropertyName == nameof(PhotoMapOptionsViewModel.Recursive))
            {
                Reproject();
            }
        };
        EmbedOptions.PropertyChanged += (_, _) =>
            OnPropertyChanged(nameof(CommandPreview));
        ConvertOptions.PropertyChanged += (_, _) =>
            OnPropertyChanged(nameof(CommandPreview));
        VerifyOptions.PropertyChanged += (_, e) =>
        {
            OnPropertyChanged(nameof(CommandPreview));
            OnPropertyChanged(nameof(ActionVerb));
            if (e.PropertyName == nameof(VerifyOptionsViewModel.SubAction))
            {
                Reproject();
            }
        };
        PanoOptions.PropertyChanged += (_, _) =>
            OnPropertyChanged(nameof(CommandPreview));
        Warnings.CollectionChanged += (_, _) =>
            OnPropertyChanged(nameof(ShowDoneWarnings));
        VerifyCards.CollectionChanged += (_, _) =>
            OnPropertyChanged(nameof(ShowDoneWarnings));

        _stateStore = stateStore ?? GuiStateStore.Ephemeral();
        Tools = new ToolsViewModel(runner,
            () => CliPath ??= _cliResolver?.Invoke(), _stateStore,
            () => IsBusy);
        Tools.PropertyChanged += (_, e) =>
        {
            if (e.PropertyName == nameof(ToolsViewModel.IsInstalling))
            {
                OnPropertyChanged(nameof(CanRun));
                RunCommand.NotifyCanExecuteChanged();
            }
        };
        foreach (var f in _stateStore.ExistingRecents())
        {
            RecentFolders.Add(f);
        }
        RecentFolders.CollectionChanged += (_, _) =>
            OnPropertyChanged(nameof(ShowRecentFolders));
    }

    /// <summary>
    /// Opens a served map URL with the OS default handler — the user's
    /// browser. A test seam in the <see cref="DjiEmbed.Gui.Views.WorkspaceView.WebViewGate"/>
    /// mould, defaulting to the real launch, so headless tests can pin it
    /// and assert the browser-fallback path without spawning anything.
    /// </summary>
    internal Action<string> UrlLauncher { get; set; } = static url =>
        Process.Start(new ProcessStartInfo(url) { UseShellExecute = true });

    /// <summary>Curated option state for the Flight map mode (M3b). Feeds both
    /// the run and the CLI strip; any change re-raises <see cref="CommandPreview"/>.</summary>
    public FlightMapOptionsViewModel FlightOptions { get; } = new();

    /// <summary>Curated option state for the Photo map mode (M3c). Feeds both
    /// the run and the CLI strip; any change re-raises <see cref="CommandPreview"/>.</summary>
    public PhotoMapOptionsViewModel PhotoOptions { get; } = new();

    /// <summary>Curated option state for the Embed telemetry mode (M3d). Feeds
    /// both the run and the CLI strip; any change re-raises <see cref="CommandPreview"/>.</summary>
    public EmbedTelemetryOptionsViewModel EmbedOptions { get; } = new();

    /// <summary>Curated option state for the Convert telemetry mode (M4a). Feeds
    /// both the run and the CLI strip; any change re-raises <see cref="CommandPreview"/>.</summary>
    public ConvertOptionsViewModel ConvertOptions { get; } = new();

    /// <summary>Curated option state for the Verify mode (M4b). Feeds both
    /// the run and the CLI strip; any change re-raises <see cref="CommandPreview"/>
    /// and the sub-action-shaped <see cref="ActionVerb"/>.</summary>
    public VerifyOptionsViewModel VerifyOptions { get; } = new();

    /// <summary>Curated option state for the 360° views mode (#532). Feeds
    /// both the editor launch and the CLI strip; any change re-raises
    /// <see cref="CommandPreview"/>.</summary>
    public PanoEditOptionsViewModel PanoOptions { get; } = new();

    /// <summary>The top bar's Tools chip: tool health, the ExifTool
    /// install and the launch update question (#642).</summary>
    public ToolsViewModel Tools { get; }

    public IReadOnlyList<WorkspaceMode> Modes => WorkspaceMode.All;

    [ObservableProperty]
    public partial string? SelectedFolder { get; set; }

    [ObservableProperty]
    public partial string? SelectedFile { get; set; }

    /// <summary>The one source chip's text: a folder shows its full path, a
    /// file just its name (the path is long and the name is what identifies
    /// the clip).</summary>
    public string? SourceDisplay =>
        SelectedFolder ?? (SelectedFile is { } f ? Path.GetFileName(f) : null);

    /// <summary>The source chip's first line: the folder or file name, or
    /// an invitation while nothing is picked.</summary>
    public string SourceTitle =>
        SelectedFolder is { } d ? DisplayPath.Leaf(d)
        : SelectedFile is { } f ? DisplayPath.Leaf(f)
        : "No footage yet";

    /// <summary>The source chip's second line: once scanned, what the folder
    /// holds ("3 flight logs · 12 photos"); before that, where it lives; or
    /// that a single file is loaded. The full path is the chip's tooltip.</summary>
    public string SourceDetail =>
        SelectedFolder is { } d
            ? _files is { } files ? FolderSummary.ChipCounts(files) : DisplayPath.Parent(d)
        : SelectedFile is not null ? "Single file"
        : "Drop a folder, or pick one";

    public bool HasSource => SelectedFolder is not null || SelectedFile is not null;

    /// <summary>Recent folders that still exist — the hero's quick
    /// re-entry list (M5a), most-recent-first, rebuilt on every push.</summary>
    public ObservableCollection<string> RecentFolders { get; } = [];

    /// <summary>The hero shows recents only while there is nothing else
    /// to look at: no source selected, no run in flight.</summary>
    public bool ShowRecentFolders =>
        RecentFolders.Count > 0 && SourceDisplay is null && !IsBusy;

    /// <summary>Where the folder picker starts: the most recent folder
    /// still on disk, or null for the picker's own default.</summary>
    public string? MostRecentExistingFolder =>
        _stateStore.ExistingRecents().FirstOrDefault();

    [ObservableProperty]
    public partial WorkspaceMode SelectedMode { get; set; } = WorkspaceMode.All[0];

    [ObservableProperty]
    public partial WorkspaceMode? SuggestedMode { get; set; }

    /// <summary>True once the user has picked a mode themselves; the
    /// starting selection is where the strip happens to open, not a
    /// choice. Session-only, like every other mode-related state — the
    /// persisted state is folders and window bounds, nothing else.</summary>
    private bool _modeChosenByUser;

    /// <summary>Set while the app follows its own folder suggestion, so
    /// <see cref="OnSelectedModeChanged"/> can tell that apart from a
    /// click on the mode strip.</summary>
    private bool _adoptingSuggestion;

    /// <summary>The suggestion is worth showing only when it differs from
    /// what is selected; repeating the current mode back at the user is
    /// noise.</summary>
    public bool ShowModeSuggestion =>
        SuggestedMode is not null && SuggestedMode != SelectedMode;

    private void AdoptSuggestion(WorkspaceMode mode)
    {
        _adoptingSuggestion = true;
        try
        {
            SelectedMode = mode;
        }
        finally
        {
            _adoptingSuggestion = false;
        }
    }

    [ObservableProperty]
    public partial bool AllGood { get; set; }

    /// <summary>
    /// True from the first line of a run to its last — including the folder
    /// scan that precedes <see cref="FlowViewModel.Step"/> becoming
    /// <see cref="FlowStep.Running"/> (#340). Everything that feeds a run
    /// (folder, mode, options) freezes on this, so the CLI strip's promise
    /// — what is shown is what runs — holds for the whole run.
    /// </summary>
    [ObservableProperty]
    public partial bool IsBusy { get; private set; }

    partial void OnIsBusyChanged(bool value)
    {
        Tools.InstallExifToolCommand.NotifyCanExecuteChanged();
        ShowSetupReportCommand.NotifyCanExecuteChanged();
        OpenExistingMapCommand.NotifyCanExecuteChanged();
        OnPropertyChanged(nameof(ShowRecentFolders));
    }

    public ObservableCollection<SetupItem> SetupItems { get; } = [];

    /// <summary>The last Verify run's report rows (M4b), rendered as
    /// cards in the done pane.</summary>
    public ObservableCollection<VerifyCard> VerifyCards { get; } = [];

    [ObservableProperty]
    public partial string? VerifyHeadline { get; set; }

    /// <summary>Maps this folder already had when it was picked (#328) —
    /// what is on disk, independent of the selected mode.</summary>
    public ObservableCollection<ExistingMap> ExistingMaps { get; } = [];

    [ObservableProperty]
    public partial string? PreviewUrl { get; set; }

    [ObservableProperty]
    public partial string? PreviewPath { get; set; }

    /// <summary>A map was made but the inline preview can't render here —
    /// the done-card explains once, calmly.</summary>
    [ObservableProperty]
    public partial bool PreviewUnavailable { get; set; }

    /// <summary>Done pane, card flavour (setup, embed, degraded maps).</summary>
    public bool ShowDoneCard => Step == FlowStep.Done && PreviewUrl is null;

    /// <summary>Inline-map pane: a finished run's map, or one the folder
    /// already had and the user asked to see (#328).</summary>
    public bool ShowPreview =>
        PreviewUrl is not null
        && (Step == FlowStep.Done || Step == FlowStep.Pick);

    /// <summary>The hero empty state: nothing picked, nothing to show.</summary>
    public bool ShowIdle => Step == FlowStep.Pick && !HasSource && PreviewUrl is null;

    /// <summary>The folder summary (#642): a source is picked and the pane
    /// has nothing better to show (no run, result or open map).</summary>
    public bool ShowSummary => Step == FlowStep.Pick && HasSource && PreviewUrl is null;

    /// <summary>True while the picked folder is being read; the summary
    /// says so instead of showing a stale table.</summary>
    [ObservableProperty]
    public partial bool IsScanning { get; private set; }

    /// <summary>What the pane's table shows for the current source and
    /// mode; null while scanning or with no source.</summary>
    [ObservableProperty]
    public partial FolderSummaryView? Summary { get; private set; }

    /// <summary>The picked folder's files from its one scan; mode and option
    /// changes re-project these without reading the disk again.</summary>
    private IReadOnlyList<FolderFile>? _files;

    /// <summary>The single-file source's row, when a file is picked.</summary>
    private FolderFile? _singleFile;

    /// <summary>Bumped by every folder pick, file pick and clear: a scan
    /// owns the state only while its generation is still the latest.</summary>
    private int _scanGeneration;

    /// <summary>Any other source change ends a folder scan's claim on the
    /// pane, so the scanning state can't outlive it.</summary>
    private void AbandonScan()
    {
        _scanGeneration++;
        IsScanning = false;
    }

    private SummaryOptions CurrentSummaryOptions => new(
        FlightOptions.Recursive, PhotoOptions.Recursive, VerifyOptions.SubAction);

    /// <summary>Rebuilds <see cref="Summary"/> from memory. While scanning
    /// it stays empty; with nothing held (an unreadable folder) the last
    /// message stands.</summary>
    private void Reproject()
    {
        if (IsScanning)
        {
            return;
        }
        if (_singleFile is { } file)
        {
            Summary = FolderSummary.ForFile(file, SelectedMode.Kind);
        }
        else if (_files is { } files)
        {
            Summary = FolderSummary.Project(files, SelectedMode.Kind, CurrentSummaryOptions);
        }
    }

    /// <summary>The three pane gates all derive from Step + PreviewUrl, so
    /// every writer of either has to re-raise all three.</summary>
    private void RaiseGateChanged()
    {
        OnPropertyChanged(nameof(ShowDoneCard));
        OnPropertyChanged(nameof(ShowPreview));
        OnPropertyChanged(nameof(ShowIdle));
        OnPropertyChanged(nameof(ShowSummary));
    }

    protected override void OnStepChangedCore(FlowStep value)
    {
        RaiseGateChanged();
        OpenExistingMapCommand.NotifyCanExecuteChanged();
    }

    partial void OnPreviewUrlChanged(string? value) => RaiseGateChanged();

    /// <summary>The action button lights up as soon as a run could work,
    /// and stays dark while ExifTool installs (a run mid-install could
    /// find half a tool).</summary>
    public bool CanRun =>
        (SelectedFolder is not null || SelectedFile is not null)
        && !Tools.IsInstalling;

    /// <summary>Whether the Flight map options panel applies to the current mode.</summary>
    public bool IsFlightMapMode => SelectedMode.Kind == WorkspaceModeKind.FlightMap;

    /// <summary>Whether the Photo map options panel applies to the current mode.</summary>
    public bool IsPhotoMapMode => SelectedMode.Kind == WorkspaceModeKind.PhotoMap;

    /// <summary>Whether the Embed telemetry options panel applies to the current mode.</summary>
    public bool IsEmbedMode => SelectedMode.Kind == WorkspaceModeKind.Embed;

    /// <summary>Whether the Convert telemetry options panel applies to the current mode.</summary>
    public bool IsConvertMode => SelectedMode.Kind == WorkspaceModeKind.Convert;

    /// <summary>Whether the Verify options panel applies to the current mode.</summary>
    public bool IsVerifyMode => SelectedMode.Kind == WorkspaceModeKind.Verify;

    /// <summary>The 360° view editor mode (#440) is selected.</summary>
    public bool IsPanoEditMode =>
        SelectedMode.Kind == WorkspaceModeKind.PanoEdit;

    /// <summary>Validate pairing needs a folder — a single file greys its
    /// segment out (the M4b enablement table).</summary>
    public bool VerifyValidateEnabled => SelectedFile is null;

    /// <summary>Sun check needs a single file — a folder greys its
    /// segment out.</summary>
    public bool VerifySunEnabled => SelectedFolder is null;

    /// <summary>The one inline sentence that explains the one greyed
    /// sub-action segment (at most one is ever disabled: a file disables
    /// only Validate, a folder only Sun). Null when nothing is greyed.</summary>
    public string? VerifySubActionNote =>
        SelectedFile is not null
            ? "Validate pairing compares a whole folder of videos with "
              + "their flight logs — choose a folder."
            : SelectedFolder is not null
                ? "Sun check reads one flight log or video — drop a "
                  + "single file."
                : null;

    /// <summary>The action button's verb. Verify is the one mode whose
    /// verb follows a sub-action switch; everywhere else it is the mode's
    /// own.</summary>
    public string ActionVerb =>
        SelectedMode.Kind == WorkspaceModeKind.Verify
            ? VerifyOptions.SubAction switch
            {
                VerifySubAction.Check => "Check metadata",
                VerifySubAction.Validate => "Validate pairing",
                VerifySubAction.Sun => "Check the sun",
                _ => throw new ArgumentOutOfRangeException(
                    nameof(VerifyOptions), VerifyOptions.SubAction, null),
            }
            : SelectedMode.Verb;

    /// <summary>The done card's raw warning list hides while a Verify
    /// report is showing: validate and verify-sun emit their findings
    /// BOTH as warning events and in the summary, and the report is the
    /// curated rendering of the same facts.</summary>
    public bool ShowDoneWarnings =>
        Warnings.Count > 0 && VerifyCards.Count == 0;

    /// <summary>The Save-as override only exists for single-file sources:
    /// the CLI's batch loop writes every output beside its source.</summary>
    public bool ConvertSaveApplies => SelectedFile is not null;

    /// <summary>
    /// True when a Photo map's "Save map to" override would leave the pins
    /// unable to find the original photos. <c>photomap --link-originals</c>
    /// writes each pin's href RELATIVE to the HTML file (the CLI's
    /// <c>--link-base</c> is never passed here, so it defaults to the mapped
    /// folder — see <c>geo/photomap.py</c>'s <c>_link_href</c>), and those
    /// hrefs are what power the embedded 360° panorama viewer (#305). Redirect
    /// the output elsewhere and every "open the original" link 404s, silently.
    /// The fix is not a curated <c>--link-base</c> control — that flag stays
    /// CLI-only by design — it's warning the user before they run. Any
    /// exception from the path APIs (an unparseable path mid-typing) yields
    /// false: a note computation must never throw into a binding.
    /// </summary>
    public bool PhotoLinksCannotReachOriginals
    {
        get
        {
            if (!PhotoOptions.LinkOriginals
                || string.IsNullOrWhiteSpace(PhotoOptions.Output)
                || SelectedFolder is null)
            {
                return false;
            }
            try
            {
                var outputDir = Path.GetDirectoryName(PhotoOptions.Output);
                if (string.IsNullOrEmpty(outputDir))
                {
                    return false;
                }
                var fullOutputDir =
                    Path.TrimEndingDirectorySeparator(Path.GetFullPath(outputDir));
                var fullSourceDir =
                    Path.TrimEndingDirectorySeparator(Path.GetFullPath(SelectedFolder));
                return !string.Equals(fullOutputDir, fullSourceDir,
                    StringComparison.OrdinalIgnoreCase);
            }
            catch (Exception)
            {
                return false;
            }
        }
    }

    /// <summary>
    /// The exact human-facing <c>dji-embed</c> command the current mode +
    /// folder would run — the CLI transparency strip (GUI 2.0 spec, M3a).
    /// Uses a <c>&lt;folder&gt;</c> placeholder before a folder is picked so
    /// the strip teaches the command shape from the idle state. Never shows
    /// <c>--progress jsonl</c> (an execution detail added by the runner).
    /// </summary>
    public string CommandPreview
    {
        get
        {
            var folder = SelectedFolder
                ?? (SelectedMode.Sources.HasFlag(SourceKinds.Folder) ? "<folder>" : null);
            // folder! is safe in the three explicit arms below: each of those
            // modes has Sources including Folder, so the line above yields the
            // "<folder>" placeholder (never null) when no folder is picked.
            var argv = SelectedMode.Kind switch
            {
                WorkspaceModeKind.FlightMap =>
                    CommandBuilder.FlightMap(folder!, FlightOptions.ToOptions()),
                WorkspaceModeKind.PhotoMap =>
                    CommandBuilder.PhotoMap(folder!, PhotoOptions.ToOptions()),
                WorkspaceModeKind.Embed =>
                    CommandBuilder.Embed(folder!, EmbedOptions.ToOptions()),
                WorkspaceModeKind.Convert =>
                    SelectedFile is { } file
                        ? CommandBuilder.Convert(file, batch: false,
                            ConvertOptions.ToOptions())
                        : CommandBuilder.Convert(folder!, batch: true,
                            ConvertOptions.ToOptions()),
                WorkspaceModeKind.Verify =>
                    CommandBuilder.Verify(
                        SelectedFile ?? SelectedFolder ?? "<source>",
                        VerifyOptions.ToOptions()),
                WorkspaceModeKind.PanoEdit =>
                    CommandBuilder.PanoEdit(folder!, PanoOptions.FullResolution),
                _ => CommandBuilder.Build(SelectedMode.Kind, folder),
            };
            return CommandLine.Format("dji-embed", argv);
        }
    }

    partial void OnSelectedFolderChanged(string? value)
    {
        // Whatever was scanned belongs to the old folder.
        _files = null;
        OnPropertyChanged(nameof(ShowIdle));
        OnPropertyChanged(nameof(ShowSummary));
        if (value is not null)
        {
            SelectedFile = null;
            if (VerifyOptions.SubAction == VerifySubAction.Sun)
            {
                VerifyOptions.SubAction = VerifySubAction.Check;
            }
        }
        OnPropertyChanged(nameof(CanRun));
        OnPropertyChanged(nameof(CommandPreview));
        OnPropertyChanged(nameof(PhotoLinksCannotReachOriginals));
        OnPropertyChanged(nameof(SourceDisplay));
        OnPropertyChanged(nameof(SourceTitle));
        OnPropertyChanged(nameof(SourceDetail));
        OnPropertyChanged(nameof(HasSource));
        OnPropertyChanged(nameof(ConvertSaveApplies));
        OnPropertyChanged(nameof(VerifyValidateEnabled));
        OnPropertyChanged(nameof(VerifySunEnabled));
        OnPropertyChanged(nameof(VerifySubActionNote));
        OnPropertyChanged(nameof(ShowRecentFolders));
        RunCommand.NotifyCanExecuteChanged();
    }

    partial void OnSelectedFileChanged(string? value)
    {
        _singleFile = null;
        OnPropertyChanged(nameof(ShowIdle));
        OnPropertyChanged(nameof(ShowSummary));
        if (value is not null)
        {
            SelectedFolder = null;
            if (VerifyOptions.SubAction == VerifySubAction.Validate)
            {
                // A disabled segment must not stay selected: the strip and
                // the action button would describe a run this source can't
                // feed.
                VerifyOptions.SubAction = VerifySubAction.Check;
            }
        }
        OnPropertyChanged(nameof(CanRun));
        OnPropertyChanged(nameof(CommandPreview));
        OnPropertyChanged(nameof(SourceDisplay));
        OnPropertyChanged(nameof(SourceTitle));
        OnPropertyChanged(nameof(SourceDetail));
        OnPropertyChanged(nameof(HasSource));
        OnPropertyChanged(nameof(ConvertSaveApplies));
        OnPropertyChanged(nameof(VerifyValidateEnabled));
        OnPropertyChanged(nameof(VerifySunEnabled));
        OnPropertyChanged(nameof(VerifySubActionNote));
        OnPropertyChanged(nameof(ShowRecentFolders));
        RunCommand.NotifyCanExecuteChanged();
    }

    partial void OnSuggestedModeChanged(WorkspaceMode? value) =>
        OnPropertyChanged(nameof(ShowModeSuggestion));

    partial void OnSelectedModeChanged(WorkspaceMode value)
    {
        // Anything that is not the app following its own suggestion is the
        // user choosing (the mode strip binds SelectedItem straight to this
        // property), and a choice outranks a suggestion from then on.
        if (!_adoptingSuggestion)
        {
            _modeChosenByUser = true;
        }
        DismissSetupReport();
        Reproject();
        OnPropertyChanged(nameof(ShowModeSuggestion));
        OnPropertyChanged(nameof(CanRun));
        OnPropertyChanged(nameof(CommandPreview));
        OnPropertyChanged(nameof(IsFlightMapMode));
        OnPropertyChanged(nameof(IsPhotoMapMode));
        OnPropertyChanged(nameof(IsEmbedMode));
        OnPropertyChanged(nameof(IsConvertMode));
        OnPropertyChanged(nameof(IsVerifyMode));
        OnPropertyChanged(nameof(IsPanoEditMode));
        OnPropertyChanged(nameof(ActionVerb));
        RunCommand.NotifyCanExecuteChanged();
    }

    protected override string GenericFailureMessage =>
        SelectedMode.FailureMessage;

    /// <summary>
    /// An absolute output override ("Save map to", "Save copies to")
    /// belongs to the source it was chosen for — carried to a new source it
    /// either overwrites that source's outputs or writes nowhere the new
    /// source shows. Every other option (tile style, privacy, container,
    /// popup fields, title, timezone, ...) is deliberately app-session
    /// state that survives a source change (GUI 2.0 spec).
    ///
    /// A new source (or none) disowns everything derived from the
    /// old one: the previous run's outputs/warnings, per-source output
    /// overrides, the browsed/primed preview. Shared by SetFolderAsync,
    /// SetFile and ClearSource so the three doors stay in step.
    /// </summary>
    private void ResetDerivedSourceState()
    {
        DismissSetupReport();
        ExistingMaps.Clear();
        Outputs.Clear();
        Warnings.Clear();
        VerifyCards.Clear();
        VerifyHeadline = null;
        FlightOptions.Output = "";
        PhotoOptions.Output = "";
        EmbedOptions.Output = "";
        ConvertOptions.Output = "";
        ResetPreview();
    }

    /// <summary>
    /// Folder drop/pick: remember it, suggest the likely mode. A new folder
    /// is a fresh start — Done/Failed flip back to the idle pane. Ignored
    /// while a run is in flight.
    /// </summary>
    public async Task SetFolderAsync(string folder)
    {
        if (IsBusy)
        {
            return;
        }
        SelectedFolder = folder;
        Summary = null;
        // The previous folder's maps must not sit under this folder's
        // "Reading the folder…" with live Open buttons.
        ExistingMaps.Clear();
        var generation = ++_scanGeneration;
        IsScanning = true;
        // One background pass: the classification the mode suggestion needs,
        // the map probe that depends on its timestamps, and the per-file list
        // the summary projects (#642).
        (FolderContents contents, IReadOnlyList<ExistingMap> maps) scan;
        try
        {
            scan = await Task.Run(() =>
            {
                var contents = _inspectFolder(folder);
                return (contents, ExistingMapFinder.Find(folder, contents));
            });
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException)
        {
            // A drive pulled or a folder locked between pick and scan: say
            // so in the pane rather than crash the (async void) pick.
            if (generation == _scanGeneration)
            {
                IsScanning = false;
                SuggestedMode = null;
                ResetDerivedSourceState();
                Summary = new FolderSummaryView(
                    SelectedMode.Title, "", "", "", null, [], null,
                    "This folder can't be read.");
                Step = FlowStep.Pick;
            }
            return;
        }
        // A second pick, a file pick or a clear can land while this scan is
        // in flight; whichever came last owns the state, so a scan that has
        // been overtaken just stops.
        if (generation != _scanGeneration)
        {
            return;
        }
        _files = scan.contents.Files;
        IsScanning = false;
        OnPropertyChanged(nameof(SourceDetail));
        // Flight logs, or videos that may carry telemetry inside (#572),
        // point at Flight map; photos at Photo map. Nothing suggests Embed
        // any more: a video either has its SRT (a flight source already)
        // or lacks it (a telemetry candidate now), so Embed is a choice.
        SuggestedMode =
            scan.contents.HasFlightLogs || scan.contents.HasTelemetryVideos
                ? WorkspaceMode.Of(WorkspaceModeKind.FlightMap)
            : scan.contents.HasPhotos ? WorkspaceMode.Of(WorkspaceModeKind.PhotoMap)
            : null;
        // A suggestion must not defeat a choice the user has already made
        // and that still works here: picking 360° views and then the pano
        // folder used to snap straight back to Photo map, every time, since
        // any folder with photos suggests Photo map (#476). Switch only
        // when nothing was chosen yet, or when what was chosen has nothing
        // to work with in this folder; otherwise the hint carries it.
        if (SuggestedMode is not null
            && (!_modeChosenByUser || !SelectedMode.Fits(scan.contents)))
        {
            AdoptSuggestion(SuggestedMode);
        }
        // A new folder is a fresh start: the previous run's outputs and
        // warnings must not frame a map that was already sitting here.
        ResetDerivedSourceState();
        foreach (var map in scan.maps)
        {
            ExistingMaps.Add(map);
        }
        Reproject();
        Step = FlowStep.Pick;
    }

    /// <summary>
    /// Single-file pick (M4a): the mirror of <see cref="SetFolderAsync"/> for
    /// modes that take one telemetry file. No inspector scan and no
    /// existing-map probe — both are folder concepts — so this is synchronous
    /// and has no overtake race to re-check.
    /// </summary>
    public void SetFile(string path)
    {
        if (IsBusy)
        {
            return;
        }
        AbandonScan();
        SelectedFile = path;
        _singleFile = FolderInspector.Describe(path);
        SuggestedMode = WorkspaceMode.Of(WorkspaceModeKind.Convert);
        // Same rule as the folder pick (#476): Verify also takes a single
        // file, so someone who chose it and then picked one keeps it.
        if (!_modeChosenByUser || !SelectedMode.Sources.HasFlag(SourceKinds.File))
        {
            AdoptSuggestion(SuggestedMode);
        }
        ResetDerivedSourceState();
        Reproject();
        Step = FlowStep.Pick;
    }

    [RelayCommand]
    private void ClearSource()
    {
        // Inert while a run is in flight: pulling the source out from under
        // a running job would also discard the output overrides. IsBusy
        // spans the run's folder scan too, and RunAsync's ownership
        // re-check after the scan stays as defence in depth.
        if (IsBusy)
        {
            return;
        }
        AbandonScan();
        SelectedFolder = null;
        SelectedFile = null;
        SuggestedMode = null;
        Summary = null;
        ResetDerivedSourceState();
        Step = FlowStep.Pick;
    }

    [RelayCommand]
    private void OpenCliDiscovery() => _openCliDiscovery();

    [RelayCommand]
    private void ShowInFolder()
    {
        if (PreviewPath is not null)
        {
            Reveal.InFolder(PreviewPath);
        }
    }

    /// <summary>A run started on this folder (M5a MRU signal): push it,
    /// rebuild the pruned display list.</summary>
    private void RememberFolder(string folder)
    {
        _stateStore.PushRecent(folder);
        RefreshRecents();
    }

    /// <summary>Rebuilds the displayed recents list from the store, pruned to
    /// folders that still exist. Shared by <see cref="RememberFolder"/> (a
    /// fresh push) and <see cref="ChooseRecentAsync"/> (a stale entry found
    /// dead at click time). Skips the rebuild when nothing changed — every
    /// run start lands here, and Clear+Add churn re-renders for nothing.</summary>
    private void RefreshRecents()
    {
        var existing = _stateStore.ExistingRecents();
        if (!existing.SequenceEqual(RecentFolders))
        {
            RecentFolders.Clear();
            foreach (var f in existing)
            {
                RecentFolders.Add(f);
            }
        }
        OnPropertyChanged(nameof(MostRecentExistingFolder));
    }

    /// <summary>Hero recents click: identical to dropping the folder.
    /// The list prunes at seed and on push, not on filesystem change —
    /// an SD card ejected mid-session leaves a dead entry, and clicking
    /// it must drop it, not crash in the folder scan.</summary>
    [RelayCommand]
    private async Task ChooseRecentAsync(string folder)
    {
        if (!Directory.Exists(folder))
        {
            RefreshRecents();
            return;
        }
        await SetFolderAsync(folder);
    }

    /// <summary>A run owns the preview pane while it is in flight. Private:
    /// it raises no PropertyChanged, so nothing may bind it — a button gets
    /// this gate from the command's own CanExecute.</summary>
    private bool CanOpenExistingMap => !IsBusy;

    /// <summary>
    /// Show a map the folder already had, in the pane a finished run would
    /// use. Mirrors <see cref="PrimePreviewAsync"/>, except that a preview
    /// which can't render falls back to the browser rather than an
    /// explanatory card: the user asked for this one map, and the browser
    /// answers that ask.
    /// </summary>
    [RelayCommand(CanExecute = nameof(CanOpenExistingMap))]
    private async Task OpenExistingMapAsync(ExistingMap map)
    {
        // Browsing an existing map is real work with the folder (M5a).
        if (SelectedFolder is { } mapFolder)
        {
            RememberFolder(mapFolder);
        }
        if (!_previewAvailable() || CliPath is null)
        {
            // OpenOutputCoreAsync still routes through the map server, so the
            // browser gets an http:// URL and the 360° viewer keeps working.
            await OpenOutputCoreAsync(map.Path);
            return;
        }
        string? url;
        try
        {
            // Browsing isn't part of a flow — nothing cancels it.
            url = await _mapServer.GetUrlAsync(
                CliPath, map.Path, CancellationToken.None);
        }
        // Nothing to cancel back to — any failure, cancellation included,
        // just means "browser instead". (PrimePreviewAsync rethrows
        // OperationCanceledException because it runs inside a flow.)
        catch (Exception)
        {
            url = null;
        }
        if (url is null)
        {
            // base., not the override: the override's first move is another
            // GetUrlAsync, and this one just failed.
            await base.OpenOutputCoreAsync(map.Path);
            return;
        }
        PreviewPath = map.Path;   // path first: the view reads it when the URL lands
        PreviewUrl = url;
    }

    [RelayCommand]
    private void ShowExistingMapInFolder(ExistingMap map) =>
        Reveal.InFolder(map.Path);

    /// <summary>"Process another": back to idle, keep folder and mode.</summary>
    protected override void GoHomeCore()
    {
        ResetPreview();
        // The other door into Pick, where a map the folder already had can
        // render: the finished run's outputs and warnings must not follow it.
        Outputs.Clear();
        Warnings.Clear();
        VerifyCards.Clear();
        VerifyHeadline = null;
        Step = FlowStep.Pick;
    }

    private void ResetPreview()
    {
        PreviewUrl = null;
        PreviewPath = null;
        PreviewUnavailable = false;
    }

    /// <summary>
    /// After a successful map run: point the pane's WebView at the first
    /// HTML output over the local server (#305 — file:// blocks the pano
    /// viewer). Runs inside the flow so Done appears with the URL already
    /// in hand; a preview that can't happen never fails the run.
    /// </summary>
    private async Task<bool> PrimePreviewAsync()
    {
        string? html = null;
        foreach (var output in Outputs)
        {
            if (output.EndsWith(".html", StringComparison.OrdinalIgnoreCase))
            {
                html = output;
                break;
            }
        }
        if (html is null)
        {
            return true;
        }
        try
        {
            if (!_previewAvailable() || CliPath is null)
            {
                PreviewUnavailable = true;
                return true;
            }
            var url = await _mapServer.GetUrlAsync(CliPath, html, FlowToken);
            if (url is null)
            {
                PreviewUnavailable = true;
                return true;
            }
            PreviewPath = html;      // path first: the view reads it when the URL lands
            PreviewUrl = url;
        }
        catch (OperationCanceledException)
        {
            throw;   // ExecuteFlowAsync maps this to Step = Pick.
        }
        catch (Exception)
        {
            PreviewUnavailable = true;
        }
        return true;
    }

    [RelayCommand(CanExecute = nameof(CanRun))]
    private async Task RunAsync()
    {
        // A run starting on a folder is the MRU signal (M5a) — before
        // anything can fail, so guard-blocked runs still count: the user
        // chose to work with this folder. File runs have no folder and
        // don't push.
        if (SelectedFile is null && SelectedFolder is { } mruFolder)
        {
            RememberFolder(mruFolder);
        }
        // Busy for the run's entire lifetime, from before the folder scan:
        // AsyncRelayCommand only covers the button, and Step only turns
        // Running later, inside ExecuteFlowAsync (#340).
        IsBusy = true;
        try
        {
            await RunCoreAsync();
        }
        finally
        {
            IsBusy = false;
        }
    }

    private async Task RunCoreAsync()
    {
        CliPath ??= _cliResolver?.Invoke();
        if (!EnsureCli())
        {
            return;
        }
        SetupItems.Clear();
        VerifyCards.Clear();
        VerifyHeadline = null;
        AllGood = false;
        // Captured with the folder and options below: SelectedMode is a
        // bare bindable property, so only captures guarantee a mid-scan
        // change cannot pair this run's folder with another mode.
        var mode = SelectedMode;
        if (mode.Kind == WorkspaceModeKind.PanoEdit
            && SelectedFolder is { } panoFolder && SelectedFile is null)
        {
            // No runner child here: the editor IS the product, launched
            // through the same stdin-lifeline contract as the serve
            // preview and shown in the preview pane (#440).
            ResetPreview();
            await ExecuteFlowAsync(async () =>
            {
                var url = await _mapServer.GetEditorUrlAsync(
                    CliPath!, panoFolder, PanoOptions.FullResolution,
                    FlowToken);
                if (url is null)
                {
                    Fail("The 360° view editor could not be started — "
                         + "check that the folder contains 360° panoramas "
                         + "(equirectangular JPGs).");
                    return false;
                }
                if (_previewAvailable())
                {
                    PreviewPath = panoFolder;  // path first: view reads it
                    PreviewUrl = url;          // when the URL lands
                }
                else
                {
                    // No WebView2: the editor still works — in the
                    // default browser (same open pattern as outputs).
                    Process.Start(
                        new ProcessStartInfo(url) { UseShellExecute = true });
                }
                return true;
            });
            return;
        }
        // A file in the slot with a folder-only mode selected: say which folder
        // the mode wants instead of failing into the CLI's usage error (#346
        // discipline — reach-aware guidance in the panel's own language).
        if (SelectedFile is not null && !mode.Sources.HasFlag(SourceKinds.File))
        {
            Fail(mode.Kind switch
            {
                WorkspaceModeKind.FlightMap =>
                    "Flight map works on a folder of footage — pick the folder "
                    + "that holds your flights, not a single file.",
                WorkspaceModeKind.PhotoMap =>
                    "Photo map works on a folder of pictures — pick the folder "
                    + "that holds your photos, not a single file.",
                WorkspaceModeKind.Embed =>
                    "Embed telemetry works on a folder of videos with their .SRT "
                    + "flight logs — pick that folder, not a single file.",
                WorkspaceModeKind.PanoEdit =>
                    "The 360° view editor works on a folder of panoramas — "
                    + "pick the folder that holds them, not a single file.",
                _ => throw new ArgumentOutOfRangeException(nameof(mode), mode.Kind, null),
            });
            return;
        }
        if (mode.Kind == WorkspaceModeKind.Convert && SelectedFile is { } source)
        {
            // No folder, no scan, no overtake window: snapshot and go.
            var single = ConvertOptions.ToOptions();
            ResetPreview();
            await ExecuteFlowAsync(async () =>
                await RunStepAsync("Converting…",
                    CommandBuilder.Convert(source, batch: false, single))
                && await PrimePreviewAsync());
            return;
        }
        if (mode.Kind == WorkspaceModeKind.Verify && SelectedFile is { } vfile)
        {
            var vopts = VerifyOptions.ToOptions();
            // The greyed switch removes shape mismatches, but not this
            // content one: check reads embedded metadata and a .SRT
            // sidecar has none — say so instead of showing three ✗ (#346
            // discipline).
            var sidecar =
                vfile.EndsWith(".srt", StringComparison.OrdinalIgnoreCase) ? ".SRT"
                : vfile.EndsWith(".ass", StringComparison.OrdinalIgnoreCase) ? ".ASS"
                : null;
            if (vopts.SubAction == VerifySubAction.Check && sidecar is not null)
            {
                Fail("Check metadata reads the video or photo itself — a "
                     + sidecar + " flight log has no embedded metadata to "
                     + "check. Use Sun check for flight logs.");
                return;
            }
            ResetPreview();
            await RunVerifyAsync(vfile, vopts);
            return;
        }
        if (SelectedFolder is not { } folder)
        {
            return;
        }
        // The folder can vanish between selection and Run — an ejected
        // SD card is the realistic path (#354). Catch it before the scan
        // throws on the UI thread, and let the hero list drop the dead
        // entry too.
        if (!Directory.Exists(folder))
        {
            RefreshRecents();
            Fail("That folder is no longer there — was the card ejected? "
                + "Pick it again.");
            return;
        }
        // Option snapshots are taken BEFORE the awaited scan: the strip
        // shows this exact command when the button is pressed, and a run
        // owns what it showed — a mid-scan edit must not repair into it.
        var flight = FlightOptions.ToOptions();
        var photo = PhotoOptions.ToOptions();
        var embed = EmbedOptions.ToOptions();
        var convert = ConvertOptions.ToOptions();
        var verify = VerifyOptions.ToOptions();
        var contents = await Task.Run(() => _inspectFolder(folder));
        // The scan runs before ExecuteFlowAsync sets Step = Running, so the
        // folder can be cleared or replaced underneath us while it is in
        // flight. The newest pick owns the state — same rule SetFolderAsync
        // applies to itself — so a run whose folder is gone just stops.
        if (SelectedFolder != folder)
        {
            return;
        }
        // Reset only now, past the awaited scan: clearing the preview any
        // earlier flashes the stale done card while a live map is still up.
        ResetPreview();
        // The scan is recursive, but embed reads one directory level and
        // the map commands recurse only with -r — so each guard asks "is
        // the media where THIS command will look" (#333, #338), and the
        // guidance names the panel's own controls, never the CLI's flags.
        switch (mode.Kind)
        {
            case WorkspaceModeKind.FlightMap
                when !(flight.Recursive
                    ? contents.HasFlightLogs || contents.HasTelemetryVideos
                    : contents.HasTopLevelFlightLogs
                      || contents.HasTopLevelTelemetryVideos):
                // "Drone videos" is deliberately loose: whether a video
                // without an .SRT really carries telemetry is the CLI's
                // call at run time (#572), and the guard must not pretend
                // to know.
                Fail(contents.HasFlightLogs || contents.HasTelemetryVideos
                    ? "Those flight logs or drone videos are in subfolders — "
                      + "turn on Include subfolders."
                    : "No flight logs (.SRT) or drone videos were found in that "
                      + "folder. Pick the folder that contains your footage"
                      + (flight.Recursive
                          ? " — subfolders are included automatically." : "."));
                return;
            case WorkspaceModeKind.FlightMap:
                await ExecuteFlowAsync(async () =>
                    await RunStepAsync(
                        "Mapping your flights…",
                        CommandBuilder.FlightMap(folder, flight))
                    && await PrimePreviewAsync());
                return;
            case WorkspaceModeKind.PhotoMap
                when !(photo.Recursive
                    ? contents.HasPhotos : contents.HasTopLevelPhotos):
                Fail(contents.HasPhotos
                    ? "Those photos are in subfolders — turn on "
                      + "Include subfolders."
                    : "No photos were found in that folder. Pick the folder "
                      + "that contains your pictures"
                      + (photo.Recursive
                          ? " — subfolders are included automatically." : "."));
                return;
            case WorkspaceModeKind.PhotoMap:
                // --link-originals defaults on: it's what powers the embedded
                // 360° panorama viewer (#305). Its relative hrefs only
                // resolve while the map stays in the photo folder — both are
                // now user choices, and PhotoLinksCannotReachOriginals is
                // what warns before a redirected "Save map to" breaks them.
                await ExecuteFlowAsync(async () =>
                    await RunStepAsync(
                        "Mapping your photos…",
                        CommandBuilder.PhotoMap(folder, photo))
                    && await PrimePreviewAsync());
                return;
            case WorkspaceModeKind.Embed when !contents.HasTopLevelVideos:
                // embed has no recursive form at all, so subfolder-only
                // videos would end as a "Done" card over a zero-file
                // warning run (#338) — say so before spending the run.
                Fail(contents.HasVideos
                    ? "The videos are in subfolders, and Embed reads only "
                      + "the folder you pick — pick the subfolder that "
                      + "holds the videos."
                    : "No videos (.MP4) were found in that folder. Pick the "
                      + "folder that holds the drone videos together with "
                      + "their .SRT flight logs.");
                return;
            case WorkspaceModeKind.Embed:
                await ExecuteFlowAsync(() => RunStepAsync(
                    "Embedding flight data into new copies…",
                    CommandBuilder.Embed(folder, embed)));
                return;
            case WorkspaceModeKind.Convert
                when !(contents.HasTopLevelFlightLogs || contents.HasTopLevelVideos
                       || contents.HasTopLevelTelemetryVideos):
                // convert -b globs one directory level (flight logs, videos
                // and the action-camera containers, #614) and has no
                // recursive flag at all — same reach rule as embed (#333/#338).
                Fail(contents.HasFlightLogs || contents.HasVideos
                     || contents.HasTelemetryVideos
                    ? "Those files are in subfolders — Convert reads only the "
                      + "folder you pick. Pick the subfolder that holds the "
                      + "flight logs or videos."
                    : "No flight logs (.SRT) or drone videos were found in "
                      + "that folder. Pick the folder that holds the footage "
                      + "to convert.");
                return;
            case WorkspaceModeKind.Convert:
                await ExecuteFlowAsync(async () =>
                    await RunStepAsync("Converting…",
                        CommandBuilder.Convert(folder, batch: true, convert))
                    && await PrimePreviewAsync());
                return;
            case WorkspaceModeKind.Verify
                when verify.SubAction == VerifySubAction.Check
                     && !(contents.HasTopLevelVideos || contents.HasTopLevelPhotos):
                // check expands one directory level (Task 1) — same reach
                // rule as embed/convert (#333, #338).
                Fail(contents.HasVideos || contents.HasPhotos
                    ? "Those files are in subfolders — Check reads only "
                      + "the folder you pick. Pick the subfolder that "
                      + "holds the videos or photos."
                    : "No videos or photos were found in that folder. "
                      + "Pick the folder that holds the drone footage to "
                      + "check.");
                return;
            case WorkspaceModeKind.Verify
                when verify.SubAction == VerifySubAction.Validate
                     && !contents.HasTopLevelVideos:
                // validate pairs each top-level .MP4 with its .SRT — no
                // top-level videos means a hollow "0 pairs" report.
                Fail(contents.HasVideos
                    ? "Those videos are in subfolders — Validate reads "
                      + "only the folder you pick. Pick the subfolder "
                      + "that holds the videos and their flight logs."
                    : "No videos (.MP4) were found in that folder. "
                      + "Validate pairing needs the folder that holds the "
                      + "videos together with their .SRT flight logs.");
                return;
            case WorkspaceModeKind.Verify:
                // Sun + folder is unreachable: the segment greys out and
                // the selection snaps back to Check on a folder pick.
                await RunVerifyAsync(folder, verify);
                return;
        }
    }

    /// <summary>
    /// One Verify run (M4b): all three sub-commands produce no outputs —
    /// their result summary IS the deliverable, parsed into the report
    /// cards the done pane renders. The RunSetupAsync idiom, not
    /// RunStepAsync: the summary must be read, not just the outputs.
    /// </summary>
    private Task RunVerifyAsync(string source, VerifyTelemetryOptions opts) =>
        ExecuteFlowAsync(async () =>
        {
            var status = opts.SubAction switch
            {
                VerifySubAction.Check => "Checking metadata…",
                VerifySubAction.Validate => "Validating pairs…",
                VerifySubAction.Sun => "Checking the sun…",
                _ => throw new ArgumentOutOfRangeException(
                    nameof(opts), opts.SubAction, null),
            };
            var result = await RunCliAsync(
                status, CommandBuilder.Verify(source, opts));
            if (result.ExitCode != 0
                || result.Terminal is not { Kind: ProgressEventKind.Result } t)
            {
                FailFrom(result);
                return false;
            }
            var report = opts.SubAction switch
            {
                VerifySubAction.Check => VerifyReport.FromCheck(t.Summary),
                VerifySubAction.Validate => VerifyReport.FromValidate(t.Summary),
                VerifySubAction.Sun => VerifyReport.FromSun(t.Summary),
                _ => throw new ArgumentOutOfRangeException(
                    nameof(opts), opts.SubAction, null),
            };
            VerifyHeadline = report.Headline;
            foreach (var card in report.Cards)
            {
                VerifyCards.Add(card);
            }
            return true;
        });

    /// <summary>The Tools popup's "Full report": today's setup checklist
    /// in the right pane, from a fresh doctor run, without touching the
    /// selected mode. A mode change, a new source or a run returns the
    /// pane to normal, as after any other done state.</summary>
    [RelayCommand(CanExecute = nameof(CanShowSetupReport))]
    private async Task ShowSetupReport()
    {
        CliPath ??= _cliResolver?.Invoke();
        if (!EnsureCli())
        {
            return;
        }
        IsBusy = true;
        try
        {
            SetupItems.Clear();
            VerifyCards.Clear();
            VerifyHeadline = null;
            AllGood = false;
            ResetPreview();
            await RunSetupAsync();
            _showingSetupReport = Step == FlowStep.Done;
        }
        finally
        {
            IsBusy = false;
        }
    }

    private bool CanShowSetupReport() => !IsBusy;

    /// <summary>True while the pane shows the setup report rather than a
    /// run's result: the report isn't tied to the mode or source, so
    /// changing either takes it away.</summary>
    private bool _showingSetupReport;

    private void DismissSetupReport()
    {
        if (!_showingSetupReport)
        {
            return;
        }
        _showingSetupReport = false;
        SetupItems.Clear();
        AllGood = false;
        if (Step == FlowStep.Done)
        {
            Step = FlowStep.Pick;
        }
    }

    private Task RunSetupAsync() => ExecuteFlowAsync(async () =>
    {
        var result = await RunCliAsync(
            "Checking…", CommandBuilder.Doctor());
        if (result.ExitCode != 0
            || result.Terminal is not { Kind: ProgressEventKind.Result } t)
        {
            FailFrom(result);
            return false;
        }
        foreach (var item in DoctorReport.Parse(t.Summary))
        {
            SetupItems.Add(item);
        }
        AllGood = t.Ok == true;
        // The report is the freshest health check there is: the chip follows.
        Tools.Apply(t.Summary);
        return true;
    });

    /// <summary>
    /// HTML maps open through the managed local server instead of file://,
    /// which blocks the 360° panorama viewer (#305). A server that fails to
    /// start falls back to the plain file open.
    /// </summary>
    protected override async Task OpenOutputCoreAsync(string path)
    {
        if (CliPath is not null
            && path.EndsWith(".html", StringComparison.OrdinalIgnoreCase))
        {
            // Opening an output isn't part of a flow — nothing cancels it.
            var url = await _mapServer.GetUrlAsync(
                CliPath, path, CancellationToken.None);
            if (url is not null)
            {
                UrlLauncher(url);
                return;
            }
        }
        await base.OpenOutputCoreAsync(path);
    }
}
