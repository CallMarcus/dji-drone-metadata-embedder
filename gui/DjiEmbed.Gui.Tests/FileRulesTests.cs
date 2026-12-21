using DjiEmbed.Gui.Services;

namespace DjiEmbed.Gui.Tests;

public class FileRulesTests
{
    [Fact]
    public void Current_loads_every_key()
    {
        var rules = FileRules.Current;
        Assert.NotEmpty(rules.FlightLogs);
        Assert.NotEmpty(rules.Photos);
        Assert.NotEmpty(rules.TelemetryVideos);
        Assert.NotEmpty(rules.ProxyVideos);
        Assert.NotEmpty(rules.EmbedVideos);
        Assert.NotEmpty(rules.CheckMedia);
        Assert.NotEmpty(rules.ValidateVideos);
        Assert.NotEmpty(rules.ValidateLogs);
        Assert.Contains("gx", rules.GoProFullResPrefixes);
        // embed reads .osv but not .mov (embedder._VIDEO_EXTENSIONS).
        Assert.Contains(".osv", rules.EmbedVideos);
        Assert.DoesNotContain(".mov", rules.EmbedVideos);
    }

    [Fact]
    public void Lookup_ignores_case()
    {
        Assert.Contains(".JPG", FileRules.Current.Photos);
        Assert.Contains(".Srt", FileRules.Current.FlightLogs);
    }

    [Fact]
    public void Parse_rejects_a_missing_key()
    {
        const string json = """
            { "flight_logs": [".srt"], "photos": [".jpg"] }
            """;
        Assert.Throws<InvalidDataException>(() => FileRules.Parse(json));
    }
}
