using System.Globalization;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Headless;
using Avalonia.Headless.XUnit;
using Avalonia.Media;
using Avalonia.Threading;
using Avalonia.VisualTree;
using DjiEmbed.Gui.Services;
using DjiEmbed.Gui.ViewModels;
using DjiEmbed.Gui.Views;

namespace DjiEmbed.Gui.Tests;

/// <summary>
/// Small text stays readable: WCAG AA asks for 4.5:1. Secondary text here is
/// the theme's text colour thinned with Opacity, so the check multiplies the
/// opacities down the tree and blends the result onto the window's own grey,
/// the darkest plain surface the app puts dark text on (cards are lighter).
/// White text (the photo behind the drop zone, accent buttons) and disabled
/// controls, which WCAG exempts, are left out.
/// </summary>
public class TextContrastTests
{
    private const double Aa = 4.5;

    private static readonly Color WindowGrey = Color.Parse("#EBEBEB");
    private static readonly Color CardGrey = Color.Parse("#F5F5F5");

    [AvaloniaFact]
    public async Task Dark_text_meets_wcag_aa_in_every_screen()
    {
        var offenders = new List<string>();
        var measured = 0;
        foreach (var content in await ScreensAsync())
        {
            var window = new Window { Width = 1140, Height = 1400, Content = content };
            window.Show();
            Dispatcher.UIThread.RunJobs();
            foreach (var expander in window.GetVisualDescendants()
                         .OfType<Expander>().ToList())
            {
                expander.IsExpanded = true;
            }
            // The panels fade in; measure them settled, not half-transparent.
            for (var i = 0; i < 80; i++)
            {
                AvaloniaHeadlessPlatform.ForceRenderTimerTick();
                Dispatcher.UIThread.RunJobs();
                window.UpdateLayout();
            }
            measured += Measure(window, offenders);

            foreach (var chip in window.GetVisualDescendants().OfType<Button>()
                         .Where(b => b.Flyout is Flyout).ToList())
            {
                chip.Flyout!.ShowAt(chip);
                Dispatcher.UIThread.RunJobs();
                measured += Measure((Control)((Flyout)chip.Flyout).Content!, offenders);
                chip.Flyout.Hide();
            }
            window.Close();
        }
        // Guards the walk itself: an empty tree would pass everything.
        Assert.True(measured > 100, $"only {measured} text blocks measured");
        Assert.True(offenders.Count == 0, "Too faint or too thin:\n"
            + string.Join('\n', offenders.Distinct().OrderBy(o => o)));
    }

    [AvaloniaTheory]
    [InlineData(PillTone.Will)]
    [InlineData(PillTone.Neutral)]
    [InlineData(PillTone.Skipped)]
    public void Summary_pills_meet_wcag_aa(PillTone tone)
    {
        var fill = PillColor(WorkspaceConverters.PillBackground, tone);
        var text = PillColor(WorkspaceConverters.PillForeground, tone);
        var ratio = Ratio(text, Over(fill, fill.A / 255.0, CardGrey));
        Assert.True(ratio >= Aa,
            $"{tone}: {ratio.ToString("0.00", CultureInfo.InvariantCulture)}:1");
    }

    private static async Task<List<Control>> ScreensAsync()
    {
        var screens = new List<Control>();

        static WorkspaceViewModel NewVm() => new(
            null, new DjiEmbedRunner(), new FakeMapServer(null), () => { },
            previewAvailable: static () => false);
        // WebView gate false BEFORE DataContext: see WorkspaceScreenTests.
        static WorkspaceView View(WorkspaceViewModel vm)
        {
            var view = new WorkspaceView { WebViewGate = static () => false };
            view.DataContext = vm;
            return view;
        }

        foreach (var mode in WorkspaceMode.All)
        {
            // The synthetic trip folder fills the summary table as well.
            var vm = ScreenshotCaptureTests.DemoTripWorkspace();
            await vm.SetFolderAsync(ScreenshotCaptureTests.DemoTrip);
            vm.SelectedMode = mode;
            vm.SuggestedMode = WorkspaceMode.All.First(m => m != mode);
            vm.ExistingMaps.Add(new ExistingMap(@"C:\demo\footage\flightmap.html",
                "Flight map", DateTime.UtcNow, Stale: true));
            screens.Add(View(vm));
        }

        var running = NewVm();
        running.Step = FlowStep.Running;
        running.CurrentItem = "DJI_0042.MP4";
        screens.Add(View(running));

        var done = NewVm();
        done.Step = FlowStep.Done;
        done.Outputs.Add(@"C:\demo\footage\flight_map.html");
        done.Warnings.Add("DJI_0007.MP4: skipped");
        done.PreviewUnavailable = true;
        done.SetupItems.Add(new SetupItem("Video tools (FFmpeg)", true, "version 7.1"));
        screens.Add(View(done));

        var failed = NewVm();
        failed.Step = FlowStep.Failed;
        failed.ErrorMessage = "It broke.";
        failed.ErrorDetails = "stack";
        screens.Add(View(failed));

        screens.Add(new CliDiscoveryView
        {
            DataContext = new CliDiscoveryViewModel(null, () => { }),
        });
        return screens;
    }

    private static int Measure(Control root, List<string> offenders)
    {
        var measured = 0;
        foreach (var text in root.GetVisualDescendants().OfType<TextBlock>())
        {
            if (!text.IsEffectivelyVisible || !text.IsEffectivelyEnabled
                || string.IsNullOrWhiteSpace(text.Text)
                || text.Foreground is not ISolidColorBrush brush
                || Luminance(brush.Color) > 0.5)
            {
                continue;
            }
            var opacity = text.GetSelfAndVisualAncestors()
                .Aggregate(brush.Opacity, static (o, v) => o * v.Opacity);
            var ratio = Ratio(
                Over(brush.Color, opacity * brush.Color.A / 255.0, WindowGrey),
                WindowGrey);
            measured++;
            // The ratio takes the ink at full coverage. Quicksand's Regular
            // strokes are thinner than a pixel at this size on a 100 % screen,
            // where they were drawn at about 3:1 (Windows, #642).
            if (text.FontSize <= 12 && text.FontWeight < FontWeight.Medium
                && text.FontFamily.Name.Contains("Quicksand", StringComparison.Ordinal))
            {
                offenders.Add($"thin: '{text.Text}' ({text.FontWeight}, {text.FontSize} px)");
            }
            if (ratio < Aa)
            {
                offenders.Add(string.Create(CultureInfo.InvariantCulture,
                    $"{ratio:0.00}:1 '{text.Text}' ({brush.Color} at {opacity:0.00}, {text.Name})"));
            }
        }
        return measured;
    }

    private static Color PillColor(
        Avalonia.Data.Converters.IValueConverter converter, PillTone tone) =>
        ((ISolidColorBrush)converter.Convert(tone, typeof(IBrush), null,
            CultureInfo.InvariantCulture)!).Color;

    private static Color Over(Color top, double alpha, Color under)
    {
        byte Mix(byte t, byte u) => (byte)Math.Round(t * alpha + u * (1 - alpha));
        return Color.FromRgb(
            Mix(top.R, under.R), Mix(top.G, under.G), Mix(top.B, under.B));
    }

    private static double Ratio(Color a, Color b)
    {
        var (la, lb) = (Luminance(a), Luminance(b));
        return (Math.Max(la, lb) + 0.05) / (Math.Min(la, lb) + 0.05);
    }

    // WCAG 2.x relative luminance.
    private static double Luminance(Color c)
    {
        static double Lin(byte channel)
        {
            var s = channel / 255.0;
            return s <= 0.04045 ? s / 12.92 : Math.Pow((s + 0.055) / 1.055, 2.4);
        }
        return 0.2126 * Lin(c.R) + 0.7152 * Lin(c.G) + 0.0722 * Lin(c.B);
    }
}
