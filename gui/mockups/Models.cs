using Avalonia.Controls;
using Avalonia.Markup.Xaml;

namespace Mockups;

public record TabModel(string Title, bool Selected, double Opacity = 1);

public record TopBarModel(string SourceTitle, string SourceDetail, bool HasSource,
    int SelectedTab, bool ToolsOk = true, bool Frozen = false)
{
    static readonly string[] Names =
        { "Flight map", "Photo map", "Embed", "Convert", "Verify", "360° views" };
    public IReadOnlyList<TabModel> Tabs => Names
        .Select((n, i) => new TabModel(n, i == SelectedTab, Frozen && i != SelectedTab ? 0.4 : 1))
        .ToList();
    public string ToolsText => ToolsOk ? "Tools ready" : "ExifTool missing";
    public string ToolsDot => ToolsOk ? "#22A04B" : "#E08A00";
    public string ToolsBackground => ToolsOk ? "#F7F7F8" : "#FFF6E5";
}

public partial class TopBar : UserControl
{
    public TopBar() => AvaloniaXamlLoader.Load(this);
}
