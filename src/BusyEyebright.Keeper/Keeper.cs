using System.Buffers.Binary;
using System.ComponentModel;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Threading.Channels;

namespace BusyEyebright.Keeping;

/// <summary>Holds terminals while windows come and go. It leaves by itself soon after the last of them.</summary>
/// <param name="allowed">Whether a program may speak to it, by the path of its file.</param>
internal sealed class Keeper(string name, Func<string?, bool> allowed, TimeSpan idle)
{
    internal const int Version = 1;
    private const int Remembered = 1 << 20; // Bytes of a screen for the one who joins later.
    private static readonly TimeSpan News = TimeSpan.FromDays(1); // How long an end waits for somebody to hear of it.
    private readonly Dictionary<string, Held> all = [];
    private int guests;
    private long busy = Environment.TickCount64;

    /// <summary>Returns when nothing is left to keep, or at once when there is already such a keeper.</summary>
    internal async Task Live()
    {
        using var stop = new CancellationTokenSource();
        var first = true;
        var watch = Watch(stop);
        try
        {
            while (true)
            {
                // Only this user: another one is refused by Windows itself.
                var pipe = new NamedPipeServerStream(name, PipeDirection.InOut, NamedPipeServerStream.MaxAllowedServerInstances, PipeTransmissionMode.Byte,
                    PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly | (first ? PipeOptions.FirstPipeInstance : 0), 65536, 65536);
                first = false;
                try { await pipe.WaitForConnectionAsync(stop.Token); }
                catch (IOException) { await pipe.DisposeAsync(); continue; } // It has gone before it was heard.
                catch { await pipe.DisposeAsync(); throw; }
                Interlocked.Increment(ref guests);
                _ = Task.Run(async () =>
                {
                    try { await using (pipe) if (allowed(Guest(pipe))) await Serve(pipe); }
                    catch (Exception error) when (error is IOException or ObjectDisposedException or OperationCanceledException) { }
                    finally { Volatile.Write(ref busy, Environment.TickCount64); Interlocked.Decrement(ref guests); }
                });
            }
        }
        catch (OperationCanceledException) { }
        catch (Exception error) when (first && error is IOException or UnauthorizedAccessException) { } // Another keeper of the same name.
        stop.Cancel();
        await watch;
    }

    private async Task Watch(CancellationTokenSource stop)
    {
        var step = TimeSpan.FromMilliseconds(Math.Min(1000, idle.TotalMilliseconds / 4));
        while (!stop.IsCancellationRequested)
        {
            try { await Task.Delay(step, stop.Token); }
            catch (OperationCanceledException) { return; }
            lock (all)
            {
                foreach (var old in all.Where(pair => pair.Value.Over is { } over && DateTime.UtcNow - over > News).ToArray()) all.Remove(old.Key);
                if (all.Count == 0 && Volatile.Read(ref guests) == 0 && Environment.TickCount64 - Volatile.Read(ref busy) > idle.TotalMilliseconds) stop.Cancel();
            }
        }
    }

    private async Task Serve(NamedPipeServerStream pipe)
    {
        if (await Wire.Hear(pipe) is not (Wire.Ask, var body) || Wire.Parse(body, Words.Default.Ask) is not { } ask) return;
        Held? held = null;
        string? problem = null;
        lock (all)
        {
            if (ask.Key is { } key)
            {
                all.TryGetValue(key, out held);
                if (ask.Do == "forget")
                {
                    if (held?.Over != null) all.Remove(key);
                }
                else if (ask.Do == "open" && held?.Over is null or { } && (held == null || held.Over != null) && ask.Line is { } line)
                    try { all[key] = held = new Held(line, ask); }
                    catch (Win32Exception error) { (held, problem) = (null, error.Message); }
            }
        }
        await Wire.Send(pipe, Wire.Ask, JsonSerializer.SerializeToUtf8Bytes(new Answer(Version, List(), problem), Words.Default.Answer));
        if (held == null || ask.Do is not ("open" or "join")) return;

        // Its own queue: a window that has stopped reading must not hold the program or the other windows.
        var queue = Channel.CreateUnbounded<(byte, byte[])>();
        held.Join(queue.Writer);
        var telling = Tell(pipe, queue.Reader);
        try
        {
            held.Size(ask.Cols, ask.Rows);
            while (await Wire.Hear(pipe) is var (kind, said))
            {
                if (kind == Wire.Typed) held.Type(said);
                else if (kind == Wire.Sized && said.Length == 4 && BinaryPrimitives.ReadInt32LittleEndian(said) is var size) held.Size(size & 0xffff, size >> 16);
                else if (kind == Wire.End) held.End();
            }
        }
        finally
        {
            held.Leave(queue.Writer);
            queue.Writer.TryComplete();
            await telling;
        }
    }

    private static async Task Tell(Stream pipe, ChannelReader<(byte Kind, byte[] Body)> queue)
    {
        try { await foreach (var (kind, body) in queue.ReadAllAsync()) await Wire.Send(pipe, kind, body); }
        catch (Exception error) when (error is IOException or ObjectDisposedException) { }
    }

    private Kept[] List()
    {
        lock (all) return [.. all.Select(pair => new Kept(pair.Key, pair.Value.Code))];
    }

    private static string? Guest(NamedPipeServerStream pipe)
    {
        if (!GetNamedPipeClientProcessId(pipe.SafePipeHandle, out var number)) return null;
        try
        {
            using var guest = System.Diagnostics.Process.GetProcessById((int)number);
            return guest.MainModule?.FileName;
        }
        catch (Exception error) when (error is ArgumentException or InvalidOperationException or Win32Exception) { return null; }
    }

    [DllImport("kernel32", SetLastError = true)]
    private static extern bool GetNamedPipeClientProcessId(Microsoft.Win32.SafeHandles.SafePipeHandle pipe, out uint process);

    /// <summary>One program, what its screen has said lately, and the windows that look at it.</summary>
    private sealed class Held
    {
        private readonly List<ChannelWriter<(byte, byte[])>> eyes = [];
        private readonly Queue<byte[]> past = [];
        private readonly Terminal terminal;
        private int length, cols, rows;

        internal Held(string line, Ask ask)
        {
            (cols, rows) = (ask.Cols, ask.Rows);
            terminal = new Terminal(line, ask.Folder, ask.Environment ?? [], cols, rows, Say, Finish);
        }

        internal int? Code { get; private set; }
        internal DateTime? Over { get; private set; }

        internal void Join(ChannelWriter<(byte, byte[])> eye)
        {
            lock (past)
            {
                foreach (var piece in past) eye.TryWrite((Wire.Said, piece));
                if (Code is { } code) eye.TryWrite((Wire.Ended, Wire.Number(code)));
                eyes.Add(eye);
                // A program that draws a whole screen draws it anew only for a new size: the beginning of the old one may be forgotten.
                if (past.Count > 0 && Code == null) terminal.Size(cols, rows - 1);
            }
        }

        internal void Leave(ChannelWriter<(byte, byte[])> eye)
        {
            lock (past) eyes.Remove(eye);
        }

        internal void Type(byte[] keys) => terminal.Type(keys);

        internal void Size(int cols, int rows) => terminal.Size(this.cols = cols, this.rows = rows);

        internal void End() => terminal.End();

        private void Say(byte[] piece)
        {
            lock (past)
            {
                past.Enqueue(piece);
                length += piece.Length;
                while (length > Remembered && past.Count > 1) length -= past.Dequeue().Length;
                foreach (var eye in eyes) eye.TryWrite((Wire.Said, piece));
            }
        }

        private void Finish(int code)
        {
            lock (past)
            {
                (Code, Over) = (code, DateTime.UtcNow);
                foreach (var eye in eyes) eye.TryWrite((Wire.Ended, Wire.Number(code)));
            }
        }
    }
}
