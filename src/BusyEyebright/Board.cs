using System.ComponentModel;
using System.IO;
using System.Net.Http;
using System.Text.Json;

namespace BusyEyebright;

/// <param name="Reading">The board answers, but has not read the logs of the chats yet.</param>
/// <param name="Read">How many logs are read by now, and of how many.</param>
internal sealed record BoardState(BoardStage Stage, Uri? Address = null, bool Reading = true, IReadOnlyList<string>? Waiting = null, (int Done, int All)? Read = null)
{
    /// <summary>Ids of the chats that wait for the user, the longest first.</summary>
    internal IReadOnlyList<string> Waits => Waiting ?? [];
}

/// <summary>Something is wrong with a chat, or with the board itself. The board names every trouble until it hears that the user has been told.</summary>
/// <param name="More">Of a build: what goes into it, or what has failed.</param>
/// <param name="Url">Of a build: its page.</param>
internal sealed record Trouble(string Id, string Why, string Project, string Title, string More = "", string Url = "");

/// <summary>
/// Moving: the old data are on their way. NotMoved: they did not come, and the board waits for the word of the user:
/// if it began anew by itself, its new files would be newer than the old ones and nothing would replace them.
/// Failed: it fell several times, more tries go on. Broken: files of the program are missing.
/// </summary>
internal enum BoardStage { Moving, NotMoved, Starting, Works, Failed, Broken }

internal sealed record BoardTimes(TimeSpan Ask, TimeSpan Start, TimeSpan Steady, IReadOnlyList<TimeSpan> Pauses)
{
    internal static BoardTimes Usual { get; } = new(TimeSpan.FromSeconds(5), TimeSpan.FromSeconds(40), TimeSpan.FromMinutes(1), [.. new[] { 1, 3, 10, 30, 60 }.Select(s => TimeSpan.FromSeconds(s))]);
}

/// <summary>Keeps the board alive: starts it, starts it again after a fall with a growing pause, and asks who waits.</summary>
internal sealed class Board(Func<IBoardRun> start, Action<string, long> log, Action<string?, long> answered, BoardTimes? given = null) : IDisposable
{
    private const int FallsToTell = 3, SilencesToEnd = 5;
    private static readonly TimeSpan Soon = TimeSpan.FromSeconds(1);
    private readonly BoardTimes times = given ?? BoardTimes.Usual;
    private readonly CancellationTokenSource end = new();
    // Without the proxy of the system: the address is on this computer.
    private readonly HttpClient http = new(new SocketsHttpHandler { UseProxy = false }) { Timeout = TimeSpan.FromSeconds(10) };
    private volatile TaskCompletionSource again = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private Task life = Task.CompletedTask;
    private volatile BoardState state = new(BoardStage.Starting);

    internal BoardState State => state;

    /// <summary>Comes from another thread.</summary>
    internal event Action? Changed;

    /// <summary>Troubles the user has not been told about, every one once. Comes from another thread.</summary>
    internal event Action<IReadOnlyList<Trouble>>? Troubled;

    internal void Start() => life = Task.Run(Live);

    /// <summary>The user does not want to wait for the next try.</summary>
    internal void Retry() => again.TrySetResult();

    private async Task Live()
    {
        var falls = 0;
        while (!end.IsCancellationRequested)
        {
            var began = Environment.TickCount64;
            var broken = false;
            try
            {
                using var run = start();
                if (await run.Address.WaitAsync(times.Start, end.Token) is { } address)
                {
                    log("board_started", Environment.TickCount64 - began);
                    Tell(state with { Stage = BoardStage.Works, Address = address, Reading = true });
                    await Follow(run, address);
                }
            }
            catch (FileNotFoundException) { broken = true; }
            catch (OperationCanceledException) { return; }
            catch (Exception error) when (error is TimeoutException or Win32Exception or IOException or InvalidOperationException) { }
            if (end.IsCancellationRequested) return;

            log(broken ? "board_missing" : "board_fell", Environment.TickCount64 - began);
            if (Environment.TickCount64 - began > times.Steady.TotalMilliseconds) falls = 0;
            falls++;
            // The eye stays as it was during a short break, but must not go on saying that somebody waits when nobody knows it.
            Tell(broken ? new(BoardStage.Broken) : falls >= FallsToTell ? new(BoardStage.Failed) : state with { Stage = BoardStage.Starting, Address = null });
            again = new(TaskCreationOptions.RunContinuationsAsynchronously);
            try
            {
                await Task.WhenAny(Task.Delay(times.Pauses[Math.Min(falls, times.Pauses.Count) - 1], end.Token), again.Task);
            }
            catch (OperationCanceledException) { return; }
            if (again.Task.IsCompleted && !end.IsCancellationRequested) Tell(state with { Stage = BoardStage.Starting });
        }
    }

    private async Task Follow(IBoardRun run, Uri address)
    {
        var silences = 0;
        while (!run.Ended.IsCompleted)
        {
            if (await Ask(address) is { } said)
            {
                silences = 0;
                Tell(new(BoardStage.Works, address, !said.Ready, said.Ready ? said.Waits : state.Waits, said.Read));
                await Pass(address, said.Troubles);
            }
            else if (!run.Ended.IsCompleted && ++silences >= SilencesToEnd) return; // It hangs.
            // The user looks at the window until the logs are read, so the answer must not come late.
            var soon = state.Reading && times.Ask > Soon ? Soon : times.Ask;
            await Task.WhenAny(run.Ended, Task.Delay(soon, end.Token));
            end.Token.ThrowIfCancellationRequested();
        }
    }

    private readonly HashSet<string> passed = []; // The board may not hear at once that they are told.

    private async Task Pass(Uri address, Trouble[] troubles)
    {
        if (troubles.Length == 0) return;
        if (troubles.Where(trouble => passed.Add(trouble.Id)).ToArray() is { Length: > 0 } news) Troubled?.Invoke(news);
        try
        {
            using var words = new StringContent(JsonSerializer.Serialize(new { ids = troubles.Select(trouble => trouble.Id) }), new System.Net.Http.Headers.MediaTypeHeaderValue("application/json"));
            using var _ = await http.PostAsync(new Uri(address, "api/told"), words, end.Token);
        }
        catch (Exception error) when (error is HttpRequestException or TaskCanceledException && !end.IsCancellationRequested) { }
    }

    private async Task<(bool Ready, string[] Waits, (int, int)? Read, Trouble[] Troubles)?> Ask(Uri address)
    {
        var began = Environment.TickCount64;
        try
        {
            var said = Read(await http.GetStringAsync(new Uri(address, "api/state"), end.Token));
            answered(said == null ? "NotUnderstood" : null, Environment.TickCount64 - began);
            return said;
        }
        catch (Exception error) when (error is HttpRequestException or TaskCanceledException && !end.IsCancellationRequested)
        {
            answered(error.GetType().Name, Environment.TickCount64 - began);
            return null;
        }
    }

    /// <summary>Null when it is not an answer of a board.</summary>
    internal static (bool Ready, string[] Waits, (int, int)? Read, Trouble[] Troubles)? Read(string text)
    {
        try
        {
            using var said = JsonDocument.Parse(text);
            var root = said.RootElement;
            return (root.GetProperty("ready").GetBoolean(), [.. root.GetProperty("waits").EnumerateArray().Select(chat => chat.GetProperty("id").GetString()!).Where(id => id != null).Distinct()],
                root.TryGetProperty("read", out var read) ? (read[0].GetInt32(), read[1].GetInt32()) : null,
                root.TryGetProperty("troubles", out var troubles) ? [.. troubles.EnumerateArray().Select(one => new Trouble(Word(one, "id"), Word(one, "why"), Word(one, "project"), Word(one, "title"), Maybe(one, "more"), Maybe(one, "url")))] : []);

            static string Maybe(JsonElement one, string name) => one.TryGetProperty(name, out var word) ? word.GetString() ?? "" : "";
            static string Word(JsonElement one, string name) => one.GetProperty(name).GetString() ?? "";
        }
        catch (Exception error) when (error is JsonException or KeyNotFoundException or InvalidOperationException or IndexOutOfRangeException or FormatException) { return null; }
    }

    private void Tell(BoardState now)
    {
        var before = state;
        state = now;
        if (now with { Waiting = null } != before with { Waiting = null } || !now.Waits.SequenceEqual(before.Waits)) Changed?.Invoke();
    }

    /// <summary>Ends the board too, and waits for it: after this the files of the program can be replaced.</summary>
    public void Dispose()
    {
        end.Cancel();
        try { life.Wait(TimeSpan.FromSeconds(6)); }
        catch (AggregateException) { }
        http.Dispose();
    }
}
