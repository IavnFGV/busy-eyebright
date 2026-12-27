using System.Diagnostics;
using System.IO;
using System.Net.Http;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using BusyGarden.Support;

namespace BusyEyebright;

/// <summary>
/// What a failure can be repeated from: how the program was started, what is chosen, where it works, whom it asked and how long the answer took.
/// Names of the lines and fields are in docs/journal.md. Fields are listed by hand: nothing is copied from a file, a chat or the text of an error.
/// </summary>
internal sealed partial class Diary(AppInfo app, string mode)
{
    private const int Most = 12; // Lines of one frequent question in one run: 500 lines must hold the last ten runs.
    private readonly string run = Guid.NewGuid().ToString("N")[..8];
    private readonly Stopwatch clock = Stopwatch.StartNew();
    private readonly Dictionary<string, string> last = [];
    private readonly Dictionary<string, (string Outcome, double Took, int Written)> often = [];
    private bool ended;

    /// <summary>The same file for the lines that Busy Garden writes itself.</summary>
    internal Journal Journal { get; } = new(app);

    /// <summary>usual, demo, stand, updated or rescue.</summary>
    internal string Mode { get; set; } = mode;

    internal void Start(string by) => Add("start", null, ("by", by));

    /// <summary>The first copy runs and does not answer this one.</summary>
    internal void Hung()
    {
        Mode = "rescue";
        Add("start", new EventError("NotResponding", null, null), ("by", "person"));
    }

    internal void Ready() => Add("ready", null, ("ms", clock.ElapsedMilliseconds));

    /// <summary>Once. A run without it was broken off.</summary>
    internal void Exit(string why)
    {
        if (ended) return;
        ended = true;
        Add("exit", null, ("why", why), ("minutes", (long)clock.Elapsed.TotalMinutes));
    }

    /// <summary>A line that is written again only when something in it is different.</summary>
    internal void Changed(string operation, params (string Name, object? Value)[] fields)
    {
        var now = string.Join("|", fields.Select(field => field.Value));
        lock (last)
        {
            if (last.TryGetValue(operation, out var before) && before == now) return;
            last[operation] = now;
        }
        Add(operation, null, fields);
    }

    /// <summary>Somebody outside was asked: another program, Windows, the network.</summary>
    internal void Asked(string operation, string? problem, long took, params (string Name, object? Value)[] fields) =>
        Add(operation, problem == null ? null : new EventError(problem, null, null), [.. fields, ("ms", took)]);

    /// <summary>The same question again and again: only another outcome and a much slower answer are news.</summary>
    /// <param name="key">What makes it the same question.</param>
    internal void Often(string key, string operation, string? problem, long took, params (string Name, object? Value)[] fields)
    {
        var outcome = problem ?? "";
        lock (often)
        {
            var known = often.TryGetValue(key, out var old);
            if (known && (old.Written >= Most || old.Outcome == outcome && took < Math.Max(3 * old.Took, 2000))) return;
            often[key] = (outcome, took, old.Written + 1);
        }
        Asked(operation, problem, took, fields);
    }

    /// <summary>The kind of the error and the places in the code. Its message may hold a path of the user. The program goes on.</summary>
    internal void Failed(string operation, Exception error) => Add(operation, Crash.Describe(error), ("goes_on", true));

    /// <summary>A line of the board, see board/journal.py. It is checked once more here: only names, numbers and short words without spaces.</summary>
    internal void Board(string line)
    {
        try
        {
            using var said = JsonDocument.Parse(line);
            var root = said.RootElement;
            if (root.ValueKind != JsonValueKind.Object || Word(root, "did") is not { } did) return;
            var (problem, took) = (Word(root, "problem"), root.TryGetProperty("ms", out var ms) && ms.TryGetInt64(out var value) ? value : 0);
            var fields = root.EnumerateObject().Where(field => field.Name is not ("did" or "problem" or "ms" or "often") && Simple().IsMatch(field.Name)).Take(12)
                .Select(field => (field.Name, Value: field.Value.ValueKind switch
                {
                    JsonValueKind.True => true,
                    JsonValueKind.False => false,
                    JsonValueKind.Number => field.Value.GetDouble(),
                    JsonValueKind.String => Word(root, field.Name),
                    _ => (object?)null,
                })).Where(field => field.Value != null).ToArray();
            if (root.TryGetProperty("often", out var often) && often.ValueKind == JsonValueKind.True)
                Often($"{did}|{Of("service")}|{Of("account")}", "board_" + did, problem, took, fields);
            else Asked("board_" + did, problem, took, fields);

            object? Of(string name) => fields.FirstOrDefault(field => field.Name == name).Value;
        }
        catch (Exception error) when (error is JsonException or InvalidOperationException or FormatException) { }
    }

    private static string? Word(JsonElement root, string name) =>
        root.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.String && value.GetString() is { } text && Simple().IsMatch(text) ? text : null;

    [GeneratedRegex(@"^[A-Za-z0-9][A-Za-z0-9_.:\-]{0,59}\z")]
    private static partial Regex Simple();

    private void Add(string operation, EventError? error, params (string Name, object? Value)[] fields)
    {
        var all = new Dictionary<string, JsonElement> { ["run"] = JsonSerializer.SerializeToElement(run), ["mode"] = JsonSerializer.SerializeToElement(Mode) };
        foreach (var (name, value) in fields) all[name] = JsonSerializer.SerializeToElement(value);
        Journal.Add(new JournalEvent(Guid.NewGuid().ToString(), error == null ? "succeeded" : "failed", operation, error, Attributes: all));
    }

    /// <summary>A report from --demo has to tell about the usual program: its lines and then those of the trial, every one marked.</summary>
    /// <param name="usual">The folder of the usual program.</param>
    /// <param name="trial">The folder of the trial; the joined journal is put into "report" there.</param>
    internal static void Join(string usual, string trial)
    {
        try
        {
            var target = Directory.CreateDirectory(Path.Combine(trial, "report")).FullName;
            File.WriteAllLines(Path.Combine(target, "events.jsonl"), [.. Lines(usual), .. Lines(trial).Select(Mark)]);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { } // The report will just know less.

        static string[] Lines(string folder) => Path.Combine(folder, "events.jsonl") is var file && File.Exists(file) ? File.ReadAllLines(file) : [];

        static string Mark(string line)
        {
            try
            {
                if (JsonNode.Parse(line) is not JsonObject item) return line;
                if (item["attributes"] is not JsonObject fields) item["attributes"] = fields = [];
                fields["mode"] ??= "demo";
                return item.ToJsonString();
            }
            catch (JsonException) { return line; }
        }
    }
}

/// <summary>Writes down how a request to the network has ended and how long the answer took. Addresses and content are not written.</summary>
internal sealed class Asking(Diary diary, string operation, HttpMessageHandler? instead) : DelegatingHandler(
    // As Busy Garden does by itself: a redirect could carry the key to another address, so it checks every one.
    instead ?? new SocketsHttpHandler { AllowAutoRedirect = false, UseCookies = false, ConnectTimeout = TimeSpan.FromSeconds(15) })
{
    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancel)
    {
        var clock = Stopwatch.StartNew();
        try
        {
            var response = await base.SendAsync(request, cancel).ConfigureAwait(false);
            var code = (int)response.StatusCode;
            Tell(code < 400 ? null : $"Http{code}", ("code", code));
            return response;
        }
        catch (Exception error) when (error is HttpRequestException or OperationCanceledException)
        {
            Tell(error is HttpRequestException { HttpRequestError: var kind } ? kind.ToString() : "NoAnswer");
            throw;
        }

        void Tell(string? problem, params (string, object?)[] fields)
        {
            // Without a network the look for updates repeats every hour.
            if (operation == "update_check") diary.Often(operation, operation, problem, clock.ElapsedMilliseconds, fields);
            else diary.Asked(operation, problem, clock.ElapsedMilliseconds, fields);
        }
    }
}
