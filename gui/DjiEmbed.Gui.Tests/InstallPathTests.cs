using System;
using System.IO;
using DjiEmbed.Gui.Services;
using Xunit;

namespace DjiEmbed.Gui.Tests;

/// <summary>An app started by the installer still has the PATH from before
/// the install, so it adds its own folders itself.</summary>
public sealed class InstallPathTests : IDisposable
{
    private readonly string _app =
        Directory.CreateTempSubdirectory("djiembed-install-").FullName;

    private string Tools => Path.Combine(_app, "tools");

    public void Dispose() => Directory.Delete(_app, recursive: true);

    private static string Join(params string[] dirs) =>
        string.Join(Path.PathSeparator, dirs);

    [Fact]
    public void Adds_the_app_and_its_tools_after_what_is_there()
    {
        Directory.CreateDirectory(Tools);
        Assert.Equal(
            Join("first", "second", _app, Tools),
            InstallPath.Extend(
                Join("first", "second"), _app + Path.DirectorySeparatorChar));
    }

    [Fact]
    public void Adds_only_what_is_missing()
    {
        Directory.CreateDirectory(Tools);
        Assert.Equal(
            Join(_app, "other", Tools),
            InstallPath.Extend(Join(_app, "other"), _app));
    }

    [Fact]
    public void Leaves_an_up_to_date_path_alone()
    {
        Directory.CreateDirectory(Tools);
        var path = Join(
            "first", _app.ToUpperInvariant(), Tools + Path.DirectorySeparatorChar);
        Assert.Equal(path, InstallPath.Extend(path, _app));
    }

    [Fact]
    public void Leaves_the_path_alone_without_a_tools_folder() =>
        Assert.Equal("first", InstallPath.Extend("first", _app));

    [Fact]
    public void Survives_an_absent_path()
    {
        Directory.CreateDirectory(Tools);
        Assert.Equal(Join(_app, Tools), InstallPath.Extend(null, _app));
    }
}
