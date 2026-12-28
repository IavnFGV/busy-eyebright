using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Threading.Channels;
using BusyEyebright.Keeping;

namespace BusyEyebright;

/// <summary>
/// The keepers of terminals, from the side of the windows. Every build of the keeper lives in a folder of its own among the data and not in that of the program,
/// so an update never has to stop one: an old keeper lives as long as its last terminal, new terminals go to the new one.
/// </summary>
/// <param name="file">The keeper that came with this program. When it is not there, as in the sources, the program itself plays its part.</param>
internal sealed class Keepers(string file, string data)
{
    internal const string Argument = "--keeper";

    /// <summary>Instead of a code: the way to the program has broken, and the program itself may still work.</summary>
    internal const int Lost = -1;

    private const string Pipes = @"\\.\pipe\";
    private static readonly TimeSpan Patience = TimeSpan.FromSeconds(10);
    private readonly string family = "busy-eyebright-keeper." + Hash(Encoding.UTF8.GetBytes(Path.GetFullPath(data).ToLowerInvariant())) + ".";
    private readonly SemaphoreSlim one = new(1, 1);
    private string? mine;

    /// <summary>All the terminals that are kept, and how those that have ended did it.</summary>
    internal async Task<IReadOnlyList<Kept>> All()
    {
        var all = new List<Kept>();
        foreach (var name in Names())
            if (await Tell(name, new("list")) is { } answer) all.AddRange(answer.All);
        return all;
    }

    /// <summary>Joins the terminal with this key, null when nobody keeps it.</summary>
    internal async Task<ITerminal?> Join(string key, int cols, int rows, Action<byte, byte[]> heard)
    {
        foreach (var name in Names())
            if (await Tell(name, new("list")) is { } answer && answer.All.Any(kept => kept.Key == key && kept.Code == null))
                return await Look(name, new("join", key, Cols: cols, Rows: rows), heard);
        return null;
    }

    /// <exception cref="Win32Exception">The program did not start.</exception>
    /// <exception cref="IOException">There is no keeper.</exception>
    internal async Task<ITerminal> Open(Ask ask, Action<byte, byte[]> heard)
    {
        await one.WaitAsync();
        try
        {
            await Forget(ask.Key!);
            var name = await Ready();
            return await Look(name, ask, heard) ?? throw new IOException("The keeper does not answer.");
        }
        finally { one.Release(); }
    }

    /// <summary>The end of a terminal is known, or it is about to begin again.</summary>
    internal async Task Forget(string key)
    {
        foreach (var name in Names()) await Tell(name, new("forget", key));
    }

    private IEnumerable<string> Names()
    {
        try { return [.. Directory.EnumerateFiles(Pipes, family + "*").Select(path => path[Pipes.Length..]).Distinct()]; }
        catch (IOException) { return []; }
    }

    internal static async Task<Answer?> Tell(string name, Ask ask)
    {
        try
        {
            await using var pipe = await Reach(name, 2000);
            return (await Asked(pipe, ask)) is { } answer ? answer : null;
        }
        catch (Exception error) when (error is IOException or TimeoutException or UnauthorizedAccessException) { return null; }
    }

    private static async Task<NamedPipeClientStream> Reach(string name, int patience)
    {
        var pipe = new NamedPipeClientStream(".", name, PipeDirection.InOut, PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly);
        try { await pipe.ConnectAsync(patience); }
        catch { await pipe.DisposeAsync(); throw; }
        return pipe;
    }

    private static async Task<Answer?> Asked(Stream pipe, Ask ask)
    {
        await Wire.Send(pipe, Wire.Ask, JsonSerializer.SerializeToUtf8Bytes(ask, Words.Default.Ask));
        using var late = new CancellationTokenSource(Patience);
        return await Wire.Hear(pipe, late.Token) is (Wire.Ask, var body) ? Wire.Parse(body, Words.Default.Answer) : null;
    }

    internal static async Task<ITerminal?> Look(string name, Ask ask, Action<byte, byte[]> heard)
    {
        NamedPipeClientStream pipe;
        try { pipe = await Reach(name, 2000); }
        catch (Exception error) when (error is TimeoutException or UnauthorizedAccessException) { return null; }
        try
        {
            if (await Asked(pipe, ask) is { } answer)
                return answer.Problem is { } problem ? throw new Win32Exception(problem) : new Kin(pipe, heard);
        }
        catch { await pipe.DisposeAsync(); throw; }
        await pipe.DisposeAsync();
        return null;
    }

    /// <summary>The keeper of this build, started when it is not there.</summary>
    private async Task<string> Ready()
    {
        var own = File.Exists(file);
        var name = mine ??= family + (own ? Hash(await File.ReadAllBytesAsync(file)) : "source");
        if (Names().Contains(name) && await Tell(name, new("list")) != null) return name;
        var program = Environment.ProcessPath!;
        if (own)
        {
            var home = Path.Combine(data, "keeper", name[family.Length..]);
            program = Path.Combine(home, Path.GetFileName(file));
            if (!File.Exists(program))
            {
                Directory.CreateDirectory(home);
                var part = $"{program}.{Environment.ProcessId}";
                File.Copy(file, part, true);
                File.Move(part, program, true); // Never half of a file under the right name.
            }
            Sweep(Path.GetDirectoryName(home)!, home);
        }
        Directory.CreateDirectory(data);
        // Through the shell, so that it gets none of the open files and pipes of this program; and not from the folder of the program, or an update could not replace that.
        var start = new ProcessStartInfo(program) { UseShellExecute = true, WorkingDirectory = data };
        foreach (var word in (string[])[.. own ? Array.Empty<string>() : [Argument], name, Environment.ProcessPath!]) start.ArgumentList.Add(word);
        using (Process.Start(start)) { }
        for (var until = Environment.TickCount64 + (long)Patience.TotalMilliseconds; Environment.TickCount64 < until; await Task.Delay(50))
            if (Names().Contains(name) && await Tell(name, new("list")) != null) return name;
        throw new IOException("The keeper has not started.");
    }

    private static void Sweep(string all, string own)
    {
        foreach (var old in Directory.GetDirectories(all))
            try { if (old != own) Directory.Delete(old, true); }
            catch (Exception error) when (error is IOException or UnauthorizedAccessException) { } // It still works.
    }

    private static string Hash(byte[] what) => Convert.ToHexStringLower(SHA256.HashData(what))[..12];

    /// <summary>A terminal at a keeper. Leaving it does not end it.</summary>
    internal sealed class Kin : ITerminal
    {
        private readonly NamedPipeClientStream pipe;
        private readonly Channel<(byte, byte[])> queue = Channel.CreateUnbounded<(byte, byte[])>();

        internal Kin(NamedPipeClientStream pipe, Action<byte, byte[]> heard)
        {
            this.pipe = pipe;
            _ = Task.Run(async () =>
            {
                try { await foreach (var (kind, body) in queue.Reader.ReadAllAsync()) await Wire.Send(pipe, kind, body); }
                catch (Exception error) when (error is IOException or ObjectDisposedException or InvalidOperationException) { }
            });
            _ = Task.Run(async () =>
            {
                while (await Wire.Hear(pipe) is var (kind, body))
                {
                    heard(kind, body);
                    if (kind == Wire.Ended) return;
                }
                heard(Wire.Ended, Wire.Number(Lost)); // The keeper has gone, or it has left a window that did not listen.
            });
        }

        public void Type(byte[] keys) => queue.Writer.TryWrite((Wire.Typed, keys));
        public void Size(int cols, int rows) => queue.Writer.TryWrite((Wire.Sized, Wire.Size(cols, rows)));
        public void End() => queue.Writer.TryWrite((Wire.End, []));

        public void Dispose()
        {
            queue.Writer.TryComplete();
            pipe.Dispose();
        }
    }
}
