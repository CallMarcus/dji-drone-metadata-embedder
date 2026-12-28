using System.Collections.Generic;
using System.Linq;
using Avalonia;

namespace DjiEmbed.Gui.Services;

/// <summary>
/// Keeps the window's title bar within reach. Avalonia centres a window that
/// is taller than the screen like any other, which puts the title bar above
/// the top edge, where nobody can grab it: the default window is taller than
/// a 1920 × 1080 screen at 150 % once the taskbar is taken off.
/// </summary>
public static class WindowFit
{
    /// <summary>
    /// The frame (title bar and borders included) as it should be on
    /// <paramref name="area"/>, the working area of the window's screen. All
    /// values are in screen pixels. An axis that fits is left as it was, also
    /// when the user parked the window partly past an edge; only a title bar
    /// that is on no screen at all comes down.
    /// </summary>
    public static PixelRect On(
        PixelRect area, PixelRect frame, IReadOnlyList<PixelRect> allAreas)
    {
        var (x, width) = frame.Width > area.Width
            ? (area.X, area.Width) : (frame.X, frame.Width);
        var (y, height) = frame.Height > area.Height
            ? (area.Y, area.Height) : (frame.Y, frame.Height);
        var titleOnAScreen = allAreas.Any(a =>
            y >= a.Y && y < a.Bottom && x < a.Right && a.X < x + width);
        if (y < area.Y && !titleOnAScreen)
        {
            y = area.Y;
        }
        return new PixelRect(x, y, width, height);
    }
}
