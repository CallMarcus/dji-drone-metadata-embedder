using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text.Json;

namespace DjiEmbed.Gui.Services;

/// <summary>
/// Which file extensions each CLI command reads, from the embedded
/// <c>file-rules.json</c> (#642). The app never hard-codes these lists:
/// <c>tests/test_gui_file_rules_contract.py</c> pins the JSON to the CLI's
/// own constants, so a CLI extension change fails CI until the app's copy
/// matches. Structural rules (top level vs <c>-r</c>, .srt over .ass,
/// the GL proxy pattern) stay in code. Every set is case-insensitive and
/// holds lower-case suffixes with the dot, except the GoPro prefixes.
/// </summary>
public sealed class FileRules
{
    private const string ResourceName = "DjiEmbed.Gui.file-rules.json";

    private static readonly Lazy<FileRules> Loaded = new(Load);

    /// <summary>The rules this build of the app ships with.</summary>
    public static FileRules Current => Loaded.Value;

    /// <summary>Flight logs flightmap and convert read (.srt, Autel .ass).</summary>
    public required IReadOnlySet<string> FlightLogs { get; init; }

    /// <summary>Photos photomap maps.</summary>
    public required IReadOnlySet<string> Photos { get; init; }

    /// <summary>Videos flightmap and convert read for telemetry inside.</summary>
    public required IReadOnlySet<string> TelemetryVideos { get; init; }

    /// <summary>Low-res proxies dropped beside their full-res file.</summary>
    public required IReadOnlySet<string> ProxyVideos { get; init; }

    /// <summary>Videos embed copies with their flight data.</summary>
    public required IReadOnlySet<string> EmbedVideos { get; init; }

    /// <summary>Media check expands a folder to (top level).</summary>
    public required IReadOnlySet<string> CheckMedia { get; init; }

    /// <summary>Videos validate pairs with a log (top level).</summary>
    public required IReadOnlySet<string> ValidateVideos { get; init; }

    /// <summary>Logs validate pairs a video with.</summary>
    public required IReadOnlySet<string> ValidateLogs { get; init; }

    /// <summary>Full-res GoPro prefixes (lower case, no dot) a <c>GL</c>
    /// proxy is matched against: <c>GL010042.LRV</c> beside
    /// <c>GX010042.MP4</c> is dropped, as <c>drop_proxy_duplicates</c> does.</summary>
    public required IReadOnlySet<string> GoProFullResPrefixes { get; init; }

    public static FileRules Parse(string json)
    {
        using var doc = JsonDocument.Parse(json);
        var root = doc.RootElement;

        IReadOnlySet<string> Set(string key)
        {
            if (!root.TryGetProperty(key, out var items)
                || items.ValueKind != JsonValueKind.Array)
            {
                throw new InvalidDataException(
                    $"file-rules.json has no '{key}' list");
            }
            return items.EnumerateArray()
                .Select(e => e.GetString() ?? "")
                .ToHashSet(StringComparer.OrdinalIgnoreCase);
        }

        return new FileRules
        {
            FlightLogs = Set("flight_logs"),
            Photos = Set("photos"),
            TelemetryVideos = Set("telemetry_videos"),
            ProxyVideos = Set("proxy_videos"),
            EmbedVideos = Set("embed_videos"),
            CheckMedia = Set("check_media"),
            ValidateVideos = Set("validate_videos"),
            ValidateLogs = Set("validate_logs"),
            GoProFullResPrefixes = Set("gopro_full_res_prefixes"),
        };
    }

    private static FileRules Load()
    {
        using var stream = Assembly.GetExecutingAssembly()
                               .GetManifestResourceStream(ResourceName)
                           ?? throw new InvalidDataException(
                               $"{ResourceName} is not embedded");
        using var reader = new StreamReader(stream);
        return Parse(reader.ReadToEnd());
    }
}
