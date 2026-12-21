using DjiEmbed.Gui.Services;
using DjiEmbed.Gui.ViewModels;

namespace DjiEmbed.Gui.Tests;

/// <summary>
/// The top bar's Tools chip (#642): tool health from a launch doctor run,
/// the pinned ExifTool install, and the launch update question (#319)
/// that moved here from the workspace.
/// </summary>
public class ToolsViewModelTests : IDisposable
{
    private readonly string _dir =
        Directory.CreateTempSubdirectory("djiembed-tools-tests").FullName;

    public void Dispose() => Directory.Delete(_dir, recursive: true);

    private const string Start =
        """{"v": 1, "event": "start", "command": "doctor"}""";

    private static string Doctor(string tools, string? update = null) =>
        """{"v": 1, "event": "result", "ok": true, "outputs": [], "summary": {"tools": """
        + tools + (update is null ? "" : ", \"update_check\": " + update) + "}}";

    private const string BothPresent =
        """{"ffmpeg": {"present": true, "version": "7.1"}, "exiftool": {"present": true, "version": "13.69"}}""";

    private const string ExifMissing =
        """{"ffmpeg": {"present": true, "version": "7.1"}, "exiftool": {"present": false}}""";

    private const string BothMissing =
        """{"ffmpeg": {"present": false}, "exiftool": {"present": false}}""";

    private ToolsViewModel Tools(string? cli, GuiStateStore? store = null,
        Func<bool>? busy = null) =>
        Tools(() => cli, store, busy);

    private ToolsViewModel Tools(Func<string?> cli, GuiStateStore? store = null,
        Func<bool>? busy = null) =>
        new(new DjiEmbedRunner(), cli,
            store ?? new GuiStateStore(Path.Combine(_dir, Guid.NewGuid().ToString("N") + ".json")),
            busy ?? (static () => false));

    private string DoctorCli(string tools, int exit = 0) =>
        FakeCli.WritePerCommand(_dir, new Dictionary<string, (string[], int)>
        {
            ["doctor"] = ([Start, Doctor(tools)], exit),
        });

    private static readonly DateTimeOffset Noon =
        new(2026, 8, 22, 12, 0, 0, TimeSpan.Zero);

    // ----- tool health ---------------------------------------------------

    [Fact]
    public async Task Launch_probe_reports_ready_when_both_tools_are_present()
    {
        var vm = Tools(DoctorCli(BothPresent));
        await vm.StartAsync(Noon);
        Assert.Equal(ToolsState.Ready, vm.State);
        Assert.Equal("Tools ready", vm.ChipText);
        Assert.Equal(2, vm.Items.Count);
        Assert.False(vm.ExifToolMissing);
        Assert.False(vm.NeedsAttention);
    }

    [Fact]
    public void Missing_exiftool_row_defers_to_the_install_button()
    {
        // #644 follow-up: the Install button says what to do about a missing
        // ExifTool, so its row no longer repeats the reinstall advice; FFmpeg
        // has no installer and keeps its advice.
        var summary = System.Text.Json.JsonDocument.Parse(
            """{"tools": """ + BothMissing + "}").RootElement.Clone();
        var vm = Tools("unused");
        vm.Apply(summary);
        var advice = DoctorReport.Parse(summary);
        var exif = vm.Items.Single(i => i.Label == "Photo tools (ExifTool)");
        var ffmpeg = vm.Items.Single(i => i.Label == "Video tools (FFmpeg)");
        Assert.Equal("Missing", exif.Detail);
        Assert.Equal(advice.Single(i => i.Label == "Video tools (FFmpeg)").Detail,
            ffmpeg.Detail);
        Assert.NotEqual("Missing", ffmpeg.Detail);
    }

    [Fact]
    public async Task One_missing_tool_names_it_on_the_chip()
    {
        var vm = Tools(DoctorCli(ExifMissing));
        await vm.StartAsync(Noon);
        Assert.Equal(ToolsState.Missing, vm.State);
        Assert.Equal("ExifTool missing", vm.ChipText);
        Assert.True(vm.ExifToolMissing);
        Assert.True(vm.NeedsAttention);
    }

    [Fact]
    public async Task Both_missing_says_tools_missing()
    {
        var vm = Tools(DoctorCli(BothMissing));
        await vm.StartAsync(Noon);
        Assert.Equal("Tools missing", vm.ChipText);
    }

    [Fact]
    public async Task Absent_tool_key_is_not_reported_missing()
    {
        var vm = Tools(DoctorCli("""{"ffmpeg": {"present": true, "version": "7.1"}}"""));
        await vm.StartAsync(Noon);
        Assert.Equal(ToolsState.Ready, vm.State);
        Assert.False(vm.ExifToolMissing);
    }

    [Fact]
    public async Task No_cli_leaves_the_chip_unchecked_and_check_again_recovers()
    {
        string? cli = null;
        var vm = Tools(() => cli);
        Assert.Equal(ToolsState.Checking, vm.State);
        Assert.Equal("Checking tools…", vm.ChipText);
        await vm.StartAsync(Noon);
        Assert.Equal(ToolsState.Unknown, vm.State);
        Assert.Equal("Tools: not checked", vm.ChipText);
        Assert.False(vm.NeedsAttention);

        cli = DoctorCli(BothPresent);
        await vm.CheckAgainCommand.ExecuteAsync(null);
        Assert.Equal(ToolsState.Ready, vm.State);
    }

    [Fact]
    public async Task Crashed_doctor_is_unknown_not_missing()
    {
        var cli = FakeCli.WriteEventStream(_dir, [Start], exitCode: 1);
        var vm = Tools(cli);
        await vm.StartAsync(Noon);
        Assert.Equal(ToolsState.Unknown, vm.State);
    }

    // ----- ExifTool install ----------------------------------------------

    private const string InstallResult =
        """{"v": 1, "event": "result", "ok": true, "outputs": [], "summary": {"tools": {"exiftool": {"present": true}}}}""";

    [Fact]
    public async Task Install_runs_the_pinned_install_then_rechecks()
    {
        var argsFile = Path.Combine(_dir, "argv.txt");
        var cli = FakeCli.WriteInstallable(_dir, argsFile,
            [Start, Doctor(ExifMissing)], [Start, Doctor(BothPresent)],
            [Start, InstallResult], installSucceeds: true);
        var vm = Tools(cli);
        await vm.StartAsync(Noon);
        Assert.True(vm.InstallExifToolCommand.CanExecute(null));

        await vm.InstallExifToolCommand.ExecuteAsync(null);

        var argv = File.ReadAllLines(argsFile).Select(l => l.Trim()).ToArray();
        Assert.Contains("doctor --install exiftool --progress jsonl", argv);
        Assert.Equal("doctor --progress jsonl", argv[^1]);
        Assert.Equal(ToolsState.Ready, vm.State);
        Assert.False(vm.IsInstalling);
        Assert.Null(vm.InstallError);
    }

    // Sandbox, 2026-12-20: with FFmpeg also missing, doctor's install run
    // ends ok:false (ok is overall tool health) although ExifTool did
    // install. Success is ExifTool present afterwards, not doctor's ok.
    [Fact]
    public async Task Install_succeeds_even_while_ffmpeg_is_still_missing()
    {
        var argsFile = Path.Combine(_dir, "argv.txt");
        const string bothMissing = BothMissing;
        const string ffmpegMissing =
            """{"ffmpeg": {"present": false}, "exiftool": {"present": true, "version": "13.69"}}""";
        var installNotOk =
            """{"v": 1, "event": "result", "ok": false, "outputs": [], "summary": {"ok": false, "tools": """
            + ffmpegMissing + "}}";
        var cli = FakeCli.WriteInstallable(_dir, argsFile,
            [Start, Doctor(bothMissing)], [Start, Doctor(ffmpegMissing)],
            [Start, installNotOk], installSucceeds: true);
        var vm = Tools(cli);
        await vm.StartAsync(Noon);
        Assert.True(vm.ExifToolMissing);

        await vm.InstallExifToolCommand.ExecuteAsync(null);

        Assert.Null(vm.InstallError);
        Assert.False(vm.ExifToolMissing);
        Assert.Equal("FFmpeg missing", vm.ChipText);
    }

    [Fact]
    public async Task Failed_install_keeps_missing_and_explains()
    {
        var argsFile = Path.Combine(_dir, "argv.txt");
        var cli = FakeCli.WriteInstallable(_dir, argsFile,
            [Start, Doctor(ExifMissing)], [Start, Doctor(BothPresent)],
            [], installSucceeds: false, installStderr: "boom");
        var vm = Tools(cli);
        await vm.StartAsync(Noon);

        await vm.InstallExifToolCommand.ExecuteAsync(null);

        Assert.Equal(ToolsState.Missing, vm.State);
        Assert.False(vm.IsInstalling);
        Assert.Equal(
            "ExifTool couldn't be installed. Check the internet connection and try again.",
            vm.InstallError);
        Assert.Contains("boom", vm.InstallErrorDetails);
    }

    [Fact]
    public async Task Install_is_disabled_while_the_workspace_is_busy()
    {
        var vm = Tools(DoctorCli(ExifMissing), busy: static () => true);
        await vm.StartAsync(Noon);
        Assert.True(vm.ExifToolMissing);
        Assert.False(vm.InstallExifToolCommand.CanExecute(null));
    }

    [Fact]
    public async Task Install_is_not_offered_when_exiftool_is_present()
    {
        var vm = Tools(DoctorCli(BothPresent));
        await vm.StartAsync(Noon);
        Assert.False(vm.InstallExifToolCommand.CanExecute(null));
    }

    // ----- launch update note (#319), moved from the workspace -----------

    private const string Rel = "https://example.invalid/releases";

    private (string Cli, string ArgsFile) UpdateCli(string updateBlock)
    {
        var argsFile = Path.Combine(_dir, "argv-" + Guid.NewGuid().ToString("N")[..6] + ".txt");
        var cli = FakeCli.WriteArgvLinesRecorder(_dir, argsFile,
            [Start, Doctor("""{"ffmpeg": {"present": true}}""", updateBlock)]);
        return (cli, argsFile);
    }

    private static string[] Argv(string argsFile) =>
        File.Exists(argsFile) ? File.ReadAllLines(argsFile) : [];

    [Fact]
    public async Task Update_check_asks_doctors_question_once_when_consent_is_unknown()
    {
        var (cli, argsFile) = UpdateCli(
            $$$"""{"consent": null, "hard_disabled": false, "current": "2.11.0", "releases_url": "{{{Rel}}}"}""");
        var store = new GuiStateStore(Path.Combine(_dir, "state.json"));
        var vm = Tools(cli, store);
        await vm.StartAsync(Noon);
        Assert.True(vm.ShowUpdateQuestion);
        Assert.Null(vm.UpdateNote);
        Assert.True(vm.NeedsAttention);
        // The probe was plain doctor — no flag, no network — and nothing
        // was stamped: an unanswered question is not a check.
        Assert.Equal(["doctor", "--progress", "jsonl"], Argv(argsFile));
        Assert.Null(store.State.LastUpdateCheck);
    }

    [Fact]
    public async Task Answering_yes_runs_the_online_check_and_notes_a_newer_version()
    {
        var (cli, argsFile) = UpdateCli(
            $$$"""{"consent": null, "hard_disabled": false, "current": "2.11.0", "latest": "99.0.0", "newer": true, "releases_url": "{{{Rel}}}"}""");
        var store = new GuiStateStore(Path.Combine(_dir, "state.json"));
        var vm = Tools(cli, store);
        await vm.StartAsync(Noon);
        await vm.AllowUpdateChecksCommand.ExecuteAsync(null);
        Assert.False(vm.ShowUpdateQuestion);
        Assert.Equal("Version 99.0.0 is available", vm.UpdateNote);
        Assert.Contains("--online", Argv(argsFile));
        Assert.NotNull(store.State.LastUpdateCheck);
        string? opened = null;
        vm.UrlLauncher = u => opened = u;
        vm.OpenReleasePageCommand.Execute(null);
        Assert.Equal(Rel, opened);
    }

    [Fact]
    public async Task Answering_no_persists_through_doctor_offline_and_stamps_the_day()
    {
        var (cli, argsFile) = UpdateCli(
            $$$"""{"consent": null, "hard_disabled": false, "current": "2.11.0", "releases_url": "{{{Rel}}}"}""");
        var store = new GuiStateStore(Path.Combine(_dir, "state.json"));
        var vm = Tools(cli, store);
        await vm.StartAsync(Noon);
        await vm.DeclineUpdateChecksCommand.ExecuteAsync(null);
        Assert.False(vm.ShowUpdateQuestion);
        Assert.Null(vm.UpdateNote);
        Assert.Contains("--offline", Argv(argsFile));
        Assert.DoesNotContain("--online", Argv(argsFile));
        Assert.NotNull(store.State.LastUpdateCheck);
    }

    [Fact]
    public async Task Remembered_consent_checks_online_and_links_the_release_page()
    {
        var (cli, argsFile) = UpdateCli(
            $$$"""{"consent": true, "hard_disabled": false, "current": "2.11.0", "latest": "99.0.0", "newer": true, "releases_url": "{{{Rel}}}"}""");
        var store = new GuiStateStore(Path.Combine(_dir, "state.json"));
        var vm = Tools(cli, store);
        await vm.StartAsync(Noon);
        Assert.False(vm.ShowUpdateQuestion);
        Assert.Equal("Version 99.0.0 is available", vm.UpdateNote);
        Assert.Equal("Look for new versions: on", vm.UpdateLine);
        // Offline probe first, then the explicit flag — the flag is the consent.
        Assert.Equal(
            ["doctor", "--progress", "jsonl", "doctor", "--online", "--progress", "jsonl"],
            Argv(argsFile));
        Assert.Equal(Noon, store.State.LastUpdateCheck);
    }

    [Fact]
    public async Task Launch_probes_every_time_but_goes_online_once_a_day()
    {
        var (cli, argsFile) = UpdateCli(
            $$$"""{"consent": true, "hard_disabled": false, "current": "2.11.0", "latest": "99.0.0", "newer": true, "releases_url": "{{{Rel}}}"}""");
        var store = new GuiStateStore(Path.Combine(_dir, "state.json"));
        await Tools(cli, store).StartAsync(Noon);
        var before = Argv(argsFile);

        // Same day, a new launch: the health probe runs, the online check doesn't.
        await Tools(cli, store).StartAsync(Noon.AddHours(6));
        Assert.Equal(
            before.Concat(["doctor", "--progress", "jsonl"]).ToArray(),
            Argv(argsFile));

        // Next day: online again.
        await Tools(cli, store).StartAsync(Noon.AddHours(25));
        Assert.Contains("--online", Argv(argsFile).Skip(before.Length + 3));
    }

    [Fact]
    public async Task Remembered_refusal_and_the_kill_switch_stay_offline_and_silent()
    {
        foreach (var block in new[]
        {
            $$$"""{"consent": false, "hard_disabled": false, "current": "2.11.0", "releases_url": "{{{Rel}}}"}""",
            $$$"""{"consent": true, "hard_disabled": true, "current": "2.11.0", "releases_url": "{{{Rel}}}"}""",
        })
        {
            var (cli, argsFile) = UpdateCli(block);
            var store = new GuiStateStore(Path.Combine(_dir, Guid.NewGuid().ToString("N") + ".json"));
            var vm = Tools(cli, store);
            await vm.StartAsync(Noon);
            Assert.False(vm.ShowUpdateQuestion);
            Assert.Null(vm.UpdateNote);
            Assert.Equal(["doctor", "--progress", "jsonl"], Argv(argsFile));
            Assert.Equal(Noon, store.State.LastUpdateCheck);
        }
    }

    [Fact]
    public async Task Update_check_is_silent_without_a_cli_or_without_the_block()
    {
        var store = new GuiStateStore(Path.Combine(_dir, "state.json"));
        await Tools((string?)null, store).StartAsync(Noon);
        Assert.Null(store.State.LastUpdateCheck);
        // An older CLI whose doctor summary predates the block: nothing to
        // act on, and no stamp either — the newer CLI gets asked next time.
        var vm = Tools(DoctorCli("""{"ffmpeg": {"present": true, "version": "7.1"}}"""), store);
        await vm.StartAsync(Noon);
        Assert.False(vm.ShowUpdateQuestion);
        Assert.Null(vm.UpdateNote);
        Assert.Equal("", vm.UpdateLine);
    }
}
