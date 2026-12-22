using System.Text.Json;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Headless;
using Avalonia.Headless.XUnit;
using Avalonia.Threading;
using Avalonia.VisualTree;
using DjiEmbed.Gui.Services;
using DjiEmbed.Gui.ViewModels;
using DjiEmbed.Gui.Views;

namespace DjiEmbed.Gui.Tests;

/// <summary>
/// The top bar (#642): source chip, mode tabs, Tools chip. Hosted in the
/// full workspace, as the app hosts it.
/// </summary>
public class TopBarTests
{
    private static (Window Window, WorkspaceViewModel Vm) Show(
        double width = 1140, double height = 720)
    {
        var vm = new WorkspaceViewModel("unused", new DjiEmbedRunner(),
            new FakeMapServer(null), () => { }, previewAvailable: static () => false);
        // WebView gate false BEFORE DataContext: see WorkspaceScreenTests.
        var view = new WorkspaceView { WebViewGate = static () => false };
        view.DataContext = vm;
        var window = new Window { Content = view, Width = width, Height = height };
        window.Show();
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        return (window, vm);
    }

    private static T Named<T>(Window w, string name) where T : Control =>
        w.GetVisualDescendants().OfType<T>().Single(c => c.Name == name);

    private static string Texts(Control c) => string.Join(" ",
        c.GetVisualDescendants().OfType<TextBlock>().Select(t => t.Text ?? ""));

    [AvaloniaFact]
    public void Tabs_list_six_modes_without_setup()
    {
        var (w, _) = Show();
        var strip = Named<ListBox>(w, "ModeStrip");
        Assert.Equal(6, strip.ItemCount);
        Assert.DoesNotContain(strip.Items.Cast<WorkspaceMode>(), m => m.Title == "Setup");
        Assert.NotNull(strip.FindAncestorOfType<TopBar>());
    }

    [AvaloniaFact]
    public void Selecting_a_tab_changes_the_mode()
    {
        var (w, vm) = Show();
        Named<ListBox>(w, "ModeStrip").SelectedIndex = 2;
        Assert.Equal(WorkspaceModeKind.Embed, vm.SelectedMode.Kind);
    }

    // The hint comes and goes with every pick and tab switch; its line is
    // reserved so the panes below stay where they are.
    [AvaloniaFact]
    public void Suggestion_hint_does_not_move_the_panes()
    {
        var (w, vm) = Show();
        var pane = Named<Control>(w, "PreviewPane");
        var hint = Named<TextBlock>(w, "ModeSuggestionHint");
        double Top(Control c) => c.TranslatePoint(new Point(0, 0), w)!.Value.Y;
        var before = Top(pane);
        Assert.False(hint.IsVisible);

        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        vm.SuggestedMode = WorkspaceMode.Of(WorkspaceModeKind.FlightMap);
        Dispatcher.UIThread.RunJobs();
        w.UpdateLayout();
        Assert.True(hint.IsVisible);
        Assert.Equal(before, Top(pane));
        // Reserved means it fits: clear of the pane, not drawn over it.
        Assert.True(Top(hint) + hint.Bounds.Height <= Top(pane));
        Assert.True(hint.Bounds.Height >= hint.DesiredSize.Height - hint.Margin.Top - hint.Margin.Bottom);
    }

    // Flight map is the first screen a new user sees: the action and the
    // command line link are reachable without scrolling. 700 is what Windows
    // leaves of the default 720 on a 1920x1080 screen at 150 % scaling.
    [AvaloniaTheory]
    [InlineData(720, 1.0)]
    [InlineData(720, 1.5)]
    [InlineData(700, 1.5)]
    public void Flight_map_fits_without_a_scrollbar(double height, double scaling)
    {
        var (w, _) = Show(height: height);
        w.SetRenderScaling(scaling);
        Dispatcher.UIThread.RunJobs();
        w.UpdateLayout();
        var column = Named<Button>(w, "RunButton").FindAncestorOfType<ScrollViewer>()!;
        Assert.True(column.Extent.Height <= column.Viewport.Height,
            $"content {column.Extent.Height:0.0} in {column.Viewport.Height:0.0}");
    }

    [AvaloniaFact]
    public void Source_chip_shows_title_and_detail()
    {
        var (w, vm) = Show();
        var chip = Named<Button>(w, "SourceChip");
        Assert.Contains("No footage yet", Texts(chip));
        Assert.Contains("Drop a folder, or pick one", Texts(chip));
        Assert.False(Named<Button>(w, "ClearSourceButton").IsVisible);

        vm.SetFile(Path.Combine(Path.GetTempPath(), "DJI_0042.SRT"));
        Dispatcher.UIThread.RunJobs();
        Assert.Contains("DJI_0042.SRT", Texts(chip));
        Assert.True(Named<Button>(w, "ClearSourceButton").IsVisible);
    }

    [AvaloniaFact]
    public void Tools_chip_text_follows_tool_state()
    {
        var (w, vm) = Show();
        var chip = Named<Button>(w, "ToolsChip");
        Assert.Contains("Checking tools…", Texts(chip));
        using var doc = JsonDocument.Parse(
            """{"tools": {"ffmpeg": {"present": true}, "exiftool": {"present": false}}}""");
        vm.Tools.Apply(doc.RootElement.Clone());
        Dispatcher.UIThread.RunJobs();
        Assert.Contains("ExifTool missing", Texts(chip));
    }

    // The 2026-12-20 spike (#642): only popups draw above the native
    // WebView; an in-window overlay hides behind it. Both menus that can
    // open over a live map must stay flyouts.
    [AvaloniaFact]
    public void Source_menu_and_tools_panel_are_flyouts()
    {
        var (w, _) = Show();
        Assert.IsType<Flyout>(Named<Button>(w, "SourceChip").Flyout);
        Assert.IsType<Flyout>(Named<Button>(w, "ToolsChip").Flyout);
    }

    [AvaloniaFact]
    public void Tools_panel_offers_install_only_when_exiftool_is_missing()
    {
        var (w, vm) = Show();
        var chip = Named<Button>(w, "ToolsChip");
        using var doc = JsonDocument.Parse(
            """{"tools": {"ffmpeg": {"present": true}, "exiftool": {"present": false}}}""");
        vm.Tools.Apply(doc.RootElement.Clone());
        chip.Flyout!.ShowAt(chip);
        Dispatcher.UIThread.RunJobs();
        var content = (Control)((Flyout)chip.Flyout).Content!;
        var install = content.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "ToolsInstallButton");
        Assert.True(install.IsEffectivelyVisible);
        Assert.Same(vm.Tools.InstallExifToolCommand, install.Command);
        Assert.Contains("Missing", Texts(content));

        using var ok = JsonDocument.Parse(
            """{"tools": {"ffmpeg": {"present": true}, "exiftool": {"present": true, "version": "13.69"}}}""");
        vm.Tools.Apply(ok.RootElement.Clone());
        Dispatcher.UIThread.RunJobs();
        Assert.False(install.IsEffectivelyVisible);
    }

    // FFmpeg has no install button, so the panel must say how to get it:
    // DoctorReport's per-OS advice, the same words the full report shows.
    [AvaloniaFact]
    public void Tools_panel_explains_how_to_get_a_missing_ffmpeg()
    {
        var (w, vm) = Show();
        var chip = Named<Button>(w, "ToolsChip");
        using var doc = JsonDocument.Parse(
            """{"tools": {"ffmpeg": {"present": false}, "exiftool": {"present": true, "version": "13.69"}}}""");
        vm.Tools.Apply(doc.RootElement.Clone());
        chip.Flyout!.ShowAt(chip);
        Dispatcher.UIThread.RunJobs();
        var content = (Control)((Flyout)chip.Flyout).Content!;
        var advice = vm.Tools.Items.Single(i => !i.Present).Detail!;
        Assert.Contains(content.GetVisualDescendants().OfType<TextBlock>(),
            t => t.Text == advice && t.IsEffectivelyVisible);
    }

    [AvaloniaFact]
    public void Top_bar_fits_at_minimum_window_width()
    {
        var (w, _) = Show(980, 640);
        var tools = Named<Button>(w, "ToolsChip");
        var strip = Named<ListBox>(w, "ModeStrip");
        var source = Named<Button>(w, "SourceChip");
        var toolsRight = tools.TranslatePoint(new Point(tools.Bounds.Width, 0), w)!.Value.X;
        Assert.True(toolsRight <= 980 - 16 + 0.5, $"Tools chip ends at {toolsRight}");
        var stripLeft = strip.TranslatePoint(new Point(0, 0), w)!.Value.X;
        var sourceRight = source.TranslatePoint(new Point(source.Bounds.Width, 0), w)!.Value.X;
        Assert.True(sourceRight <= stripLeft, $"source ends {sourceRight}, tabs start {stripLeft}");
        var stripRight = strip.TranslatePoint(new Point(strip.Bounds.Width, 0), w)!.Value.X;
        var toolsLeft = tools.TranslatePoint(new Point(0, 0), w)!.Value.X;
        Assert.True(stripRight <= toolsLeft, $"tabs end {stripRight}, tools start {toolsLeft}");
        // Every tab shows whole: the strip is as wide as it wants to be.
        Assert.True(strip.Bounds.Width >= strip.DesiredSize.Width - 0.5);
    }
}
