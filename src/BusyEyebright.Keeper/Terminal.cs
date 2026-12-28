using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

namespace BusyEyebright.Keeping;

/// <summary>What stands behind the page of a terminal: a program in a hidden console, here or at the keeper.</summary>
internal interface ITerminal : IDisposable
{
    void Type(byte[] keys);
    void Size(int cols, int rows);

    /// <summary>Closes the program itself, not only this look at it.</summary>
    void End();
}

/// <summary>A program in a console without a window (ConPTY). Said and Ended come from another thread, Ended is the last.</summary>
internal sealed class Terminal : ITerminal
{
    private const int StillActive = 259;
    private static readonly TimeSpan Patience = TimeSpan.FromSeconds(3);
    private readonly object door = new();
    private readonly SafeFileHandle keys, shown;
    private readonly FileStream typing;
    private readonly Action<byte[]> said;
    private readonly Action<int> ended;
    private readonly nint process;
    private nint console;

    /// <param name="line">The command line as Windows takes it.</param>
    /// <exception cref="Win32Exception">The program did not start.</exception>
    internal Terminal(string line, string? folder, IReadOnlyDictionary<string, string> environment, int cols, int rows, Action<byte[]> said, Action<int> ended)
    {
        (this.said, this.ended) = (said, ended);
        if (!CreatePipe(out var theirs, out keys, 0, 0) || !CreatePipe(out shown, out var screen, 0, 0)) throw new Win32Exception();
        using (theirs)
        using (screen)
            if (CreatePseudoConsole(Pack(cols, rows), theirs, screen, 0, out console) is var failed and not 0) throw new Win32Exception(failed);
        typing = new FileStream(keys, FileAccess.Write, 0);
        nint size = 0, block = 0;
        var attributes = nint.Zero;
        try
        {
            InitializeProcThreadAttributeList(0, 1, 0, ref size);
            attributes = Marshal.AllocHGlobal(size);
            if (!InitializeProcThreadAttributeList(attributes, 1, 0, ref size)) throw new Win32Exception();
            if (!UpdateProcThreadAttribute(attributes, 0, 0x20016, console, nint.Size, 0, 0)) throw new Win32Exception();
            // Empty handles on purpose: otherwise the program would write to those of this one.
            var start = new Startup { Size = Marshal.SizeOf<Startup>(), Flags = 0x100, Attributes = attributes };
            var words = new StringBuilder();
            foreach (var (name, value) in environment.OrderBy(pair => pair.Key, StringComparer.OrdinalIgnoreCase)) words.Append(name).Append('=').Append(value).Append('\0');
            block = Marshal.StringToHGlobalUni(words.Append('\0').ToString());
            if (!CreateProcess(null, new StringBuilder(line), 0, 0, false, 0x80400, block, folder, ref start, out var made)) throw new Win32Exception();
            CloseHandle(made.Thread);
            process = made.Process;
        }
        catch
        {
            ClosePseudoConsole(console);
            typing.Dispose();
            shown.Dispose();
            throw;
        }
        finally
        {
            Marshal.FreeHGlobal(attributes);
            Marshal.FreeHGlobal(block);
        }
        var reader = new Thread(Read) { IsBackground = true, Name = "terminal" };
        reader.Start();
        new Thread(() => Follow(reader)) { IsBackground = true, Name = "terminal end" }.Start();
    }

    public void Type(byte[] typed)
    {
        try { lock (typing) typing.Write(typed); }
        catch (Exception error) when (error is IOException or ObjectDisposedException) { } // It has ended: Ended tells about it.
    }

    public void Size(int cols, int rows)
    {
        lock (door)
            if (console != 0) _ = ResizePseudoConsole(console, Pack(cols, rows));
    }

    /// <summary>The program sees its console gone and leaves; a chat in the background goes on.</summary>
    public void End() => ThreadPool.QueueUserWorkItem(_ =>
    {
        Shut();
        lock (door)
            if (!closed && WaitForSingleObject(process, (uint)Patience.TotalMilliseconds) != 0) TerminateProcess(process, 1);
    });

    public void Dispose() => End();

    private bool closed; // The handle of the process.

    private void Shut()
    {
        nint gone;
        lock (door) (gone, console) = (console, 0);
        if (gone != 0) ClosePseudoConsole(gone);
    }

    private void Read()
    {
        var piece = new byte[65536];
        using var screen = new FileStream(shown, FileAccess.Read, 0);
        try
        {
            while (screen.Read(piece) is > 0 and var count) said(piece[..count]);
        }
        catch (IOException) { }
    }

    private void Follow(Thread reader)
    {
        WaitForSingleObject(process, uint.MaxValue);
        Shut(); // What is still on its way comes to the reader before the end.
        reader.Join(Patience);
        int code;
        lock (door)
        {
            if (!GetExitCodeProcess(process, out code) || code == StillActive) code = -1;
            CloseHandle(process);
            closed = true;
        }
        lock (typing) typing.Dispose();
        ended(code);
    }

    /// <summary>Arguments as one command line, by the rules of the C library that nearly all programs follow.</summary>
    internal static string Line(IEnumerable<string> arguments) => string.Join(' ', arguments.Select(Quoted));

    private static string Quoted(string word)
    {
        if (word.Length > 0 && !word.AsSpan().ContainsAny(" \t\n\v\"")) return word;
        var (line, slashes) = (new StringBuilder("\""), 0);
        foreach (var c in word)
        {
            if (c == '"') line.Append('\\', slashes + 1); // As many again, and one for the mark itself.
            slashes = c == '\\' ? slashes + 1 : 0;
            line.Append(c);
        }
        return line.Append('\\', slashes).Append('"').ToString();
    }

    private static int Pack(int cols, int rows) => Math.Clamp(rows, 2, 400) << 16 | Math.Clamp(cols, 10, 600);

    [StructLayout(LayoutKind.Sequential)]
    private struct Startup
    {
        internal int Size;
        private readonly nint a, b, c;
        private readonly int x, y, width, height, letters, lines, fill;
        internal int Flags;
        private readonly short show, more;
        private readonly nint d, input, output, error;
        internal nint Attributes;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct Made
    {
        internal nint Process, Thread;
        private readonly int process, thread;
    }

    [DllImport("kernel32", SetLastError = true)] private static extern bool CreatePipe(out SafeFileHandle read, out SafeFileHandle write, nint security, int size);
    [DllImport("kernel32")] private static extern int CreatePseudoConsole(int size, SafeFileHandle input, SafeFileHandle output, int flags, out nint console);
    [DllImport("kernel32")] private static extern int ResizePseudoConsole(nint console, int size);
    [DllImport("kernel32")] private static extern void ClosePseudoConsole(nint console);
    [DllImport("kernel32", SetLastError = true)] private static extern bool InitializeProcThreadAttributeList(nint list, int count, int flags, ref nint size);
    [DllImport("kernel32", SetLastError = true)] private static extern bool UpdateProcThreadAttribute(nint list, int flags, nint what, nint value, nint size, nint before, nint returned);
    [DllImport("kernel32", SetLastError = true, CharSet = CharSet.Unicode, EntryPoint = "CreateProcessW")]
    private static extern bool CreateProcess(string? program, StringBuilder line, nint process, nint thread, bool inherit, int flags, nint environment, string? folder, ref Startup start, out Made made);
    [DllImport("kernel32")] private static extern uint WaitForSingleObject(nint handle, uint milliseconds);
    [DllImport("kernel32")] private static extern bool GetExitCodeProcess(nint process, out int code);
    [DllImport("kernel32")] private static extern bool TerminateProcess(nint process, int code);
    [DllImport("kernel32")] private static extern bool CloseHandle(nint handle);
}
