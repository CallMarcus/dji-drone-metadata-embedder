using Avalonia.Controls;
using Avalonia.Headless;
using Avalonia.Headless.XUnit;
using Avalonia.Styling;
using Avalonia.Threading;
using Avalonia.VisualTree;
using DjiEmbed.Gui.Services;
using DjiEmbed.Gui.ViewModels;
using DjiEmbed.Gui.Views;
using Xunit;

namespace DjiEmbed.Gui.Tests;

/// <summary>
/// Opt-in tooling, not a test of behaviour: renders the app's screens and
/// writes PNGs so visual changes can be reviewed without a Windows machine.
/// Each screen is written in light as name.png and in dark as name-dark.png.
/// </summary>
public class ScreenshotCaptureTests
{
    [AvaloniaFact]
    public void Captures_home_screen_to_png_when_requested()
    {
        var outPath = Environment.GetEnvironmentVariable("DJIEMBED_CAPTURE_PNG");
        Assert.SkipWhen(string.IsNullOrEmpty(outPath),
            "Set DJIEMBED_CAPTURE_PNG=<path.png> to capture the home screen.");

        var window = new MainWindow { DataContext = new MainViewModel() };
        Capture(window, outPath!);
    }

    /// <summary>
    /// Renders every view in every flow step with representative fake data
    /// and writes one PNG per screen into DJIEMBED_CAPTURE_DIR.
    /// </summary>
    [AvaloniaFact]
    public async Task Captures_every_screen_to_dir_when_requested()
    {
        var dir = Environment.GetEnvironmentVariable("DJIEMBED_CAPTURE_DIR");
        Assert.SkipWhen(string.IsNullOrEmpty(dir),
            "Set DJIEMBED_CAPTURE_DIR=<dir> to capture all screens.");
        Directory.CreateDirectory(dir!);

        string Png(string name) => Path.Combine(dir!, name + ".png");
        static Action NoOp() => () => { };

        Capture(new MainWindow { DataContext = new MainViewModel() },
            Png("home"));

        var workspace = new WorkspaceViewModel(
            null, new DjiEmbedRunner(), new FakeMapServer(null), NoOp(),
            previewAvailable: static () => false);
        CaptureView(new WorkspaceView { DataContext = workspace },
            Png("workspace-pick"));

        // The folder summary (#642): a synthetic trip folder, fed through
        // the inspector seam so the shown paths read like a real Windows
        // machine rather than a temp dir.
        var summary = DemoTripWorkspace();
        await summary.SetFolderAsync(DemoTrip);
        summary.ExistingMaps.Add(new ExistingMap(DemoTrip + @"\flightmap.html",
            "Flight map", DateTime.UtcNow.AddDays(-2), Stale: true));
        CaptureView(new WorkspaceView { DataContext = summary },
            Png("workspace-summary-flight"));
        summary.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        CaptureView(new WorkspaceView { DataContext = summary },
            Png("workspace-summary-embed"));

        var dragged = new WorkspaceView { DataContext = workspace };
        FolderPicking.SetDragOver(dragged.FindControl<Border>("DropZone")!, true);
        CaptureView(dragged, Png("workspace-pick-dragover"));

        workspace.Step = FlowStep.Running;
        workspace.StatusText = "Embedding your flight data…";
        workspace.CurrentItem = "DJI_0042.MP4";
        workspace.Current = 3;
        workspace.Total = 12;
        CaptureView(new WorkspaceView { DataContext = workspace },
            Png("workspace-running"));

        workspace.Step = FlowStep.Done;
        workspace.Outputs.Add(@"C:\Users\demo\Videos\flight\photo_map.html");
        workspace.Outputs.Add(@"C:\Users\demo\Videos\flight\flight_map.html");
        workspace.Warnings.Add("DJI_0007.MP4: skipped — no matching .SRT flight log");
        CaptureView(new WorkspaceView { DataContext = workspace },
            Png("workspace-done"));

        var setupDone = new WorkspaceViewModel(
            null, new DjiEmbedRunner(), new FakeMapServer(null), NoOp(),
            previewAvailable: static () => false);
        setupDone.Step = FlowStep.Done;
        setupDone.AllGood = true;
        setupDone.SetupItems.Add(new SetupItem(
            "Video tools (FFmpeg)", true, "version 7.1"));
        setupDone.SetupItems.Add(new SetupItem(
            "Photo tools (ExifTool)", true, "version 13.29"));
        CaptureView(new WorkspaceView { DataContext = setupDone },
            Png("workspace-setup-done"));

        var failed = new WorkspaceViewModel(
            null, new DjiEmbedRunner(), new FakeMapServer(null), NoOp(),
            previewAvailable: static () => false);
        failed.Step = FlowStep.Failed;
        failed.ErrorMessage = "Something went wrong while embedding the "
            + "flight data. Your original videos were not changed.";
        failed.ErrorDetails = string.Join('\n',
            Enumerable.Range(1, 30).Select(i => $"ffmpeg: pass {i} …"))
            + "\nTraceback (most recent call last):\n"
            + "  File \"processor.py\", line 214, in embed\n"
            + "RuntimeError: ffmpeg exited with code 1";
        CaptureView(new WorkspaceView { DataContext = failed },
            Png("workspace-failed"));

        var failedOpen = new WorkspaceView { DataContext = failed };
        var failedWindow = new Window
        {
            Width = 1140, Height = 720, Content = failedOpen,
        };
        failedWindow.Show();
        Dispatcher.UIThread.RunJobs();
        foreach (var expander in failedWindow.GetVisualDescendants()
                     .OfType<Expander>().ToList())
        {
            expander.IsExpanded = true;
        }
        Capture(failedWindow, Png("workspace-failed-details"));

        var discovery = new CliDiscoveryViewModel(null, NoOp());
        CaptureView(new CliDiscoveryView { DataContext = discovery },
            Png("cli-discovery"), width: 560, height: 520);
    }

    /// <summary>
    /// Done step with an inline map preview: toolbar plus the preview
    /// inset. The view's WebView gate is pinned false, so the pane shows
    /// the calm fallback note instead of a NativeWebView — deterministic
    /// on every host (constructing the control headlessly would fail
    /// asynchronously on display-less CI), and better for layout review
    /// than the blank pane it used to render. Deliberately a separate
    /// method rather than part of
    /// Captures_every_screen_to_dir_when_requested: this one exercises
    /// the attach path, and that is kept isolated from the main matrix
    /// run — don't merge them.
    /// </summary>
    [AvaloniaFact]
    public void Captures_preview_state_to_dir_when_requested()
    {
        var dir = Environment.GetEnvironmentVariable("DJIEMBED_CAPTURE_DIR");
        Assert.SkipWhen(string.IsNullOrEmpty(dir),
            "Set DJIEMBED_CAPTURE_DIR=<dir> to capture the preview state.");
        Directory.CreateDirectory(dir!);

        var vm = new WorkspaceViewModel(
            null, new DjiEmbedRunner(), new FakeMapServer(null), () => { },
            previewAvailable: static () => false);
        // Forward slashes, unlike the other fake paths: the toolbar shows
        // Path.GetFileName(PreviewPath), and on the Linux capture host
        // that only splits on '/' — backslashes would render whole.
        vm.PreviewPath = "C:/Users/demo/Videos/flight/flight_map.html";
        vm.PreviewUrl = "http://127.0.0.1:1/flight_map.html";
        vm.Step = FlowStep.Done;
        // Gate before DataContext: assigning the DataContext fires
        // SyncPreview immediately, which would otherwise probe for real.
        var view = new WorkspaceView { WebViewGate = static () => false };
        view.DataContext = vm;
        CaptureView(view, Path.Combine(dir!, "workspace-preview.png"));
    }

    [AvaloniaFact]
    public void Captures_hero_recents_to_dir_when_requested()
    {
        var dir = Environment.GetEnvironmentVariable("DJIEMBED_CAPTURE_DIR");
        Assert.SkipWhen(string.IsNullOrEmpty(dir),
            "Set DJIEMBED_CAPTURE_DIR=<dir> to capture the hero recents.");
        Directory.CreateDirectory(dir!);

        var vm = new WorkspaceViewModel(
            null, new DjiEmbedRunner(), new FakeMapServer(null), () => { },
            previewAvailable: static () => false);
        // Straight into the shown list: the store only returns folders that
        // exist, and this picture is the README's, so it must read like a
        // user's Windows machine, never the capture host's temp dir.
        vm.RecentFolders.Add(@"C:\Users\demo\Videos\harbor-flight");
        vm.RecentFolders.Add(@"C:\Users\demo\Videos\alps-trip");
        var view = new WorkspaceView { WebViewGate = static () => false };
        view.DataContext = vm;
        CaptureView(view, Path.Combine(dir!, "workspace-hero-recents.png"));
    }

    /// <summary>
    /// Done step on a machine without a usable web view engine: the done
    /// card with the preview-unavailable note visible instead of the
    /// inline map, above the output row whose Open button the note
    /// points at.
    /// </summary>
    [AvaloniaFact]
    public void Captures_degraded_done_state_to_dir_when_requested()
    {
        var dir = Environment.GetEnvironmentVariable("DJIEMBED_CAPTURE_DIR");
        Assert.SkipWhen(string.IsNullOrEmpty(dir),
            "Set DJIEMBED_CAPTURE_DIR=<dir> to capture the degraded state.");
        Directory.CreateDirectory(dir!);

        var vm = new WorkspaceViewModel(
            null, new DjiEmbedRunner(), new FakeMapServer(null), () => { },
            previewAvailable: static () => false);
        vm.Outputs.Add(@"C:\Users\demo\Videos\flight\flight_map.html");
        vm.PreviewUnavailable = true;
        vm.Step = FlowStep.Done;
        // No PreviewUrl is set, so nothing attaches — but pin the gate
        // anyway so this capture can never construct a WebView on any host.
        var view = new WorkspaceView { WebViewGate = static () => false };
        view.DataContext = vm;
        CaptureView(view,
            Path.Combine(dir!, "workspace-done-degraded.png"));
    }

    /// <summary>
    /// Pick step on a folder an earlier run already mapped: the
    /// "Already in this folder" zone at its tallest — both map kinds, one
    /// of them stale — so the left column's fold can be reviewed in the
    /// exact case that inserts it above OPTIONS.
    /// </summary>
    [AvaloniaFact]
    public void Captures_existing_maps_panel_to_dir_when_requested()
    {
        var dir = Environment.GetEnvironmentVariable("DJIEMBED_CAPTURE_DIR");
        Assert.SkipWhen(string.IsNullOrEmpty(dir),
            "Set DJIEMBED_CAPTURE_DIR=<dir> to capture the existing-maps panel.");
        Directory.CreateDirectory(dir!);

        var vm = new WorkspaceViewModel(
            null, new DjiEmbedRunner(), new FakeMapServer(null), () => { },
            previewAvailable: static () => false);
        vm.SelectedFolder = @"C:\Users\demo\Videos\flight";
        vm.ExistingMaps.Add(new ExistingMap(
            @"C:\Users\demo\Videos\flight\flightmap.html", "Flight map",
            DateTime.UtcNow.AddDays(-2), Stale: true));
        vm.ExistingMaps.Add(new ExistingMap(
            @"C:\Users\demo\Videos\flight\photomap.html", "Photo map",
            DateTime.UtcNow.AddHours(-3), Stale: false));
        var view = new WorkspaceView { WebViewGate = static () => false };
        view.DataContext = vm;
        CaptureView(view, Path.Combine(dir!, "workspace-existing-maps.png"));
    }

    internal const string DemoTrip = @"C:\Users\demo\Videos\Bled June";

    /// <summary>A workspace whose folder scan returns a fixed, synthetic
    /// trip: three DJI clips with their logs, one clip without, twelve
    /// photos. No disk involved.</summary>
    internal static WorkspaceViewModel DemoTripWorkspace()
    {
        var when = new DateTime(2026, 6, 14, 12, 0, 0, DateTimeKind.Utc);
        FolderFile F(string name, long size, string? log = null) =>
            new(DemoTrip + "\\" + name, name,
                FolderInspector.KindOf(Path.GetExtension(name).ToLowerInvariant())!.Value,
                Path.GetExtension(name).ToLowerInvariant(), size, when,
                TopLevel: true, InProcessed: false, log);
        List<FolderFile> files =
        [
            F("DJI_20260614101203_0001_D.MP4", 3_328_599_000, ".srt"),
            F("DJI_20260614101203_0001_D.SRT", 412_000),
            F("DJI_20260614103010_0002_D.MP4", 4_294_967_000, ".srt"),
            F("DJI_20260614103010_0002_D.SRT", 618_000),
            F("DJI_20260614110542_0003_D.MP4", 3_865_470_000, ".srt"),
            F("DJI_20260614110542_0003_D.SRT", 480_000),
            F("DJI_0007.MP4", 429_496_000),
            .. Enumerable.Range(1, 12).Select(i => F($"DJI_20260614_{i:0000}.JPG", 6_200_000)),
        ];
        var contents = new FolderContents(
            HasFlightLogs: true, HasPhotos: true, HasVideos: true,
            HasTopLevelFlightLogs: true, HasTopLevelPhotos: true, HasTopLevelVideos: true,
            NewestFlightLogUtc: when, NewestPhotoUtc: when,
            HasTelemetryVideos: true, HasTopLevelTelemetryVideos: true)
        {
            Files = files,
        };
        return new WorkspaceViewModel(
            null, new DjiEmbedRunner(), new FakeMapServer(null), () => { },
            previewAvailable: static () => false,
            folderInspector: _ => contents);
    }

    /// <summary>
    /// The Photo map curated options (M3c): once at its defaults with
    /// Advanced closed — the state a novice actually meets — and once with
    /// Advanced open, Fuzz chosen and popup details unticked, which is the
    /// only state that renders the fuzz caveat and the "Use default" reset.
    /// </summary>
    [AvaloniaFact]
    public async Task Captures_photo_map_options_to_dir_when_requested()
    {
        var dir = Environment.GetEnvironmentVariable("DJIEMBED_CAPTURE_DIR");
        Assert.SkipWhen(string.IsNullOrEmpty(dir),
            "Set DJIEMBED_CAPTURE_DIR=<dir> to capture the Photo map options.");
        Directory.CreateDirectory(dir!);

        var vm = DemoTripWorkspace();
        await vm.SetFolderAsync(DemoTrip);
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.PhotoMap);
        var view = new WorkspaceView { WebViewGate = static () => false };
        view.DataContext = vm;
        // Taller than the app's 720: the point of this capture is to review
        // the whole panel at once, which the real window scrolls to reach.
        CaptureView(view, Path.Combine(dir!, "workspace-photo-options.png"),
            height: 1100);

        vm.PhotoOptions.SelectedPrivacy = vm.PhotoOptions.PrivacyOptions
            .Single(p => p.Value == MapPrivacy.Fuzz);
        vm.PhotoOptions.ShowCamera = false;
        vm.PhotoOptions.ShowAltitude = false;
        vm.PhotoOptions.Output = @"C:\Users\demo\Desktop\holiday-map.html";
        var opened = new WorkspaceView { WebViewGate = static () => false };
        opened.DataContext = vm;
        var window = new Window { Width = 1140, Height = 1400, Content = opened };
        window.Show();
        Dispatcher.UIThread.RunJobs();
        opened.FindControl<Expander>("PhotoAdvanced")!.IsExpanded = true;
        // The expander reveals its content with an animation; without
        // advancing the headless render clock the capture catches it
        // half-open and the Advanced rows are clipped away.
        for (var i = 0; i < 80; i++)
        {
            AvaloniaHeadlessPlatform.ForceRenderTimerTick();
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();
        }
        Capture(window, Path.Combine(dir!, "workspace-photo-options-advanced.png"));
    }

    /// <summary>
    /// The Embed telemetry curated options (M3d): once at its defaults with
    /// Advanced closed — the state a novice actually meets — and once with
    /// Advanced open, "Remove GPS entirely" chosen and the launch point
    /// ticked, the only state that renders the emptied-home note and the
    /// "Use default" reset.
    /// </summary>
    [AvaloniaFact]
    public void Captures_embed_options_to_dir_when_requested()
    {
        var dir = Environment.GetEnvironmentVariable("DJIEMBED_CAPTURE_DIR");
        Assert.SkipWhen(string.IsNullOrEmpty(dir),
            "Set DJIEMBED_CAPTURE_DIR=<dir> to capture the Embed options.");
        Directory.CreateDirectory(dir!);

        var vm = new WorkspaceViewModel(
            null, new DjiEmbedRunner(), new FakeMapServer(null), () => { },
            previewAvailable: static () => false);
        vm.SelectedFolder = @"C:\Users\demo\Videos\flight";
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        var view = new WorkspaceView { WebViewGate = static () => false };
        view.DataContext = vm;
        // Taller than the app's 720: the point of this capture is to review
        // the whole panel at once, which the real window scrolls to reach.
        CaptureView(view, Path.Combine(dir!, "workspace-embed-options.png"),
            height: 1100);

        vm.EmbedOptions.SelectedPrivacy = vm.EmbedOptions.PrivacyOptions
            .Single(p => p.Value == TelemetryPrivacy.Drop);
        vm.EmbedOptions.ExtractHome = true;
        vm.EmbedOptions.DatAuto = true;
        vm.EmbedOptions.Output = @"C:\Users\demo\Desktop\embedded";
        var opened = new WorkspaceView { WebViewGate = static () => false };
        opened.DataContext = vm;
        var window = new Window { Width = 1140, Height = 1400, Content = opened };
        window.Show();
        Dispatcher.UIThread.RunJobs();
        opened.FindControl<Expander>("EmbedAdvanced")!.IsExpanded = true;
        // The expander reveals its content with an animation; without
        // advancing the headless render clock the capture catches it
        // half-open and the Advanced rows are clipped away. Interleaved
        // ticks are required — one big tick count does NOT settle it.
        for (var i = 0; i < 80; i++)
        {
            AvaloniaHeadlessPlatform.ForceRenderTimerTick();
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();
        }
        Capture(window, Path.Combine(dir!, "workspace-embed-options-advanced.png"));
    }

    /// <summary>
    /// The Convert curated options (M4a): a single telemetry file selected
    /// (so the save-as row applies, unlike the folder-source captures
    /// above) with KML chosen so the footprint section renders, and
    /// Advanced open — the state that shows the panel's full shape: the
    /// format/privacy combos, the footprint controls, and the tz/save-as
    /// Advanced rows together.
    /// </summary>
    [AvaloniaFact]
    public void Captures_convert_options_to_dir_when_requested()
    {
        var dir = Environment.GetEnvironmentVariable("DJIEMBED_CAPTURE_DIR");
        Assert.SkipWhen(string.IsNullOrEmpty(dir),
            "Set DJIEMBED_CAPTURE_DIR=<dir> to capture the Convert options.");
        Directory.CreateDirectory(dir!);

        var vm = new WorkspaceViewModel(
            null, new DjiEmbedRunner(), new FakeMapServer(null), () => { },
            previewAvailable: static () => false);
        vm.SetFile(@"C:\Users\demo\Videos\flight\DJI_0001.SRT");
        vm.ConvertOptions.SelectedFormat = vm.ConvertOptions.Formats
            .Single(f => f.Key == "kml");
        var view = new WorkspaceView { WebViewGate = static () => false };
        view.DataContext = vm;
        // Taller than the app's 720: the point of this capture is to review
        // the whole panel at once, which the real window scrolls to reach.
        var window = new Window { Width = 1140, Height = 1400, Content = view };
        window.Show();
        Dispatcher.UIThread.RunJobs();
        view.FindControl<Expander>("ConvertAdvanced")!.IsExpanded = true;
        // The expander reveals its content with an animation; without
        // advancing the headless render clock the capture catches it
        // half-open and the Advanced rows are clipped away. Interleaved
        // ticks are required — one big tick count does NOT settle it.
        for (var i = 0; i < 80; i++)
        {
            AvaloniaHeadlessPlatform.ForceRenderTimerTick();
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();
        }
        Capture(window, Path.Combine(dir!, "workspace-convert-options-advanced.png"));
    }

    /// <summary>
    /// The Verify curated options (M4b): a folder selected (so the
    /// Validate segment is live and the Sun note explains why Sun check
    /// is greyed) with Validate pairing chosen and Advanced open — the
    /// state that shows the panel's full shape: the sub-action switch,
    /// the note, and the drift-threshold Advanced row together.
    /// </summary>
    [AvaloniaFact]
    public async Task Captures_verify_options_to_dir_when_requested()
    {
        var dir = Environment.GetEnvironmentVariable("DJIEMBED_CAPTURE_DIR");
        Assert.SkipWhen(string.IsNullOrEmpty(dir),
            "Set DJIEMBED_CAPTURE_DIR=<dir> to capture the Verify options.");
        Directory.CreateDirectory(dir!);

        var folder = Path.Combine(Path.GetTempPath(),
            "djiembed-capture-" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "DJI_0001.MP4"), "");

        var vm = new WorkspaceViewModel(
            null, new DjiEmbedRunner(), new FakeMapServer(null), () => { },
            previewAvailable: static () => false);
        await vm.SetFolderAsync(folder);
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Verify);
        var view = new WorkspaceView { WebViewGate = static () => false };
        view.DataContext = vm;
        var window = new Window { Width = 1140, Height = 1200, Content = view };
        window.Show();
        Dispatcher.UIThread.RunJobs();
        view.FindControl<RadioButton>("ValidateSubActionRadio")!.IsChecked = true;
        view.FindControl<Expander>("VerifyAdvanced")!.IsExpanded = true;
        // The expander reveals its content with an animation; without
        // advancing the headless render clock the capture catches it
        // half-open and the Advanced rows are clipped away. Interleaved
        // ticks are required — one big tick count does NOT settle it.
        for (var i = 0; i < 80; i++)
        {
            AvaloniaHeadlessPlatform.ForceRenderTimerTick();
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();
        }
        Capture(window, Path.Combine(dir!, "workspace-verify-options.png"));
    }

    /// <summary>
    /// One capture per workspace mode at option defaults — the state a
    /// novice meets — for the callmarcus.com mode pages. Folder modes use
    /// a fake selected folder; Convert uses a single fake .SRT (its
    /// save-as row applies to files); Verify needs a real temp folder
    /// because its panel gates on folder contents; Setup reuses the
    /// setup-done construction so the page shows the green checks.
    /// </summary>
    [AvaloniaFact]
    public async Task Captures_mode_defaults_to_dir_when_requested()
    {
        var dir = Environment.GetEnvironmentVariable("DJIEMBED_CAPTURE_DIR");
        Assert.SkipWhen(string.IsNullOrEmpty(dir),
            "Set DJIEMBED_CAPTURE_DIR=<dir> to capture the mode defaults.");
        Directory.CreateDirectory(dir!);

        string Png(string name) => Path.Combine(dir!, name + ".png");

        static WorkspaceViewModel NewVm() => new(
            null, new DjiEmbedRunner(), new FakeMapServer(null), () => { },
            previewAvailable: static () => false);

        static void CaptureMode(WorkspaceViewModel vm, string outPath)
        {
            var view = new WorkspaceView { WebViewGate = static () => false };
            view.DataContext = vm;
            CaptureView(view, outPath, height: 1100);
        }

        foreach (var (kind, name) in new (WorkspaceModeKind, string)[]
                 {
                     (WorkspaceModeKind.FlightMap, "mode-flight-map"),
                     (WorkspaceModeKind.PhotoMap, "mode-photo-map"),
                     (WorkspaceModeKind.Embed, "mode-embed"),
                 })
        {
            var vm = NewVm();
            vm.SelectedFolder = @"C:\Users\demo\Videos\flight";
            vm.SelectedMode = WorkspaceMode.Of(kind);
            CaptureMode(vm, Png(name));
        }

        var convert = NewVm();
        convert.SetFile(@"C:\Users\demo\Videos\flight\DJI_0001.SRT");
        CaptureMode(convert, Png("mode-convert"));

        var folder = Path.Combine(Path.GetTempPath(),
            "djiembed-capture-" + Guid.NewGuid().ToString("N")[..8]);
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "DJI_0001.MP4"), "");
        var verify = NewVm();
        await verify.SetFolderAsync(folder);
        // SetFolderAsync's real temp folder is only there to make the
        // panel's folder-gated state (VerifyValidateEnabled etc.) real —
        // the rendered PNG must never show the host's temp path, so swap
        // in the same fake Windows path every other mode capture uses.
        // Reassigning SelectedFolder (rather than calling SetFolderAsync
        // again) doesn't touch ExistingMaps/Outputs/Warnings or the
        // already-default SubAction, so the panel stays at its defaults.
        verify.SelectedFolder = @"C:\Users\demo\Videos\flight";
        verify.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Verify);
        CaptureMode(verify, Png("mode-verify"));

        var pano = NewVm();
        pano.SelectedFolder = @"C:\Users\demo\Photos\panoramas";
        pano.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.PanoEdit);
        CaptureMode(pano, Png("mode-360-views"));

        var setup = NewVm();
        setup.Step = FlowStep.Done;
        setup.AllGood = true;
        setup.SetupItems.Add(new SetupItem(
            "Video tools (FFmpeg)", true, "version 7.1"));
        setup.SetupItems.Add(new SetupItem(
            "Photo tools (ExifTool)", true, "version 13.29"));
        CaptureMode(setup, Png("mode-setup"));
    }

    private static void CaptureView(
        Control view, string outPath, double width = 1140, double height = 720)
    {
        // Doc pictures show a settled Tools chip, not the launch-time
        // "Checking tools…" that no probe will ever answer here.
        if (view.DataContext is WorkspaceViewModel { Tools.State: ToolsState.Checking } vm)
        {
            using var tools = System.Text.Json.JsonDocument.Parse(
                """{"tools": {"ffmpeg": {"present": true, "version": "7.1"}, "exiftool": {"present": true, "version": "13.69"}}}""");
            vm.Tools.Apply(tools.RootElement.Clone());
        }
        Capture(new Window { Width = width, Height = height, Content = view },
            outPath);
    }

    private static void Capture(Window window, string outPath)
    {
        window.RequestedThemeVariant = ThemeVariant.Light;
        window.Show();
        SaveFrame(window, outPath);
        // Switched while open, as when Windows changes theme (#646).
        window.RequestedThemeVariant = ThemeVariant.Dark;
        SaveFrame(window, Path.ChangeExtension(outPath, null) + "-dark.png");
        window.Close();
    }

    private static void SaveFrame(Window window, string outPath)
    {
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        // Let the M5b enter animations finish: captures must never show
        // a region mid-fade. Interleaved ticks are required.
        for (var i = 0; i < 80; i++)
        {
            AvaloniaHeadlessPlatform.ForceRenderTimerTick();
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();
        }

        var frame = window.CaptureRenderedFrame();
        Assert.NotNull(frame);
        frame!.Save(outPath, new Avalonia.Media.Imaging.PngBitmapEncoderOptions());
    }
}
