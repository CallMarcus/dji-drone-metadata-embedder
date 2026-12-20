using System.Runtime.CompilerServices;
using Avalonia.Controls;
using Avalonia.Headless;
using Avalonia.Headless.XUnit;
using Avalonia.Threading;

namespace Mockups;

/// <summary>
/// Renders each mockup screen at the app's default window size (1140×720)
/// into png/ beside this file, or into MOCKUP_DIR when set.
/// </summary>
public class CaptureTests
{
    static string OutDir([CallerFilePath] string here = "") =>
        Environment.GetEnvironmentVariable("MOCKUP_DIR")
            ?? Path.Combine(Path.GetDirectoryName(here)!, "png");

    static void Shot(UserControl screen, TopBarModel top, string name)
    {
        screen.FindControl<TopBar>("Top")!.DataContext = top;
        var w = new Window { Width = 1140, Height = 720, Content = screen };
        w.Show();
        // Interleaved ticks let expanders and enter animations settle.
        for (var i = 0; i < 80; i++)
        {
            AvaloniaHeadlessPlatform.ForceRenderTimerTick();
            Dispatcher.UIThread.RunJobs();
            w.UpdateLayout();
        }
        Directory.CreateDirectory(OutDir());
        w.CaptureRenderedFrame()!.Save(Path.Combine(OutDir(), name + ".png"));
        w.Close();
    }

    static TopBarModel Bled(int tab, bool toolsOk = true, bool frozen = false) =>
        new("Bled June", "3 flights · 12 photos · 5 videos", true, tab, toolsOk, frozen);

    [AvaloniaFact] public void Idle() =>
        Shot(new Idle(), new TopBarModel("No footage yet", "Drop a folder, or pick one", false, 0), "1-idle");
    [AvaloniaFact] public void FlightPreview() => Shot(new FlightPreview(), Bled(0), "2-flight-map-preview");
    [AvaloniaFact] public void PhotoAdvanced() => Shot(new PhotoAdvanced(), Bled(1), "3-photo-map-advanced");
    [AvaloniaFact] public void EmbedSummary() => Shot(new EmbedSummary(), Bled(2), "4-embed-folder-summary");
    [AvaloniaFact] public void Running() => Shot(new Running(), Bled(2, frozen: true), "5-embed-running");
    [AvaloniaFact] public void ToolsFlyout() => Shot(new ToolsFlyout(), Bled(2, toolsOk: false), "6-tools-chip-open");
    [AvaloniaFact] public void Convert() => Shot(new Convert(), Bled(3), "7-convert");
    [AvaloniaFact] public void Verify() => Shot(new Verify(), Bled(4), "8-verify");
    [AvaloniaFact] public void Pano() =>
        Shot(new Pano(), new TopBarModel("Harbour panoramas", "4 panoramas", true, 5), "9-360-views-editor");
    [AvaloniaFact] public void FlightSaved() => Shot(new FlightSaved(), Bled(0), "10-flight-map-saved");
    [AvaloniaFact] public void EmbedDone() => Shot(new EmbedDone(), Bled(2), "11-embed-done");
    [AvaloniaFact] public void EmbedFailed() => Shot(new EmbedFailed(), Bled(2), "12-embed-partial-failure");
}
