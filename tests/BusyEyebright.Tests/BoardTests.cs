using System.Diagnostics;
using System.IO;
using BusyGarden.Motion;
using BusyGarden.Motion.Data;
using Xunit;

namespace BusyEyebright.Tests;

/// <summary>The life of the board process with a tiny board instead of the real one: that one would read the logs of the user.</summary>
public sealed class BoardTests : IDisposable
{
    private static readonly BoardTimes Quick = new(TimeSpan.FromMilliseconds(50), TimeSpan.FromSeconds(30), TimeSpan.FromMinutes(1), [TimeSpan.FromMilliseconds(50)]);
    private readonly string folder = Directory.CreateDirectory(Path.Combine(Path.GetTempPath(), "busy-eyebright-board-" + Guid.NewGuid().ToString("N"))).FullName;
    private readonly List<string> said = [];

    public BoardTests() => Waits();

    public void Dispose()
    {
        try { Directory.Delete(folder, true); }
        catch (IOException) { }
    }

    private ProcessStartInfo Stub(string what = "") => BoardFiles.Quiet("powershell.exe",
        ["-NoProfile", "-ExecutionPolicy", "Bypass", "-File", Path.Combine(AppContext.BaseDirectory, "stub-board.ps1"), "-Folder", folder, "-Do", what]);

    private Board Make(Func<IBoardRun> start, BoardTimes? times = null) => new(start, (what, _) => { lock (said) said.Add(what); }, (_, _) => { }, times ?? Quick);

    private void Waits(params string[] ids) => Says($$"""{"ready": true, "waits": [{{string.Join(",", ids.Select(id => $$"""{"id": "{{id}}", "at": 1}"""))}}]}""");

    private void Says(string state)
    {
        var file = Path.Combine(folder, "state.json");
        File.WriteAllText(file + ".new", state);
        for (var i = 0; ; i++)
            try { File.Move(file + ".new", file, true); return; }
            catch (Exception error) when (i < 50 && error is IOException or UnauthorizedAccessException) { Thread.Sleep(20); } // The board is reading it.
    }

    private int[] Starts
    {
        get
        {
            return [.. Written("starts.txt").Split('\n')[..^1].Select(int.Parse)];
        }
    }

    /// <summary>What the board has written so far. It may be writing right now.</summary>
    private string Written(string name)
    {
        var file = Path.Combine(folder, name);
        if (!File.Exists(file)) return "";
        using var reader = new StreamReader(new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.ReadWrite));
        return reader.ReadToEnd();
    }

    private static async Task Until(Func<bool> done, string what)
    {
        for (var i = 0; i < 600; i++)
        {
            if (done()) return;
            await Task.Delay(50);
        }
        Assert.Fail("Has not come: " + what);
    }

    [Fact]
    public void FirstReadingTellsHowFarItIs()
    {
        Assert.Equal((3, 40), Board.Read("""{"ready": false, "waits": [], "read": [3, 40]}""")?.Read);
        Assert.Null(Board.Read("""{"ready": true, "waits": []}""")!.Value.Read);
    }

    [Fact]
    public async Task ATroubleIsToldOnce()
    {
        using var board = Make(() => new ChildBoard(Stub()));
        var told = new List<Trouble>();
        board.Troubled += news => { lock (told) told.AddRange(news); };
        const string One = """{"id": "a|request|5", "why": "request", "at": 5, "project": "garden", "title": "Beds"}""", Other = """{"id": "b|git", "why": "git", "at": 5, "project": "garden", "title": "Roses"}""";
        int Count() { lock (told) return told.Count; }

        Says($$"""{"ready": true, "waits": [], "troubles": [{{One}}]}""");
        board.Start();
        await Until(() => Count() == 1, "the first trouble");
        await Task.Delay(400); // The stub does not remember what it was told, a board may not hear at once either.
        Says($$"""{"ready": true, "waits": [], "troubles": [{{One}}, {{Other}}]}""");
        await Until(() => Count() == 2, "the second one");
        Assert.Equal([new("a|request|5", "request", "garden", "Beds"), new("b|git", "git", "garden", "Roses")], told);
        await Until(() => Written("asked.txt").Contains("api/told"), "the board has heard that it was told");
    }

    private static bool Alive(int id)
    {
        try { return !Process.GetProcessById(id).HasExited; }
        catch (ArgumentException) { return false; }
    }

    [Fact]
    public async Task BoardStartsTellsWhoWaitsAndEndsWithTheProgram()
    {
        using (var board = Make(() => new ChildBoard(Stub()) { Patience = TimeSpan.FromSeconds(30) })) // A busy computer of GitHub ends the stub slowly.
        {
            var told = 0;
            board.Changed += () => Interlocked.Increment(ref told);
            board.Start();
            await Until(() => board.State is { Stage: BoardStage.Works, Reading: false }, "the board works");
            Waits("a", "b");
            await Until(() => board.State.Waits.SequenceEqual(["a", "b"]), "two wait");
            var before = told;
            await Task.Delay(400);
            Assert.Equal(before, told); // The same answer is not news.
            Waits();
            await Until(() => board.State.Waits.Count == 0, "nobody waits");
        }
        Assert.False(Alive(Assert.Single(Starts)));
        Assert.True(File.Exists(Path.Combine(folder, "ends.txt")), "It was killed and has not ended by itself");
    }

    [Fact]
    public async Task FallenBoardStartsAgain()
    {
        using var board = Make(() => new ChildBoard(Stub()));
        Waits("a");
        board.Start();
        await Until(() => board.State.Waits.Count == 1, "one waits");
        var (first, address) = (Starts[0], board.State.Address);
        Process.GetProcessById(first).Kill();
        await Until(() => Starts.Length == 2 && board.State is { Stage: BoardStage.Works, Reading: false } now && now.Address != address, "the second life");
        Assert.Equal(["a"], board.State.Waits);
        lock (said) Assert.Contains("board_fell", said);
    }

    [Fact]
    public async Task BoardThatDoesNotStartIsToldAboutAndTriesGoOn()
    {
        var what = "fall";
        var log = Path.Combine(folder, "board.log");
        using var board = Make(() => new ChildBoard(Stub(what), log));
        board.Start();
        await Until(() => board.State.Stage == BoardStage.Failed, "words about the failure");
        Assert.Empty(board.State.Waits);
        what = "";
        await Until(() => board.State.Stage == BoardStage.Works, "the board works after all");
        Assert.Contains("cannot start", File.ReadAllText(log));
    }

    [Fact]
    public async Task ButtonDoesNotWaitForThePause()
    {
        var starts = 0;
        using var board = Make(() => { starts++; throw new IOException(); }, Quick with { Pauses = [TimeSpan.FromHours(1)] });
        board.Start();
        await Until(() => starts == 1, "the first try");
        await Until(() => { board.Retry(); return starts >= 2; }, "the second try"); // The same press may already bring the third.
    }

    [Fact]
    public async Task SilentBoardIsNotWaitedForForever()
    {
        using var board = Make(() => new ChildBoard(Stub("silent")), Quick with { Start = TimeSpan.FromSeconds(3) });
        board.Start();
        await Until(() => Starts.Length >= 2, "another try");
        Assert.False(Alive(Starts[0]));
    }

    [Fact]
    public async Task MissingFilesAreToldAtOnce()
    {
        var files = BoardFiles.Find(folder); // An installed program without its parts.
        Assert.False(files.Whole);
        using var board = Make(() => new ChildBoard(files.Command("--child")));
        board.Start();
        await Until(() => board.State.Stage == BoardStage.Broken, "words about the files");
    }

    [Fact]
    public void ChildDoesNotKnowThatItsParentWasStartedFromAChat()
    {
        foreach (var file in new[] { @"python\python.exe", @"service\bin\claude-board" })
        {
            Directory.CreateDirectory(Path.GetDirectoryName(Path.Combine(folder, file))!);
            File.WriteAllText(Path.Combine(folder, file), "");
        }
        Environment.SetEnvironmentVariable("CLAUDE_TEST", "1");
        try
        {
            var start = BoardFiles.Find(folder).Command("--child", "--port", "0");
            Assert.DoesNotContain(start.Environment.Keys, name => name.StartsWith("CLAUDE", StringComparison.OrdinalIgnoreCase));
            Assert.Equal(["-B", Path.Combine(folder, @"service\bin\claude-board"), "--child", "--port", "0", "--data", AppFolder.Path], start.ArgumentList);
            Assert.True(start.CreateNoWindow);
        }
        finally { Environment.SetEnvironmentVariable("CLAUDE_TEST", null); }
    }

    [Theory]
    [InlineData("""{"port": 8771}""", 8771)]
    [InlineData("""{"port": 0}""", null)]
    [InlineData("""{"port": "8771"}""", null)]
    [InlineData("[]", null)]
    [InlineData("Доска", null)]
    [InlineData("", null)]
    public void OnlyThePortIsTakenFromTheOutput(string line, int? port) => Assert.Equal(port, ChildBoard.Port(line));

    [Theory]
    [InlineData("""{"ok": true, "moved": ["board.jsonl"], "backup": null, "problem": null}""", true, "")]
    [InlineData("""{"ok": false, "moved": [], "backup": null, "problem": "Диск полон"}""", false, "Диск полон")]
    [InlineData("""{"ok": true, "problem": "Проверьте задание"}""", true, "Проверьте задание")]
    [InlineData("предупреждение\r\n{\"ok\": true}\r\n", true, "")]
    [InlineData("", false, "")]
    [InlineData("null", false, "")]
    public void AnswerAboutOldDataIsUnderstood(string said, bool done, string problem) =>
        Assert.Equal(new Adoption.Result(done, problem), Adoption.Read(said));

    [Fact]
    public async Task OldDataAreAskedForOnce()
    {
        var path = AppFolder.Path;
        AppFolder.Path = folder;
        Assert.True(Adoption.Needed(new()));
        Assert.False(Adoption.Needed(new() { Adopted = true }));
        File.WriteAllText(AppFolder.Of("board.jsonl"), "");
        Assert.False(Adoption.Needed(new()));
        AppFolder.Path = path;
        ProcessStartInfo Say(string words) => BoardFiles.Quiet("cmd.exe", ["/d", "/c", "echo", words]);
        Assert.False((await Adoption.Run(() => Say("hello"), TimeSpan.FromSeconds(30))).Done);
        Assert.False((await Adoption.Run(() => BoardFiles.Quiet(Path.Combine(folder, "no.exe"), []), TimeSpan.FromSeconds(30))).Done);
        Assert.False((await Adoption.Run(() => BoardFiles.Quiet("ping.exe", ["-n", "30", "127.0.0.1"]), TimeSpan.FromMilliseconds(300))).Done);
    }

    [Fact]
    public void EyesOpenForThoseWhoWaitAndDozeWhenAllIsQuiet()
    {
        var eyes = new Eyes(Flower.Get("eyebright"));
        var now = 0.0;
        void Follow(params string[] waits) => eyes.Follow(waits, now += 10);
        foreach (var eye in new[] { eyes.Window, eyes.Clock }) Assert.Equal((null, true), (eye.Seen, eye.At(0).Open < 1));
        Follow("a", "b");
        Assert.Equal(["a", "b"], eyes.Clock.Waiting);
        Assert.Equal(EyePose.Calm, eyes.Clock.At(now + 9)); // Open and straight ahead.
        Assert.Equal(EyePose.Calm, eyes.Window.At(now + 9));
        var turns = 0;
        eyes.Window.Changed += () => turns++;
        Follow("a", "b");
        Assert.Equal(0, turns);
        // One is answered and another asks between two looks: the eye does not doze off.
        Follow("c");
        Assert.Equal("c", eyes.Window.Seen);
        Assert.NotEqual("дремлет", eyes.Window.State);
        Follow();
        Assert.Equal((null, "дремлет"), (eyes.Window.Seen, eyes.Window.State));
        Assert.True(eyes.Window.At(now + 9).Open < 1);
    }

    [Fact]
    public void TheHeaderThrowsAndThenShowsAgainWhoWaits()
    {
        var eyes = new Eyes(Flower.Get("eyebright"));
        var throwing = new Throwing(eyes.Window);
        var told = 0;
        throwing.Changed += () => told++;
        eyes.Follow(["a"], 0);
        var before = told;
        throwing.Throw(100);
        Assert.Equal(before + 1, told);
        Assert.Equal((1.0, 0.0, 0.0), (throwing.At(100).Open, throwing.At(100 + Throwing.Fire / 2).Open, throwing.At(100 + Throwing.Fire).Open));
        Assert.Equal((true, false), (throwing.Moving(100 + Throwing.Whole - .01), throwing.Moving(100 + Throwing.Whole + .01)));
        Assert.Equal(eyes.Window.At(110), throwing.At(110));
        eyes.Follow([], 120); // It dozes as soon as nobody waits.
        Assert.Equal((eyes.Window.At(130), true), (throwing.At(130), throwing.At(130).Open < 1));
    }

    /// <summary>A window that is closed drops its requests, also those that nobody has taken yet.</summary>
    [Fact]
    public async Task MadeUpBoardOutlivesDroppedRequests()
    {
        using var demo = new BoardDemo(AppContext.BaseDirectory, () => false);
        var address = (await demo.Address)!;
        await Parallel.ForAsync(0, 400, async (_, stop) =>
        {
            using var dropped = new System.Net.Sockets.Socket(System.Net.Sockets.SocketType.Stream, System.Net.Sockets.ProtocolType.Tcp) { LingerState = new(true, 0) };
            await dropped.ConnectAsync(address.Host, address.Port, stop);
        });
        using var client = new System.Net.Http.HttpClient { Timeout = TimeSpan.FromSeconds(5) };
        Assert.Contains("demo-1", await client.GetStringAsync(new Uri(address, "/api/board")));
    }

    [Fact]
    public async Task MadeUpBoardAnswersLikeTheRealOne()
    {
        using var demo = new BoardDemo(folder, () => false);
        using var board = Make(() => demo);
        board.Start();
        await Until(() => board.State.Waits.Count == 3, "three made-up chats wait");
        Assert.Equal(["demo-3", "demo-2", "demo-1"], board.State.Waits);
        using var http = new System.Net.Http.HttpClient();
        foreach (var path in new[] { "api/board", "api/spending", "" }) Assert.True((await http.GetAsync(new Uri(board.State.Address!, path))).IsSuccessStatusCode);
    }
}
