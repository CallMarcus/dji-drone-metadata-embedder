using Avalonia;
using Avalonia.Headless;
using DjiEmbed.Gui;
using Mockups;

[assembly: AvaloniaTestApplication(typeof(TestAppBuilder))]

namespace Mockups;

public class TestAppBuilder
{
    public static AppBuilder BuildAvaloniaApp() => AppBuilder
        .Configure<App>()
        .UseSkia()
        .UseHeadless(new AvaloniaHeadlessPlatformOptions { UseHeadlessDrawing = false });
}
