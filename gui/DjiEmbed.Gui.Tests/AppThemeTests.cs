using Avalonia;
using Avalonia.Controls;
using Avalonia.Headless.XUnit;
using Avalonia.Media;
using Avalonia.Styling;
using Avalonia.Threading;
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

    private static Color ColorOf(IBrush? brush) =>
        Assert.IsAssignableFrom<ISolidColorBrush>(brush).Color;
}
