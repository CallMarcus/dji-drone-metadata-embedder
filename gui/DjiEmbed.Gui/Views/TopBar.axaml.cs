using System;
using Avalonia.Controls;
using Avalonia.Interactivity;
using Avalonia.Threading;
using DjiEmbed.Gui.ViewModels;

namespace DjiEmbed.Gui.Views;

/// <summary>
/// The workspace's top bar (#642): source chip, mode tabs, Tools chip.
/// Picking needs a TopLevel for the dialogs and the workspace already owns
/// that logic, so the two Choose items are raised as events for the host.
/// </summary>
public partial class TopBar : UserControl
{
    public event EventHandler? ChooseFolderRequested;
    public event EventHandler? ChooseFileRequested;

    public TopBar()
    {
        InitializeComponent();
        // Any click inside the source menu (a recent, a Choose item) is a
        // choice: close the menu so it doesn't sit over the result. Posted,
        // because a button raises Click before it runs its command, and
        // closing the menu detaches the recents and unbinds that command.
        SourceMenu.AddHandler(Button.ClickEvent,
            (_, _) => Dispatcher.UIThread.Post(() => SourceChip.Flyout?.Hide()),
            RoutingStrategies.Bubble);
    }

    private void OnChooseFolderClick(object? sender, RoutedEventArgs e) =>
        ChooseFolderRequested?.Invoke(this, EventArgs.Empty);

    private void OnChooseFileClick(object? sender, RoutedEventArgs e) =>
        ChooseFileRequested?.Invoke(this, EventArgs.Empty);

    private async void OnFullReportClick(object? sender, RoutedEventArgs e)
    {
        ToolsChip.Flyout?.Hide();
        if (DataContext is WorkspaceViewModel vm
            && vm.ShowSetupReportCommand.CanExecute(null))
        {
            await vm.ShowSetupReportCommand.ExecuteAsync(null);
        }
    }
}
