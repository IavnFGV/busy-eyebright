using System.Diagnostics;
using System.IO;
using System.Text.Json;

namespace BusyEyebright;

/// <summary>One life of a board: from its start until it ends or is disposed.</summary>
internal interface IBoardRun : IDisposable
{
    /// <summary>Where it answers. Null when it has ended before that.</summary>
    Task<Uri?> Address { get; }
    Task Ended { get; }
}

/// <summary>
/// The board as a child process. It ends when its input is closed, and Windows closes it also when this program is killed.
/// Not a job object: the terminals which the board opens for chats would end with it.
/// </summary>
internal sealed class ChildBoard : IBoardRun
{
    private const int LogLimit = 1_000_000;
    private readonly Process process;
    private readonly TaskCompletionSource<Uri?> address = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private readonly TaskCompletionSource ended = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private readonly string? log;
    private int logged;
    private volatile bool leaves;

    /// <param name="log">Errors of the board go there. They stay on this computer and are not a part of a report.</param>
    /// <param name="hear">Everything it says besides its address, a line at a time: for the journal.</param>
    internal ChildBoard(ProcessStartInfo start, string? log = null, Action<string>? hear = null)
    {
        this.log = log;
        process = new Process { StartInfo = start, EnableRaisingEvents = true };
        process.OutputDataReceived += (_, e) => { 
            if (e.Data is not { } line) return;
            if (Port(line) is { } port) address.TrySetResult(new Uri($"http://127.0.0.1:{port}/"));
            else hear?.Invoke(line);
        };
        process.ErrorDataReceived += (_, e) => { if (e.Data is { } line) Write(line); };
        process.Exited += async (_, _) =>
        {
            if (!leaves) hear?.Invoke($"{{\"did\":\"exit\",\"problem\":\"Ended\",\"code\":{process.ExitCode}}}");
            ended.TrySetResult();
            await Task.Delay(200); // The last line may still be on its way.
            address.TrySetResult(null);
        };
        process.Start();
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();
    }

    /// <summary>How long it may take to end by itself before it is killed.</summary>
    internal TimeSpan Patience { get; init; } = TimeSpan.FromSeconds(3);

    public Task<Uri?> Address => address.Task;
    public Task Ended => ended.Task;
    internal int Id => process.Id;

    internal static int? Port(string line)
    {
        try
        {
            using var said = JsonDocument.Parse(line);
            return said.RootElement.ValueKind == JsonValueKind.Object && said.RootElement.TryGetProperty("port", out var port) && port.ValueKind == JsonValueKind.Number && port.TryGetInt32(out var number) && number is > 0 and < 65536 ? number : null;
        }
        catch (JsonException) { return null; }
    }

    private void Write(string line)
    {
        if (log == null || (logged += line.Length) > LogLimit) return;
        try { File.AppendAllText(log, line + Environment.NewLine); }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { }
    }

    public void Dispose()
    {
        leaves = true;
        try
        {
            process.StandardInput.Close();
            if (!process.WaitForExit(Patience)) process.Kill(); // Only itself, not the terminals it has opened.
            process.WaitForExit(1000);
        }
        catch (Exception error) when (error is InvalidOperationException or IOException or System.ComponentModel.Win32Exception) { }
        process.Dispose();
    }
}
