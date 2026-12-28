using System;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;

namespace DjiEmbed.Gui.Services;

/// <summary>
/// Puts the installed app's own folders on this process's PATH. The Windows
/// installer adds them to the user PATH, but an app started from its last
/// page still has the PATH from before the install, so the bundled FFmpeg
/// and ExifTool looked missing until the app was reopened. Child processes
/// inherit the result, including the terminal the app can open.
/// </summary>
internal static class InstallPath
{
    internal static void Apply()
    {
        if (Platforms.Current != OSPlatform.Windows)
        {
            return;
        }
        var current = Environment.GetEnvironmentVariable("PATH");
        var wanted = Extend(current, AppContext.BaseDirectory);
        if (wanted != current)
        {
            Environment.SetEnvironmentVariable("PATH", wanted);
        }
    }

    /// <summary>
    /// <paramref name="path"/> with the app folder and its <c>tools</c>
    /// folder at the end, where the installer puts them too, so a tool the
    /// user installed themselves still wins. Unchanged when there is no
    /// <c>tools</c> folder (a developer build) or both are already there.
    /// </summary>
    internal static string? Extend(string? path, string baseDirectory)
    {
        var app = Path.TrimEndingDirectorySeparator(baseDirectory);
        var tools = Path.Combine(app, "tools");
        if (!Directory.Exists(tools))
        {
            return path;
        }
        var parts = (path ?? string.Empty)
            .Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries);
        var present = parts
            .Select(p => Path.TrimEndingDirectorySeparator(p.Trim()))
            .ToHashSet(StringComparer.OrdinalIgnoreCase);
        var missing = new[] { app, tools }.Where(d => !present.Contains(d)).ToArray();
        return missing.Length == 0
            ? path
            : string.Join(Path.PathSeparator, parts.Concat(missing));
    }
}
