using System.Diagnostics;
using System.Text;

namespace DjiEmbed.Gui.Tests;

/// <summary>
/// Writes platform fake-CLI scripts that play back canned --progress jsonl
/// streams, so runner/flow tests need no Python.
/// </summary>
internal static class FakeCli
{
    private static bool IsWindows => OperatingSystem.IsWindows();

    internal static string WriteEventStream(string dir,
        IEnumerable<string> stdoutLines, int exitCode = 0,
        string? stderrLine = null, int sleepSeconds = 0)
    {
        if (IsWindows)
        {
            var body = EchoLinesCmd(stdoutLines);
            if (stderrLine is not null) body += $"echo {stderrLine} 1>&2\r\n";
            if (sleepSeconds > 0) body += $"ping -n {sleepSeconds + 1} 127.0.0.1 > nul\r\n";
            body += $"exit /b {exitCode}\r\n";
            return WriteScript(dir, "@echo off\r\n" + body);
        }
        var sh = EchoLinesSh(stdoutLines);
        if (stderrLine is not null) sh += $"echo '{stderrLine}' >&2\n";
        if (sleepSeconds > 0) sh += $"sleep {sleepSeconds}\n";
        sh += $"exit {exitCode}\n";
        return WriteScript(dir, "#!/bin/sh\n" + sh);
    }

    /// <summary>
    /// A fake CLI that branches on its first argument (the subcommand), so
    /// one script can answer both the flightmap and photomap invocation.
    /// </summary>
    internal static string WritePerCommand(string dir,
        IReadOnlyDictionary<string, (string[] Lines, int ExitCode)> commands)
    {
        if (IsWindows)
        {
            var body = "@echo off\r\n";
            foreach (var (cmd, spec) in commands)
            {
                body += $"if \"%1\"==\"{cmd}\" (\r\n"
                    + EchoLinesCmd(spec.Lines)
                    + $"exit /b {spec.ExitCode}\r\n)\r\n";
            }
            body += "exit /b 99\r\n";
            return WriteScript(dir, body);
        }
        var sh = "#!/bin/sh\ncase \"$1\" in\n";
        foreach (var (cmd, spec) in commands)
        {
            sh += $"{cmd})\n" + EchoLinesSh(spec.Lines) + $"exit {spec.ExitCode}\n;;\n";
        }
        sh += "esac\nexit 99\n";
        return WriteScript(dir, sh);
    }

    /// <summary>
    /// A fake CLI that appends its argv to <paramref name="argsFile"/>, then
    /// plays back <paramref name="stdoutLines"/> and exits 0.
    /// </summary>
    internal static string WriteArgsRecorder(string dir, string argsFile,
        IEnumerable<string> stdoutLines)
    {
        if (IsWindows)
        {
            return WriteScript(dir, "@echo off\r\n"
                + $"echo %* >> \"{argsFile}\"\r\n"
                + EchoLinesCmd(stdoutLines) + "exit /b 0\r\n");
        }
        return WriteScript(dir, "#!/bin/sh\n"
            + $"echo \"$@\" >> '{argsFile}'\n"
            + EchoLinesSh(stdoutLines) + "exit 0\n");
    }

    /// <summary>
    /// Like <see cref="WriteArgsRecorder"/>, but records ONE ARGUMENT PER
    /// LINE so argument boundaries survive — <c>%*</c>/<c>"$@"</c> joined
    /// with spaces cannot tell <c>--title "My Trip"</c> from two arguments.
    /// For tests that compare the full argv sequence (#334).
    /// </summary>
    internal static string WriteArgvLinesRecorder(string dir, string argsFile,
        IEnumerable<string> stdoutLines)
    {
        if (IsWindows)
        {
            // cmd splits unquoted arguments at commas and semicolons too, so
            // swap those for placeholders before %1 is read, and back after.
            // (It also splits at "=", which this substitution cannot replace.)
            // Redirect-first (`>> "f" echo x`), or an argument ending in a
            // digit would turn `echo x2>> f` into a stream-2 redirect.
            return WriteScript(dir, "@echo off\r\n"
                + "if \"%~1\"==\"\" goto argdone\r\n"
                + "set raw=%*\r\n"
                + "set raw=%raw:,=#C#%\r\n"
                + "set raw=%raw:;=#S#%\r\n"
                + "call :record %raw%\r\n"
                + ":argdone\r\n"
                + EchoLinesCmd(stdoutLines) + "exit /b 0\r\n"
                + ":record\r\n"
                + "if \"%~1\"==\"\" exit /b 0\r\n"
                + "set \"arg=%~1\"\r\n"
                + "set \"arg=%arg:#C#=,%\"\r\n"
                + "set \"arg=%arg:#S#=;%\"\r\n"
                + $">> \"{argsFile}\" echo %arg%\r\n"
                + "shift\r\n"
                + "goto record\r\n");
        }
        return WriteScript(dir, "#!/bin/sh\n"
            + $"for a in \"$@\"; do printf '%s\\n' \"$a\" >> '{argsFile}'; done\n"
            + EchoLinesSh(stdoutLines) + "exit 0\n");
    }

    /// <summary>
    /// A fake serve child that prints its URL line, floods one MB down the
    /// chosen stream (far past any OS pipe buffer), touches
    /// <paramref name="doneFile"/>, then stays alive. If the parent never
    /// drains that stream, the flood blocks and the done-file never
    /// appears — the #490 save deadlock in miniature.
    /// </summary>
    internal static string WritePipeFlood(string dir, string urlLine,
        string doneFile, bool toStderr)
    {
        var redirect = toStderr ? " 1>&2" : "";
        var chunk = new string('x', 250);
        if (IsWindows)
        {
            return WriteScript(dir, "@echo off\r\n"
                + $"echo {urlLine}\r\n"
                + $"for /L %%i in (1,1,4000) do echo {chunk}{redirect}\r\n"
                + $"type nul > \"{doneFile}\"\r\n"
                + "ping -n 31 127.0.0.1 > nul\r\n");
        }
        return WriteScript(dir, "#!/bin/sh\n"
            + $"echo '{urlLine}'\n"
            + "i=0\nwhile [ $i -lt 4000 ]; do\n"
            + $"echo '{chunk}'{redirect}\n"
            + "i=$((i+1))\ndone\n"
            + $": > '{doneFile}'\n"
            + "sleep 30\n");
    }

    // cmd's echo prints quotes as they are: doubling them would double them in
    // the output and break the JSON.
    private static string EchoLinesCmd(IEnumerable<string> lines) =>
        string.Concat(lines.Select(l => "echo " + l + "\r\n"));

    private static string EchoLinesSh(IEnumerable<string> lines) =>
        string.Concat(lines.Select(l =>
            "echo '" + l.Replace("'", "'\\''") + "'\n"));

    /// <summary>
    /// A fake CLI for the ExifTool install flow: every invocation appends
    /// its whole argv as one line to <paramref name="argsFile"/>. A
    /// <c>doctor --install …</c> call either succeeds (plays
    /// <paramref name="installLines"/>, drops a marker file) or fails with
    /// <paramref name="installStderr"/> and exit 1; any other call plays
    /// <paramref name="afterLines"/> once the marker exists, else
    /// <paramref name="beforeLines"/>.
    /// </summary>
    internal static string WriteInstallable(string dir, string argsFile,
        IEnumerable<string> beforeLines, IEnumerable<string> afterLines,
        IEnumerable<string> installLines, bool installSucceeds,
        string installStderr = "install failed")
    {
        var marker = Path.Combine(dir, "installed-" + Guid.NewGuid().ToString("N")[..6]);
        if (IsWindows)
        {
            var install = installSucceeds
                ? EchoLinesCmd(installLines) + $"type nul > \"{marker}\"\r\nexit /b 0\r\n"
                : $"echo {installStderr} 1>&2\r\nexit /b 1\r\n";
            return WriteScript(dir, "@echo off\r\n"
                + $">> \"{argsFile}\" echo %*\r\n"
                + "if \"%2\"==\"--install\" (\r\n" + install + ")\r\n"
                + $"if exist \"{marker}\" (\r\n" + EchoLinesCmd(afterLines)
                + "exit /b 0\r\n)\r\n"
                + EchoLinesCmd(beforeLines) + "exit /b 0\r\n");
        }
        var installSh = installSucceeds
            ? EchoLinesSh(installLines) + $"touch '{marker}'\nexit 0\n"
            : $"echo '{installStderr}' >&2\nexit 1\n";
        return WriteScript(dir, "#!/bin/sh\n"
            + $"printf '%s\\n' \"$*\" >> '{argsFile}'\n"
            + "if [ \"$2\" = \"--install\" ]; then\n" + installSh + "fi\n"
            + $"if [ -f '{marker}' ]; then\n" + EchoLinesSh(afterLines)
            + "exit 0\nfi\n"
            + EchoLinesSh(beforeLines) + "exit 0\n");
    }

    internal static string WriteScript(string dir, string body)
    {
        var path = Path.Combine(dir,
            "fake-cli-" + Guid.NewGuid().ToString("N")[..8]
            + (IsWindows ? ".cmd" : ".sh"));
        if (IsWindows)
        {
            File.WriteAllText(path, body);
            return path;
        }
        // Have a child write and mark the script, so this process never holds a
        // write handle to it that a script started by a parallel test could
        // inherit. Linux refuses to execute a file open for writing (ETXTBSY, #653).
        var startInfo = new ProcessStartInfo("/bin/sh")
        {
            RedirectStandardInput = true,
            StandardInputEncoding = new UTF8Encoding(encoderShouldEmitUTF8Identifier: false),
            UseShellExecute = false,
        };
        startInfo.ArgumentList.Add("-c");
        startInfo.ArgumentList.Add("cat > \"$1\" && chmod 700 \"$1\"");
        startInfo.ArgumentList.Add("sh");
        startInfo.ArgumentList.Add(path);
        using var writer = Process.Start(startInfo)
            ?? throw new InvalidOperationException("could not start /bin/sh to write the fake CLI");
        writer.StandardInput.Write(body);
        writer.StandardInput.Close();
        writer.WaitForExit();
        if (writer.ExitCode != 0)
        {
            throw new InvalidOperationException($"writing the fake CLI failed with exit code {writer.ExitCode}");
        }
        return path;
    }
}
