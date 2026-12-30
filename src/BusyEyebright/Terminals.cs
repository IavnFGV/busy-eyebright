using System.Collections;
using System.ComponentModel;
using System.IO;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using System.Windows.Threading;
using BusyEyebright.Keeping;
using BusyGarden.Wpf;

namespace BusyEyebright;

/// <summary>What a page asks about the terminal of one chat. Only the window hears it: a page in a browser and another program have no way here.</summary>
internal sealed partial record TerminalAsk(string Do, string Key, string Text, int Cols, int Rows, int Bytes)
{
    /// <summary>The chat works in a Linux of this computer: its paths are written in another way.</summary>
    internal bool Linux { get; init; }

    /// <summary>Files that were dropped on the terminal. The browser tells their paths to the window, not to the page.</summary>
    internal IReadOnlyList<string> Files { get; init; } = [];

    private const int Longest = 1 << 20;

    [GeneratedRegex("^[0-9a-z-]{5,36}$")]
    private static partial Regex Chat();

    /// <summary>Null for anything else that the page says.</summary>
    internal static TerminalAsk? Read(string json)
    {
        if (!json.StartsWith('{') || json.Length > Longest) return null;
        try
        {
            using var said = JsonDocument.Parse(json);
            var root = said.RootElement;
            string Word(string name) => root.TryGetProperty(name, out var word) && word.ValueKind == JsonValueKind.String ? word.GetString()! : "";
            int Number(string name, int most) => root.TryGetProperty(name, out var number) && number.ValueKind == JsonValueKind.Number && number.TryGetInt32(out var size) ? Math.Clamp(size, 2, most) : 24;
            return Word("term") is "open" or "look" or "join" or "type" or "size" or "leave" or "end" or "all" or "calm" or "ack" or "files" && (Word("term") == "all" || Chat().IsMatch(Word("key")))
                ? new(Word("term"), Word("key"), Word("text"), Number("cols", 600), Number("rows", 400), Number("bytes", Longest)) { Linux = root.TryGetProperty("linux", out var linux) && linux.ValueKind == JsonValueKind.True } : null;
        }
        catch (JsonException) { return null; }
    }
}

/// <summary>
/// The terminals that the pages show. A chat of Claude in the background lives by itself, so its terminal is only a look at it and stays here;
/// the others are given to a keeper and outlive this program. All of it belongs to the thread of the windows.
/// </summary>
/// <param name="made">For a trial with made-up chats: a terminal that starts nothing.</param>
internal sealed class Terminals(Func<Uri?> board, Keepers keepers, Diary? diary, Func<string, Action<byte, byte[]>, ITerminal>? made = null) : IDisposable
{
    private readonly HttpClient http = new(new SocketsHttpHandler { UseProxy = false }) { Timeout = TimeSpan.FromSeconds(40) };
    private readonly Dictionary<(PageView, string), Look> looks = [];
    private readonly Dictionary<string, int> fallen = []; // Those that were only a look: a keeper remembers its own.
    private readonly HashSet<PageView> pages = [];
    private readonly DispatcherTimer watch = new() { Interval = TimeSpan.FromSeconds(5) };
    /// <summary>On a stand the programs in terminals must see its home too, not the real one.</summary>
    internal Action<IDictionary<string, string?>>? Dress { get; init; }

    private string known = "";
    private bool asking, over;

    /// <summary>A page may ask from now on.</summary>
    internal void Serve(PageView page)
    {
        page.Terminal += ask => Hear(page, ask);
        page.Emptied += () => Drop(page);
        pages.Add(page);
        if (watch.IsEnabled) return;
        watch.Tick += (_, _) => _ = Tell();
        watch.Start();
    }

    internal void Leave(PageView page)
    {
        Drop(page);
        pages.Remove(page);
    }

    private void Drop(PageView page)
    {
        foreach (var (at, look) in looks.Where(pair => pair.Key.Item1 == page).ToArray())
        {
            looks.Remove(at);
            look.Dispose();
        }
    }

    private void Hear(PageView page, TerminalAsk ask)
    {
        if (over) return;
        var at = (page, ask.Key);
        looks.TryGetValue(at, out var look);
        switch (ask.Do)
        {
            case "all":
                known = "";
                _ = Tell();
                break;
            case "open" or "look" or "join":
                look?.Dispose();
                _ = Open(looks[at] = new Look(page, ask.Key), ask);
                break;
            case "leave":
                looks.Remove(at);
                look?.Dispose();
                break;
            case "type":
                look?.Terminal?.Type(Encoding.UTF8.GetBytes(ask.Text));
                break;
            case "files" when look?.Terminal != null && ask.Files.Count > 0:
                page.Post(new JsonObject { ["term"] = "paths", ["key"] = ask.Key, ["text"] = Paths.Words(ask.Files, ask.Linux) }.ToJsonString()); // The page pastes it: only it knows how the agent takes what is pasted.
                break;
            case "ack":
                look?.Drawn(ask.Bytes);
                break;
            case "size":
                look?.Terminal?.Size(ask.Cols, ask.Rows);
                break;
            case "end":
                look?.Terminal?.End();
                break;
            case "calm":
                fallen.Remove(ask.Key);
                _ = Calm(ask.Key);
                break;
        }
    }

    private async Task Calm(string key)
    {
        await keepers.Forget(key);
        await Tell();
    }

    private async Task Open(Look look, TerminalAsk ask)
    {
        var (began, key) = (Environment.TickCount64, ask.Key);
        string? problem = null;
        void Heard(byte kind, byte[] body)
        {
            if (kind == Wire.Ended) look.Page.Dispatcher.BeginInvoke(() => _ = Finish(look, BitConverter.ToInt32(body)));
            else look.Hear(kind, body);
        }
        try
        {
            ITerminal? terminal;
            if (made != null) terminal = made(key, look.Hear);
            else if ((terminal = await keepers.Join(key, ask.Cols, ask.Rows, Heard)) == null)
            {
                if (ask.Do == "join") throw new InvalidDataException(Speech.Text("terminal.gone"));
                var way = await Way(key, ask.Do == "look");
                var environment = Clean(way["environment"]!.AsObject(), Dress);
                var (line, folder) = (Keeping.Terminal.Line(way["start"]!.AsArray().Select(word => (string)word!)), (string?)way["folder"]);
                terminal = (bool)way["attach"]!
                    ? await Task.Run(() => new Terminal(line, folder, environment, ask.Cols, ask.Rows, Heard))
                    : await keepers.Open(new("open", key, line, folder, environment, ask.Cols, ask.Rows), Heard);
            }
            fallen.Remove(key);
            if (look.Take(terminal)) look.Tell("works");
        }
        catch (Exception error) when (error is HttpRequestException or TaskCanceledException or Win32Exception or IOException or InvalidDataException or JsonException or UnauthorizedAccessException)
        {
            problem = error is InvalidDataException ? null : error.GetType().Name; // A refusal of the board is in the line of the board.
            look.Tell("refused", why: error is InvalidDataException or Win32Exception ? error.Message : Speech.Text("terminal.no-answer"));
        }
        diary?.Often("terminal_open", "terminal_open", problem, Environment.TickCount64 - began);
        await Tell();
    }

    private async Task Finish(Look look, int code)
    {
        if (code == Keepers.Lost && look.Alive && (await Task.Run(keepers.All)).Any(kept => kept.Key == look.Key && kept.Code == null))
        {
            look.Tell("lost"); // The page joins it again.
            return;
        }
        if (code == 0) await keepers.Forget(look.Key); // It was closed as it should be, there is nothing to tell on the card.
        else if (look.Alive) fallen[look.Key] = code;
        look.Tell("ended", code);
        await Tell();
    }

    /// <summary>How to start the terminal of a chat. The board decides it by the number of the chat; its refusal comes in words.</summary>
    /// <param name="look">Only a look at a chat that works: one that has ended meanwhile does not go on by itself.</param>
    private async Task<JsonObject> Way(string key, bool look)
    {
        var address = board() ?? throw new HttpRequestException("The board does not work.");
        using var words = new StringContent(JsonSerializer.Serialize(new { session = key, look }), new MediaTypeHeaderValue("application/json"));
        using var answer = await http.PostAsync(new Uri(address, "api/terminal?lang=" + (Speech.Russian ? "ru" : "en")), words);
        var said = JsonNode.Parse(await answer.Content.ReadAsStringAsync()) as JsonObject ?? [];
        return answer.IsSuccessStatusCode && said["start"] is JsonArray ? said : throw new InvalidDataException((string?)said["error"] ?? Speech.Text("terminal.no-answer"));
    }

    /// <summary>A chat must not think that it was started from inside another chat, or that it runs in the terminal from which this program was started.</summary>
    private static readonly string[] Foreign = ["CLAUDE", "TERM_PROGRAM", "VSCODE_", "ELECTRON_", "WT_"];

    internal static Dictionary<string, string> Clean(JsonObject added, Action<IDictionary<string, string?>>? dress = null)
    {
        var all = new Dictionary<string, string?>(StringComparer.OrdinalIgnoreCase);
        foreach (DictionaryEntry pair in Environment.GetEnvironmentVariables())
            if ((string)pair.Key is var name && !Foreign.Any(start => name.StartsWith(start, StringComparison.OrdinalIgnoreCase))
                && (!name.StartsWith("CODEX_", StringComparison.OrdinalIgnoreCase) || name.Equals("CODEX_HOME", StringComparison.OrdinalIgnoreCase))) all[name] = (string?)pair.Value ?? "";
        all["COLORTERM"] = "truecolor";
        dress?.Invoke(all);
        foreach (var (name, value) in added) all[name] = (string?)value ?? "";
        return all.ToDictionary(one => one.Key, one => one.Value ?? "", StringComparer.OrdinalIgnoreCase);
    }

    /// <summary>The pages hear which chats have a terminal that is kept and which of them have fallen.</summary>
    private async Task Tell()
    {
        if (asking || over) return;
        asking = true;
        try
        {
            var all = new JsonArray();
            foreach (var kept in made == null ? await Task.Run(keepers.All) : [])
                all.Add(new JsonObject { ["key"] = kept.Key, ["code"] = kept.Code });
            foreach (var (key, code) in fallen.Where(one => !all.Any(kept => (string?)kept!["key"] == one.Key)).ToArray()) all.Add(new JsonObject { ["key"] = key, ["code"] = code });
            var said = new JsonObject { ["term"] = "all", ["all"] = all }.ToJsonString();
            if (said == known) return;
            known = said;
            foreach (var page in pages) page.Post(said);
        }
        finally { asking = false; }
    }

    public void Dispose()
    {
        over = true;
        watch.Stop();
        foreach (var look in looks.Values) look.Dispose();
        looks.Clear();
        http.Dispose();
    }

    /// <summary>
    /// One page looking at one terminal. What the program says comes in small pieces from another thread and goes to the page in large ones.
    /// The page tells how much it has drawn, and a program that is far ahead of it waits, as in VS Code.
    /// </summary>
    private sealed class Look(PageView page, string key) : IDisposable
    {
        private const int High = 100_000, Low = 5_000; // Bytes that are not drawn yet: the reading stops at the first and goes on at the second.
        private readonly List<(byte Kind, MemoryStream Body)> waits = [];
        private int undrawn;
        private bool sent, gone, over;

        internal PageView Page => page;
        internal string Key => key;
        internal bool Alive => !gone;
        internal ITerminal? Terminal { get; private set; }

        /// <returns>False when there is nothing to look at any more.</returns>
        internal bool Take(ITerminal terminal)
        {
            if (gone) terminal.Dispose();
            else Terminal = terminal;
            if (terminal is not Keepers.Kin) lock (waits) waits.Insert(0, (Wire.Live, new())); // It has no past.
            return !gone && !over; // It may have ended already.
        }

        internal void Hear(byte kind, byte[] body)
        {
            lock (waits)
            {
                if (gone) return;
                if (kind != Wire.Said || waits is [] or [.., { Kind: not Wire.Said }]) waits.Add((kind, new()));
                waits[^1].Body.Write(body);
                if (!sent) page.Dispatcher.BeginInvoke(DispatcherPriority.Background, Pass);
                sent = true;
                if (kind != Wire.Said || (undrawn += body.Length) <= High || page.Dispatcher.CheckAccess()) return;
                while (!gone && undrawn > Low) Monitor.Wait(waits);
            }
        }

        internal void Drawn(int bytes)
        {
            lock (waits)
            {
                undrawn = Math.Max(0, undrawn - bytes);
                if (undrawn <= Low) Monitor.PulseAll(waits);
            }
        }

        private void Pass()
        {
            if (Terminal == null && !gone && !over) return; // The first question of the program would find nobody to pass the answer to.
            (byte Kind, MemoryStream Body)[] all;
            lock (waits)
            {
                (all, sent) = ([.. waits], false);
                waits.Clear();
            }
            foreach (var (kind, body) in all)
            {
                if (gone) return;
                if (kind == Wire.Said) page.Post($"{{\"term\":\"said\",\"key\":\"{key}\",\"data\":\"{Convert.ToBase64String(body.GetBuffer(), 0, (int)body.Length)}\"}}");
                else if (kind == Wire.Live) page.Post($"{{\"term\":\"live\",\"key\":\"{key}\"}}");
                else if (kind == Wire.Sized && Wire.Size(body.ToArray()) is var (cols, rows)) page.Post($"{{\"term\":\"sized\",\"key\":\"{key}\",\"cols\":{cols},\"rows\":{rows}}}");
            }
        }

        internal void Tell(string state, int? code = null, string? why = null)
        {
            over = state != "works";
            if (over) Pass(); // The last words come before the end.
            if (!gone) page.Post(new JsonObject { ["term"] = "state", ["key"] = key, ["state"] = state, ["code"] = code, ["why"] = why, ["windows"] = Environment.OSVersion.Version.Build }.ToJsonString());
            if (!over) Pass();
        }

        public void Dispose()
        {
            lock (waits)
            {
                gone = true;
                Monitor.PulseAll(waits);
            }
            Terminal?.Dispose();
            Terminal = null;
        }
    }
}
