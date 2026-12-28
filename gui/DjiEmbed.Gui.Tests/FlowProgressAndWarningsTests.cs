using Avalonia.Controls;
using Avalonia.Headless.XUnit;
using Avalonia.LogicalTree;
using Avalonia.Threading;
using Avalonia.VisualTree;
using DjiEmbed.Gui.Services;
using DjiEmbed.Gui.ViewModels;
using DjiEmbed.Gui.Views;
using Xunit;

namespace DjiEmbed.Gui.Tests;

// #292: long runs should feel alive ("DJI_0042.MP4 (3 of 12)") and CLI
// warnings must reach the Done screen — a silent partial success looks
// like a full success.
public class FlowProgressAndWarningsTests : IDisposable
{
    private readonly string _dir =
        Directory.CreateTempSubdirectory("djiembed-flowprog-tests").FullName;

    public void Dispose() => Directory.Delete(_dir, recursive: true);

    private string MakeFolder()
    {
        var folder = Path.Combine(_dir, "footage");
        Directory.CreateDirectory(folder);
        File.WriteAllText(Path.Combine(folder, "DJI_0001.MP4"), "");
        File.WriteAllText(Path.Combine(folder, "DJI_0001.SRT"), "");
        return folder;
    }

    private static WorkspaceViewModel Vm(string? cli) =>
        new(cli, new DjiEmbedRunner(), new FakeMapServer(null), () => { },
            previewAvailable: static () => false);

    /// <summary>A sliding progress bar redraws the window on every frame,
    /// also while it is hidden: once a folder had been read, the bar for that
    /// kept the app busy at 14 % of a processor core on a Mac, against 1.4 %
    /// without it. So only a visible one may slide.</summary>
    [AvaloniaFact]
    public async Task Hidden_progress_bars_do_not_keep_sliding()
    {
        var vm = ScreenshotCaptureTests.DemoTripWorkspace();
        var view = new WorkspaceView { WebViewGate = static () => false };
        view.DataContext = vm;
        var window = new Window { Width = 1140, Height = 720, Content = view };
        window.Show();
        var tools = window.GetVisualDescendants().OfType<Button>()
            .First(b => b.Name == "ToolsChip");
        tools.Flyout!.ShowAt(tools);
        Dispatcher.UIThread.RunJobs();
        var flyout = (Control)((Flyout)tools.Flyout).Content!;

        void AssertOnlyVisibleBarsSlide(int sliding)
        {
            Dispatcher.UIThread.RunJobs();
            var bars = view.GetLogicalDescendants()
                .Concat(flyout.GetLogicalDescendants()).OfType<ProgressBar>()
                .Distinct().ToList();
            Assert.Equal(3, bars.Count);
            Assert.All(bars, b => Assert.True(
                b.IsEffectivelyVisible || !b.IsIndeterminate));
            Assert.Equal(sliding, bars.Count(b => b.IsIndeterminate));
        }

        AssertOnlyVisibleBarsSlide(0);
        await vm.SetFolderAsync(ScreenshotCaptureTests.DemoTrip);
        AssertOnlyVisibleBarsSlide(0);
        vm.Step = FlowStep.Running;
        AssertOnlyVisibleBarsSlide(1);
        vm.Total = 12;
        AssertOnlyVisibleBarsSlide(0);
        vm.Total = null;
        AssertOnlyVisibleBarsSlide(1);
        // A run that never reported a total still has none at the end.
        vm.Step = FlowStep.Done;
        AssertOnlyVisibleBarsSlide(0);
        vm.Step = FlowStep.Failed;
        AssertOnlyVisibleBarsSlide(0);
        tools.Flyout.Hide();
        window.Close();
    }

    [Fact]
    public void Progress_detail_names_the_file_and_the_count()
    {
        var vm = Vm(null);
        vm.CurrentItem = "DJI_0042.MP4";
        vm.Current = 3;
        vm.Total = 12;
        Assert.Equal("DJI_0042.MP4 (3 of 12)", vm.ProgressDetail);
    }

    [Fact]
    public void Progress_detail_without_a_total_is_just_the_file()
    {
        var vm = Vm(null);
        vm.CurrentItem = "DJI_0042.MP4";
        Assert.Equal("DJI_0042.MP4", vm.ProgressDetail);
    }

    [Fact]
    public void Progress_detail_without_an_item_is_null()
    {
        var vm = Vm(null);
        vm.Current = 3;
        vm.Total = 12;
        Assert.Null(vm.ProgressDetail);
    }

    [Fact]
    public async Task Warning_events_are_collected_for_the_done_screen()
    {
        var cli = FakeCli.WriteEventStream(_dir,
        [
            """{"v": 1, "event": "start", "command": "embed", "total": 3}""",
            """{"v": 1, "event": "warning", "message": "no matching SRT", "item": "DJI_0002.MP4"}""",
            """{"v": 1, "event": "warning", "message": "2 files skipped"}""",
            """{"v": 1, "event": "result", "ok": true, "outputs": ["/footage/processed"], "summary": {}}""",
        ]);
        var vm = Vm(cli);
        // The folder has both a video and a flight log, so it would suggest
        // flight-map mode — force Embed to keep this test's intent (an
        // embed run collecting warnings) unambiguous.
        await vm.SetFolderAsync(MakeFolder());
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        await vm.RunCommand.ExecuteAsync(null);
        Assert.Equal(FlowStep.Done, vm.Step);
        Assert.Equal(
            ["DJI_0002.MP4: no matching SRT", "2 files skipped"],
            vm.Warnings);
    }

    [Fact]
    public async Task Warnings_do_not_leak_into_the_next_run()
    {
        var cli = FakeCli.WriteEventStream(_dir,
        [
            """{"v": 1, "event": "start", "command": "embed", "total": 1}""",
            """{"v": 1, "event": "warning", "message": "one warning"}""",
            """{"v": 1, "event": "result", "ok": true, "outputs": [], "summary": {}}""",
        ]);
        var vm = Vm(cli);
        var folder = MakeFolder();
        await vm.SetFolderAsync(folder);
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        await vm.RunCommand.ExecuteAsync(null);
        await vm.RunCommand.ExecuteAsync(null);
        Assert.Equal(["one warning"], vm.Warnings);
    }

    [AvaloniaFact]
    public void Running_screen_shows_the_progress_detail()
    {
        var vm = Vm(null);
        vm.Step = FlowStep.Running;
        vm.StatusText = "Embedding your flight data…";
        vm.CurrentItem = "DJI_0042.MP4";
        vm.Current = 3;
        vm.Total = 12;
        var window = ShowView(new WorkspaceView { DataContext = vm });
        Assert.Contains(Texts(window), t => t == "DJI_0042.MP4 (3 of 12)");
    }

    [AvaloniaFact]
    public void Done_screen_shows_warnings()
    {
        var vm = Vm(null);
        vm.Step = FlowStep.Done;
        vm.Warnings.Add("DJI_0002.MP4: no matching SRT");
        vm.Warnings.Add("IMG_0001.JPG: no GPS position");
        var window = ShowView(new WorkspaceView { DataContext = vm });
        Assert.Contains(Texts(window),
            t => t?.Contains("no matching SRT") == true);
        Assert.Contains(Texts(window),
            t => t?.Contains("no GPS position") == true);
    }

    private static Window ShowView(Control view)
    {
        var window = new Window { Width = 1140, Height = 720, Content = view };
        window.Show();
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        return window;
    }

    private static List<string?> Texts(Window window) =>
        window.GetVisualDescendants().OfType<TextBlock>()
            .Where(t => t.IsEffectivelyVisible)
            .Select(t => t.Text).ToList();
}
