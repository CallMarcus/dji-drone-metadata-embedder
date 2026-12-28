using System.Diagnostics;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Headless;
using Avalonia.Headless.XUnit;
using Avalonia.Media;
using Avalonia.Styling;
using Avalonia.Threading;
using Avalonia.VisualTree;
using DjiEmbed.Gui.ViewModels;
using DjiEmbed.Gui.Views;

namespace DjiEmbed.Gui.Tests;

// #646: SukiUI's controls follow the theme, but its style for a plain window
// keeps a light grey background and black text in both. Following a dark
// system theme then put white labels on a light window.
public class AppThemeTests
{
    [AvaloniaFact]
    public void App_follows_the_system_theme()
    {
        Assert.Equal(ThemeVariant.Default, Application.Current!.RequestedThemeVariant);
    }

    [AvaloniaFact]
    public void Window_background_and_text_follow_the_theme_while_open()
    {
        var window = new MainWindow
        {
            DataContext = new MainViewModel(),
            RequestedThemeVariant = ThemeVariant.Light,
        };
        window.Show();
        Dispatcher.UIThread.RunJobs();
        Assert.Equal(Color.Parse("#ECECEC"), ColorOf(window.Background));
        Assert.Equal(Colors.Black, ColorOf(window.Foreground));

        window.RequestedThemeVariant = ThemeVariant.Dark;
        Dispatcher.UIThread.RunJobs();
        Assert.Equal(Color.Parse("#1E1E1E"), ColorOf(window.Background));
        Assert.Equal(Color.Parse("#EDFFFFFF"), ColorOf(window.Foreground));
        window.Close();
    }

    [AvaloniaTheory]
    [InlineData("CopyCommandButton", false)]
    [InlineData("ToolsChip", true)]
    public void Hovered_and_open_buttons_follow_the_theme(string name, bool open)
    {
        var window = new MainWindow { DataContext = new MainViewModel() };
        window.Show();
        Dispatcher.UIThread.RunJobs();
        var button = window.GetVisualDescendants().OfType<Button>()
            .First(b => b.Name == name);
        if (open)
        {
            button.Flyout!.ShowAt(button);
        }
        else
        {
            window.MouseMove(button.TranslatePoint(new Point(5, 5), window)!.Value);
        }
        foreach (var (theme, accent) in new[]
                 { (ThemeVariant.Light, "#0A59F7"), (ThemeVariant.Dark, "#B5CDFC"),
                   (ThemeVariant.Light, "#0A59F7") })
        {
            window.RequestedThemeVariant = theme;
            // SukiUI fades its button colours; read them settled. The fades
            // run on real time (0.2 s), whatever the number of ticks.
            var clock = Stopwatch.StartNew();
            while (clock.ElapsedMilliseconds < 500)
            {
                AvaloniaHeadlessPlatform.ForceRenderTimerTick();
                Dispatcher.UIThread.RunJobs();
            }
            Assert.Equal(Color.Parse(accent), ColorOf(button.Foreground));
            var outline = button.GetVisualDescendants().OfType<Border>()
                .First(b => b.Name == "RootBorder");
            Assert.Equal(Color.Parse(accent), ColorOf(outline.BorderBrush));
        }
        button.Flyout?.Hide();
        window.Close();
    }

    private static Color ColorOf(IBrush? brush) =>
        Assert.IsAssignableFrom<ISolidColorBrush>(brush).Color;
}
