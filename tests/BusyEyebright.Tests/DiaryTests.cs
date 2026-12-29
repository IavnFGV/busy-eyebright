using System.Diagnostics;
using System.IO;
using System.Text.Json;
using BusyGarden.Support;
using Xunit;

namespace BusyEyebright.Tests;

/// <summary>A failure can be repeated from the journal, and there is nothing of the person in it.</summary>
public sealed class DiaryTests : IDisposable
{
    private readonly (string Path, string Usual) before = (AppFolder.Path, AppFolder.Usual);

    public DiaryTests() => AppFolder.Path = AppFolder.Usual = Path.Combine(before.Path, Guid.NewGuid().ToString("N"));
    public void Dispose() => (AppFolder.Path, AppFolder.Usual) = before;

    private static JsonElement[] Lines(string? folder = null) =>
        [.. File.ReadAllLines(Path.Combine(folder ?? AppFolder.Path, "events.jsonl")).Select(line => JsonDocument.Parse(line).RootElement)];
    private static string Operation(JsonElement line) => line.GetProperty("operation").GetString()!;
    private static JsonElement Field(JsonElement line, string name) => line.GetProperty("attributes").GetProperty(name);

    [Fact]
    public void RunIsSeenFromStartToExit()
    {
        var diary = new Diary(Services.About(), "usual");
        diary.Start("windows");
        diary.Changed("state", ("theme", "Dark"));
        diary.Changed("state", ("theme", "Dark"));
        diary.Changed("state", ("theme", "Light"));
        try { throw new IOException(@"D:\papers\secret.txt"); }
        catch (IOException error) { diary.Failed("page", error); }
        diary.Ready();
        diary.Exit("person");
        diary.Exit("other");
        var lines = Lines();
        Assert.Equal(["start", "state", "state", "page", "ready", "exit"], lines.Select(Operation));
        Assert.Single(lines.Select(line => Field(line, "run").GetString()).Distinct());
        Assert.Equal(("windows", "usual"), (Field(lines[0], "by").GetString(), Field(lines[0], "mode").GetString()));
        Assert.Contains("RunIsSeenFromStartToExit", lines[3].GetRawText());
        Assert.Equal("person", Field(lines[^1], "why").GetString());
        Assert.DoesNotContain("secret", File.ReadAllText(AppFolder.Of("events.jsonl")));
    }

    [Fact]
    public void HungCopyIsNamed()
    {
        new Diary(Services.About(), "usual").Hung();
        var line = Assert.Single(Lines());
        Assert.Equal(("start", "failed", "NotResponding", "rescue"), (Operation(line), line.GetProperty("status").GetString(), line.GetProperty("error").GetProperty("type").GetString(), Field(line, "mode").GetString()));
    }

    /// <summary>The board asks every few seconds: only news is written, or the journal would forget yesterday.</summary>
    [Fact]
    public void FrequentQuestionIsWrittenWhenSomethingIsNew()
    {
        var diary = new Diary(Services.About(), "usual");
        void Ask(string? problem, long took, int account = 0) =>
            diary.Board(JsonSerializer.Serialize(new { did = "limits", problem, ms = took, often = true, service = "codex", account }));
        foreach (var took in new long[] { 300, 900, 1500, 9000, 8000 }) Ask(null, took);
        Ask("TimeoutError", 20000);
        Ask("TimeoutError", 20000);
        Ask(null, 300);
        Ask(null, 300, account: 1);
        Assert.Equal([300, 9000, 20000, 300, 300], Lines().Select(line => Field(line, "ms").GetInt32()));
        for (var i = 0; i < 100; i++) Ask(i % 2 == 0 ? "TimeoutError" : null, 1);
        Assert.InRange(Lines().Length, 6, 30);
    }

    /// <summary>The board has the names of the chats. Whatever it says, only short words of the code get into the journal.</summary>
    [Fact]
    public void NothingOfAChatGetsIntoTheJournal()
    {
        var diary = new Diary(Services.About(), "usual");
        diary.Board("""{"did": "chat_open", "problem": "board.no_folder", "ms": 12, "agent": "claude", "linux": false, "title": "Секретный чат", "folder": "D:\\papers\\secret", "mail": "anna@example.com", "many": ["secret"], "deep": {"a": "secret"}, "nothing": null}""");
        foreach (var bad in new[] { "", "secret", "[1]", "\"secret\"", "{\"did\": \"secret words\"}", "{\"did\": 5}", "{\"ms\": 5}", "{\"did\": \"x\", \"ms\": \"secret\"" }) diary.Board(bad);
        var line = Assert.Single(Lines());
        Assert.Equal(["run", "mode", "agent", "linux", "ms"], line.GetProperty("attributes").EnumerateObject().Select(field => field.Name));
        Assert.Equal(("board_chat_open", "board.no_folder"), (Operation(line), line.GetProperty("error").GetProperty("type").GetString()));
        var text = File.ReadAllText(AppFolder.Of("events.jsonl"));
        foreach (var word in new[] { "secret", "anna", "papers", "екретн", "u0421" }) Assert.DoesNotContain(word, text);
    }

    /// <summary>A chat open in a terminal is no error of the program: a report must not count it (#114, #115).</summary>
    [Fact]
    public void OrdinaryRefusalIsNotAFailure()
    {
        new Diary(Services.About(), "usual").Board("""{"did": "chat_start", "problem": null, "ms": 12, "refused": "board.not_agreed", "why": "late"}""");
        var line = Assert.Single(Lines());
        Assert.Equal(("succeeded", "board.not_agreed", "late"), (line.GetProperty("status").GetString(), Field(line, "refused").GetString(), Field(line, "why").GetString()));
        Assert.False(line.TryGetProperty("error", out var error) && error.ValueKind != JsonValueKind.Null);
    }

    /// <summary>The stand plays GitHub with a delay, and the journal has the outcome and the time.</summary>
    [Theory]
    [InlineData("none", UpdateState.NoReleases, null)]
    [InlineData("new", UpdateState.Available, null)]
    [InlineData("fails", UpdateState.Failed, "ConnectionError")]
    public async Task StandPlaysGitHub(string updates, UpdateState state, string? problem)
    {
        var diary = new Diary(Services.About(), "stand");
        using var services = new Services(diary, true, () => true, new Stand { Updates = updates, UpdatesMs = 300 });
        await services.Checker.CheckAsync();
        await services.Checker.CheckAsync();
        Assert.Equal(state, services.Checker.State);
        Assert.False(services.Feedback.CanSend);
        var line = Assert.Single(Lines());
        Assert.Equal(("update_check", "stand"), (Operation(line), Field(line, "mode").GetString()));
        Assert.InRange(Field(line, "ms").GetInt32(), 250, 30_000);
        Assert.Equal(problem, line.TryGetProperty("error", out var error) ? error.GetProperty("type").GetString() : null);
    }

    /// <summary>The board of a stand must not see the person: neither the home nor the real claude.</summary>
    [Fact]
    public void StandHasItsOwnHome()
    {
        File.WriteAllText(Path.Combine(Directory.CreateDirectory(AppFolder.Path).FullName, "stand.json"), """{ "updates": "new", "updates_ms": 5, "window": true, "video_card": false }""");
        var stand = Stand.Read(AppFolder.Path);
        Assert.Equal(("new", 5, true, false), (stand.Updates, stand.UpdatesMs, stand.Window, stand.VideoCard));
        var start = stand.Dress(new ProcessStartInfo("board.exe"));
        Assert.All(new[] { "USERPROFILE", "HOME", "LOCALAPPDATA" }, name => Assert.StartsWith(AppFolder.Path, start.Environment[name]));
        Assert.Equal([Path.Combine(AppFolder.Path, "programs"), Environment.SystemDirectory], start.Environment["PATH"]!.Split(';'));
        Assert.Contains("--stand", start.ArgumentList);
        // Only when it is told so, the real home and programs.
        var real = new Stand { Real = true }.Dress(new ProcessStartInfo("board.exe"));
        Assert.Equal((Environment.GetEnvironmentVariable("PATH"), 0), (real.Environment["PATH"], real.ArgumentList.Count));
        Assert.Equal(Stand.NameOf(AppFolder.Path), Stand.NameOf(AppFolder.Path.ToUpperInvariant() + "\\"));
        Assert.NotEqual(Stand.NameOf(AppFolder.Path), Stand.NameOf(AppFolder.Path + "1"));
    }

    /// <summary>A report from --demo has the lines of the usual program, and every line of the trial is marked.</summary>
    [Fact]
    public void ReportOfATrialTellsAboutTheUsualProgram()
    {
        new Diary(Services.About(), "usual").Start("person");
        AppFolder.Path = AppFolder.Of("demo");
        var diary = new Diary(Services.About(), "demo");
        diary.Start("person");
        diary.Journal.Add(new JournalEvent("x", "succeeded", "update_verify")); // As Busy Garden writes it.
        using var services = new Services(diary, true, () => true);
        services.Gather();
        Assert.Equal(["usual", "demo", "demo"], Lines(AppFolder.Of("report")).Select(line => Field(line, "mode").GetString()));
        var report = Feedback.Describe(services.Feedback.Build(true, "words", null));
        Assert.Contains("\"mode\":\"usual\"", report);
        Assert.Contains("\"mode\":\"demo\"", report);
    }

    [Fact]
    public void SourceOfSettingsIsKnown()
    {
        Assert.Equal("first", AppSettings.Load().Source);
        Assert.True(new AppSettings().WatchLimits);
        new AppSettings { WatchLimits = false }.Save();
        Assert.False(AppSettings.Load().WatchLimits);
        Assert.Equal("kept", AppSettings.Load().Source);
        File.WriteAllText(AppFolder.Of("settings.json"), "{ broken");
        Assert.Equal("broken", AppSettings.Load().Source);
    }

    [Fact]
    public void ScreensHaveOnlyNumbers() => Assert.Matches(@"^(\d+x\d+@\d+(, )?)*$", Place.Screens());
}
