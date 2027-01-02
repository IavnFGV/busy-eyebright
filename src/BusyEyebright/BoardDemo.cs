using System.IO;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace BusyEyebright;

/// <summary>A board inside the program for --demo and --shot. All the chats are made up: it has no way to the logs of the user, and its buttons do nothing.</summary>
internal sealed class BoardDemo : IBoardRun
{
    private const string Stub = "<!DOCTYPE html><meta charset=utf-8><title>Demo</title><body>Demo";
    private readonly TcpListener listener = new(IPAddress.Loopback, 0);
    private readonly TaskCompletionSource ended = new();
    private readonly string pages;
    private readonly Func<bool> russian;

    /// <param name="pages">The folder with the page of the board.</param>
    internal BoardDemo(string pages, Func<bool> russian)
    {
        (this.pages, this.russian) = (pages, russian);
        listener.Start();
        Address = Task.FromResult<Uri?>(new Uri($"http://127.0.0.1:{((IPEndPoint)listener.LocalEndpoint).Port}/"));
        _ = Task.Run(Listen);
    }

    /// <summary>For pictures: nobody waits.</summary>
    internal bool Quiet { get; set; }

    /// <summary>An architect leads other chats.</summary>
    internal bool Led { get; set; }

    /// <summary>For tests: what the terminal of any chat starts.</summary>
    internal string[]? Starts { get; set; }

    /// <summary>For tests: whether it is a look at a chat in the background.</summary>
    internal bool Attach { get; set; }

    /// <summary>For tests: the chats come this much later than the page.</summary>
    internal TimeSpan Slow { get; set; }

    /// <summary>For tests: how much of the five hours of the second account is spent.</summary>
    internal int Spent { get; set; } = 30;

    /// <summary>The limits whose tick is off.</summary>
    private HashSet<string> Unshown { get; } = [];

    public Task<Uri?> Address { get; }
    public Task Ended => ended.Task;

    public void Dispose()
    {
        listener.Stop();
        ended.TrySetResult();
    }

    private async Task Listen()
    {
        while (!ended.Task.IsCompleted)
            try
            {
                var client = await listener.AcceptTcpClientAsync();
                _ = Task.Run(() => Serve(client));
            }
            catch (SocketException) { } // The page was closed before its request was taken: the others are still waiting.
            catch (Exception error) when (error is ObjectDisposedException or InvalidOperationException) { return; }
    }

    private async Task Serve(TcpClient client)
    {
        using (client)
            try
            {
                client.ReceiveTimeout = 5000;
                var stream = client.GetStream();
                using var reader = new StreamReader(stream, Encoding.ASCII, false, 4096, leaveOpen: true);
                var ask = (await reader.ReadLineAsync() ?? "").Split(' ');
                var left = 0L;
                while (await reader.ReadLineAsync() is { Length: > 0 } line)
                    if (line.StartsWith("Content-Length:", StringComparison.OrdinalIgnoreCase)) _ = long.TryParse(line[15..], out left);
                // Windows drops the answer when a connection closes with unread data, such as an attached picture.
                var given = "";
                for (var part = new char[4096]; left > 0;)
                    if (await reader.ReadAsync(part.AsMemory(0, (int)Math.Min(left, part.Length))) is > 0 and var got)
                    {
                        left -= got;
                        if (given.Length < 4096) given += new string(part, 0, got);
                    }
                    else break;
                if (ask.Length < 2) return;
                if (ask[1].StartsWith("/api/shown") && JsonNode.Parse(given) is { } tick)
                    if ((bool)tick["on"]!) Unshown.Remove((string)tick["key"]!); else Unshown.Add((string)tick["key"]!);
                if (ask[1].StartsWith("/api/start") || ask[1].StartsWith("/api/run")) Begin(JsonNode.Parse(given)!);
                if (ask[1].StartsWith("/api/board") && Slow > TimeSpan.Zero) await Task.Delay(Slow);
                var (kind, body) = Answer(ask[1].Split('?')[0], ask[1]);
                await stream.WriteAsync(Encoding.ASCII.GetBytes($"HTTP/1.1 {(body == null ? "404 Not Found" : "200 OK")}\r\nContent-Type: {kind}\r\nContent-Length: {body?.Length ?? 0}\r\nCache-Control: no-store\r\nContent-Security-Policy: default-src 'self' 'unsafe-inline'; img-src data: blob:; frame-ancestors 'none'\r\nConnection: close\r\n\r\n"));
                if (body != null) await stream.WriteAsync(body);
            }
            catch (Exception error) when (error is IOException or SocketException or ObjectDisposedException) { }
    }

    private (string Kind, byte[]? Body) Answer(string path, string address)
    {
        const string json = "application/json; charset=utf-8";
        byte[]? File(string name) => Path.Combine(pages, name) is var file && System.IO.File.Exists(file) ? System.IO.File.ReadAllBytes(file) : null;
        // The real board puts the texts into its page too.
        byte[]? Page() => File("page.html") is { } page && File("texts.json") is { } texts ? Encoding.UTF8.GetBytes(Encoding.UTF8.GetString(page).Replace("\"%TEXTS%\"", JsonNode.Parse(texts)!.ToJsonString())) : null;
        byte[] Bytes(JsonNode node) => Encoding.UTF8.GetBytes(node.ToJsonString());
        return path switch
        {
            "/" => ("text/html; charset=utf-8", Page() ?? Encoding.UTF8.GetBytes(Stub)),
            "/Onest.ttf" => ("font/ttf", File("Onest.ttf")),
            "/xterm.css" => ("text/css; charset=utf-8", File("xterm.css")),
            "/markdown.js" or "/birth.js" or "/architects.js" or "/terminal.js" or "/xterm.js" => ("text/javascript; charset=utf-8", File(path[1..])),
            "/api/board" => (json, Bytes(Chats())),
            "/api/state" => (json, Bytes(State())),
            "/api/feed" => (json, Bytes(Feed(address))),
            "/api/choices" => (json, Bytes(Choices())),
            "/api/projects" => (json, Bytes(Projects())),
            "/api/handover" => (json, Bytes(new JsonObject { ["text"] = (string)Read()["handover"]! })),
            "/api/limits" => (json, Bytes(new JsonObject
            {
                ["ok"] = true, ["cost"] = new JsonObject
                {
                    ["claude"] = new JsonObject { ["starts"] = 42, ["kb"] = 1176, ["cpu"] = 31.5, ["peak"] = 214_000_000, ["read"] = 88_000_000, ["written"] = 2_100_000 },
                    ["codex"] = new JsonObject { ["starts"] = 2, ["kb"] = 552, ["cpu"] = 1.9, ["peak"] = 96_000_000, ["read"] = 37_000_000, ["written"] = 400_000 },
                    ["board"] = new JsonObject { ["cpu"] = 64.2, ["peak"] = 71_000_000, ["read"] = 24_000_000, ["written"] = 9_000_000 },
                },
            })),
            "/api/spending" => (json, Bytes(Spending())),
            "/api/attach" => (json, Bytes(new JsonObject { ["ok"] = true, ["file"] = "demo" })),
            "/api/reply" => (json, Bytes(new JsonObject { ["ok"] = true, ["state"] = "came" })),
            "/api/terminal" when Starts != null => (json, Bytes(new JsonObject { ["start"] = new JsonArray([.. Starts.Select(word => (JsonNode)word)]), ["folder"] = null, ["environment"] = new JsonObject(), ["attach"] = Attach })),
            "/api/start" or "/api/run" => (json, Bytes(new JsonObject { ["session"] = $"demo-born-{born.Count}" })),
            _ when path.StartsWith("/api/") => (json, Bytes(new JsonObject { ["ok"] = true })),
            _ => ("text/plain", null),
        };
    }

    private JsonObject Read()
    {
        using var stream = typeof(BoardDemo).Assembly.GetManifestResourceStream($"demo/{(russian() ? "ru" : "en")}.json")!;
        return JsonNode.Parse(stream)!.AsObject();
    }

    private const double Unseen = 150; // The last two lines of a conversation are new to the user.

    private static double Now => DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() / 1000.0;

    private static bool Waits(JsonNode card) => (string?)card["col"] is "ask" or "stuck";

    private JsonObject State() => new()
    {
        ["ready"] = true,
        ["waits"] = new JsonArray([.. Read()["cards"]!.AsArray().Where(card => !Quiet && Waits(card!)).OrderByDescending(card => (double)card!["ago"]!).Select(card => (JsonNode)new JsonObject
        {
            ["id"] = (string)card!["id"]!, ["at"] = Now - (double)card["ago"]!, ["why"] = (string)card["col"]!, ["project"] = (string)card["project"]!, ["title"] = (string)card["title"]!,
        })]),
    };

    /// <summary>A chat begun in the made-up board: its agent answers in a few seconds, and every second one does not start, so that both ends can be seen.</summary>
    private void Begin(JsonNode asked)
    {
        var plan = (string?)asked["id"];
        var task = plan == null ? asked : Planned(Now).Single(each => (string)each!["id"]! == plan)!;
        lock (born) born.Add((plan, Now, (string)task["text"]!, Path.GetFileName((string?)task["folder"] ?? "demo"), (string?)task["account"], (string?)task["agent"] ?? "claude"));
    }

    private readonly List<(string? Plan, double At, string Text, string Project, string? Account, string Agent)> born = [];
    private const double Thinks = 6;

    private IEnumerable<JsonObject> Born()
    {
        lock (born)
            return [.. born.Select((chat, i) =>
            {
                var (ago, fails) = (Now - chat.At, i % 2 == 1);
                var begins = ago < Thinks;
                return new JsonObject
                {
                    ["id"] = $"demo-born-{i + 1}", ["project"] = chat.Project, ["title"] = chat.Text, ["account"] = chat.Account?.Split('@')[0], ["agent"] = chat.Agent, ["ago"] = ago, ["opens"] = begins && chat.Agent != "claude" ? "here" : null, ["cost"] = 0, ["begins"] = begins,
                    ["col"] = begins || !fails ? "now" : "stuck",
                    ["note"] = begins ? russian() ? "Начинает" : "Starting" : fails ? russian() ? "Нет связи с агентом" : "No connection to the agent" : russian() ? "Читает задачу" : "Reading the task",
                };
            })];
    }

    private JsonObject Chats()
    {
        var (all, now, days) = (Read(), Now, new JsonObject());
        foreach (var chat in Born()) all["cards"]!.AsArray().Add(chat);
        if (Led) Lead(all);
        var cards = new JsonArray();
        foreach (var made in all["cards"]!.AsArray())
        {
            if (Quiet && Waits(made!)) continue;
            var card = made!.DeepClone().AsObject();
            var (ago, cost, project, codex) = ((double)card["ago"]!, (double)card["cost"]!, (string)card["project"]!, (string)card["agent"]! == "codex");
            card.Remove("ago");
            card.Remove("cost");
            foreach (var (key, value) in new (string, JsonNode?)[]
            {
                ("at", now - ago), ("user", now - ago - 600), ("spent", new JsonArray(cost, (long)(cost * 900_000))), ("session", (string)card["id"]!), ("place", "Windows"), ("live", (string)card["col"]! == "now"), ("job", (string)card["col"]! == "now" && !codex ? "demo" : null), ("reply", new JsonObject { ["how"] = (string)card["col"]! switch { "now" => "busy", "ask" => "wait", "stuck" => "limit", _ => "closed" } }),
                ("app", "cli"), ("model", codex ? "gpt-demo" : "claude-demo"), ("skills", new JsonArray()), ("cwd", @"C:\demo"), ("email", card["account"] == null ? null : (string)card["account"]! + "@example.com"),
            }) card[key] = value;
            var fresh = (bool?)card["fresh"] == true;
            (card["fresh"], card["works"], card["ended"], card["seen"]) = (fresh, (string)card["col"]! == "now", (string)card["col"]! is "ok" or "hand" or "later", fresh ? now - Unseen : now);
            card["notes"] ??= new JsonArray();
            foreach (var note in card["notes"]!.AsArray())
            {
                note!["at"] = now - (double)note["ago"]!;
                note.AsObject().Remove("ago");
            }
            if (card["watch"] is { } watch) watch["at"] = now - (double)watch["ago"]!;
            foreach (var helper in card["helpers"]?.AsArray() ?? [])
            {
                var began = now - (double)helper!["ago"]!;
                (helper["began"], helper["last"]) = (began, began + (double)helper["long"]!);
            }
            cards.Add(card);
            if (!days.ContainsKey(project)) days[project] = new JsonArray();
            foreach (var (from, to) in new[] { (ago + 5000, ago), (ago + 30000, ago + 21000) }) days[project]!.AsArray().Add(new JsonArray(now - from, now - to));
        }
        var builds = new JsonArray();
        foreach (var made in all["builds"]!.AsArray())
        {
            var (build, card, over) = (made!.DeepClone().AsObject(), cards.FirstOrDefault(card => (string)card!["id"]! == (string)made["session"]!), (string)made["kind"]! != "goes");
            if (card == null) continue;
            foreach (var (key, value) in new (string, JsonNode?)[]
            {
                ("id", "build-" + (string)made["session"]!), ("shown", (string)card["project"]!), ("why", null), ("failed", new JsonArray()), ("fails", 0), ("url", "https://github.com/"), ("at", now - (over ? 1500 : 240)), ("ended", over ? now - 900 : null),
            }) build[key] = value;
            builds.Add(build);
            card["build"] = build.DeepClone();
        }
        return new() { ["builds"] = new JsonObject { ["folded"] = false, ["rows"] = builds }, ["ready"] = true, ["now"] = now, ["awake"] = true, ["limits"] = Limits(now), ["planned"] = Planned(now), ["left"] = Left(now), ["leads"] = Led ? Leads(now) : new JsonArray(), ["unwanted"] = new JsonArray(), ["cards"] = cards, ["skills"] = new JsonArray(), ["days"] = days };
    }

    /// <summary>A task that waits for its start.</summary>
    private JsonArray Planned(double now) => new([.. Read()["planned"]!.AsArray().Select((made, i) =>
    {
        var (task, account) = (made!.DeepClone().AsObject(), (string?)made["account"]);
        foreach (var (key, value) in new (string, JsonNode?)[]
        {
            ("id", $"demo-plan-{i}"), ("at", now - 7200), ("place", "Windows"), ("folder", @"C:\demo\" + (string)made["project"]!), ("title", (string)made["text"]!), ("copy", false), ("email", account == null ? null : account + "@example.com"),
        }) task[key] = value;
        return (JsonNode)task;
    }).Where(task => born.All(chat => chat.Plan != (string)task["id"]!))]);

    /// <summary>The cards of the architect and of its chats, as the service names them.</summary>
    private void Lead(JsonObject all)
    {
        var lead = all["lead"]!;
        foreach (var (session, title, note, doing) in lead["jobs"]!.AsArray().Where(job => job!["session"] != null).Select(job => ((string)job!["session"]!, (string)job["title"]!, russian() ? "Работает" : "Working", job["doing"]))
                     .Append((Architect, (string)lead["title"]!, russian() ? "Раздал дела и ждёт помощников" : "Has handed out the tasks", null)))
        {
            var card = all["cards"]!.AsArray().First(made => (string)made!["id"]! == session)!.AsObject();
            foreach (var old in new[] { "notes", "watch", "helpers", "fresh" }) card.Remove(old);
            card["doing"] = doing?.DeepClone();
            (card["project"], card["title"], card["note"], card["col"], card["ago"]) = ((string)lead["project"]!, title, note, "now", 15.0);
        }
    }

    private const string Architect = "demo-5";

    /// <summary>An architect of Codex with the chats it has begun.</summary>
    private JsonArray Leads(double now)
    {
        var lead = Read()["lead"]!.DeepClone().AsObject();
        foreach (var (key, value) in new (string, JsonNode?)[]
        {
            ("id", "demo-lead"), ("at", now - 2400), ("place", "Windows"), ("folder", @"C:\demo\" + (string)lead["project"]!), ("agent", "codex"), ("account", null), ("model", "gpt-6.3-astra"), ("session", Architect), ("may", new JsonArray()), ("split", false), ("put", 0),
        }) lead[key] = value;
        foreach (var (job, i) in lead["jobs"]!.AsArray().Select((job, i) => (job!.AsObject(), i)))
            (job["id"], job["at"]) = ($"{i + 1}", now - 420 * (i + 1));
        return new(lead);
    }

    /// <summary>What agents have left to do.</summary>
    private JsonArray Left(double now) => new([.. Read()["left"]!.AsArray().Select((made, i) =>
    {
        var piece = made!.DeepClone().AsObject();
        foreach (var (key, value) in new (string, JsonNode?)[]
        {
            ("id", $"demo-left-{i}"), ("at", now - 3600 * (1 + 5 * i * i)), ("wait", (bool?)made["wait"] == true), ("planned", (bool?)made["planned"] == true ? now : null), ("chat", false),
            ("email", made["account"] == null ? null : (string)made["account"]! + "@example.com"),
        }) piece[key] = value;
        return (JsonNode)piece;
    })]);

    /// <summary>What is said and done in a made-up chat. All of it comes at once, and there is never anything new.</summary>
    private JsonObject Feed(string address)
    {
        var lines = Read()["feeds"]!.AsObject().FirstOrDefault(feed => $"{address}&".Contains($"session={feed.Key}&")).Value?.AsArray();
        if (address.Contains("after=")) lines = null;
        var (at, talk) = (Now - 60 * ((lines?.Count ?? 0) + 1), new[] { "me", "say", "ask", "stop" });
        return new()
        {
            ["items"] = new JsonArray([.. (lines ?? []).Select(line => ((string)line![0]!, (string)line[1]!)).Select(line => (JsonNode)new JsonObject
            {
                ["kind"] = talk.Contains(line.Item1) ? line.Item1 : "did", ["at"] = at += 60, ["what"] = talk.Contains(line.Item1) ? line.Item2 : new JsonArray(line.Item1, line.Item2),
            })]),
            ["start"] = address.Contains("after=") ? 1 : 0, ["end"] = 1, ["older"] = false,
        };
    }

    /// <summary>Where a new task may be started. Pressing the button starts nothing here.</summary>
    private JsonArray Choices() => new(new JsonObject
    {
        ["place"] = "Windows", ["accounts"] = new JsonArray("anna@example.com", "studio@example.com"), ["agents"] = new JsonArray("claude", "codex", "antigravity"),
        ["models"] = new JsonObject
        {
            ["claude"] = Named(("opus", "Opus"), ("sonnet", "Sonnet"), ("haiku", "Haiku")), ["codex"] = Named(("gpt-6.3-astra", "Astra 6.3"), ("gpt-6.2-sol", "Sol 6.2"), ("gpt-6-luna", "Luna 6")),
            ["antigravity"] = Named(("gemini-4-carbon-high", "Gemini Carbon")),
        },
        // The first project lies in two folders.
        ["projects"] = new JsonArray([.. Read()["projects"]!.AsArray().SelectMany((name, i) => i == 0 ? new[] { (string)name!, (string)name! + " 2" } : [(string)name!], (name, folder) => (JsonNode)new JsonObject
        {
            ["folder"] = @"C:\demo\" + folder, ["project"] = (string)name!, ["key"] = (string)name!, ["git"] = true, ["linked"] = folder != (string)name!,
        })]),
    }, Asleep());

    private static JsonArray Named(params (string, string)[] models) => new([.. models.Select(model => (JsonNode)new JsonArray(model.Item1, model.Item2))]);

    /// <summary>A Linux that does not run.</summary>
    private static JsonObject Asleep() => new() { ["place"] = "Ubuntu", ["linux"] = true, ["asleep"] = true, ["projects"] = new JsonArray(), ["accounts"] = new JsonArray(), ["agents"] = new JsonArray(), ["models"] = new JsonObject() };

    /// <summary>The same projects for their own tab: who has worked there and the last chats.</summary>
    private JsonObject Projects()
    {
        var (now, place, cards) = (Now, Choices()[0]!.AsObject(), Read()["cards"]!.AsArray());
        string? Mail(JsonNode? account) => account == null ? null : (string)account! + "@example.com";
        var all = place["projects"]!.AsArray().GroupBy(folder => (string)folder!["key"]!).Select(folders =>
        {
            var chats = cards.Where(card => (string)card!["project"]! == folders.Key).OrderBy(card => (double)card!["ago"]!).ToArray();
            var been = chats.GroupBy(card => ((string)card!["agent"]!, Mail(card["account"]))).ToArray();
            return (JsonNode)new JsonObject
            {
                ["key"] = folders.Key, ["name"] = folders.Key, ["hidden"] = false, ["at"] = chats.Length > 0 ? now - (double)chats[0]!["ago"]! : 0, ["works"] = chats.Any(card => (string)card!["col"]! == "now"),
                ["folders"] = new JsonArray([.. folders.Select(folder => (JsonNode)new JsonObject
                {
                    ["place"] = "Windows", ["folder"] = (string)folder!["folder"]!, ["gone"] = false, ["drop"] = (bool)folder["linked"]!,
                    ["asks"] = new JsonArray([.. place["accounts"]!.AsArray().Select(mail => (string)mail!).Where(mail => been.All(who => who.Key.Item2 != mail)).Select(mail => (JsonNode)mail!)]),
                })]),
                ["been"] = new JsonArray([.. been.Select(who => (JsonNode)new JsonArray(who.Key.Item1, who.Key.Item2 ?? "", who.Count() * 4 + folders.Key.Length))]),
                ["chats"] = new JsonArray([.. chats.Select(card => (JsonNode)new JsonObject
                {
                    ["session"] = (string)card!["id"]!, ["title"] = (string)card["title"]!, ["agent"] = (string)card["agent"]!, ["account"] = (string?)card["account"], ["email"] = Mail(card["account"]),
                    ["place"] = "Windows", ["cwd"] = (string)folders.First()!["folder"]!, ["at"] = now - (double)card["ago"]!, ["col"] = (string)card["col"]!,
                })]),
            };
        });
        return new()
        {
            ["places"] = new JsonArray(new JsonObject { ["place"] = "Windows", ["accounts"] = place["accounts"]!.DeepClone(), ["agents"] = place["agents"]!.DeepClone() }, Asleep()),
            ["projects"] = new JsonArray([.. all.OrderByDescending(project => (bool)project["works"]!).ThenByDescending(project => (double)project["at"]!)]),
        };
    }

    /// <summary>What is left: one is almost used up, one is measured long ago.</summary>
    private JsonArray Limits(double now)
    {
        return new(One("codex", null, null, 40, 38, 9000, 21, 300000), One("claude", "anna", null, 60, 94, 4000, 45, 200000),
            One("claude", "studio", null, 60, Spent, 12000, 62, 420000, russian() ? "Студия" : "Studio"), One("antigravity", null, "Gemini", 2400, 12, 15000, 8, 500000));

        JsonObject One(string service, string? account, string? group, double ago, int hours, double hoursEnd, int week, double weekEnd, string? name = null) => new()
        {
            ["service"] = service, ["account"] = account, ["email"] = account == null ? null : account + "@example.com", ["name"] = name, ["group"] = group, ["at"] = now - ago,
            ["key"] = $"{service}|{account}|{group}", ["shown"] = !Unshown.Contains($"{service}|{account}|{group}"),
            ["windows"] = new JsonArray(new JsonArray(300, hours, now + hoursEnd), new JsonArray(10080, week, now + weekEnd)),
        };
    }

    private JsonObject Spending()
    {
        var (names, today) = (Read()["projects"]!.AsArray().Select(name => (string)name!).ToArray(), DateTime.Today);
        double Cost(int project, int day) => Math.Round((5 - project) * (1.2 + Math.Sin(day * 1.7 + project)) * .9, 2);
        var totals = names.Select((_, i) => Enumerable.Range(0, 7).Sum(day => Cost(i, day))).ToArray();
        var sum = totals.Sum();
        JsonArray Rows(params (string Name, double Share)[] rows) => new([.. rows.Select(row => (JsonNode)new JsonArray(row.Name, row.Name, sum * row.Share, (long)(sum * row.Share * 900_000)))]);
        JsonArray Pairs(params string[] all) => new([.. all.Select(name => (JsonNode)new JsonArray(name, name))]);
        JsonObject Price(double once) => new() { ["Input"] = once, ["Write"] = once * 1.25, ["WriteHour"] = once * 2, ["Read"] = once / 10, ["Output"] = once * 5 };
        return new()
        {
            ["days"] = 7, ["unit"] = "day", ["now"] = Now, ["first"] = Now - 30 * 86400, ["filling"] = false, ["dollars"] = sum, ["before"] = sum * 1.1, ["tokens"] = (long)(sum * 900_000),
            ["cached"] = (long)(sum * 810_000), ["helpers"] = sum * .2, ["unpriced"] = new JsonArray(),
            ["points"] = new JsonArray([.. Enumerable.Range(0, 7).Select(day => (JsonNode)today.AddDays(day - 6).ToString("yyyy-MM-dd"))]),
            ["series"] = new JsonArray([.. names.Select((name, i) => (JsonNode)new JsonObject { ["name"] = name, ["color"] = i, ["values"] = new JsonArray([.. Enumerable.Range(0, 7).Select(day => (JsonNode)Cost(i, day))]) })]),
            ["project"] = Rows([.. names.Select((name, i) => (name, totals[i] / sum))]), ["account"] = Rows(("studio", .6), ("anna", .4)), ["model"] = Rows(("claude-demo", .85), ("gpt-demo", .15)), ["agent"] = Rows(("claude", .85), ("codex", .15)),
            ["chat"] = new JsonArray(), ["projects"] = Pairs(names), ["accounts"] = Pairs("anna", "studio"), ["agents"] = Pairs("claude", "codex"),
            ["prices"] = new JsonObject
            {
                ["checked"] = today.ToString("yyyy-MM-dd"), ["changes"] = new JsonArray(),
                ["rows"] = new JsonArray(new JsonObject { ["Model"] = "claude-demo", ["Usual"] = Price(4) }, new JsonObject { ["Model"] = "gpt-demo", ["Usual"] = Price(2) }),
            },
        };
    }
}
