namespace DjiEmbed.Gui.Services;

/// <summary>
/// Splits a path for display by hand, on both separators. Stored and shown
/// paths are wire-format text (the VerifyReport.FileName lesson): on Linux
/// <c>Path.GetFileName</c> does not split '\', so a Windows path would show
/// whole. Display only; never use these to touch the file system.
/// </summary>
public static class DisplayPath
{
    /// <summary>The last segment; a bare root ("/", "\") has none and falls
    /// back to the path itself.</summary>
    public static string Leaf(string path)
    {
        var trimmed = path.TrimEnd('/', '\\');
        if (trimmed.Length == 0)
        {
            return path;
        }
        var cut = trimmed.LastIndexOfAny(['/', '\\']);
        return cut < 0 ? trimmed : trimmed[(cut + 1)..];
    }

    /// <summary>Everything above the last segment; a root or a bare name has
    /// no parent and gives "".</summary>
    public static string Parent(string path)
    {
        var trimmed = path.TrimEnd('/', '\\');
        var cut = trimmed.LastIndexOfAny(['/', '\\']);
        return cut < 0 ? "" : cut == 0 ? trimmed[..1] : trimmed[..cut];
    }
}
