using Avalonia;
using DjiEmbed.Gui.Services;

namespace DjiEmbed.Gui.Tests;

/// <summary>The window opened with its title bar above the screen's edge on
/// small, scaled-up screens. The numbers are screen pixels.</summary>
public class WindowFitTests
{
    // 1920 x 1080 at 150 % with a 72 px taskbar.
    private static readonly PixelRect Laptop = new(0, 0, 1920, 1008);

    private static PixelRect Fit(PixelRect frame, params PixelRect[] others) =>
        WindowFit.On(Laptop, frame, [Laptop, .. others]);

    [Fact]
    public void A_window_taller_than_the_screen_shrinks_and_starts_at_the_top()
    {
        // 1140 x 720 at 150 % plus a 47 px title bar, centred by Avalonia.
        Assert.Equal(new PixelRect(105, 0, 1710, 1008),
            Fit(new PixelRect(105, -60, 1710, 1127)));
    }

    [Fact]
    public void A_window_wider_than_the_screen_shrinks_to_its_width()
    {
        Assert.Equal(new PixelRect(0, 40, 1920, 900),
            Fit(new PixelRect(-40, 40, 2000, 900)));
    }

    [Fact]
    public void A_window_that_fits_stays_where_it_is()
    {
        var frame = new PixelRect(390, 140, 1140, 751);
        Assert.Equal(frame, Fit(frame));
    }

    [Fact]
    public void A_title_bar_above_the_screen_comes_down()
    {
        Assert.Equal(new PixelRect(100, 0, 1140, 751),
            Fit(new PixelRect(100, -30, 1140, 751)));
    }

    [Fact]
    public void A_title_bar_on_the_screen_above_stays()
    {
        var frame = new PixelRect(100, -30, 1140, 751);
        Assert.Equal(frame, Fit(frame, new PixelRect(0, -1080, 1920, 1080)));
    }

    [Fact]
    public void A_window_parked_past_the_side_or_bottom_stays()
    {
        var frame = new PixelRect(-7, 500, 1140, 751);
        Assert.Equal(frame, Fit(frame));
    }

    [Fact]
    public void The_area_below_a_menu_bar_counts()
    {
        var area = new PixelRect(0, 30, 1024, 640);
        Assert.Equal(new PixelRect(0, 30, 1024, 640),
            WindowFit.On(area, new PixelRect(-58, -24, 1140, 748), [area]));
    }
}
