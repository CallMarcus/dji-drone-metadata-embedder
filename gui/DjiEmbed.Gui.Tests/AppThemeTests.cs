using Avalonia;
using Avalonia.Headless.XUnit;
using Avalonia.Styling;

namespace DjiEmbed.Gui.Tests;

// #646: every screen is designed in light only; following a dark system
// theme turned many labels white on the light window. Until dark mode is
// supported the app asks for light whatever the system says.
public class AppThemeTests
{
    [AvaloniaFact]
    public void App_asks_for_the_light_theme_whatever_the_system_uses()
    {
        Assert.Equal(ThemeVariant.Light, Application.Current!.RequestedThemeVariant);
    }
}
