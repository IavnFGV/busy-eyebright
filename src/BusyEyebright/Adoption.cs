using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Text.Json;

namespace BusyEyebright;

/// <summary>Brings the data of the board from before the program. The board itself does it, here it is only asked once.</summary>
internal static class Adoption
{
    /// <param name="Problem">Words of the board for the user. They may come with success too, and be empty after a failure.</param>
    internal sealed record Result(bool Done, string Problem = "");

    internal static bool Needed(AppSettings settings) => !settings.Adopted && !File.Exists(AppFolder.Of("board.jsonl"));

    internal static async Task<Result> Run(Func<ProcessStartInfo> command, TimeSpan patience)
    {
        try
        {
            using var process = Process.Start(command())!;
            process.StandardInput.Close();
            var (said, errors) = (process.StandardOutput.ReadToEndAsync(), process.StandardError.ReadToEndAsync());
            using var late = new CancellationTokenSource(patience);
            try { await process.WaitForExitAsync(late.Token); }
            catch (OperationCanceledException)
            {
                process.Kill(entireProcessTree: true); // It can be repeated: what is already copied stays.
                return new(false);
            }
            await errors;
            return Read(await said);
        }
        catch (Exception error) when (error is IOException or Win32Exception or InvalidOperationException) { return new(false); }
    }

    internal static Result Read(string said)
    {
        foreach (var line in said.Split('\n').Reverse())
            try
            {
                using var answer = JsonDocument.Parse(line);
                var root = answer.RootElement;
                if (root.ValueKind != JsonValueKind.Object || !root.TryGetProperty("ok", out var ok)) continue;
                return new(ok.ValueKind == JsonValueKind.True, root.TryGetProperty("problem", out var problem) && problem.ValueKind == JsonValueKind.String ? problem.GetString()! : "");
            }
            catch (JsonException) { }
        return new(false);
    }
}
