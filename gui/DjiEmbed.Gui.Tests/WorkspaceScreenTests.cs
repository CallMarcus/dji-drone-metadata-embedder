using Avalonia;
using Avalonia.Controls;
using Avalonia.Headless;
using Avalonia.Headless.XUnit;
using Avalonia.Input;
using Avalonia.Input.Platform;
using Avalonia.Threading;
using Avalonia.VisualTree;
using DjiEmbed.Gui.Services;
using DjiEmbed.Gui.ViewModels;
using DjiEmbed.Gui.Views;

namespace DjiEmbed.Gui.Tests;

// The workspace screen is the GUI 2.0 contract made testable (spec
// 2026-07-18): one window, four modes in the strip, a drop-zone hero,
// a CLI footer link — no menu bar, no tabs, no settings.
public class WorkspaceScreenTests
{
    private static Window ShowWorkspace(WorkspaceViewModel? vm = null)
    {
        // Pin the WebView gate false BEFORE DataContext: assigning the
        // DataContext fires SyncPreview immediately, and this suite must
        // never construct a NativeWebView — its adapter failures surface
        // asynchronously on the dispatcher (GTK on display-less CI), not
        // in any catchable ctor. False makes every attach take the
        // fallback-note path deterministically on every platform.
        var view = new WorkspaceView { WebViewGate = static () => false };
        view.DataContext = vm ?? NewWorkspaceViewModel();
        var window = new Window { Content = view, Width = 1140, Height = 720 };
        window.Show();
        return window;
    }

    private static WorkspaceViewModel NewWorkspaceViewModel() =>
        new("unused", new DjiEmbedRunner(), new FakeMapServer(null), () => { },
            previewAvailable: static () => false);

    private static (WorkspaceViewModel Vm, string Folder, IDisposable Cleanup)
        RecentsVm()
    {
        var dir = Directory.CreateTempSubdirectory("djiembed-recents-screen");
        var folder = Directory.CreateDirectory(
            Path.Combine(dir.FullName, "flights")).FullName;
        File.WriteAllText(Path.Combine(folder, "DJI_0001.SRT"), "");
        var store = GuiStateStore.Ephemeral();
        store.PushRecent(folder);
        var vm = new WorkspaceViewModel(
            "unused", new DjiEmbedRunner(), new FakeMapServer(null),
            () => { }, previewAvailable: static () => false,
            stateStore: store);
        return (vm, folder, new TempDir(dir.FullName));
    }

    private sealed class TempDir(string path) : IDisposable
    {
        public string Dir => path;

        public void Dispose() => Directory.Delete(path, recursive: true);
    }

    [AvaloniaFact]
    public void Hero_lists_recent_folders_with_the_pinned_header()
    {
        var (vm, folder, cleanup) = RecentsVm();
        using var _ = cleanup;
        var window = ShowWorkspace(vm);

        var section = window.GetVisualDescendants().OfType<StackPanel>()
            .Single(p => p.Name == "RecentFoldersSection");
        Assert.True(section.IsVisible);
        var texts = section.GetVisualDescendants()
            .OfType<TextBlock>().Select(t => t.Text).ToList();
        Assert.Contains("Recent folders", texts);
        Assert.Contains("flights", texts);   // leaf name, not the full path
        Assert.DoesNotContain(folder, texts);
    }

    // The text was laid out at its full width and cut at the card's edge, so
    // its ellipsis never showed (seen on Windows, #642).
    [AvaloniaFact]
    public void Long_recent_path_is_trimmed_inside_its_card()
    {
        var vm = NewWorkspaceViewModel();
        vm.RecentFolders.Add(
            @"C:\Users\demo\Videos\Drone footage archive\Summer trips 2026\Lake Bled\Day 3");
        var window = ShowWorkspace(vm);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var card = window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Classes.Contains("recentCard"));
        foreach (var text in card.GetVisualDescendants().OfType<TextBlock>())
        {
            var right = text.TranslatePoint(new Point(text.Bounds.Width, 0), card)!.Value.X;
            Assert.True(right <= card.Bounds.Width - card.Padding.Right + 0.5,
                $"'{text.Text}' ends at {right:0} in a {card.Bounds.Width:0} px card");
        }
        Assert.Contains(card.GetVisualDescendants().OfType<TextBlock>(),
            t => t.TextLayout.TextLines[0].HasCollapsed);
    }

    [AvaloniaFact]
    public void Clicking_a_recent_selects_the_folder_and_hides_the_list()
    {
        var (vm, folder, cleanup) = RecentsVm();
        using var _ = cleanup;
        var window = ShowWorkspace(vm);

        var list = window.GetVisualDescendants().OfType<ItemsControl>()
            .Single(c => c.Name == "RecentFoldersList");
        var button = list.GetVisualDescendants().OfType<Button>().Single();
        Assert.Same(vm.ChooseRecentCommand, button.Command);
        button.Command!.Execute(button.CommandParameter);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        Assert.Equal(folder, vm.SelectedFolder);
        Assert.False(window.GetVisualDescendants().OfType<StackPanel>()
            .Single(p => p.Name == "RecentFoldersSection").IsVisible);
    }

    [AvaloniaFact]
    public void No_recents_means_no_hero_section_visible()
    {
        var window = ShowWorkspace();
        Assert.False(window.GetVisualDescendants().OfType<StackPanel>()
            .Single(p => p.Name == "RecentFoldersSection").IsVisible);
    }

    [AvaloniaFact]
    public void Mode_strip_shows_exactly_the_six_modes()
    {
        var window = ShowWorkspace();
        var strip = window.GetVisualDescendants().OfType<ListBox>()
            .Single(l => l.Name == "ModeStrip");
        Assert.Equal(6, strip.ItemCount);
    }

    [AvaloniaFact]
    public void Source_zone_has_drop_zone_and_choose_button()
    {
        var window = ShowWorkspace();
        Assert.Single(window.GetVisualDescendants().OfType<Border>(),
            b => b.Name == "DropZone");
        Assert.Single(window.GetVisualDescendants().OfType<Button>(),
            b => b.Name == "ChooseFolderButton");
    }

    [AvaloniaFact]
    public void Action_button_carries_the_selected_modes_verb()
    {
        var window = ShowWorkspace();
        var texts = window.GetVisualDescendants()
            .OfType<TextBlock>().Select(t => t.Text).ToList();
        Assert.Contains("Generate flight map", texts);
    }

    [AvaloniaFact]
    public void Cli_escape_hatch_footer_link_survives()
    {
        var window = ShowWorkspace();
        var link = window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Classes.Contains("footerLink"));
        var text = string.Join(" ", link.GetVisualDescendants()
            .OfType<TextBlock>().Select(t => t.Text ?? ""));
        Assert.Contains("dji-embed", text);
    }

    [AvaloniaFact]
    public void Update_question_and_note_live_in_the_tools_panel_and_hide_by_default()
    {
        // #319, moved by #642: nothing shows until the view model says so;
        // the question brings its Yes/No, the note its release-page link.
        var vm = NewWorkspaceViewModel();
        var window = ShowWorkspace(vm);
        var chip = window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "ToolsChip");
        chip.Flyout!.ShowAt(chip);
        Dispatcher.UIThread.RunJobs();
        var panel = (Control)((Flyout)chip.Flyout).Content!;
        var panels = panel.GetVisualDescendants().OfType<StackPanel>().ToList();
        var question = panels.Single(n => n.Name == "ToolsUpdateQuestion");
        var note = panels.Single(n => n.Name == "ToolsUpdateNote");
        Assert.False(question.IsVisible);
        Assert.False(note.IsVisible);

        vm.Tools.ShowUpdateQuestion = true;
        Assert.True(question.IsVisible);
        var labels = panel.GetVisualDescendants().OfType<Button>()
            .Where(b => b.Name is "UpdateYes" or "UpdateNo")
            .Select(b => b.Command).ToList();
        Assert.Equal(2, labels.Count);
        Assert.All(labels, Assert.NotNull);

        vm.Tools.UpdateNote = "Version 99.0.0 is available";
        Assert.True(note.IsVisible);
        var text = string.Join(" ", note.GetVisualDescendants()
            .OfType<TextBlock>().Select(t => t.Text ?? ""));
        Assert.Contains("99.0.0", text);
        var link = panel.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "UpdateReleaseLink");
        Assert.Contains("download page", ((TextBlock)link.Content!).Text);
        // The left column keeps only the CLI escape-hatch link.
        Assert.Single(window.GetVisualDescendants().OfType<Button>(),
            b => b.Classes.Contains("footerLink"));
    }

    [AvaloniaFact]
    public void Left_column_has_no_source_or_mode_cards()
    {
        var window = ShowWorkspace();
        var names = window.GetVisualDescendants().OfType<Control>()
            .Select(c => c.Name).ToHashSet();
        foreach (var gone in new[] { "SourceCard", "ModeCard", "UpdateQuestion", "UpdateNotePanel" })
        {
            Assert.DoesNotContain(gone, names);
        }
    }

    [AvaloniaFact]
    public void Recent_cards_and_source_menu_share_the_choose_recent_command()
    {
        var (vm, folder, cleanup) = RecentsVm();
        using var _ = cleanup;
        var window = ShowWorkspace(vm);
        Dispatcher.UIThread.RunJobs();
        var card = window.GetVisualDescendants().OfType<ItemsControl>()
            .Single(c => c.Name == "RecentFoldersList")
            .GetVisualDescendants().OfType<Button>().Single();
        Assert.Same(vm.ChooseRecentCommand, card.Command);
        Assert.Equal(folder, card.CommandParameter);

        var chip = window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "SourceChip");
        chip.Flyout!.ShowAt(chip);
        Dispatcher.UIThread.RunJobs();
        var item = ((Control)((Flyout)chip.Flyout).Content!)
            .GetVisualDescendants().OfType<ItemsControl>()
            .Single(c => c.Name == "SourceMenuRecents")
            .GetVisualDescendants().OfType<Button>().Single();
        Assert.Same(vm.ChooseRecentCommand, item.Command);
        Assert.Equal(folder, item.CommandParameter);
    }

    // Closing the menu on Click unbound the recent's command before it ran,
    // so picking one only closed the menu (found on a Mac, 2026-12-27).
    [AvaloniaFact]
    public async Task Clicking_a_recent_folder_in_the_menu_loads_it()
    {
        var (vm, folder, cleanup) = RecentsVm();
        using var _ = cleanup;
        var window = ShowWorkspace(vm);
        Dispatcher.UIThread.RunJobs();
        var chip = window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "SourceChip");
        chip.Flyout!.ShowAt(chip);
        Dispatcher.UIThread.RunJobs();
        var item = ((Control)((Flyout)chip.Flyout).Content!)
            .GetVisualDescendants().OfType<ItemsControl>()
            .Single(c => c.Name == "SourceMenuRecents")
            .GetVisualDescendants().OfType<Button>().Single();
        var top = (Window)TopLevel.GetTopLevel(item)!;
        var centre = item.TranslatePoint(
            new Point(item.Bounds.Width / 2, item.Bounds.Height / 2), top)!.Value;

        top.MouseDown(centre, MouseButton.Left);
        top.MouseUp(centre, MouseButton.Left);
        for (var i = 0; i < 200 && (vm.IsScanning || vm.SelectedFolder is null); i++)
        {
            Dispatcher.UIThread.RunJobs();
            await Task.Delay(10);
        }

        Assert.Equal(folder, vm.SelectedFolder);
        Assert.False(chip.Flyout.IsOpen);
    }

    [Fact]
    public void Warnings_heading_counts_in_plain_english()
    {
        string? Heading(int count) => (string?)WorkspaceConverters.WarningsHeading
            .Convert(count, typeof(string), null,
                System.Globalization.CultureInfo.InvariantCulture);
        Assert.Equal("⚠️ 1 warning", Heading(1));
        Assert.Equal("⚠️ 2 warnings", Heading(2));
    }

    // macOS shows this name in the menu bar; unset, it read
    // "Avalonia Application".
    [AvaloniaFact]
    public void The_application_carries_the_product_name() =>
        Assert.Equal("DJI Metadata Embedder", Application.Current!.Name);

    // #642's goal: at the default window size the action is reachable
    // without scrolling, in every mode, with Advanced closed.
    [AvaloniaFact]
    public void Action_button_is_visible_without_scrolling_in_every_mode()
    {
        var dir = Directory.CreateTempSubdirectory("djiembed-fold").FullName;
        try
        {
            foreach (var mode in WorkspaceMode.All)
            {
                var vm = NewWorkspaceViewModel();
                vm.SelectedFolder = dir;
                vm.SelectedMode = mode;
                var window = ShowWorkspace(vm);
                Dispatcher.UIThread.RunJobs();
                window.UpdateLayout();
                var run = window.GetVisualDescendants().OfType<Button>()
                    .Single(b => b.Name == "RunButton");
                var bottom = run.TranslatePoint(
                    new Avalonia.Point(0, run.Bounds.Height), window)!.Value.Y;
                Assert.True(bottom <= 720 - 16,
                    $"{mode.Title}: action ends at {bottom:0}");
                window.Close();
            }
        }
        finally
        {
            Directory.Delete(dir, recursive: true);
        }
    }

    // The options scroll, the action doesn't: opening Advanced in the
    // smallest window used to push the button out of view (#642).
    [AvaloniaTheory]
    [InlineData(640)]
    [InlineData(720)]
    public void Action_stays_put_when_advanced_opens(double height)
    {
        foreach (var mode in WorkspaceMode.All)
        {
            var vm = NewWorkspaceViewModel();
            vm.SelectedFolder = "/home/demo/flights";
            vm.SelectedMode = mode;
            var window = ShowWorkspace(vm);
            window.Height = height;
            Settle(window);
            T Named<T>(string name) where T : Control =>
                window.GetVisualDescendants().OfType<T>().Single(c => c.Name == name);
            double Top(Control c) => c.TranslatePoint(new Point(0, 0), window)!.Value.Y;
            var run = Named<Button>("RunButton");
            var before = Top(run);

            vm.VerifyOptions.SubAction = VerifySubAction.Validate;
            foreach (var advanced in window.GetVisualDescendants().OfType<Expander>()
                         .Where(e => e.IsEffectivelyVisible).ToList())
            {
                advanced.IsExpanded = true;
            }
            Settle(window);

            var scroll = Named<ScrollViewer>("OptionsScroll");
            Assert.True(Top(run) >= Top(scroll) + scroll.Bounds.Height,
                $"{mode.Title}: the options run under the action");
            var link = window.GetVisualDescendants().OfType<Button>()
                .Single(b => b.Classes.Contains("footerLink"));
            Assert.True(Top(link) + link.Bounds.Height <= height - 16 + 0.5,
                $"{mode.Title}: the column ends at {Top(link) + link.Bounds.Height:0}");
            if (mode.Kind != WorkspaceModeKind.Verify)   // its command text changed
            {
                Assert.Equal(before, Top(run), 0.5);
            }

            // Everything in the options can still be reached.
            scroll.ScrollToEnd();
            Settle(window);
            var panel = (Control)scroll.Content!;
            Assert.True(Top(panel) + panel.Bounds.Height <= Top(run) + 0.5,
                $"{mode.Title}: the last option hides behind the action");
            window.Close();
        }
    }

    // A long path in the command must not eat the room the options need.
    [AvaloniaFact]
    public void A_long_command_scrolls_in_its_own_strip()
    {
        var vm = NewWorkspaceViewModel();
        vm.SelectedFolder = "/home/demo/" + string.Join("/",
            Enumerable.Repeat("a rather long folder name", 30));
        var window = ShowWorkspace(vm);
        window.Height = 640;
        Settle(window);
        var strip = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "CommandStrip");
        Assert.True(strip.Bounds.Height <= 100, $"strip is {strip.Bounds.Height:0} high");
        var scroll = strip.GetVisualDescendants().OfType<ScrollViewer>().Single();
        Assert.True(scroll.Extent.Height > scroll.Viewport.Height);
    }

    // The expander opens with an animation; interleaved ticks finish it.
    private static void Settle(Window window)
    {
        for (var i = 0; i < 80; i++)
        {
            AvaloniaHeadlessPlatform.ForceRenderTimerTick();
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();
        }
    }

    [AvaloniaFact]
    public void Idle_pane_keeps_the_photo_identity()
    {
        var window = ShowWorkspace();
        var images = window.GetVisualDescendants().OfType<Image>().ToList();
        Assert.Contains(images, i => i.Source is not null);
    }

    [AvaloniaFact]
    public void Idle_pane_invites_a_drop()
    {
        var window = ShowWorkspace();

        Assert.Contains(window.GetVisualDescendants().OfType<Image>(),
            i => i.Name == "IdleAppIcon" && i.Source is not null);
        var texts = window.GetVisualDescendants().OfType<TextBlock>()
            .Select(t => t.Text).ToList();
        Assert.Contains("Drop a folder of footage anywhere", texts);
        Assert.Contains(texts, t =>
            t?.Contains("Everything stays on this computer") == true);
    }

    // Hidden controls stay in the visual tree, so existence checks prove
    // nothing about the IsVisible bindings — these two tests assert
    // IsEffectivelyVisible in both directions instead.
    [AvaloniaFact]
    public void Preview_state_shows_toolbar_and_hides_the_done_card()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.PreviewPath = "flightmap.html";
        vm.PreviewUrl = "http://127.0.0.1:1/flightmap.html";
        vm.Step = FlowStep.Done;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        var buttons = window.GetVisualDescendants().OfType<Button>().ToList();
        Assert.True(buttons.Single(b => b.Name == "OpenInBrowserButton")
            .IsEffectivelyVisible);
        Assert.True(buttons.Single(b => b.Name == "ShowInFolderButton")
            .IsEffectivelyVisible);
        Assert.True(window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "PreviewHost").IsEffectivelyVisible);
        Assert.False(window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Text == "✅ Done").IsEffectivelyVisible);
    }

    [AvaloniaFact]
    public void Setting_a_preview_url_never_crashes_a_machine_without_webview()
    {
        // The gate is pinned false (see ShowWorkspace): a machine without a
        // usable web engine must degrade to the in-pane note — never throw,
        // never even construct the control — and the note must actually be
        // visible; that is the machine-without-webview UX promise.
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.PreviewPath = "flightmap.html";
        vm.PreviewUrl = "http://127.0.0.1:1/flightmap.html";
        vm.Step = FlowStep.Done;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        var host = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "PreviewHost");
        var note = Assert.IsType<TextBlock>(host.Child);   // fallback note, not a WebView
        Assert.True(note.IsEffectivelyVisible);
        vm.GoHomeCommand.Execute(null);
        Dispatcher.UIThread.RunJobs();
        Assert.Null(host.Child);               // leaving Done detaches whatever was there
        vm.PreviewUrl = "http://127.0.0.1:1/again.html";
        Dispatcher.UIThread.RunJobs();
        Assert.NotNull(host.Child);            // and a second run re-attaches
    }

    [AvaloniaFact]
    public void Recreated_view_syncs_an_already_live_preview()
    {
        // The VM outlives the view: ViewLocator rebuilds the workspace view
        // on every CurrentPage flip (footer link → CLI discovery → back), so
        // a fresh view must adopt a preview that is already showing.
        var vm = NewWorkspaceViewModel();
        vm.PreviewPath = "flightmap.html";
        vm.PreviewUrl = "http://127.0.0.1:1/flightmap.html";
        vm.Step = FlowStep.Done;
        var window = ShowWorkspace(vm);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        var host = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "PreviewHost");
        Assert.NotNull(host.Child);
    }

    [AvaloniaFact]
    public void Degraded_done_card_carries_the_calm_webview_note()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.PreviewUnavailable = true;
        vm.Step = FlowStep.Done;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        // The note's tail is platform-aware (WebView2 is only named on
        // Windows), so locate it by its platform-stable first sentence.
        var tip = window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => (t.Text ?? "").Contains("couldn't be previewed"));
        Assert.True(tip.IsEffectivelyVisible);

        vm.PreviewUnavailable = false;   // a healthy Done never shows the tip
        Dispatcher.UIThread.RunJobs();
        Assert.False(tip.IsEffectivelyVisible);
    }

    [AvaloniaFact]
    public void Cli_transparency_strip_shows_the_live_command()
    {
        var window = ShowWorkspace();   // default mode Flight map, no folder
        var strip = window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "CommandPreviewText");
        Assert.Contains("dji-embed flightmap", strip.Text);
        Assert.Contains("<folder>", strip.Text);          // no folder picked yet
        Assert.DoesNotContain("--progress", strip.Text);  // teaching form, not the machine flag
        Assert.Single(window.GetVisualDescendants().OfType<Button>(),
            b => b.Name == "CopyCommandButton");
    }

    // Manual plan §2.6 "Copy is exact": the strip's Copy button must put the
    // preview on the clipboard byte-identically — a transformation on the way
    // out would break the paste-into-a-terminal promise.
    // M4b: the Verify options panel renders only for Verify, with the
    // advanced expander hidden entirely for the default sub-action (Check
    // has no advanced options at all).
    [AvaloniaFact]
    public void Verify_mode_shows_the_options_panel_with_advanced_hidden_for_check()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Verify);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var panel = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "VerifyOptionsPanel");
        Assert.True(panel.IsEffectivelyVisible);
        Assert.False(window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "FlightOptionsPanel").IsEffectivelyVisible);
        Assert.False(window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "PhotoOptionsPanel").IsEffectivelyVisible);
        Assert.False(window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "EmbedOptionsPanel").IsEffectivelyVisible);
        Assert.False(window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "ConvertOptionsPanel").IsEffectivelyVisible);

        var check = window.GetVisualDescendants().OfType<RadioButton>()
            .Single(r => r.Name == "CheckSubActionRadio");
        Assert.True(check.IsChecked);

        var advanced = window.GetVisualDescendants().OfType<Expander>()
            .Single(e => e.Name == "VerifyAdvanced");
        Assert.False(advanced.IsEffectivelyVisible);
    }

    [AvaloniaFact]
    public void Non_verify_mode_hides_the_verify_options_panel()
    {
        var window = ShowWorkspace();   // default mode Flight map
        var panel = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "VerifyOptionsPanel");
        Assert.False(panel.IsEffectivelyVisible);
    }

    // #336-style: flip every control from the CONTROL side and assert the
    // strip moved, catching a wrong-OBJECT binding that a compiled-binding
    // build would let through.
    [AvaloniaFact]
    public void Verify_controls_flow_into_the_command_strip()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Verify);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var validate = window.GetVisualDescendants().OfType<RadioButton>()
            .Single(r => r.Name == "ValidateSubActionRadio");
        validate.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        Assert.Equal(VerifySubAction.Validate, vm.VerifyOptions.SubAction);
        Assert.Contains("validate", vm.CommandPreview);

        var advanced = window.GetVisualDescendants().OfType<Expander>()
            .Single(e => e.Name == "VerifyAdvanced");
        advanced.IsExpanded = true;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        var drift = window.GetVisualDescendants().OfType<Slider>()
            .Single(s => s.Name == "DriftThresholdSlider");
        drift.Value = 2.5;
        Dispatcher.UIThread.RunJobs();
        Assert.Contains("--drift-threshold 2.5", vm.CommandPreview);

        vm.SetFile("/clips/DJI_0001.SRT");
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Verify);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        var sun = window.GetVisualDescendants().OfType<RadioButton>()
            .Single(r => r.Name == "SunSubActionRadio");
        sun.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        Assert.Contains("verify-sun", vm.CommandPreview);
        window.UpdateLayout();
        var tz = window.GetVisualDescendants().OfType<TextBox>()
            .Single(t => t.Name == "VerifyTzBox");
        tz.Text = "+02:00";
        Dispatcher.UIThread.RunJobs();
        Assert.Contains("--tz-offset +02:00", vm.CommandPreview);
    }

    // At most one sub-action segment is ever disabled: a file disables only
    // Validate, a folder only Sun, and the inline note explains whichever
    // one it is.
    [AvaloniaFact]
    public async Task Verify_sub_action_radios_grey_out_by_source_shape()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Verify);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var validate = window.GetVisualDescendants().OfType<RadioButton>()
            .Single(r => r.Name == "ValidateSubActionRadio");
        var sun = window.GetVisualDescendants().OfType<RadioButton>()
            .Single(r => r.Name == "SunSubActionRadio");
        var note = window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "VerifySubActionNoteText");

        // No source: both enabled, note invisible.
        Assert.True(validate.IsEnabled);
        Assert.True(sun.IsEnabled);
        Assert.False(note.IsEffectivelyVisible);

        vm.SetFile("/clips/DJI_0001.SRT");
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Verify);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.False(validate.IsEnabled);
        Assert.True(sun.IsEnabled);
        Assert.True(note.IsEffectivelyVisible);
        Assert.Equal("Validate pairing compares a whole folder of videos with "
            + "their flight logs — choose a folder.", note.Text);

        var dir = Directory.CreateTempSubdirectory("djiembed-screen-verify-source").FullName;
        try
        {
            await vm.SetFolderAsync(dir);
            vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Verify);
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();
            Assert.True(validate.IsEnabled);
            Assert.False(sun.IsEnabled);
            Assert.True(note.IsEffectivelyVisible);
            Assert.Equal("Sun check reads one flight log or video — drop a "
                + "single file.", note.Text);
        }
        finally
        {
            Directory.Delete(dir, recursive: true);
        }
    }

    [AvaloniaFact]
    public void Verify_contextual_sections_follow_the_sub_action()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Verify);
        vm.VerifyOptions.SubAction = VerifySubAction.Validate;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var advanced = window.GetVisualDescendants().OfType<Expander>()
            .Single(e => e.Name == "VerifyAdvanced");
        Assert.True(advanced.IsEffectivelyVisible);
        advanced.IsExpanded = true;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var driftSection = window.GetVisualDescendants().OfType<StackPanel>()
            .Single(s => s.Name == "DriftSection");
        var tzSection = window.GetVisualDescendants().OfType<StackPanel>()
            .Single(s => s.Name == "VerifyTzSection");
        Assert.True(driftSection.IsEffectivelyVisible);
        Assert.False(tzSection.IsEffectivelyVisible);

        vm.VerifyOptions.SubAction = VerifySubAction.Sun;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.False(driftSection.IsEffectivelyVisible);
        Assert.True(tzSection.IsEffectivelyVisible);
        Assert.True(advanced.IsEffectivelyVisible);
    }

    [AvaloniaFact]
    public void Run_button_verb_follows_the_verify_sub_action()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Verify);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var runButton = window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "RunButton");
        var label = runButton.GetVisualDescendants().OfType<TextBlock>().Single();
        Assert.Equal("Check metadata", label.Text);

        var validate = window.GetVisualDescendants().OfType<RadioButton>()
            .Single(r => r.Name == "ValidateSubActionRadio");
        validate.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        Assert.Equal("Validate pairing", label.Text);

        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.FlightMap);
        Dispatcher.UIThread.RunJobs();
        Assert.Equal("Generate flight map", label.Text);
    }

    // Same fixture as WorkspaceViewModelTests's ValidateStream — duplicated
    // here rather than hoisted, since nothing in this file shares fixtures
    // with that one today.
    private static readonly string[] ValidateStream =
    [
        """{"v": 1, "event": "start", "command": "validate"}""",
        """{"v": 1, "event": "warning", "message": "No SRT file found for: DJI_0002.MP4"}""",
        """{"v": 1, "event": "result", "ok": true, "outputs": [], "summary": {"total_files": 2, "valid_pairs": 1, "issues": ["No SRT file found for: DJI_0002.MP4"], "warnings": [], "file_analyses": []}}""",
    ];

    [AvaloniaFact]
    public async Task Verify_done_pane_renders_the_report_and_hides_raw_warnings()
    {
        var dir = Directory.CreateTempSubdirectory("djiembed-screen-verify-done").FullName;
        try
        {
            File.WriteAllText(Path.Combine(dir, "DJI_0001.MP4"), "");
            File.WriteAllText(Path.Combine(dir, "DJI_0002.MP4"), "");
            var cli = FakeCli.WriteEventStream(dir, ValidateStream);
            var vm = new WorkspaceViewModel(cli, new DjiEmbedRunner(),
                new FakeMapServer(null), () => { },
                previewAvailable: static () => false);
            var window = ShowWorkspace(vm);
            await vm.SetFolderAsync(dir);
            vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Verify);
            vm.VerifyOptions.SubAction = VerifySubAction.Validate;
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();

            await vm.RunCommand.ExecuteAsync(null);
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();

            var report = window.GetVisualDescendants().OfType<StackPanel>()
                .Single(s => s.Name == "VerifyReportSection");
            Assert.True(report.IsEffectivelyVisible);
            var headline = window.GetVisualDescendants().OfType<TextBlock>()
                .Single(t => t.Name == "VerifyHeadlineText");
            Assert.Equal("1 of 2 pairs check out", headline.Text);
            var warnings = window.GetVisualDescendants().OfType<ItemsControl>()
                .Single(i => i.Name == "DoneWarningsList");
            Assert.False(warnings.IsEffectivelyVisible);
        }
        finally
        {
            Directory.Delete(dir, recursive: true);
        }
    }

    [AvaloniaFact]
    public async Task Copy_command_puts_the_exact_preview_on_the_clipboard()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;

        window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "CopyCommandButton")
            .RaiseEvent(new Avalonia.Interactivity.RoutedEventArgs(
                Button.ClickEvent));
        Dispatcher.UIThread.RunJobs();

        var copied = await window.Clipboard!.TryGetTextAsync();
        Assert.Equal(vm.CommandPreview, copied);
        Assert.Equal("dji-embed flightmap <folder> -r", copied);
    }

    // M3b: the Flight map options panel renders only for Flight map, with the
    // Advanced expander closed by default.
    [AvaloniaFact]
    public void Flight_map_mode_shows_the_options_panel_with_advanced_collapsed()
    {
        var window = ShowWorkspace();   // default mode Flight map
        var panel = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "FlightOptionsPanel");
        Assert.True(panel.IsEffectivelyVisible);
        var advanced = window.GetVisualDescendants().OfType<Expander>()
            .Single(e => e.Name == "FlightAdvanced");
        Assert.False(advanced.IsExpanded);
    }

    [AvaloniaFact]
    public void Non_flight_map_mode_hides_the_options_panel()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        var panel = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "FlightOptionsPanel");
        Assert.False(panel.IsEffectivelyVisible);
    }

    // #336: the Flight panel had zero interactive-control binding tests.
    // Compiled bindings catch a mistyped property PATH at build time; the
    // surviving failure modes are a control bound to the wrong OBJECT
    // (PhotoOptions.Recursive here compiles fine) or a dropped binding
    // attribute — so flip every control from the CONTROL side and assert its
    // own options VM moved, and the strip with it.
    [AvaloniaFact]
    public void Flight_map_controls_bind_to_the_flight_options_view_model()
    {
        var window = ShowWorkspace();   // default mode Flight map
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;

        var recursive = window.GetVisualDescendants().OfType<ToggleSwitch>()
            .Single(t => t.Name == "FlightRecursiveToggle");
        Assert.True(recursive.IsChecked);
        recursive.IsChecked = false;
        Dispatcher.UIThread.RunJobs();
        Assert.False(vm.FlightOptions.Recursive);
        Assert.DoesNotContain(" -r", vm.CommandPreview);

        var style = window.GetVisualDescendants().OfType<ComboBox>()
            .Single(c => c.Name == "FlightStyleCombo");
        Assert.Same(vm.FlightOptions.TileStyles, style.ItemsSource);
        style.SelectedItem =
            vm.FlightOptions.TileStyles.Single(t => t.Key == "opentopomap");
        Dispatcher.UIThread.RunJobs();
        Assert.Equal("opentopomap", vm.FlightOptions.SelectedTileStyle.Key);
        Assert.Contains("--tile-style opentopomap", vm.CommandPreview);

        var airspace = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "FlightAirspaceCheck");
        airspace.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        Assert.True(vm.FlightOptions.Airspace);
        Assert.Contains("--airspace", vm.CommandPreview);

        var privacy = window.GetVisualDescendants().OfType<ComboBox>()
            .Single(c => c.Name == "FlightPrivacyCombo");
        Assert.Same(vm.FlightOptions.PrivacyOptions, privacy.ItemsSource);
        privacy.SelectedItem = vm.FlightOptions.PrivacyOptions
            .Single(p => p.Value == MapPrivacy.Fuzz);
        Dispatcher.UIThread.RunJobs();
        Assert.Equal(MapPrivacy.Fuzz, vm.FlightOptions.SelectedPrivacy.Value);
        Assert.Contains("--redact fuzz", vm.CommandPreview);
        // Fuzz suppresses the still-ticked airspace flag (#427).
        Assert.DoesNotContain("--airspace", vm.CommandPreview);

        var joinGap = window.GetVisualDescendants().OfType<Slider>()
            .Single(s => s.Name == "JoinGapSlider");
        joinGap.Value = 0;
        Dispatcher.UIThread.RunJobs();
        Assert.Equal(0, vm.FlightOptions.JoinGap);
        Assert.Contains("--join-gap 0", vm.CommandPreview);

        var exportAll = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "FlightExportAllCheck");
        exportAll.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        Assert.True(vm.FlightOptions.ExportAll);
        Assert.Contains("--format all", vm.CommandPreview);

        var tz = window.GetVisualDescendants().OfType<TextBox>()
            .Single(t => t.Name == "FlightTzBox");
        tz.Text = "+02:00";
        Dispatcher.UIThread.RunJobs();
        Assert.Equal("+02:00", vm.FlightOptions.TzOffset);
        Assert.Contains("--tz-offset +02:00", vm.CommandPreview);

        var title = window.GetVisualDescendants().OfType<TextBox>()
            .Single(t => t.Name == "FlightTitleBox");
        title.Text = "Alps";
        Dispatcher.UIThread.RunJobs();
        Assert.Equal("Alps", vm.FlightOptions.Title);
        Assert.Contains("--title Alps", vm.CommandPreview);
    }

    // #366: the 3D toggle binds to the options VM, surfaces --3d in the
    // strip, and greys the two controls whose flags the builder suppresses
    // (Map style: CLI-ignored; export all: CLI UsageError). Airspace stays
    // enabled — the pair has been legal since #424 (#530). Choices made
    // before entering 3D must come back when it is unchecked.
    [AvaloniaFact]
    public void Three_d_toggle_binds_and_greys_the_flat_map_options()
    {
        var window = ShowWorkspace();   // default mode Flight map
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;

        var toggle = window.GetVisualDescendants().OfType<ToggleSwitch>()
            .Single(t => t.Name == "FlightThreeDToggle");
        Assert.False(toggle.IsChecked);
        var note = window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "FlightThreeDNote");
        Assert.False(note.IsVisible);

        toggle.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        Assert.True(vm.FlightOptions.ThreeD);
        Assert.Contains("--3d", vm.CommandPreview);
        Assert.True(note.IsVisible);

        var style = window.GetVisualDescendants().OfType<ComboBox>()
            .Single(c => c.Name == "FlightStyleCombo");
        Assert.False(style.IsEnabled);

        var airspace = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "FlightAirspaceCheck");
        Assert.True(airspace.IsEnabled);

        var advanced = window.GetVisualDescendants().OfType<Expander>()
            .Single(e => e.Name == "FlightAdvanced");
        advanced.IsExpanded = true;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        var exportAll = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "FlightExportAllCheck");
        Assert.False(exportAll.IsEnabled);

        toggle.IsChecked = false;
        Dispatcher.UIThread.RunJobs();
        Assert.DoesNotContain("--3d", vm.CommandPreview);
        Assert.True(style.IsEnabled);
        Assert.True(airspace.IsEnabled);
        Assert.True(exportAll.IsEnabled);
        Assert.False(note.IsVisible);
    }

    // #431 review: every airspace note must mirror the emitted argv — the
    // network disclosure only while --airspace is actually in the command,
    // the fuzz note exactly while the checkbox is ticked but Fuzz keeps the
    // flag out. 3D no longer suppresses the flag (#530), so both notes
    // carry straight through it.
    [AvaloniaFact]
    public void Flight_map_airspace_notes_mirror_the_emitted_argv()
    {
        var window = ShowWorkspace();   // default mode Flight map
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;

        var check = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "FlightAirspaceCheck");
        var note = window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "FlightAirspaceNote");
        var fuzzNote = window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "FlightAirspaceFuzzNote");
        Assert.False(note.IsVisible);
        Assert.False(fuzzNote.IsVisible);

        check.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.Contains("--airspace", vm.CommandPreview);
        Assert.True(note.IsEffectivelyVisible);
        Assert.False(fuzzNote.IsVisible);

        vm.FlightOptions.SelectedPrivacy = vm.FlightOptions.PrivacyOptions
            .Single(p => p.Value == MapPrivacy.Fuzz);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.DoesNotContain("--airspace", vm.CommandPreview);
        Assert.False(note.IsVisible);
        Assert.True(fuzzNote.IsEffectivelyVisible);

        vm.FlightOptions.ThreeD = true;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.True(check.IsEnabled);
        Assert.False(note.IsVisible);
        Assert.True(fuzzNote.IsEffectivelyVisible);

        vm.FlightOptions.SelectedPrivacy = vm.FlightOptions.PrivacyOptions
            .Single(p => p.Value == MapPrivacy.Keep);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.Contains("--airspace", vm.CommandPreview);
        Assert.Contains("--3d", vm.CommandPreview);
        Assert.True(note.IsEffectivelyVisible);
        Assert.False(fuzzNote.IsVisible);
    }

    // #431 review: the flight record fetches airspace + terrain data, so
    // Export all discloses the fetch exactly while the record will be
    // written, and swaps to the skip note under Fuzz (the CLI then skips
    // the record and fetches nothing).
    [AvaloniaFact]
    public void Flight_map_record_notes_follow_export_all_and_privacy()
    {
        var window = ShowWorkspace();   // default mode Flight map
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;

        var advanced = window.GetVisualDescendants().OfType<Expander>()
            .Single(e => e.Name == "FlightAdvanced");
        advanced.IsExpanded = true;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var exportAll = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "FlightExportAllCheck");
        var networkNote = window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "FlightRecordNetworkNote");
        var skipNote = window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "FlightRecordSkipNote");
        Assert.False(networkNote.IsVisible);
        Assert.False(skipNote.IsVisible);

        exportAll.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.True(networkNote.IsEffectivelyVisible);
        Assert.False(skipNote.IsVisible);

        vm.FlightOptions.SelectedPrivacy = vm.FlightOptions.PrivacyOptions
            .Single(p => p.Value == MapPrivacy.Fuzz);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.False(networkNote.IsVisible);
        Assert.True(skipNote.IsEffectivelyVisible);
    }

    // #392: the crossfade checkbox appears only while the 3D toggle is on —
    // the flag does nothing on the flat map, and a control that silently
    // does nothing is worse than no control. Its fuzz caveat surfaces only
    // when the emitted argv will actually pair linking with fuzz.
    [AvaloniaFact]
    public void Flight_map_link_originals_appears_only_in_three_d()
    {
        var window = ShowWorkspace();   // default mode Flight map
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;

        var link = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "FlightLinkOriginalsCheck");
        Assert.False(link.IsEffectivelyVisible);

        var toggle = window.GetVisualDescendants().OfType<ToggleSwitch>()
            .Single(t => t.Name == "FlightThreeDToggle");
        toggle.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.True(link.IsEffectivelyVisible);
        Assert.False(link.IsChecked);

        link.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        Assert.True(vm.FlightOptions.LinkOriginals);
        Assert.Contains("--link-originals", vm.CommandPreview);

        var caveat = window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "FlightFuzzCaveatNote");
        Assert.False(caveat.IsVisible);
        vm.FlightOptions.SelectedPrivacy = vm.FlightOptions.PrivacyOptions
            .Single(p => p.Value == MapPrivacy.Fuzz);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.True(caveat.IsEffectivelyVisible);

        toggle.IsChecked = false;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.False(link.IsEffectivelyVisible);
        Assert.False(caveat.IsEffectivelyVisible);
        Assert.DoesNotContain("--link-originals", vm.CommandPreview);
    }

    [AvaloniaFact]
    public void Flight_map_clear_output_button_is_bound_to_its_command()
    {
        var window = ShowWorkspace();   // default mode Flight map
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.FlightOptions.Output = "/out/map.html";
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var clear = window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "ClearOutputButton");
        // A Button with a NULL Command still reports IsEffectivelyEnabled ==
        // true, so identity is the only assertion that proves the binding.
        Assert.Same(vm.FlightOptions.ClearOutputCommand, clear.Command);
    }

    [AvaloniaFact]
    public async Task A_folder_with_an_existing_map_shows_the_already_here_panel()
    {
        var dir = Directory.CreateTempSubdirectory("djiembed-screen-maps").FullName;
        try
        {
            File.WriteAllText(Path.Combine(dir, "DJI_0001.SRT"), "");
            File.WriteAllText(Path.Combine(dir, "flightmap.html"), "");
            var window = ShowWorkspace();
            var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;

            await vm.SetFolderAsync(dir);
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();

            var panel = window.GetVisualDescendants().OfType<Border>()
                .Single(b => b.Name == "ExistingMapsPanel");
            Assert.True(panel.IsEffectivelyVisible);
        }
        finally
        {
            Directory.Delete(dir, recursive: true);
        }
    }

    // A state transition, not a fresh window: asserting "hidden" on a
    // workspace that never had maps would pass against a hard-coded False
    // or a misspelled binding path. Picking a second folder also proves
    // ExistingMaps.Clear() propagates through the !!Count binding.
    [AvaloniaFact]
    public async Task A_picked_folder_with_no_existing_maps_hides_the_panel()
    {
        var withMap = Directory.CreateTempSubdirectory("djiembed-screen-with").FullName;
        var without = Directory.CreateTempSubdirectory("djiembed-screen-without").FullName;
        try
        {
            File.WriteAllText(Path.Combine(withMap, "DJI_0001.SRT"), "");
            File.WriteAllText(Path.Combine(withMap, "flightmap.html"), "");
            File.WriteAllText(Path.Combine(without, "DJI_0001.SRT"), "");
            var window = ShowWorkspace();
            var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
            var panel = window.GetVisualDescendants().OfType<Border>()
                .Single(b => b.Name == "ExistingMapsPanel");

            await vm.SetFolderAsync(withMap);
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();
            Assert.True(panel.IsEffectivelyVisible);

            await vm.SetFolderAsync(without);
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();
            Assert.False(panel.IsEffectivelyVisible);
        }
        finally
        {
            Directory.Delete(withMap, recursive: true);
            Directory.Delete(without, recursive: true);
        }
    }

    // The item template is most of this panel, and the outer Border's
    // visibility says nothing about it. ExistingMaps is a public collection,
    // so the rows can be driven straight from the VM — no temp dirs needed.
    [AvaloniaFact]
    public void An_existing_map_row_shows_its_title_age_and_live_commands()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        // The maps strip lives in the folder summary (#642), shown once a
        // source is picked; no scan needed to drive the rows.
        vm.SelectedFolder = @"C:\d";
        vm.ExistingMaps.Add(new ExistingMap(@"C:\d\flightmap.html", "Flight map",
            DateTime.UtcNow.AddDays(-2), Stale: true));
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var texts = window.GetVisualDescendants().OfType<TextBlock>()
            .Select(t => t.Text ?? "").ToList();
        Assert.Contains("Flight map", texts);
        Assert.Contains("2 days ago", texts);
        Assert.True(window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "StaleNote").IsEffectivelyVisible);
        // Identity, not enabledness, is what proves the
        // $parent[ItemsControl].((vm:WorkspaceViewModel)DataContext) path
        // resolved: an Avalonia Button with a null Command still renders
        // enabled (verified by deleting the binding — every enabled-based
        // assertion still passed), so only the instance is load-bearing.
        var open = window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "OpenExistingMapButton");
        Assert.Same(vm.OpenExistingMapCommand, open.Command);
        Assert.Same(vm.ExistingMaps[0], open.CommandParameter);
        Assert.True(open.IsEffectivelyEnabled);   // and CanExecute lets it click
        var reveal = window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "ShowExistingMapButton");
        Assert.Same(vm.ShowExistingMapInFolderCommand, reveal.Command);
        Assert.Same(vm.ExistingMaps[0], reveal.CommandParameter);
    }

    [AvaloniaFact]
    public void A_fresh_existing_map_hides_the_stale_note()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        // The maps strip lives in the folder summary (#642), shown once a
        // source is picked; no scan needed to drive the rows.
        vm.SelectedFolder = @"C:\d";
        vm.ExistingMaps.Add(new ExistingMap(@"C:\d\photomap.html", "Photo map",
            DateTime.UtcNow.AddHours(-3), Stale: false));
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        Assert.False(window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "StaleNote").IsEffectivelyVisible);
    }

    // The preview header's GoHome button says "Process another" only when a
    // run actually produced the map — browsing one the folder already had
    // processed nothing.
    [AvaloniaFact]
    public void Preview_header_labels_the_go_home_button_for_the_step()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.PreviewPath = "flightmap.html";
        vm.PreviewUrl = "http://127.0.0.1:1/flightmap.html";
        vm.Step = FlowStep.Pick;              // an existing map, browsed
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        var button = window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "ClosePreviewButton");
        var label = button.GetVisualDescendants().OfType<TextBlock>().Single();
        Assert.Equal("Close map", label.Text);

        vm.Step = FlowStep.Done;              // a map this run just made
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.Equal("Process another", label.Text);
    }

    // M3c: the Photo map options panel renders only for Photo map, with the
    // Advanced expander closed by default.
    [AvaloniaFact]
    public void Photo_map_mode_shows_its_options_panel_with_advanced_collapsed()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.PhotoMap);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var panel = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "PhotoOptionsPanel");
        Assert.True(panel.IsEffectivelyVisible);
        var advanced = window.GetVisualDescendants().OfType<Expander>()
            .Single(e => e.Name == "PhotoAdvanced");
        Assert.False(advanced.IsExpanded);
        // The two map panels are mutually exclusive.
        Assert.False(window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "FlightOptionsPanel").IsEffectivelyVisible);
    }

    [AvaloniaFact]
    public void Flight_map_mode_hides_the_photo_options_panel()
    {
        var window = ShowWorkspace();   // default mode Flight map
        var panel = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "PhotoOptionsPanel");
        Assert.False(panel.IsEffectivelyVisible);
    }

    [AvaloniaFact]
    public void Photo_map_popup_checkboxes_bind_to_the_options_view_model()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.PhotoMap);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var camera = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "PopupCameraCheck");
        Assert.True(camera.IsChecked);
        camera.IsChecked = false;
        Dispatcher.UIThread.RunJobs();
        Assert.False(vm.PhotoOptions.ShowCamera);
        Assert.Contains("--popup-fields", vm.CommandPreview);
    }

    // #336, Photo panel: the controls the camera-checkbox test above does not
    // reach — including the four popup checkboxes that were named but never
    // driven. Cumulative unchecks walk --popup-fields down to one name, so
    // every flip shows up in the strip, not just in the VM.
    [AvaloniaFact]
    public void Photo_map_controls_bind_to_the_photo_options_view_model()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.PhotoMap);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var recursive = window.GetVisualDescendants().OfType<ToggleSwitch>()
            .Single(t => t.Name == "PhotoRecursiveToggle");
        Assert.True(recursive.IsChecked);
        recursive.IsChecked = false;
        Dispatcher.UIThread.RunJobs();
        Assert.False(vm.PhotoOptions.Recursive);
        Assert.DoesNotContain(" -r", vm.CommandPreview);

        var style = window.GetVisualDescendants().OfType<ComboBox>()
            .Single(c => c.Name == "PhotoStyleCombo");
        Assert.Same(vm.PhotoOptions.TileStyles, style.ItemsSource);
        style.SelectedItem =
            vm.PhotoOptions.TileStyles.Single(t => t.Key == "cyclosm");
        Dispatcher.UIThread.RunJobs();
        Assert.Equal("cyclosm", vm.PhotoOptions.SelectedTileStyle.Key);
        Assert.Contains("--tile-style cyclosm", vm.CommandPreview);

        var privacy = window.GetVisualDescendants().OfType<ComboBox>()
            .Single(c => c.Name == "PhotoPrivacyCombo");
        Assert.Same(vm.PhotoOptions.PrivacyOptions, privacy.ItemsSource);
        privacy.SelectedItem = vm.PhotoOptions.PrivacyOptions
            .Single(p => p.Value == MapPrivacy.Fuzz);
        Dispatcher.UIThread.RunJobs();
        Assert.Equal(MapPrivacy.Fuzz, vm.PhotoOptions.SelectedPrivacy.Value);
        Assert.Contains("--redact fuzz", vm.CommandPreview);

        var checkboxes = window.GetVisualDescendants().OfType<CheckBox>().ToList();
        var name = checkboxes.Single(c => c.Name == "PopupNameCheck");
        name.IsChecked = false;
        Dispatcher.UIThread.RunJobs();
        Assert.False(vm.PhotoOptions.ShowName);
        Assert.Contains("--popup-fields timestamp,camera,altitude,credit",
            vm.CommandPreview);

        var time = checkboxes.Single(c => c.Name == "PopupTimeCheck");
        time.IsChecked = false;
        Dispatcher.UIThread.RunJobs();
        Assert.False(vm.PhotoOptions.ShowTimestamp);
        Assert.Contains("--popup-fields camera,altitude,credit", vm.CommandPreview);

        var altitude = checkboxes.Single(c => c.Name == "PopupAltitudeCheck");
        altitude.IsChecked = false;
        Dispatcher.UIThread.RunJobs();
        Assert.False(vm.PhotoOptions.ShowAltitude);
        Assert.Contains("--popup-fields camera,credit", vm.CommandPreview);

        var credit = checkboxes.Single(c => c.Name == "PopupCreditCheck");
        credit.IsChecked = false;
        Dispatcher.UIThread.RunJobs();
        Assert.False(vm.PhotoOptions.ShowCredit);
        Assert.Contains("--popup-fields camera", vm.CommandPreview);

        var exportAll = checkboxes.Single(c => c.Name == "PhotoExportAllCheck");
        exportAll.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        Assert.True(vm.PhotoOptions.ExportAll);
        Assert.Contains("--format all", vm.CommandPreview);

        var title = window.GetVisualDescendants().OfType<TextBox>()
            .Single(t => t.Name == "PhotoTitleBox");
        title.Text = "Beach";
        Dispatcher.UIThread.RunJobs();
        Assert.Equal("Beach", vm.PhotoOptions.Title);
        Assert.Contains("--title Beach", vm.CommandPreview);
    }

    [AvaloniaFact]
    public void Photo_map_clear_output_button_is_bound_to_its_command()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.PhotoMap);
        vm.PhotoOptions.Output = "/out/map.html";
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var clear = window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "ClearPhotoOutputButton");
        // A Button with a NULL Command still reports IsEffectivelyEnabled ==
        // true, so identity is the only assertion that proves the binding.
        Assert.Same(vm.PhotoOptions.ClearOutputCommand, clear.Command);
    }

    // Branch review: photomap links pins to the originals with an href
    // RELATIVE to the HTML file, so redirecting "Save map to" outside the
    // source folder silently breaks every "open the original" link.
    [AvaloniaFact]
    public async Task Link_reach_note_appears_only_when_the_output_would_leave_the_source_folder()
    {
        var dir = Directory.CreateTempSubdirectory("djiembed-screen-linkreach").FullName;
        var elsewhere = Directory.CreateTempSubdirectory("djiembed-screen-linkreach-out").FullName;
        try
        {
            File.WriteAllText(Path.Combine(dir, "IMG_1.JPG"), "");
            var window = ShowWorkspace();
            var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
            await vm.SetFolderAsync(dir);
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();

            var note = window.GetVisualDescendants().OfType<TextBlock>()
                .Single(t => t.Name == "LinkReachNote");
            Assert.False(note.IsEffectivelyVisible);

            vm.PhotoOptions.Output = Path.Combine(elsewhere, "photomap.html");
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();
            Assert.True(note.IsEffectivelyVisible);
        }
        finally
        {
            Directory.Delete(dir, recursive: true);
            Directory.Delete(elsewhere, recursive: true);
        }
    }

    // The one privacy-relevant message in the panel: a fuzzed map still
    // leaks exact GPS through linked originals. Proves the IsVisible
    // binding path itself, not just the ViewModel property it reads.
    [AvaloniaFact]
    public void Fuzz_caveat_note_tracks_privacy_and_link_originals()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.PhotoMap);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var note = window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "FuzzCaveatNote");
        Assert.False(note.IsEffectivelyVisible);   // defaults: Keep + linked

        vm.PhotoOptions.SelectedPrivacy = vm.PhotoOptions.PrivacyOptions[1];   // Fuzz
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.True(note.IsEffectivelyVisible);

        vm.PhotoOptions.LinkOriginals = false;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.False(note.IsEffectivelyVisible);
    }

    [AvaloniaFact]
    public void Photo_map_link_originals_checkbox_binds_to_the_options_view_model()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.PhotoMap);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var link = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "LinkOriginalsCheck");
        Assert.True(link.IsChecked);
        link.IsChecked = false;
        Dispatcher.UIThread.RunJobs();
        Assert.False(vm.PhotoOptions.LinkOriginals);
        Assert.DoesNotContain("--link-originals", vm.CommandPreview);
    }

    [AvaloniaFact]
    public void Embed_mode_shows_its_options_panel_with_advanced_collapsed()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var panel = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "EmbedOptionsPanel");
        Assert.True(panel.IsEffectivelyVisible);
        var advanced = window.GetVisualDescendants().OfType<Expander>()
            .Single(e => e.Name == "EmbedAdvanced");
        Assert.False(advanced.IsExpanded);
        // All three options panels are mutually exclusive.
        Assert.False(window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "FlightOptionsPanel").IsEffectivelyVisible);
        Assert.False(window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "PhotoOptionsPanel").IsEffectivelyVisible);
    }

    [AvaloniaFact]
    public void Flight_map_mode_hides_the_embed_options_panel()
    {
        var window = ShowWorkspace();   // default mode Flight map
        var panel = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "EmbedOptionsPanel");
        Assert.False(panel.IsEffectivelyVisible);
    }

    [AvaloniaFact]
    public void Embed_checkboxes_bind_to_their_own_options_view_model()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var home = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "ExtractHomeCheck");
        Assert.False(home.IsChecked);
        home.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        Assert.True(vm.EmbedOptions.ExtractHome);
        Assert.Contains("--extract-home", vm.CommandPreview);

        // A wrong-OBJECT binding (e.g. PhotoOptions.X in this panel) compiles
        // fine, so assert the flag actually lands in the Embed argv.
        var dat = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "DatAutoCheck");
        dat.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        Assert.True(vm.EmbedOptions.DatAuto);
        Assert.Contains("--dat-auto", vm.CommandPreview);
    }

    // #336, Embed panel: the two Advanced checkboxes that were named but
    // never driven by the sibling test above.
    [AvaloniaFact]
    public void Embed_advanced_checkboxes_bind_to_the_embed_options_view_model()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var exiftool = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "ExifToolCheck");
        Assert.False(exiftool.IsChecked);
        exiftool.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        Assert.True(vm.EmbedOptions.UseExifTool);
        Assert.Contains("--exiftool", vm.CommandPreview);

        var audio = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "AudioSidecarCheck");
        Assert.False(audio.IsChecked);
        audio.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        Assert.True(vm.EmbedOptions.AudioSidecar);
        Assert.Contains("--audio-sidecar", vm.CommandPreview);
    }

    [AvaloniaFact]
    public void Embed_clear_output_button_is_bound_to_its_command()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        vm.EmbedOptions.Output = "/out/copies";
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var clear = window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "ClearEmbedOutputButton");
        // A Button with a NULL Command still reports IsEffectivelyEnabled ==
        // true, so identity is the only assertion that proves the binding.
        Assert.Same(vm.EmbedOptions.ClearOutputCommand, clear.Command);
    }

    // #335: the three Choose… click handlers differ only in which panel's
    // Output they assign — a cross-wired copy-paste (Photo's button on the
    // flight handler, say) keeps every other test green while the click
    // lands in the wrong panel. The picker seams are pinned so no native
    // dialog ever opens headless; the OTHER two outputs are asserted
    // untouched because that is precisely the failure shape.
    [AvaloniaFact]
    public void Flight_choose_button_routes_the_picked_path_to_the_flight_output()
    {
        var window = ShowWorkspace();   // default mode Flight map
        var view = (WorkspaceView)window.Content!;
        var vm = (WorkspaceViewModel)view.DataContext!;
        var titles = new List<string>();
        view.SavePicker = (_, title, _) =>
        {
            titles.Add(title);
            return Task.FromResult<string?>("/picked/flightmap.html");
        };

        window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "ChooseOutputButton")
            .RaiseEvent(new Avalonia.Interactivity.RoutedEventArgs(Button.ClickEvent));
        Dispatcher.UIThread.RunJobs();

        Assert.Equal(["Save the flight map as"], titles);
        Assert.Equal("/picked/flightmap.html", vm.FlightOptions.Output);
        Assert.Equal("", vm.PhotoOptions.Output);
        Assert.Equal("", vm.EmbedOptions.Output);
    }

    [AvaloniaFact]
    public void Photo_choose_button_routes_the_picked_path_to_the_photo_output()
    {
        var window = ShowWorkspace();
        var view = (WorkspaceView)window.Content!;
        var vm = (WorkspaceViewModel)view.DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.PhotoMap);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        var titles = new List<string>();
        view.SavePicker = (_, title, _) =>
        {
            titles.Add(title);
            return Task.FromResult<string?>("/picked/photomap.html");
        };

        window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "ChoosePhotoOutputButton")
            .RaiseEvent(new Avalonia.Interactivity.RoutedEventArgs(Button.ClickEvent));
        Dispatcher.UIThread.RunJobs();

        Assert.Equal(["Save the photo map as"], titles);
        Assert.Equal("/picked/photomap.html", vm.PhotoOptions.Output);
        Assert.Equal("", vm.FlightOptions.Output);
        Assert.Equal("", vm.EmbedOptions.Output);
    }

    [AvaloniaFact]
    public void Embed_choose_button_routes_the_picked_folder_to_the_embed_output()
    {
        var window = ShowWorkspace();
        var view = (WorkspaceView)window.Content!;
        var vm = (WorkspaceViewModel)view.DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        // Embed's -o is a DIRECTORY, so this button must take the folder
        // picker, never the save dialog — the decoy would betray it.
        view.SavePicker = static (_, _, _) =>
            Task.FromResult<string?>("/decoy/from-the-save-dialog.html");
        view.OutputFolderPicker = static (_, _) =>
            Task.FromResult<string?>("/picked/copies");

        window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "ChooseEmbedOutputButton")
            .RaiseEvent(new Avalonia.Interactivity.RoutedEventArgs(Button.ClickEvent));
        Dispatcher.UIThread.RunJobs();

        Assert.Equal("/picked/copies", vm.EmbedOptions.Output);
        Assert.Equal("", vm.FlightOptions.Output);
        Assert.Equal("", vm.PhotoOptions.Output);
    }

    // The one privacy-relevant message in this panel: "Remove GPS entirely"
    // empties the launch point the checkbox just asked for. Proves the
    // IsVisible binding path, not just the ViewModel property behind it.
    [AvaloniaFact]
    public void Home_emptied_note_appears_only_when_dropping_and_extracting()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var note = window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "HomeEmptiedNote");
        Assert.False(note.IsEffectivelyVisible);   // defaults: Keep, no home

        vm.EmbedOptions.ExtractHome = true;
        vm.EmbedOptions.SelectedPrivacy = vm.EmbedOptions.PrivacyOptions
            .Single(p => p.Value == TelemetryPrivacy.Drop);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.True(note.IsEffectivelyVisible);

        vm.EmbedOptions.ExtractHome = false;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.False(note.IsEffectivelyVisible);
    }

    // The Advanced expander's counterpart to the home note: ExifTool can't
    // write MKV, and the curated container combo sits three rows above, so
    // the no-op pair is two clicks away. Proves the IsVisible binding path.
    [AvaloniaFact]
    public void Exiftool_mkv_note_appears_only_when_exiftool_meets_mkv()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var note = window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "ExifToolMkvNote");
        Assert.False(note.IsEffectivelyVisible);   // defaults: MP4, no ExifTool

        vm.EmbedOptions.UseExifTool = true;
        vm.EmbedOptions.SelectedContainer =
            vm.EmbedOptions.Containers.Single(c => c.Key == "mkv");
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.True(note.IsEffectivelyVisible);

        vm.EmbedOptions.UseExifTool = false;
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.False(note.IsEffectivelyVisible);
    }

    // Driven from the CONTROL side on purpose: the note test above mutates
    // SelectedPrivacy on the ViewModel and so never exercises the combo's
    // binding. A wrong-object ItemsSource compiles, renders a plausible
    // list, and silently cannot round-trip a selection.
    [AvaloniaFact]
    public void Embed_combo_boxes_round_trip_a_selection_into_the_argv()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var privacy = window.GetVisualDescendants().OfType<ComboBox>()
            .Single(c => c.Name == "EmbedPrivacyCombo");
        Assert.Same(vm.EmbedOptions.PrivacyOptions, privacy.ItemsSource);
        privacy.SelectedItem = vm.EmbedOptions.PrivacyOptions
            .Single(p => p.Value == TelemetryPrivacy.Drop);

        var container = window.GetVisualDescendants().OfType<ComboBox>()
            .Single(c => c.Name == "ContainerCombo");
        Assert.Same(vm.EmbedOptions.Containers, container.ItemsSource);
        container.SelectedItem =
            vm.EmbedOptions.Containers.Single(c => c.Key == "mkv");

        Dispatcher.UIThread.RunJobs();
        Assert.Contains("--redact drop", vm.CommandPreview);
        Assert.Contains("--container mkv", vm.CommandPreview);
    }

    // #340: the CLI strip's promise — what is shown is what runs — only
    // holds if nothing that feeds it can change during a run. SOURCE, MODE
    // and the options panels freeze; the strip's Copy button does not
    // (what it copies IS what is running).
    [AvaloniaFact]
    public async Task Left_column_freezes_while_a_run_is_in_flight()
    {
        var dir = Directory.CreateTempSubdirectory("djiembed-screen-busy").FullName;
        try
        {
            var cli = FakeCli.WriteEventStream(dir,
            [
                """{"v": 1, "event": "start", "command": "flightmap", "total": 1}""",
                """{"v": 1, "event": "result", "ok": true, "outputs": ["flightmap.html"], "summary": {}}""",
            ]);
            var gate = new TaskCompletionSource();
            Func<string, FolderContents> inspect = _ => new FolderContents(
                true, false, false, true, false, false, null, null,
                HasTelemetryVideos: false, HasTopLevelTelemetryVideos: false);
            var vm = new WorkspaceViewModel(cli, new DjiEmbedRunner(),
                new FakeMapServer(null), () => { },
                previewAvailable: static () => false,
                folderInspector: d => inspect(d));
            var window = ShowWorkspace(vm);
            await vm.SetFolderAsync(dir);
            inspect = _ =>
            {
                gate.Task.Wait();
                return new FolderContents(
                    true, false, false, true, false, false, null, null,
                    HasTelemetryVideos: false, HasTopLevelTelemetryVideos: false);
            };

            var run = vm.RunCommand.ExecuteAsync(null);
            Dispatcher.UIThread.RunJobs();

            var byName = (string name) => window.GetVisualDescendants()
                .OfType<Control>().Single(c => c.Name == name);
            Assert.False(byName("ModeStrip").IsEnabled);
            Assert.False(byName("SourceChip").IsEnabled);
            Assert.False(byName("FlightOptionsPanel").IsEnabled);
            Assert.False(byName("PhotoOptionsPanel").IsEnabled);
            Assert.False(byName("EmbedOptionsPanel").IsEnabled);
            Assert.False(byName("ConvertOptionsPanel").IsEnabled);
            Assert.False(byName("VerifyOptionsPanel").IsEnabled);
            Assert.True(byName("CopyCommandButton").IsEffectivelyEnabled);
            // Recents disappear while a run is in flight: ShowRecentFolders
            // gates on !IsBusy, so a mid-run click can never swap the source.
            Assert.False(window.GetVisualDescendants().OfType<StackPanel>()
                .Single(p => p.Name == "RecentFoldersSection").IsVisible);

            gate.SetResult();
            await run;
            Dispatcher.UIThread.RunJobs();
            Assert.True(byName("ModeStrip").IsEnabled);
            Assert.True(byName("SourceChip").IsEnabled);
        }
        finally
        {
            Directory.Delete(dir, recursive: true);
        }
    }

    // M4a: the SOURCE card's second button ("Choose a file…") routes
    // through the same test-seam mould as SavePicker/OutputFolderPicker —
    // pinned here so the picked path lands on SelectedFile without ever
    // touching a real file dialog headless.
    [AvaloniaFact]
    public void Choose_file_button_routes_through_the_file_picker_seam()
    {
        var view = new WorkspaceView { WebViewGate = static () => false };
        var vm = NewWorkspaceViewModel();
        view.FilePicker = static (_) => Task.FromResult<string?>("C:/x/DJI_1.SRT");
        view.DataContext = vm;
        var button = view.FindControl<Button>("ChooseFileButton")!;
        button.RaiseEvent(new Avalonia.Interactivity.RoutedEventArgs(Button.ClickEvent));
        Dispatcher.UIThread.RunJobs();
        Assert.Equal("C:/x/DJI_1.SRT", vm.SelectedFile);
    }

    // Field report (2026-08-09): the picker gained photo file types, and a
    // picked photo must land as its FOLDER — the photo modes (Photo map,
    // 360° views) work on folders; SetFile means "telemetry for Convert".
    [AvaloniaFact]
    public void Choose_file_button_routes_a_photo_to_its_folder()
    {
        var dir = Directory.CreateTempSubdirectory("djiembed-photo-pick");
        try
        {
            var photo = Path.Combine(dir.FullName, "PANO0001.jpg");
            File.WriteAllText(photo, "");
            var view = new WorkspaceView { WebViewGate = static () => false };
            var vm = NewWorkspaceViewModel();
            view.FilePicker = (_) => Task.FromResult<string?>(photo);
            view.DataContext = vm;
            var button = view.FindControl<Button>("ChooseFileButton")!;
            button.RaiseEvent(
                new Avalonia.Interactivity.RoutedEventArgs(Button.ClickEvent));
            Dispatcher.UIThread.RunJobs();
            Assert.Equal(dir.FullName, vm.SelectedFolder);
            Assert.Null(vm.SelectedFile);
            // Let the folder scan finish before the directory disappears.
            for (var i = 0; i < 200 && vm.SuggestedMode is null; i++)
            {
                Thread.Sleep(10);
                Dispatcher.UIThread.RunJobs();
            }
        }
        finally
        {
            dir.Delete(recursive: true);
        }
    }

    // #476: the mode strip's suggestion is a hint, not a command. It shows
    // only when it differs from what is selected — repeating the current
    // mode back at the user is noise, and imposing it was the bug.
    [AvaloniaFact]
    public void Mode_suggestion_hint_shows_only_when_it_differs()
    {
        var window = ShowWorkspace();
        var view = (WorkspaceView)window.Content!;
        var vm = (WorkspaceViewModel)view.DataContext!;
        var hint = view.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "ModeSuggestionHint");
        Assert.False(hint.IsVisible);

        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.PanoEdit);
        vm.SuggestedMode = WorkspaceMode.Of(WorkspaceModeKind.PhotoMap);
        Dispatcher.UIThread.RunJobs();
        Assert.True(hint.IsVisible);
        Assert.Contains("Photo map", hint.Text!);

        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.PhotoMap);
        Dispatcher.UIThread.RunJobs();
        Assert.False(hint.IsVisible);
    }

    // M4a: the Convert options panel renders only for Convert, with the
    // Advanced expander closed by default. The panel's freeze-while-busy
    // behaviour is covered alongside the other three panels' by
    // Left_column_freezes_while_a_run_is_in_flight (#340).
    [AvaloniaFact]
    public void Convert_mode_shows_the_options_panel_with_advanced_collapsed()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Convert);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var panel = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "ConvertOptionsPanel");
        Assert.True(panel.IsEffectivelyVisible);
        var advanced = window.GetVisualDescendants().OfType<Expander>()
            .Single(e => e.Name == "ConvertAdvanced");
        Assert.False(advanced.IsExpanded);
    }

    // #532: the 360° views panel's one option — full-resolution serving —
    // binds through to the CLI strip as --max-width 0.
    [AvaloniaFact]
    public void Pano_edit_full_resolution_checkbox_drives_the_strip()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.PanoEdit);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var panel = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "PanoEditOptionsPanel");
        Assert.True(panel.IsEffectivelyVisible);
        var check = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "PanoFullResolutionCheck");
        Assert.False(check.IsChecked);
        Assert.DoesNotContain("--max-width", vm.CommandPreview);

        check.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        Assert.True(vm.PanoOptions.FullResolution);
        Assert.Contains("--max-width 0", vm.CommandPreview);

        check.IsChecked = false;
        Dispatcher.UIThread.RunJobs();
        Assert.DoesNotContain("--max-width", vm.CommandPreview);
    }

    // The app offers no backup clean-up control (CLI-only by decision), so
    // the panel must at least tell users what the _original copies are
    // and how to remove them.
    [AvaloniaFact]
    public void Pano_edit_panel_explains_the_original_backups()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.PanoEdit);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var note = window.GetVisualDescendants().OfType<TextBlock>()
            .Single(t => t.Name == "PanoBackupNote");
        Assert.True(note.IsEffectivelyVisible);
        Assert.Contains("<name>_original", note.Text);
        Assert.Contains("dji-embed panoedit --clean-backups", note.Text);
    }

    [AvaloniaFact]
    public void Non_convert_mode_hides_the_convert_options_panel()
    {
        var window = ShowWorkspace();   // default mode Flight map
        var panel = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "ConvertOptionsPanel");
        Assert.False(panel.IsEffectivelyVisible);
    }

    // #336-style: flip every control from the CONTROL side and assert its
    // own options VM moved, catching a wrong-OBJECT binding that a
    // compiled-binding build would let through.
    [AvaloniaFact]
    public void Convert_panel_controls_bind_the_convert_options()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Convert);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var format = window.GetVisualDescendants().OfType<ComboBox>()
            .Single(c => c.Name == "ConvertFormatCombo");
        Assert.Same(vm.ConvertOptions.Formats, format.ItemsSource);
        format.SelectedItem = vm.ConvertOptions.Formats.Single(f => f.Key == "kml");
        Dispatcher.UIThread.RunJobs();
        Assert.Equal("kml", vm.ConvertOptions.SelectedFormat.Key);
        Assert.Contains("convert kml", vm.CommandPreview);

        var privacy = window.GetVisualDescendants().OfType<ComboBox>()
            .Single(c => c.Name == "ConvertPrivacyCombo");
        Assert.Same(vm.ConvertOptions.PrivacyOptions, privacy.ItemsSource);
        privacy.SelectedItem = vm.ConvertOptions.PrivacyOptions
            .Single(p => p.Value == TelemetryPrivacy.Fuzz);
        Dispatcher.UIThread.RunJobs();
        Assert.Equal(TelemetryPrivacy.Fuzz, vm.ConvertOptions.SelectedPrivacy.Value);
        Assert.Contains("--redact fuzz", vm.CommandPreview);

        var tz = window.GetVisualDescendants().OfType<TextBox>()
            .Single(t => t.Name == "ConvertTzBox");
        tz.Text = "+02:00";
        Dispatcher.UIThread.RunJobs();
        Assert.Equal("+02:00", vm.ConvertOptions.TzOffset);
        Assert.Contains("--tz-offset +02:00", vm.CommandPreview);

        var footprints = window.GetVisualDescendants().OfType<CheckBox>()
            .Single(c => c.Name == "FootprintsCheck");
        Assert.False(footprints.IsChecked);
        footprints.IsChecked = true;
        Dispatcher.UIThread.RunJobs();
        Assert.True(vm.ConvertOptions.Footprints);
        Assert.Contains("--footprint", vm.CommandPreview);

        var interval = window.GetVisualDescendants().OfType<Slider>()
            .Single(s => s.Name == "FootprintIntervalSlider");
        interval.Value = 5;
        Dispatcher.UIThread.RunJobs();
        Assert.Equal(5, vm.ConvertOptions.FootprintInterval);
        Assert.Contains("--footprint-interval 5", vm.CommandPreview);

        var model = window.GetVisualDescendants().OfType<ComboBox>()
            .Single(c => c.Name == "ConvertModelCombo");
        Assert.Same(vm.ConvertOptions.Models, model.ItemsSource);
        model.SelectedItem = vm.ConvertOptions.Models.Single(m => m.Key == "air3");
        Dispatcher.UIThread.RunJobs();
        Assert.Equal("air3", vm.ConvertOptions.SelectedModel.Key);
        Assert.Contains("--model air3", vm.CommandPreview);

        // Switch to cot to reach the CoT-only controls.
        format.SelectedItem = vm.ConvertOptions.Formats.Single(f => f.Key == "cot");
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var cotInterval = window.GetVisualDescendants().OfType<Slider>()
            .Single(s => s.Name == "CotIntervalSlider");
        cotInterval.Value = 3;
        Dispatcher.UIThread.RunJobs();
        Assert.Equal(3, vm.ConvertOptions.CotInterval);
        Assert.Contains("--interval 3", vm.CommandPreview);

        var cotType = window.GetVisualDescendants().OfType<TextBox>()
            .Single(t => t.Name == "CotTypeBox");
        cotType.Text = "a-h-A";
        Dispatcher.UIThread.RunJobs();
        Assert.Equal("a-h-A", vm.ConvertOptions.CotType);
        Assert.Contains("--cot-type a-h-A", vm.CommandPreview);

        var clear = window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "ClearConvertOutputButton");
        // A Button with a NULL Command still reports IsEffectivelyEnabled ==
        // true, so identity is the only assertion that proves the binding.
        Assert.Same(vm.ConvertOptions.ClearOutputCommand, clear.Command);
    }

    [AvaloniaFact]
    public async Task Convert_conditional_sections_follow_the_format()
    {
        var window = ShowWorkspace();
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Convert);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var footprintSection = window.GetVisualDescendants().OfType<StackPanel>()
            .Single(s => s.Name == "FootprintSection");
        var cotSection = window.GetVisualDescendants().OfType<StackPanel>()
            .Single(s => s.Name == "CotSection");
        var saveSection = window.GetVisualDescendants().OfType<StackPanel>()
            .Single(s => s.Name == "ConvertSaveSection");

        // Default format is gpx: neither conditional section, no file source.
        Assert.False(footprintSection.IsEffectivelyVisible);
        Assert.False(cotSection.IsEffectivelyVisible);
        Assert.False(saveSection.IsEffectivelyVisible);

        vm.ConvertOptions.SelectedFormat =
            vm.ConvertOptions.Formats.Single(f => f.Key == "kml");
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.True(footprintSection.IsEffectivelyVisible);
        Assert.False(cotSection.IsEffectivelyVisible);

        vm.ConvertOptions.SelectedFormat =
            vm.ConvertOptions.Formats.Single(f => f.Key == "cot");
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.False(footprintSection.IsEffectivelyVisible);
        Assert.True(cotSection.IsEffectivelyVisible);

        vm.SetFile("C:/clips/DJI_0001.SRT");
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.True(saveSection.IsEffectivelyVisible);

        var dir = Directory.CreateTempSubdirectory("djiembed-screen-convert-savesection").FullName;
        try
        {
            await vm.SetFolderAsync(dir);
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();
            Assert.False(saveSection.IsEffectivelyVisible);   // a folder source has no save-as
        }
        finally
        {
            Directory.Delete(dir, recursive: true);
        }
    }

    // #335-style: the seam is pinned so no native dialog opens headless, and
    // the suggested name proves the picker is wired with the SOURCE file's
    // stem and the currently-selected format's own suffix.
    [AvaloniaFact]
    public void Choose_convert_output_routes_through_the_typed_save_picker()
    {
        var window = ShowWorkspace();
        var view = (WorkspaceView)window.Content!;
        var vm = (WorkspaceViewModel)view.DataContext!;
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Convert);
        vm.SetFile("C:/clips/DJI_0001.SRT");
        vm.ConvertOptions.SelectedFormat =
            vm.ConvertOptions.Formats.Single(f => f.Key == "kml");
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        string? suggestedName = null;
        string? pattern = null;
        view.ConvertSavePicker = (_, _, name, _, ext) =>
        {
            suggestedName = name;
            pattern = ext;
            return Task.FromResult<string?>("C:/x/DJI_0001.kml");
        };

        window.GetVisualDescendants().OfType<Button>()
            .Single(b => b.Name == "ChooseConvertOutputButton")
            .RaiseEvent(new Avalonia.Interactivity.RoutedEventArgs(Button.ClickEvent));
        Dispatcher.UIThread.RunJobs();

        Assert.Equal("DJI_0001.kml", suggestedName);
        Assert.Equal("*.kml", pattern);
        Assert.Equal("C:/x/DJI_0001.kml", vm.ConvertOptions.Output);
    }

    // ---- Folder summary in the pane (#642) ----

    private static async Task<(Window Window, WorkspaceViewModel Vm)> PickInWindow(
        string dir, int width = 1140, int height = 720)
    {
        var window = ShowWorkspace();
        window.Width = width;
        window.Height = height;
        var vm = (WorkspaceViewModel)((WorkspaceView)window.Content!).DataContext!;
        await vm.SetFolderAsync(dir);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        return (window, vm);
    }

    private static T Named<T>(Window window, string name) where T : Control =>
        window.GetVisualDescendants().OfType<T>().Single(c => c.Name == name);

    [AvaloniaFact]
    public async Task Summary_replaces_drop_zone_after_pick()
    {
        using var dir = new TempDir(Directory.CreateTempSubdirectory("djiembed-sum").FullName);
        File.WriteAllText(Path.Combine(dir.Dir, "DJI_0001.SRT"), "");
        var window = ShowWorkspace();
        Assert.True(Named<Border>(window, "DropZone").IsEffectivelyVisible);
        window.Close();

        var (picked, _) = await PickInWindow(dir.Dir);
        Assert.False(Named<Border>(picked, "DropZone").IsEffectivelyVisible);
        var heading = Named<TextBlock>(picked, "SummaryHeading");
        Assert.True(heading.IsEffectivelyVisible);
        Assert.Equal("What goes on the map", heading.Text);
    }

    [AvaloniaFact]
    public async Task Existing_maps_live_in_the_pane_not_the_left_column()
    {
        using var dir = new TempDir(Directory.CreateTempSubdirectory("djiembed-sum").FullName);
        File.WriteAllText(Path.Combine(dir.Dir, "DJI_0001.SRT"), "");
        File.WriteAllText(Path.Combine(dir.Dir, "flightmap.html"), "");
        var (window, _) = await PickInWindow(dir.Dir);
        var panel = Named<Border>(window, "ExistingMapsPanel");
        Assert.True(panel.IsEffectivelyVisible);
        Assert.Contains(panel.GetVisualAncestors().OfType<Control>(),
            c => c.Name == "SummaryPanel");
    }

    [AvaloniaFact]
    public async Task Large_summary_is_virtualised()
    {
        using var dir = new TempDir(Directory.CreateTempSubdirectory("djiembed-sum").FullName);
        for (var i = 0; i < 2000; i++)
        {
            File.WriteAllText(Path.Combine(dir.Dir, $"IMG_{i:0000}.JPG"), "");
        }
        var (window, vm) = await PickInWindow(dir.Dir);
        Assert.Equal(WorkspaceModeKind.PhotoMap, vm.SelectedMode.Kind);
        Assert.Equal(2000, vm.Summary!.Rows.Count);
        var table = Named<ItemsControl>(window, "SummaryTable");
        Assert.InRange(table.GetRealizedContainers().Count(), 1, 199);
    }

    [AvaloniaTheory]
    [InlineData(1140, 720)]
    [InlineData(980, 640)]
    public async Task Summary_header_visible_at_default_and_minimum_size(int w, int h)
    {
        using var dir = new TempDir(Directory.CreateTempSubdirectory("djiembed-sum").FullName);
        for (var i = 0; i < 60; i++)
        {
            File.WriteAllText(Path.Combine(dir.Dir, $"DJI_{i:0000}.SRT"), "");
        }
        var (window, _) = await PickInWindow(dir.Dir, w, h);
        var header = Named<Grid>(window, "SummaryHeaderRow");
        Assert.True(header.IsEffectivelyVisible);
        var bottom = header.TranslatePoint(new Point(0, header.Bounds.Height), window)!.Value.Y;
        Assert.True(bottom <= h, $"header ends at {bottom}, window is {h} high");
        var footnote = Named<TextBlock>(window, "SummaryFootnote");
        var footBottom = footnote.TranslatePoint(
            new Point(0, footnote.Bounds.Height), window)!.Value.Y;
        Assert.True(footBottom <= h, $"footnote ends at {footBottom}, window is {h} high");
    }

    [AvaloniaFact]
    public async Task Pill_column_absent_in_photo_map()
    {
        using var dir = new TempDir(Directory.CreateTempSubdirectory("djiembed-sum").FullName);
        File.WriteAllText(Path.Combine(dir.Dir, "IMG_1.JPG"), "");
        File.WriteAllText(Path.Combine(dir.Dir, "DJI_0001.MP4"), "");
        var (window, vm) = await PickInWindow(dir.Dir);
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.PhotoMap);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        Assert.False(Named<TextBlock>(window, "SummaryPillHeader").IsEffectivelyVisible);

        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        var pill = Named<TextBlock>(window, "SummaryPillHeader");
        Assert.True(pill.IsEffectivelyVisible);
        Assert.Equal("What happens", pill.Text);
    }

    [AvaloniaFact]
    public async Task Summary_message_replaces_the_table()
    {
        using var dir = new TempDir(Directory.CreateTempSubdirectory("djiembed-sum").FullName);
        File.WriteAllText(Path.Combine(dir.Dir, "IMG_1.JPG"), "");
        var (window, vm) = await PickInWindow(dir.Dir);
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        var message = Named<TextBlock>(window, "SummaryMessage");
        Assert.True(message.IsEffectivelyVisible);
        Assert.StartsWith("Nothing in this folder for", message.Text);
        Assert.False(Named<ItemsControl>(window, "SummaryTable").IsEffectivelyVisible);
    }
}
