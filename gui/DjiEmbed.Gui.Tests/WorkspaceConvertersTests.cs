using System.Globalization;
using DjiEmbed.Gui.Views;

namespace DjiEmbed.Gui.Tests;

public class WorkspaceConvertersTests
{
    [Theory]
    [InlineData(@"C:\Drone\alps-trip", "alps-trip")]
    [InlineData("/home/marcus/footage/", "footage")]
    [InlineData(@"C:\", "C:")]
    [InlineData("/", "/")]
    [InlineData(@"\", @"\")]
    public void FolderLeafName_always_shows_something(
        string path, string expected) =>
        Assert.Equal(expected, WorkspaceConverters.FolderLeafName.Convert(
            path, typeof(string), null, CultureInfo.InvariantCulture));

    // #642's recent cards: the parent path under the leaf name, split the
    // same wire-format way as FolderLeafName.
    [Theory]
    [InlineData(@"C:\Drone\alps-trip", @"C:\Drone")]
    [InlineData("/home/marcus/footage/", "/home/marcus")]
    [InlineData("/footage", "/")]
    [InlineData(@"C:\", "")]
    [InlineData("/", "")]
    public void ParentFolder_is_the_path_above_the_leaf(
        string path, string expected) =>
        Assert.Equal(expected, WorkspaceConverters.ParentFolder.Convert(
            path, typeof(string), null, CultureInfo.InvariantCulture));
}
