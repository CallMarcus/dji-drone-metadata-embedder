using System;
using System.Collections.Generic;
using System.Linq;
using Avalonia;
using Avalonia.Controls;
using Avalonia.Threading;
using DjiEmbed.Gui.Services;

namespace DjiEmbed.Gui.Views;

public partial class MainWindow : Window
{
    private readonly GuiStateStore? _store;

    // Last bounds seen in the Normal state: Avalonia has no RestoreBounds,
    // so closing while maximized saves these instead — un-maximizing after
    // the next launch then lands somewhere sane.
    private PixelPoint _normalPosition;
    private Size _normalSize;

    public MainWindow() : this(null)
    {
    }

    public MainWindow(GuiStateStore? store)
    {
        InitializeComponent();
        // Release builds carry their stamped version in the title so any
        // screenshot names the build it came from (#532); dev builds keep
        // the bare name.
        Title = AppVersion.WindowTitle;
        _store = store;
        if (store?.State.Window is { } b
            && GuiState.RestorableOn(b, ScreenRects()))
        {
            // CenterScreen (the XAML default) would override a manual
            // Position on open; switching to Manual makes ours stick.
            WindowStartupLocation = WindowStartupLocation.Manual;
            Position = new PixelPoint(b.X, b.Y);
            Width = b.Width;
            Height = b.Height;
            if (b.Maximized)
            {
                WindowState = WindowState.Maximized;
            }
        }
        _normalPosition = Position;
        _normalSize = new Size(Width, Height);
        // These subscriptions are never torn down — deliberately: this is
        // the app's only window and it lives for the process lifetime.
        PositionChanged += (_, e) =>
        {
            if (WindowState == WindowState.Normal)
            {
                _normalPosition = e.Point;
            }
        };
        SizeChanged += (_, e) =>
        {
            if (WindowState == WindowState.Normal)
            {
                _normalSize = e.NewSize;
            }
        };
        Closing += (_, _) => SaveBounds();
        Opened += (_, _) => FitToScreen();
    }

    private bool _fitted;

    /// <summary>Runs once, when the window first has a normal shape on a
    /// screen: only then are the title bar's height and the scale known.</summary>
    private void FitToScreen()
    {
        if (_fitted || !IsVisible || WindowState != WindowState.Normal
            || (Screens.ScreenFromWindow(this) ?? Screens.Primary) is not { } screen)
        {
            return;
        }
        _fitted = true;
        var borders = (FrameSize ?? ClientSize) - ClientSize;
        var frame = new PixelRect(Position,
            PixelSize.FromSize(ClientSize + borders, DesktopScaling));
        var fitted = WindowFit.On(screen.WorkingArea, frame,
            Screens.All.Select(static s => s.WorkingArea).ToList());
        if (fitted == frame)
        {
            return;
        }
        // An axis that already fitted keeps its size to the last decimal.
        if (fitted.Width != frame.Width)
        {
            var width = fitted.Width / DesktopScaling - borders.Width;
            MinWidth = Math.Min(MinWidth, width);
            Width = width;
        }
        if (fitted.Height != frame.Height)
        {
            var height = fitted.Height / DesktopScaling - borders.Height;
            MinHeight = Math.Min(MinHeight, height);
            Height = height;
        }
        Position = fitted.Position;
    }

    protected override void OnPropertyChanged(AvaloniaPropertyChangedEventArgs change)
    {
        base.OnPropertyChanged(change);
        // Opened maximized: fit the normal shape when it first shows.
        if (change.Property == WindowStateProperty && IsVisible)
        {
            Dispatcher.UIThread.Post(FitToScreen);
        }
    }

    // Position is physical pixels while Width/Height are DIPs, so under a
    // non-100% scale this intersection is approximate — good enough for
    // "is any part of the window still reachable", which is all the gate
    // asks (spec 2026-07-22).
    private IReadOnlyList<(int X, int Y, int Width, int Height)> ScreenRects() =>
        Screens.All
            .Select(s => (s.WorkingArea.X, s.WorkingArea.Y,
                s.WorkingArea.Width, s.WorkingArea.Height))
            .ToList();

    private void SaveBounds()
    {
        if (_store is null)
        {
            return;
        }
        // Live values while Normal (robust even where the platform never
        // fired SizeChanged); the tracked normals only stand in while the
        // window is maximized and the live ones describe the wrong state.
        var maximized = WindowState == WindowState.Maximized;
        var pos = maximized ? _normalPosition : Position;
        var size = maximized ? _normalSize : new Size(Width, Height);
        _store.SaveWindow(new WindowBounds(
            pos.X, pos.Y, (int)size.Width, (int)size.Height, maximized));
    }
}
