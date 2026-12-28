using System.Diagnostics;
using System.Globalization;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Controls.Primitives;
using Avalonia.Headless;
using Avalonia.Headless.XUnit;
using Avalonia.Media;
using Avalonia.Styling;
using Avalonia.Threading;
using Avalonia.VisualTree;
using DjiEmbed.Gui.Services;
using DjiEmbed.Gui.ViewModels;
using DjiEmbed.Gui.Views;

namespace DjiEmbed.Gui.Tests;

/// <summary>
/// Small text stays readable: WCAG AA asks for 4.5:1. Secondary text here is
/// the theme's text colour thinned with Opacity, so the check multiplies the
/// opacities down the tree and blends the result onto the plain surface that
/// is hardest to read on: the window's own grey in light (cards are lighter),
/// the lightest card in dark. In light, white text (the photo behind the drop
/// zone, accent buttons) is left out; so are disabled controls, which WCAG
/// exempts. In dark nothing is left out by colour: dark text there is the
/// very mistake to catch (#646).
/// </summary>
public class TextContrastTests
{
    private const double Aa = 4.5;

    // The rendered greys: the window and card in light, and in dark a card
    // and the existing-maps strip, the lightest surface that carries text.
    private static readonly Color LightWindow = Color.Parse("#EBEBEB");
    private static readonly Color LightCard = Color.Parse("#F5F5F5");
    private static readonly Color DarkCard = Color.Parse("#252525");
    private static readonly Color DarkStrip = Color.Parse("#2B2B35");

    [AvaloniaTheory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task Text_meets_wcag_aa_in_every_screen(bool dark)
    {
        var offenders = new List<string>();
        var measured = 0;
        foreach (var content in await ScreensAsync())
        {
            var window = new Window
            {
                Width = 1140, Height = 1400, Content = content,
                RequestedThemeVariant = dark ? ThemeVariant.Dark : ThemeVariant.Light,
            };
            window.Show();
            Dispatcher.UIThread.RunJobs();
            foreach (var expander in window.GetVisualDescendants()
                         .OfType<Expander>().ToList())
            {
                expander.IsExpanded = true;
            }
            Settle(window);
            measured += Measure(window, dark, offenders);

            foreach (var chip in window.GetVisualDescendants().OfType<Button>()
                         .Where(b => b.Flyout is Flyout).ToList())
            {
                chip.Flyout!.ShowAt(chip);
                Dispatcher.UIThread.RunJobs();
                measured += Measure(
                    (Control)((Flyout)chip.Flyout).Content!, dark, offenders);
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
    [InlineData("PillWill", false)]
    [InlineData("PillNeutral", false)]
    [InlineData("PillSkipped", false)]
    [InlineData("PillWill", true)]
    [InlineData("PillNeutral", true)]
    [InlineData("PillSkipped", true)]
    public void Summary_pills_meet_wcag_aa(string pill, bool dark)
    {
        var fill = AppColor(pill + "Background", dark);
        var text = AppColor(pill + "Foreground", dark);
        var ratio = Ratio(text,
            Over(fill, fill.A / 255.0, dark ? DarkCard : LightCard));
        Assert.True(ratio >= Aa,
            $"{pill}: {ratio.ToString("0.00", CultureInfo.InvariantCulture)}:1");
    }

    /// <summary>The pills on screen take the colours measured above, also
    /// when the system theme changes while the app is open.</summary>
    [AvaloniaFact]
    public async Task Summary_pills_on_screen_follow_the_theme()
    {
        var vm = ScreenshotCaptureTests.DemoTripWorkspace();
        await vm.SetFolderAsync(ScreenshotCaptureTests.DemoTrip);
        vm.SelectedMode = WorkspaceMode.Of(WorkspaceModeKind.Embed);
        var view = new WorkspaceView { WebViewGate = static () => false };
        view.DataContext = vm;
        var window = new Window { Width = 1140, Height = 720, Content = view };
        window.Show();
        foreach (var dark in new[] { false, true })
        {
            window.RequestedThemeVariant = dark ? ThemeVariant.Dark : ThemeVariant.Light;
            Dispatcher.UIThread.RunJobs();
            foreach (var (label, pill) in new[]
                     { ("Will embed", "PillWill"), ("Skipped: no log", "PillSkipped") })
            {
                var text = window.GetVisualDescendants().OfType<TextBlock>()
                    .First(t => t.Text == label && t.IsEffectivelyVisible);
                var border = text.GetVisualAncestors().OfType<Border>().First();
                Assert.Equal(AppColor(pill + "Foreground", dark),
                    ((ISolidColorBrush)text.Foreground!).Color);
                Assert.Equal(AppColor(pill + "Background", dark),
                    ((ISolidColorBrush)border.Background!).Color);
            }
        }
        window.Close();
    }

    /// <summary>WCAG AA asks 3:1 of what shows where a control is. SukiUI
    /// draws an empty checkbox, radio button, switched-off toggle and slider
    /// track at 5 % strength in light and 30 % in dark.</summary>
    [AvaloniaTheory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task Empty_controls_stand_out_from_the_card(bool dark)
    {
        var faint = new List<string>();
        var measured = new HashSet<Type>();
        foreach (var content in await ScreensAsync())
        {
            var window = new Window
            {
                Width = 1140, Height = 1400, Content = content,
                RequestedThemeVariant = dark ? ThemeVariant.Dark : ThemeVariant.Light,
            };
            window.Show();
            Dispatcher.UIThread.RunJobs();
            foreach (var expander in window.GetVisualDescendants()
                         .OfType<Expander>().ToList())
            {
                expander.IsExpanded = true;
            }
            Settle(window);
            foreach (var control in window.GetVisualDescendants().OfType<Control>()
                         .Where(c => c.IsEffectivelyVisible && c.IsEffectivelyEnabled
                             && c is CheckBox { IsChecked: false }
                                 or RadioButton { IsChecked: false }
                                 or ToggleSwitch { IsChecked: false } or Slider))
            {
                var part = control is Slider
                    ? control.GetVisualDescendants().OfType<RepeatButton>()
                        .First(b => b.Name == "PART_IncreaseButton")
                    : control;
                var edge = part.GetVisualDescendants().OfType<Border>()
                    .First(b => b.Name == "PART_ClipBorder");
                var color = ((ISolidColorBrush)edge.BorderBrush!).Color;
                var opacity = edge.GetSelfAndVisualAncestors()
                    .Aggregate(color.A / 255.0, static (o, v) => o * v.Opacity);
                var card = dark ? DarkCard : LightCard;
                var ratio = Ratio(Over(color, opacity, card), card);
                measured.Add(control.GetType());
                if (ratio < 3 || edge.BorderThickness.Top < 1)
                {
                    faint.Add(string.Create(CultureInfo.InvariantCulture,
                        $"{ratio:0.00}:1 {control.GetType().Name} {control.Name}"));
                }
            }
            window.Close();
        }
        Assert.Equal(4, measured.Count);
        Assert.True(faint.Count == 0, "Too faint:\n"
            + string.Join('\n', faint.Distinct().OrderBy(f => f)));
    }

    /// <summary>The panels fade in; measure them settled, not
    /// half-transparent. Fades run on real time, so counting ticks isn't
    /// enough: a fast Mac got through 80 of them before a 0.2 s fade ended.
    /// The longest fade is 0.35 s.</summary>
    private static void Settle(Window window)
    {
        var clock = Stopwatch.StartNew();
        for (var i = 0; i < 80 || clock.ElapsedMilliseconds < 500; i++)
        {
            AvaloniaHeadlessPlatform.ForceRenderTimerTick();
            Dispatcher.UIThread.RunJobs();
            window.UpdateLayout();
        }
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

    private static int Measure(Control root, bool dark, List<string> offenders)
    {
        var surface = dark ? DarkStrip : LightWindow;
        var measured = 0;
        foreach (var text in root.GetVisualDescendants().OfType<TextBlock>())
        {
            if (!text.IsEffectivelyVisible || !text.IsEffectivelyEnabled
                || string.IsNullOrWhiteSpace(text.Text)
                || text.Foreground is not ISolidColorBrush brush
                || (!dark && Luminance(brush.Color) > 0.5))
            {
                continue;
            }
            var opacity = text.GetSelfAndVisualAncestors()
                .Aggregate(brush.Opacity, static (o, v) => o * v.Opacity);
            var ratio = Ratio(
                Over(brush.Color, opacity * brush.Color.A / 255.0, surface),
                surface);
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

    private static Color AppColor(string key, bool dark)
    {
        Assert.True(Application.Current!.TryGetResource(key,
            dark ? ThemeVariant.Dark : ThemeVariant.Light, out var brush), key);
        return Assert.IsAssignableFrom<ISolidColorBrush>(brush).Color;
    }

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
