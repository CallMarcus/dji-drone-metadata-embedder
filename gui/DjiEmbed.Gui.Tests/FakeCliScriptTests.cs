using System.Collections.Concurrent;
using System.Diagnostics;

namespace DjiEmbed.Gui.Tests;

public sealed class FakeCliScriptTests
{
    [Fact]
    public async Task Scripts_start_while_other_workers_write_theirs()
    {
        // Regression test for #653: a script must not fail with ETXTBSY when
        // another worker is writing its own fake CLI at the same moment.
        var dir = Path.Combine(Path.GetTempPath(), "dji-embed-fakecli-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        try
        {
            var failures = new ConcurrentBag<string>();
            var workers = Enumerable.Range(0, 8).Select(_ => Task.Run(() =>
            {
                for (var i = 0; i < 150; i++)
                {
                    var script = FakeCli.WriteEventStream(dir, ["ok"], exitCode: 0);
                    try
                    {
                        using var run = Process.Start(new ProcessStartInfo(script)
                        {
                            RedirectStandardOutput = true,
                            UseShellExecute = false,
                        })!;
                        var stdout = run.StandardOutput.ReadToEnd();
                        run.WaitForExit();
                        if (run.ExitCode != 0 || !stdout.Contains("ok", StringComparison.Ordinal))
                        {
                            failures.Add($"{Path.GetFileName(script)}: exit {run.ExitCode}");
                        }
                    }
                    catch (Exception ex)
                    {
                        failures.Add($"{Path.GetFileName(script)}: {ex.Message}");
                    }
                }
            })).ToArray();
            await Task.WhenAll(workers);
            Assert.Empty(failures);
        }
        finally
        {
            Directory.Delete(dir, recursive: true);
        }
    }
}
