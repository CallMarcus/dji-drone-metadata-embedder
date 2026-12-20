using Avalonia.Controls;
using Avalonia.Controls.Shapes;
using Avalonia.Headless.XUnit;
using Avalonia.Input;
using Avalonia.Media;
using Avalonia.Threading;
using Avalonia.VisualTree;
using DjiEmbed.Gui.Services;
using DjiEmbed.Gui.ViewModels;
using DjiEmbed.Gui.Views;
using Xunit;

namespace DjiEmbed.Gui.Tests;

// #292: the drop zone needs a visible dashed outline and a drag-over
// highlight so it's obvious a folder can be dropped. GUI 2.0's single
// WorkspaceView replaced the per-task pick screens, so the old two-view
// theory (makemap/embed) collapses to one — there's only one drop zone
// to check now, regardless of the selected mode.
public class DropZoneAffordanceTests
{
    private static Window ShowView(Control view)
    {
        var window = new Window { Width = 1140, Height = 720, Content = view };
        window.Show();
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();
        return window;
    }

    private static WorkspaceView PickView() => new()
    {
        DataContext = new WorkspaceViewModel(
            null, new DjiEmbedRunner(), new FakeMapServer(null), () => { },
            previewAvailable: static () => false),
    };

    [AvaloniaFact]
    public void Pick_screen_drop_zone_has_a_dashed_outline()
    {
        var window = ShowView(PickView());
        var outlines = window.GetVisualDescendants().OfType<Rectangle>()
            .Where(r => r.StrokeDashArray is { Count: > 0 });
        Assert.NotEmpty(outlines);
    }

    // #572: this is a golden string — it's the only place telling a user
    // that a folder of videos with no .SRT (or a lone .SRT/.MP4 file)
    // works too, so an edit that drifts it should fail a test, not just
    // the axaml diff.
    [AvaloniaFact]
    public void Drop_zone_caption_names_sidecarless_video_and_single_file_support()
    {
        var window = ShowView(PickView());
        var caption = window.GetVisualDescendants().OfType<TextBlock>()
            .FirstOrDefault(t => t.Text ==
                "photos, drone videos with or without .SRT flight logs, "
                + "or both — or a single .SRT/.MP4 to convert");
        Assert.NotNull(caption);
    }

    [AvaloniaFact]
    public void Pick_screen_names_its_drop_zone()
    {
        var window = ShowView(PickView());
        var zone = window.GetVisualDescendants().OfType<Border>()
            .FirstOrDefault(b => b.Name == "DropZone");
        Assert.NotNull(zone);
    }

    // #642: pick and drop live in the preview pane's idle state now, not
    // in the left column.
    [AvaloniaFact]
    public void Drop_zone_lives_in_the_preview_pane()
    {
        var window = ShowView(PickView());
        var zone = window.GetVisualDescendants().OfType<Border>()
            .Single(b => b.Name == "DropZone");
        var pane = zone.GetVisualAncestors().OfType<Control>()
            .First(a => a.Name == "PreviewPane");
        Assert.Equal(1, Grid.GetColumn(pane));
    }

    // #642: a folder can be dropped anywhere in the window, so the whole
    // view takes drops and hit-tests everywhere (a null background would
    // let drags over empty space fall through).
    [AvaloniaFact]
    public void Whole_view_accepts_drops()
    {
        var view = PickView();
        ShowView(view);
        Assert.True(DragDrop.GetAllowDrop(view));
        Assert.NotNull(view.Background);
    }

    [AvaloniaFact]
    public void Drag_over_toggles_the_dragover_class_on_the_zone()
    {
        var zone = new Border();
        FolderPicking.SetDragOver(zone, true);
        Assert.Contains("dragover", zone.Classes);
        FolderPicking.SetDragOver(zone, false);
        Assert.DoesNotContain("dragover", zone.Classes);
    }

    // Field report (2026-08-09): with a null Background the Border is
    // invisible to hit-testing, so drags over the empty middle of the zone
    // never reached AllowDrop — the highlight only fired over the text.
    [AvaloniaFact]
    public void Drop_zone_has_a_hit_testable_background()
    {
        var window = ShowView(PickView());
        var zone = window.GetVisualDescendants().OfType<Border>()
            .First(b => b.Name == "DropZone");
        Assert.NotNull(zone.Background);
    }

    // Carried from Task 9 review: the dragover style used to be beaten by a
    // local Stroke= value on the Rectangle, so the highlight never rendered.
    // This proves the Stroke brush itself changes, not just the class.
    [AvaloniaFact]
    public void Drag_over_changes_the_drop_zone_outline_stroke()
    {
        var window = ShowView(PickView());
        var dropZone = window.GetVisualDescendants().OfType<Border>()
            .First(b => b.Name == "DropZone");
        var outline = window.GetVisualDescendants().OfType<Rectangle>()
            .First(r => r.Classes.Contains("dropOutline"));

        var before = Assert.IsAssignableFrom<ISolidColorBrush>(outline.Stroke);
        var beforeColor = before.Color;

        FolderPicking.SetDragOver(dropZone, true);
        Dispatcher.UIThread.RunJobs();
        window.UpdateLayout();

        var after = Assert.IsAssignableFrom<ISolidColorBrush>(outline.Stroke);
        Assert.NotEqual(beforeColor, after.Color);
        Assert.Equal(Color.Parse("#6366f1"), after.Color);
    }
}
