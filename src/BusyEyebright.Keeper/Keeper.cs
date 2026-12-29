using System.IO;
using System.Buffers.Binary;
using System.ComponentModel;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Threading.Channels;

namespace BusyEyebright.Keeping;

/// <summary>Holds terminals while windows come and go. It leaves by itself soon after the last of them.</summary>
/// <param name="allowed">Whether a program may speak to it, by the path of its file.</param>
/// <param name="remembered">Bytes of a screen for the one who joins later.</param>
internal sealed partial class Keeper(string name, Func<string?, bool> allowed, TimeSpan idle, int remembered = 2 << 20)
{
    internal const int Version = 1;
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
        var fresh = false;
        lock (all)
        {
            if (ask.Key is { } key)
            {
                all.TryGetValue(key, out held);
                if (ask.Do == "forget")
                {
                    if (held?.Over != null) all.Remove(key);
                }
                else if (ask.Do == "open" && held is null or { Over: not null } && ask.Line is { } line)
                    try { (all[key], fresh) = (held = new Held(line, ask, remembered), true); }
                    catch (Win32Exception error) { (held, problem) = (null, error.Message); }
            }
        }
        await Wire.Send(pipe, Wire.Ask, JsonSerializer.SerializeToUtf8Bytes(new Answer(Version, List(), problem), Words.Default.Answer));
        if (held == null || ask.Do is not ("open" or "join")) return;

        var eye = new Eye();
        held.Join(eye, fresh);
        // One that is not listened to any more goes together with its pipe.
        var telling = eye.Pass(pipe).ContinueWith(_ => pipe.Dispose(), TaskScheduler.Default);
        try
        {
            held.Size(ask.Cols, ask.Rows);
            while (await Wire.Hear(pipe) is var (kind, said))
            {
                if (kind == Wire.Typed) held.Type(said);
                else if (kind == Wire.Sized && said.Length == 4 && Wire.Size(said) is var (cols, rows)) held.Size(cols, rows);
                else if (kind == Wire.End) held.End();
            }
        }
        finally
        {
            held.Leave(eye);
            eye.Close();
            await telling;
        }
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

    /// <summary>One window that looks: its own queue, so that a slow one does not mix with the others.</summary>
    private sealed class Eye
    {
        private const int Much = 1 << 20;
        private static readonly TimeSpan Patience = TimeSpan.FromSeconds(5);
        private readonly Channel<(byte Kind, byte[] Body)> queue = Channel.CreateUnbounded<(byte, byte[])>();
        private int waits; // Bytes.

        internal void Tell(byte kind, byte[] body)
        {
            if (queue.Writer.TryWrite((kind, body))) Interlocked.Add(ref waits, body.Length);
        }

        /// <summary>A program waits for the one who looks, as in any terminal; but one who does not look at all is left.</summary>
        internal void Keep()
        {
            for (var until = Environment.TickCount64 + (long)Patience.TotalMilliseconds; Volatile.Read(ref waits) > Much; Thread.Sleep(10))
                if (Environment.TickCount64 > until) { Close(); return; }
        }

        internal void Close() => queue.Writer.TryComplete();

        internal async Task Pass(Stream pipe)
        {
            try
            {
                await foreach (var (kind, body) in queue.Reader.ReadAllAsync())
                {
                    await Wire.Send(pipe, kind, body);
                    Interlocked.Add(ref waits, -body.Length);
                }
            }
            catch (Exception error) when (error is IOException or ObjectDisposedException or InvalidOperationException) { }
            finally
            {
                Close();
                Volatile.Write(ref waits, 0);
            }
        }
    }

    /// <summary>One program, what its screen has said lately with the sizes it was said for, and the windows that look at it.</summary>
    private sealed partial class Held
    {
        private readonly List<Eye> eyes = [];
        private readonly Queue<(byte Kind, byte[] Body)> past = [];
        private readonly Terminal terminal;
        private byte[] began; // The size at the beginning of the past.
        private readonly int remembered;
        private int length, cols, rows;
        private bool cut;
        private readonly SortedDictionary<int, bool> modes = []; // The whole screen, the mouse and the like, as the forgotten beginning has left them.
        private string torn = ""; // A word to the terminal may lie in two pieces.
        private const int Together = 2026; // Hold the picture until it is whole: it is over in a moment, and for a late guest it would never end.

        [GeneratedRegex(@"\e\[\?([0-9;]{1,40})([hl])")]
        private static partial Regex Mode();

        internal Held(string line, Ask ask, int remembered)
        {
            this.remembered = remembered;
            (cols, rows) = (ask.Cols, ask.Rows);
            began = Wire.Size(cols, rows);
            terminal = new Terminal(line, ask.Folder, ask.Environment ?? [], cols, rows, Hear);
        }

        internal int? Code { get; private set; }
        internal DateTime? Over { get; private set; }

        /// <param name="fresh">It has just begun: its first questions to the terminal still wait for an answer, Windows holds the program for three seconds without it.</param>
        internal void Join(Eye eye, bool fresh)
        {
            lock (past)
            {
                eye.Tell(Wire.Sized, began);
                if (modes.Count > 0) eye.Tell(Wire.Said, Encoding.ASCII.GetBytes(string.Concat(modes.Select(mode => $"\e[?{mode.Key}{(mode.Value ? 'h' : 'l')}"))));
                if (fresh) eye.Tell(Wire.Live, []);
                foreach (var (kind, piece) in past) eye.Tell(kind, piece);
                if (!fresh) eye.Tell(Wire.Live, []);
                if (Code is { } code) eye.Tell(Wire.Ended, Wire.Number(code));
                eyes.Add(eye);
                // A program that draws a whole screen draws it anew only for a new size, and the beginning of the old one is forgotten.
                if (cut && Code == null) terminal.Size(cols, rows - 1);
            }
        }

        internal void Leave(Eye eye)
        {
            lock (past) eyes.Remove(eye);
        }

        internal void Type(byte[] keys) => terminal.Type(keys);

        internal void Size(int cols, int rows)
        {
            lock (past)
            {
                if ((cols, rows) != (this.cols, this.rows)) past.Enqueue((Wire.Sized, Wire.Size(this.cols = cols, this.rows = rows)));
                terminal.Size(cols, rows);
            }
        }

        internal void End() => terminal.End();

        private void Forget(byte[] piece)
        {
            var said = torn + Encoding.Latin1.GetString(piece);
            foreach (Match match in Mode().Matches(said))
                foreach (var word in match.Groups[1].Value.Split(';'))
                    if (int.TryParse(word, out var mode) && mode != Together) modes[mode] = match.Groups[2].Value == "h";
            torn = said.LastIndexOf('\e') is >= 0 and var last && said.Length - last < 50 ? said[last..] : "";
        }

        private void Hear(byte kind, byte[] body)
        {
            Eye[] all;
            lock (past)
            {
                if (kind == Wire.Ended) (Code, Over) = (BinaryPrimitives.ReadInt32LittleEndian(body), DateTime.UtcNow);
                else
                {
                    past.Enqueue((kind, body));
                    length += body.Length;
                    while (length > remembered && past.Count > 1)
                    {
                        var (old, piece) = past.Dequeue();
                        if (old == Wire.Sized) began = piece;
                        else
                        {
                            (length, cut) = (length - piece.Length, true);
                            Forget(piece);
                        }
                    }
                }
                all = [.. eyes];
                foreach (var eye in all) eye.Tell(kind, body);
            }
            foreach (var eye in all) eye.Keep();
        }
    }
}
