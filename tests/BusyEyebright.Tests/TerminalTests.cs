using System.IO;
using System.Text;
using System.Text.Json.Nodes;
using BusyEyebright;
using BusyEyebright.Keeping;
using Xunit;

namespace BusyEyebright.Tests;

public sealed class TerminalTests : IDisposable
{
    private readonly string data = Path.Combine(Path.GetTempPath(), "eyebright-terminal-" + Guid.NewGuid().ToString("N"));

    public void Dispose()
    {
        try { Directory.Delete(data, true); }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { }
    }

    /// <summary>What a terminal says, gathered until the needed word.</summary>
    private sealed class Ear
    {
        private readonly StringBuilder all = new();
        internal TaskCompletionSource<int> Ended { get; } = new(TaskCreationOptions.RunContinuationsAsynchronously);
        internal List<string> Kinds { get; } = [];

        internal void Hear(byte kind, byte[] body)
        {
            if (kind == Wire.Ended) Ended.TrySetResult(BitConverter.ToInt32(body));
            lock (all)
            {
                if (kind == Wire.Said) all.Append(Encoding.UTF8.GetString(body));
                Kinds.Add(kind == Wire.Sized ? $"{Wire.Size(body)}" : ((char)kind).ToString());
            }
        }

        internal string Text { get { lock (all) return all.ToString(); } }

        internal async Task Hears(string word, int seconds = 10)
        {
            for (var i = 0; i < seconds * 40 && !Text.Contains(word); i++) await Task.Delay(25);
            Assert.Contains(word, Text);
        }
    }

    private static Dictionary<string, string> Around => Terminals.Clean([]);
    private static async Task<int> Soon(Ear ear)
    {
        try { return await ear.Ended.Task.WaitAsync(TimeSpan.FromSeconds(20)); }
        catch (TimeoutException) { throw new TimeoutException($"No end after {ear.Text.Length} letters: …{ear.Text[Math.Max(0, ear.Text.Length - 200)..]}"); }
    }

    [Fact]
    public async Task ATerminalSpeaksHearsAndTellsHowItHasEnded()
    {
        var ear = new Ear();
        using var terminal = new Terminal("cmd.exe /q /k echo ready", null, new Dictionary<string, string>(Around) { ["WORD"] = "привет" }, 100, 30, ear.Hear);
        await ear.Hears("ready");
        terminal.Type(Encoding.UTF8.GetBytes("chcp 65001>nul & echo [%WORD%] мир\r"));
        await ear.Hears("[привет] мир");
        terminal.Size(60, 20);
        terminal.Type("mode con\r"u8.ToArray());
        await ear.Hears("60");
        terminal.Type("exit 7\r"u8.ToArray());
        Assert.Equal(7, await Soon(ear));
    }

    [Fact]
    public async Task ATerminalIsClosedWithItsProgram()
    {
        var ear = new Ear();
        var terminal = new Terminal("cmd.exe /q /k echo ready", null, Around, 80, 24, ear.Hear);
        await ear.Hears("ready");
        terminal.End();
        Assert.Equal(0, await Soon(ear)); // Windows has another code for it, but it was closed as it was asked to.
        terminal.Type([65]); // Late words of a page do no harm.
        terminal.Size(50, 50);
    }

    [Fact]
    public void AProgramThatIsNotThereIsTold() =>
        Assert.Throws<System.ComponentModel.Win32Exception>(() => new Terminal("no-such-program-at-all.exe", null, Around, 80, 24, (_, _) => { }));

    [Fact]
    public async Task TheLastWordsAreNotLost()
    {
        var ear = new Ear();
        using var terminal = new Terminal("cmd.exe /q /c for /l %i in (1,1,200) do @echo line %i", null, Around, 100, 30, ear.Hear);
        Assert.Equal(0, await Soon(ear));
        Assert.Contains("line 200", ear.Text);
    }

    [Theory]
    [InlineData("a b", "\"a b\"")]
    [InlineData("", "\"\"")]
    [InlineData("plain", "plain")]
    [InlineData("say \"hi\"", "\"say \\\"hi\\\"\"")]
    [InlineData(@"C:\with space\", @"""C:\with space\\""")]
    [InlineData(@"C:\plain\", @"C:\plain\")]
    public void ArgumentsStayWhole(string word, string line) => Assert.Equal(line, Terminal.Line([word]));

    [Fact]
    public async Task AKeptTerminalOutlivesTheWindowAndIsJoinedAgain()
    {
        var name = "busy-eyebright-keeper-test." + Guid.NewGuid().ToString("N");
        var living = new Keeper(name, _ => true, TimeSpan.FromSeconds(1)).Live();
        await new Keeper(name, _ => true, TimeSpan.FromSeconds(1)).Live().WaitAsync(TimeSpan.FromSeconds(5)); // The second keeper of the same name leaves at once.
        var (first, second) = (new Ear(), new Ear());
        var ask = new Ask("open", "chat-1", "cmd.exe /q /k echo ready", null, Around, 90, 25);
        var look = await Keepers.Look(name, ask, first.Hear);
        await first.Hears("ready");
        look!.Dispose();
        await Task.Delay(1500); // Longer than the keeper would stay without a terminal.
        Assert.False(living.IsCompleted);
        // Asked to open the same chat, it does not start it twice.
        using var again = await Keepers.Look(name, ask, second.Hear);
        await second.Hears("ready");
        for (var i = 0; i < 100 && !second.Kinds.Contains("L"); i++) await Task.Delay(25);
        Assert.Equal(("(90, 25)", "L"), (second.Kinds[0], second.Kinds.First(kind => kind is not ("O" or "(90, 25)")))); // The past in its size, then the program itself.
        again!.Type("exit 3\r"u8.ToArray());
        Assert.Equal(3, await Soon(second));
        // The end waits until somebody has heard of it.
        Assert.Equal([new Kept("chat-1", 3)], (await Keepers.Tell(name, new("list")))!.All);
        Assert.Empty((await Keepers.Tell(name, new("forget", "chat-1")))!.All);
        again.Dispose();
        await living.WaitAsync(TimeSpan.FromSeconds(10));
    }

    [Fact]
    public async Task ALongPastKeepsTheWholeScreen()
    {
        var name = "busy-eyebright-keeper-test." + Guid.NewGuid().ToString("N");
        var living = new Keeper(name, _ => true, TimeSpan.FromSeconds(1), 2000).Live();
        var (first, second) = (new Ear(), new Ear());
        // More than the keeper remembers comes after the first words, which turn on the whole screen.
        const string much = "[Console]::Write([char]27+'[?1049h');$s='x'*110;for($i=0;$i -lt 60;$i++){[Console]::WriteLine($s+$i)};[Console]::Write('done');[void][Console]::ReadLine()";
        using var look = await Keepers.Look(name, new Ask("open", "chat-1", Terminal.Line(["powershell.exe", "-NoProfile", "-Command", much]), null, Around, 120, 30), first.Hear);
        await first.Hears("done", 20);
        using var again = await Keepers.Look(name, new Ask("join", "chat-1", null, null, null, 120, 30), second.Hear);
        await second.Hears("done");
        Assert.Contains("\e[?1049h", second.Text[..200]);
        Assert.DoesNotContain("x0\r", second.Text); // The beginning is forgotten indeed.
        again!.End();
        look!.Dispose();
        await Soon(second);
        await Keepers.Tell(name, new("forget", "chat-1"));
        again.Dispose();
        await living.WaitAsync(TimeSpan.FromSeconds(10));
    }

    [Fact]
    public async Task AKeeperDoesNotListenToOtherPrograms()
    {
        var name = "busy-eyebright-keeper-test." + Guid.NewGuid().ToString("N");
        string? guest = null;
        var living = new Keeper(name, path => { guest = path; return false; }, TimeSpan.FromSeconds(1)).Live();
        Assert.Null(await Keepers.Tell(name, new("list")));
        Assert.Equal(Environment.ProcessPath, guest, ignoreCase: true);
        await living.WaitAsync(TimeSpan.FromSeconds(10));
    }

    [Theory]
    [InlineData("""{"term":"open","key":"demo-4","cols":100,"rows":30}""", "open demo-4 100x30")]
    [InlineData("""{"term":"look","key":"demo-4","cols":100,"rows":30}""", "look demo-4 100x30")]
    [InlineData("""{"term":"size","key":"demo-4","cols":100000,"rows":-5}""", "size demo-4 600x2")]
    [InlineData("""{"term":"all","key":""}""", "all  24x24")]
    [InlineData("""{"term":"files","key":"demo-4","files":["C:\\secret"]}""", "files demo-4 24x24")]
    [InlineData("""{"term":"open","key":"../../x"}""", null)]
    [InlineData("""{"term":"open","key":"demo-4');alert(1"}""", null)]
    [InlineData("""{"term":"run","key":"demo-4"}""", null)]
    [InlineData("\"drawn\"", null)]
    [InlineData("{", null)]
    [InlineData("[]", null)]
    [InlineData("""{"term":5,"key":"demo-4"}""", null)]
    public void OnlyAFewWordsOfThePageAreHeard(string said, string? heard) =>
        Assert.Equal(heard, TerminalAsk.Read(said) is { } ask ? $"{ask.Do} {ask.Key} {ask.Cols}x{ask.Rows}" : null);

    [Fact]
    public void OnlyTheBrowserTellsPathsOfFiles()
    {
        var ask = TerminalAsk.Read("""{"term":"files","key":"demo-4","linux":true,"files":["C:\\secret"]}""")!;
        Assert.True(ask.Linux);
        Assert.Empty(ask.Files);
    }

    [Theory]
    [InlineData(@"C:\one\a.txt", @"C:\one\a.txt", "/mnt/c/one/a.txt")]
    [InlineData(@"D:\мои файлы\a.txt", "\"D:\\мои файлы\\a.txt\"", "'/mnt/d/мои файлы/a.txt'")]
    [InlineData(@"\\wsl.localhost\Ubuntu\home\a\a.txt", @"\\wsl.localhost\Ubuntu\home\a\a.txt", "/home/a/a.txt")]
    [InlineData(@"\\wsl$\Ubuntu\home\a\it's $1.txt", "\"\\\\wsl$\\Ubuntu\\home\\a\\it's $1.txt\"", @"'/home/a/it'\''s $1.txt'")]
    [InlineData(@"\\server\share\a.txt", @"\\server\share\a.txt", @"'\\server\share\a.txt'")]
    [InlineData(@"C:\", @"C:\", "/mnt/c/")]
    public void ADroppedFileIsWrittenAsItsSystemWritesIt(string path, string windows, string linux)
    {
        Assert.Equal(windows, Paths.Words([path], false));
        Assert.Equal(linux, Paths.Words([path], true));
        Assert.Equal(windows + " " + windows, Paths.Words([path, path], false));
    }

    [Fact]
    public void AChatDoesNotKnowThatItWasStartedFromAChat()
    {
        Environment.SetEnvironmentVariable("CLAUDE_TEST_ONLY", "1");
        Environment.SetEnvironmentVariable("CODEX_TEST_ONLY", "1");
        try
        {
            var clean = Terminals.Clean(new JsonObject { ["CLAUDE_CONFIG_DIR"] = "D:\\one" });
            Assert.Equal(["CLAUDE_CONFIG_DIR"], clean.Keys.Where(name => name.StartsWith("CLAUDE")));
            Assert.DoesNotContain("CODEX_TEST_ONLY", clean.Keys);
            Assert.Contains("PATH", clean.Keys, StringComparer.OrdinalIgnoreCase);
        }
        finally
        {
            Environment.SetEnvironmentVariable("CLAUDE_TEST_ONLY", null);
            Environment.SetEnvironmentVariable("CODEX_TEST_ONLY", null);
        }
    }
}
