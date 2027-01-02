using System.Diagnostics;
using System.IO;
using System.Runtime.CompilerServices;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Media;
using BusyGarden.Motion;
using BusyGarden.Motion.Data;
using BusyGarden.Wpf;
using Xunit;

[assembly: CollectionBehavior(DisableTestParallelization = true)] // The folder of settings is one for all.

namespace BusyEyebright.Tests;

/// <summary>Only on GitHub: the windows are opened outside the screen, but such a window could still take the keyboard from the person at the computer.</summary>
internal sealed class OnGitHubFactAttribute : FactAttribute
{
    public OnGitHubFactAttribute()
    {
        if (Environment.GetEnvironmentVariable("GITHUB_ACTIONS") != "true") Skip = "Windows are checked on GitHub only";
    }
}

public sealed class Tests
{
    /// <summary>The tests never touch the settings and the data of the person who runs them.</summary>
    [ModuleInitializer]
    internal static void Setup() => AppFolder.Path = AppFolder.Usual = Path.Combine(Path.GetTempPath(), "busy-eyebright-tests-" + Guid.NewGuid().ToString("N"));

    [Fact]
    public void SettingsAreKept()
    {
        Assert.Equal("first", AppSettings.Load().Source);
        Assert.True(new AppSettings { CheckUpdates = false, Language = "English", Pair = "berry", Adopted = true }.Save());
        var read = AppSettings.Load();
        Assert.Equal((false, true, "English", "berry", true, "kept"), (read.CheckUpdates, read.Animation, read.Language, read.Pair, read.Adopted, read.Source));
        File.WriteAllText(AppFolder.Of("settings.json"), """{ "Theme": "Dark", "BoardMaximized": false }"""); // Of a version before the number.
        read = AppSettings.Load();
        Assert.Equal(("Dark", false, 1, "kept"), (read.Theme, read.BoardMaximized, read.Schema, read.Source));
        using (File.Open(AppFolder.Of("settings.json"), FileMode.Open, FileAccess.Read, FileShare.None)) Assert.Equal("unreadable", AppSettings.Load().Source);
        File.Delete(AppFolder.Of("settings.json"));
    }

    [Theory]
    [InlineData("{ broken", "broken")]
    [InlineData("null", "broken")]
    [InlineData("", "broken")]
    [InlineData("""{ "Theme": 3 }""", "broken")]
    [InlineData("""{ "Schema": 0 }""", "broken")]
    [InlineData("""{ "Schema": "two" }""", "broken")]
    [InlineData("""{ "Schema": 2, "CheckUpdates": false }""", "newer")]
    public void SettingsOfAnotherFormatAreKeptAside(string text, string source)
    {
        Directory.CreateDirectory(AppFolder.Path);
        File.WriteAllText(AppFolder.Of("settings.json"), text);
        var read = AppSettings.Load();
        Assert.Equal((true, source), (read.CheckUpdates, read.Source));
        Assert.True(read.Save());
        Assert.Equal(text, File.ReadAllText(AppFolder.Of("settings.broken.json")));
        File.Delete(AppFolder.Of("settings.json"));
        File.Delete(AppFolder.Of("settings.broken.json"));
    }

    [Fact]
    public void BoardOpensOverTheWholeScreenAndRemembersItsPlace()
    {
        Assert.True(new AppSettings().BoardMaximized);
        Assert.Null(new AppSettings().BoardPlace);
        Assert.True(new AppSettings { BoardMaximized = false, BoardPlace = [10, 20, 900, 600] }.Save());
        var kept = AppSettings.Load();
        File.Delete(AppFolder.Of("settings.json"));
        Assert.False(kept.BoardMaximized);
        Assert.Equal([10, 20, 900, 600], kept.BoardPlace!);
        var here = new Rect(SystemParameters.VirtualScreenLeft + 10, SystemParameters.VirtualScreenTop + 10, 900, 600);
        Assert.Equal(here, BoardWindow.Seen(here));
        Assert.Null(BoardWindow.Seen(new Rect(SystemParameters.VirtualScreenLeft - 5000, 0, 900, 600))); // That screen is not here any more.
    }

    [Theory]
    [InlineData("Dark", ThemeChoice.Dark)]
    [InlineData("77", ThemeChoice.System)]
    [InlineData("Purple", ThemeChoice.System)]
    [InlineData(null, ThemeChoice.System)]
    public void UnknownChoiceIsTheUsualOne(string? name, ThemeChoice choice) => Assert.Equal(choice, AppSettings.Choice<ThemeChoice>(name));

    [Theory]
    [InlineData("http://127.0.0.1:9000/?app=1#!day", true)]
    [InlineData("http://127.0.0.1:9001/", false)]
    [InlineData("https://127.0.0.1:9000/", false)]
    [InlineData("http://localhost:9000/", false)]
    [InlineData("http://127.0.0.1:9000@example.com/", false)]
    [InlineData("http://user@127.0.0.1:9000/", false)]
    [InlineData("http://127.0.0.1.example.com:9000/", false)]
    [InlineData("file:///C:/Windows/win.ini", false)]
    [InlineData("about:blank", false)]
    [InlineData("", false)]
    public void OnlyTheBoardOpensInside(string address, bool inside)
    {
        Assert.Equal(inside, Links.Inside(address, new Uri("http://127.0.0.1:9000/")));
        Assert.False(Links.Inside(address, null));
    }

    [Theory]
    [InlineData("https://github.com/IavnFGV/busy-eyebright", true)]
    [InlineData("http://127.0.0.1:9000/", true)]
    [InlineData("codex://threads/1", true)]
    [InlineData("CODEX://threads/1", true)]
    [InlineData("file:///C:/Windows/System32/calc.exe", false)]
    [InlineData("ms-settings:display", false)]
    [InlineData("javascript:alert(1)", false)]
    [InlineData(@"C:\Windows\System32\calc.exe", false)]
    [InlineData(@"\\server\share\a.exe", false)]
    [InlineData("calc.exe", false)]
    public void OnlyKnownLinksLeaveTheWindow(string address, bool allowed)
    {
        Assert.Equal(allowed, Links.Outside(address));
        if (!allowed) Assert.False(Links.Open(address));
    }

    [Fact]
    public void PageKnowsTheLanguageAndTheTheme()
    {
        var board = new Uri("http://127.0.0.1:9000/");
        Assert.Equal("http://127.0.0.1:9000/?app=1&lang=ru&theme=dark&pair=sea", Links.Page(board, true, true, "sea").AbsoluteUri);
        Assert.Equal("http://127.0.0.1:9000/?app=1&lang=en&theme=light&pair=berry", Links.Page(board, false, false, "berry").AbsoluteUri);
        Assert.Equal("http://127.0.0.1:9000/?app=1&lang=en&theme=light&pair=berry&chats=1", Links.Chats(board, false, false, "berry").AbsoluteUri);
    }

    /// <summary>Every key of the code is in both dictionaries, and nothing there is left over.</summary>
    [Fact]
    public void DictionariesAndCodeHaveTheSameKeys()
    {
        var folder = Path.Combine(Home(), "..", "..", "src", "BusyEyebright");
        HashSet<string> Read(string language) =>
            [.. JsonSerializer.Deserialize<Dictionary<string, string>>(File.ReadAllText(Path.Combine(folder, "texts", language + ".json")))!.Keys];
        var code = string.Concat(Directory.GetFiles(folder, "*.cs").Select(File.ReadAllText));
        var used = Regex.Matches(code, @"\bSpeech\.Text\(""([^""]+)""").Select(match => match.Groups[1].Value).ToArray();
        Assert.Equal(Regex.Count(code, @"\bSpeech\.Text\("), used.Length); // A key made in the code cannot be checked.
        var russian = Read("ru");
        Assert.Equal(russian.Order(), Read("en").Order());
        Assert.Equal(russian.Order(), used.Distinct().Order());
    }

    /// <summary>The page cannot read the times of the garden, so its own number is checked here. It moves nothing itself.</summary>
    [Fact]
    public void PageHasTheTimesOfTheGarden()
    {
        var page = File.ReadAllText(Path.Combine(Home(), "..", "..", "board", "page.html"));
        Assert.Contains($"const HINT={BusyGarden.Motion.Data.Timings.Get("hint").Seconds * 1000};", page);
        Assert.DoesNotMatch(@"transition:(?!none)|animation:|@keyframes|behavior:", page);
    }

    /// <summary>The page has the colors of every pair a person can choose. Without a pair, as in a browser, it has those of the flower.</summary>
    [Fact]
    public void PageHasTheColorsOfTheGarden()
    {
        var page = File.ReadAllText(Path.Combine(Home(), "..", "..", "board", "page.html"));
        using var colors = JsonDocument.Parse(File.ReadAllText(Path.Combine(Home(), "..", "..", "busy-garden", "data", "colors.json")));
        var own = BusyGarden.Motion.Data.Flower.Get("eyebright").Pair;
        var pairs = colors.RootElement.GetProperty("pairs").EnumerateArray().Where(pair => !pair.TryGetProperty("only", out _)).ToArray();
        Assert.Contains(pairs, pair => pair.GetProperty("id").GetString() == own);
        foreach (var pair in pairs)
        {
            var id = pair.GetProperty("id").GetString();
            string In(string theme) => string.Join(';', new[] { ("accent", "accent"), ("on", "onAccent"), ("tint", "tint"), ("word", "accentText") }
                .Select(name => $"--{name.Item1}:{pair.GetProperty(theme).GetProperty(name.Item2).GetString()}"));
            if (id == own)
            {
                Assert.Matches(@"(?m)^:root\{[^}]*" + In("light"), page);
                Assert.Matches(@":root\[data-theme=dark\]\{[^}]*" + In("dark"), page);
            }
            else Assert.Contains($":root[data-pair={id}]{{{In("light")}}}:root[data-pair={id}][data-theme=dark]{{{In("dark")}}}", page);
        }
    }

    /// <summary>A copy that does not answer must not look as if all is well. A build that cannot answer is believed.</summary>
    [Fact]
    public void ArchitectsOfAnOlderVersionAreFoundByName()
    {
        var data = Directory.CreateTempSubdirectory("Очанка ").FullName;
        var paper = Path.Combine(data, "leads", "0123456789ab.json");
        File.WriteAllText(Path.Combine(data, "board-leads.json"), """[{"token":"ffff","title":"Another"},{"token":"0123456789abcdef","title":"Полить сад"}]""");
        Assert.Equal("Полить сад", Architects.Name(paper));
        Assert.Equal(Speech.Text("architects.nameless"), Architects.Name(Path.Combine(data, "leads", "eeeeeeeeeeee.json")));
        Assert.Equal(Speech.Text("architects.nameless"), Architects.Name(Path.Combine(data, "no", "leads", "0123456789ab.json")));
        Assert.Null(Architects.Paper(@"""D:\App\python.exe"" -B D:\App\servicein\claude-board --child --data D:\data"));
        Assert.Equal(@"D:\data\leads\a.json", Architects.Paper(@"D:\App\python.exe -X utf8 D:\App\serviceoard\architect.py D:\data\leads\a.json"));

        var start = new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "cmd.exe")) { UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true };
        foreach (var word in new[] { "/k", "rem", Path.Combine(data, "architect.py"), paper }) start.ArgumentList.Add(word);
        using var process = Process.Start(start)!;
        try { Assert.Equal(["Полить сад"], Architects.Old(start.FileName)); }
        finally { process.Kill(); process.WaitForExit(); }
        Assert.Empty(Architects.Old(start.FileName));
        Directory.Delete(data, true);
    }

    [Fact]
    public void SecondCopyWaitsForAnAnswer()
    {
        var name = @"Local\BusyEyebright.Tests." + Guid.NewGuid().ToString("N");
        using var show = new EventWaitHandle(false, EventResetMode.AutoReset);
        Assert.True(Program.Answers(show, name, TimeSpan.Zero));
        Assert.True(show.WaitOne(0));

        using var answer = new EventWaitHandle(true, EventResetMode.ManualReset, name); // The answer to somebody before.
        Assert.False(Program.Answers(show, name, TimeSpan.FromMilliseconds(100)));
        Assert.True(show.WaitOne(0));

        var shown = ThreadPool.RegisterWaitForSingleObject(show, (_, _) => answer.Set(), null, Timeout.Infinite, false);
        Assert.True(Program.Answers(show, name, TimeSpan.FromSeconds(10)));
        shown.Unregister(null);
    }

    /// <summary>The movie of an installation begins without petals, only grows, and its waiting starts where it ends.</summary>
    [Fact]
    public void FlowerOpensWhileAnUpdateIsInstalled()
    {
        var flower = Flower.Get("eyebright");
        var whole = Eye.Of(flower)!.Draw(EyePose.Calm, 144);
        double Long(EyePicture picture) => picture.Lines.Sum(line => line.Points.Zip(line.Points.Skip(1)).Sum(pair => Math.Abs(pair.First.X - pair.Second.X) + Math.Abs(pair.First.Y - pair.Second.Y)));
        Assert.Empty(Peeking.Grow(whole, 0).Lines);
        var steps = Enumerable.Range(0, 101).Select(i => Long(Peeking.Grow(whole, i / 100.0))).ToArray();
        Assert.All(steps.Zip(steps.Skip(1)), pair => Assert.True(pair.Second >= pair.First - 1e-9));
        Assert.Equal(Long(whole), steps[^1]);
        Assert.Equal(0, Peeking.Pose(0).Open);
        Assert.True(Peeking.Pose(.34) is { Open: .5, X: -1 } && Peeking.Pose(.62) is { Open: .5, X: 1 });
        foreach (var pose in new[] { Peeking.Pose(1), EyebrightLife.Glance(flower, 0), EyebrightLife.Glance(flower, 1) }) Assert.Equal(EyePose.Calm, pose);
    }

    private static string Home([CallerFilePath] string file = "") => Path.GetDirectoryName(file)!;

    [Fact]
    public async Task DemoShowsTheRealPageWithItsTexts()
    {
        using var demo = new BoardDemo(BoardFiles.Find(Path.TrimEndingDirectorySeparator(AppContext.BaseDirectory)).Pages, () => true);
        using var client = new System.Net.Http.HttpClient();
        var page = await client.GetStringAsync(await demo.Address);
        Assert.Contains("const TEXTS={\"ru\"", page);
        Assert.DoesNotContain("%TEXTS%", page);
        Assert.Contains("function words(", await client.GetStringAsync(new Uri((await demo.Address)!, "/markdown.js")));
        Assert.Contains("const ARCHITECTS=", await client.GetStringAsync(new Uri((await demo.Address)!, "/architects.js")));
    }

    [Fact]
    public void AWarningNamesTheTroubleAndTheChat()
    {
        Speech.Load(typeof(App).Assembly);
        Speech.Choose(LanguageChoice.English);
        Trouble one = new("a|request|5", "request", "garden", "Beds");
        Assert.Equal(("The model has not answered for a long time", "garden: Beds"), Phrases.Warning([one]));
        Assert.Equal("garden: Beds\nAnd more chats: 2", Phrases.Warning([one, one, one]).More);
        Assert.Equal("The board has not been updated for a while", Phrases.Warning([new("board|1", "board", "", "")]).Words);
        Assert.Equal(("The computer turns off in 5 minutes", "It can be stopped on the board."), Phrases.Warning([new("night|1|2", "night", "", "")]));
        Assert.Equal("A chat is out of sight: its system does not answer", Phrases.Warning([one with { Why = "unseen" }]).Words);
        Assert.Equal(("A part of the board does not work", "The cards may be out of date. Click to open the board."), Phrases.Warning([new("part|builds|1", "part", "", "")]));
        Trouble build = new("build|b1|green", "build-out", "garden", "Garden 1.4.0", "• Beds\n• Roses", "https://github.com/a/b");
        Assert.Equal(("Released: Garden 1.4.0", "garden\n• Beds\n• Roses"), Phrases.Warning([build]));
        Assert.Equal(("The build failed: Garden 1.4.0", "garden\nFailed: tests, app"), Phrases.Warning([build with { Why = "build-bad", More = "tests\napp" }]));
        Assert.Equal("A chat has stopped", Phrases.Warning([one with { Why = "something new" }]).Words);
    }

    /// <summary>Every window, the menu and the hint in both languages and themes, and then the life of the same windows.</summary>
    [OnGitHubFact]
    public void AllWindowsAreDrawnAndLive()
    {
        var (path, folder, code) = (AppFolder.Path, Path.Combine(AppFolder.Path, "pictures"), -1);
        Exception? problem = null; // Or the test would only say that something is wrong.
        var thread = new Thread(() => code = Pictures.Make(folder, async (app, board, settings, demo) =>
        {
            try { await Live(app, board, settings, demo); }
            catch (Exception error) { problem = error; }
        }));
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        thread.Join();
        AppFolder.Path = path;
        Assert.True(problem == null, problem?.ToString());
        Assert.True(code == 0, Pictures.Problem?.ToString());
        Assert.Equal(1 + 2 + 4 * (18 + 4 + 6 + 5 + 1 + 2 + 5 + 1), Directory.GetFiles(folder, "*.png").Length);
    }

    [Theory]
    [InlineData("\"pick:\"", "")]
    [InlineData("\"pick:D:\\\\сад\"", @"D:\сад")]
    [InlineData("\"drawn\"", null)]
    [InlineData("{\"pick\":1}", null)]
    public void ThePageAsksForAFolder(string json, string? path) => Assert.Equal(path, PageView.Wanted(json));

    [Theory]
    [InlineData(@"\\other\share")]
    [InlineData("/home/anna")]
    [InlineData("..")]
    [InlineData("D:x")]
    public void TheWindowOfFoldersDoesNotLookElsewhere(string path) => Assert.Equal("", PageView.Near(path));

    private static async Task Live(App app, BoardWindow board, SettingsWindow settings, BoardDemo demo)
    {
        // Another language comes into the open windows, nothing stays in the old one.
        Speech.Choose(LanguageChoice.English);
        foreach (var section in Enumerable.Range(0, settings.Count))
        {
            settings.Section = section;
            await Pictures.Settle();
            var words = new Window[] { settings, board }.SelectMany(window => Parts<TextBlock>(window).Select(block => block.Text).Append(window.Title).Concat(Parts<FrameworkElement>(window)
                .Where(part => part.Name is not ("PART_Close" or "PART_Hide")).Select(AutomationProperties.GetName))); // Busy Garden does not change these two.
            Assert.Empty(words.Where(text => Regex.IsMatch(text, "[А-Яа-яЁё]") && text != "Русский").Distinct());
        }

        // An update waits for the architects of an older version, by their names.
        settings.Section = 2;
        settings.WaitFor(["Garden", "Greenhouse"]);
        await Pictures.Settle();
        Assert.Contains(Parts<TextBlock>(settings), block => block.IsVisible && block.Text.Contains("“Garden”, “Greenhouse”"));
        settings.WaitFor([]);
        Assert.DoesNotContain(Parts<TextBlock>(settings), block => block.Text.Contains("Greenhouse"));

        // The page cannot leave the board or ask anybody else.
        await Until(() => board.Page.Ready);
        List<string> opened = []; // A script from outside counts as a click, so the links must not go to the real browser.
        board.Page.Open = address => { opened.Add(address); return true; };
        foreach (var script in new[] { "location.href='https://example.com/'", "location.href='codex://threads/demo'" })
        {
            var before = opened.Count;
            await board.Page.Run(script);
            for (var i = 0; i < 60 && opened.Count == before; i++) await Task.Delay(50);
            await Task.Delay(300); // Not twice.
        }
        Assert.Equal(["https://example.com/", "codex://threads/demo"], opened);
        Assert.StartsWith("\"http://127.0.0.1:", await board.Page.Run("location.href"));
        var stranger = new System.Net.Sockets.TcpListener(System.Net.IPAddress.Loopback, 0);
        stranger.Start();
        var port = ((System.Net.IPEndPoint)stranger.LocalEndpoint).Port;
        await board.Page.Run($"fetch('http://127.0.0.1:{port}/',{{mode:'no-cors'}}).finally(()=>window.asked='yes')");
        for (var i = 0; i < 100 && await board.Page.Run("window.asked") != "\"yes\""; i++) await Task.Delay(50);
        Assert.Equal("\"yes\"", await board.Page.Run("window.asked"));
        Assert.False(stranger.Pending(), "The page has reached another address");
        stranger.Stop();

        // A chat begins: the page asks the window for a flame and gets an answer, and a flower sits in the new card until the agent has answered.
        await board.Page.Run("born('demo-1')");
        for (var i = 0; i < 100 && await board.Page.Run("!!document.querySelector('.card .birth svg')") != "true"; i++) await Task.Delay(50);
        Assert.Equal("true", await board.Page.Run("!!document.querySelector('.card .birth svg')"));
        await board.Page.Run("born('demo-2')");
        for (var i = 0; i < 100 && await board.Page.Run("document.querySelectorAll('.birth').length") != "2"; i++) await Task.Delay(20);
        Assert.Equal("2", await board.Page.Run("document.querySelectorAll('.birth').length"));

        // Until the logs are read there is a flower and no word that nobody waits; a pressed button stays where it was and goes out.
        var works = app.State;
        app.Pretend(new(BoardStage.Works, works.Address));
        await Pictures.Settle();
        Assert.False(board.Page.Ready);
        Assert.Contains("Reading the logs of the chats", Seen());
        Assert.DoesNotContain("Nobody is waiting", Seen());
        app.Pretend(new(BoardStage.Failed));
        await Pictures.Settle();
        var again = Parts<Button>(board).Single(button => button.IsVisible && button.Content as string == "Try now");
        var place = again.TranslatePoint(default, board);
        again.RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));
        app.Pretend(new(BoardStage.Starting));
        await Pictures.Settle();
        Assert.Equal((true, false, "Try now"), (again.IsVisible, again.IsEnabled, again.Content));
        Assert.Equal(place, again.TranslatePoint(default, board));
        app.Pretend(new(BoardStage.Failed));
        Assert.True(again.IsEnabled);
        app.Pretend(works);
        await Until(() => board.Page.Ready);

        // The page takes the place of the flower only with its cards, however late they are.
        const string cards = "document.querySelectorAll('.card').length>0&&!document.documentElement.classList.contains('wait')";
        demo.Slow = TimeSpan.FromSeconds(2);
        app.Pretend(new(BoardStage.Starting));
        board.Page.Stop(); // As at the first start.
        app.Pretend(works);
        await Task.Delay(1000);
        Assert.False(board.Page.Ready);
        Assert.Contains("Loading the board", Seen());
        await Until(() => board.Page.Ready);
        Assert.Equal("true", await board.Page.Run(cards));
        demo.Slow = default;

        // The theme and the language change together: the page is opened once, not again after a while.
        foreach (var (theme, language) in new[] { (ThemeChoice.Dark, LanguageChoice.Russian), (ThemeChoice.Light, LanguageChoice.English) })
        {
            app.Theme.Choose(theme);
            await Task.Delay(30); // The first page is on its way.
            Speech.Choose(language);
            await Until(() => board.Page is { Ready: true, Loading: false });
            await board.Page.Run("window.mine='yes'");
            await Task.Delay(2500);
            Assert.Equal("\"yes\"", await board.Page.Run("window.mine"));
        }

        // A tick on the tab of the limits takes one off the board and out of a new task, and its card opens under the mouse.
        const string plates = "document.querySelectorAll('#lnow p').length", first = "document.querySelector('#leach input')";
        Assert.Equal("4", await board.Page.Run(plates));
        await board.Page.Run("document.querySelector('#lnow').lastChild.dispatchEvent(new MouseEvent('mouseover',{bubbles:true}))");
        await Shows("!$('#pop').hidden");
        Assert.Equal("true", await board.Page.Run("(c=>{const t=$('#leach').lastChild.cloneNode(true);t.querySelector('.tick').remove();return c.innerHTML==t.innerHTML})($('#pop').firstChild)"));
        await board.Page.Run("document.body.dispatchEvent(new MouseEvent('mouseover',{bubbles:true}))");
        Assert.Equal("true", await board.Page.Run("$('#pop').hidden"));
        await board.Page.Run(first + ".click()");
        await Shows(plates + "==3");
        Assert.Equal("[4,false]", await board.Page.Run($"[document.querySelectorAll('#leach input').length,{first}.checked]"));
        await board.Page.Run(first + ".click()");
        await Shows(plates + "==4");

        // One chat is one card with its marks inside, also when an older board names it by a mark. What is new has a sign until the chat is opened.
        const string signs = "[...document.querySelectorAll('.card')].filter(b=>b.querySelector('.pill')).map(b=>b.of.id).sort().join()";
        Assert.Equal("\"demo-1,demo-6,demo-8\"", await board.Page.Run(signs));
        Assert.Equal("[9,1,2]", await board.Page.Run("(c=>[c.filter(b=>b.of).length,c.filter(b=>b.dataset.p).length,c.filter(b=>!b.of&&!b.dataset.p).length])([...document.querySelectorAll('.card')])")); // Chats, a task that has not begun, and what is planned from the list.

        // With nothing planned the column is gone and the others take its place; hidden by the filter it stays and tells so.
        const string columns = "[$('#board').children.length,getComputedStyle($('#board')).getPropertyValue('--cols').trim(),!!$('#veil-plan')]";
        Assert.Equal("[5,\"5\",false]", await board.Page.Run(columns));
        Assert.Equal("[5,\"5\",true]", await board.Page.Run($"(()=>{{fp='no such';draw();const r={columns};fp='';draw();return r}})()"));
        Assert.Equal("[4,\"4\",false]", await board.Page.Run($"(()=>{{const d=D;D={{...d,planned:[],left:d.left.map(x=>({{...x,planned:null}}))}};draw();const r={columns};D=d;draw();return r}})()"));
        Assert.Equal("[5,\"5\",false]", await board.Page.Run(columns));
        Assert.Equal("2", await board.Page.Run("[...document.querySelectorAll('.card')].find(b=>b.of?.id=='demo-4').querySelectorAll('.nt:not(.more)').length"));
        Assert.Equal("3", await board.Page.Run("[...document.querySelectorAll('.card')].find(b=>b.of?.id=='demo-4').querySelectorAll('.nt.more').length")); // What for, what now, who helps.
        Assert.Equal("\"demo-6\"", await board.Page.Run("key(find('nt6aa'))"));
        await board.Page.Run("show(find('nt6aa'))");
        for (var i = 0; i < 100 && await board.Page.Run("document.querySelectorAll('#feed .newline').length") != "1"; i++) await Task.Delay(50);
        Assert.Equal("true", await board.Page.Run("document.querySelector('#feed .newline').nextElementSibling.matches('.it')&&document.querySelector('#feed .fl').lastElementChild.matches('.outs')"));
        Assert.Equal("[2,1]", await board.Page.Run("[document.querySelectorAll('#feed .nr').length,document.querySelectorAll('#feed .nr button').length]"));
        Assert.Equal("\"demo-1,demo-8\"", await board.Page.Run(signs));
        await board.Page.Run("hide()");

        // In the open window of a new task only what is left changes, together with the board: not the text, the choice, the focus or the place.
        const string task = "JSON.stringify([$('#tq').value,$('#tp').selectedIndex,account,document.activeElement==window.picked&&picked.isConnected,$('#task').scrollTop,picked.querySelector('.ind b:last-child').textContent,$('#thow').textContent.split(':')[0],$('#go').disabled,[...document.querySelectorAll('#lnow p')].some(p=>p.textContent.includes('Studio')&&p.textContent.includes(picked.querySelector('.ind b:last-child').textContent))])";
        await board.Page.Run("$('#new').click()");
        for (var i = 0; i < 100 && await board.Page.Run("$('#tp').options.length>1") != "true"; i++) await Task.Delay(50);
        await board.Page.Run("$('#tp').selectedIndex=1;chosen();$('#tq').value='Half a thought';$('#task').style.maxHeight='300px';window.picked=$('#ta [aria-pressed=true]');picked.focus();$('#task').scrollTop=60");
        Assert.Equal("[\"Half a thought\",1,\"studio@example.com\",true,60,\"70%\",\"The chat keeps working even when its window or Busy Eyebright is closed.\",false,true]", JsonSerializer.Deserialize<string>(await board.Page.Run(task)));
        demo.Spent = 100;
        await board.Page.Run("load()");
        for (var i = 0; i < 100 && await board.Page.Run("[...document.querySelectorAll('#lnow b')].some(b=>b.textContent=='0%')") != "true"; i++) await Task.Delay(50);
        Assert.Equal("[\"Half a thought\",1,\"studio@example.com\",true,60,\"0%\",\"Studio has nothing left\",false,true]", JsonSerializer.Deserialize<string>(await board.Page.Run(task)));
        await board.Page.Run("$('#tq').value='';$('#task').close()");

        // A folder is chosen in the window of Windows, opened where the person already is. A change of mind leaves all as it was.
        List<string> near = [];
        var chosen = "";
        board.Page.Pick = (owner, from) => { Assert.Same(board, owner); near.Add(from); return chosen == "?" ? throw new InvalidOperationException() : chosen; };
        var here = Path.GetTempPath().TrimEnd('\\');
        async Task<string> Picks(string button, string field, string written, string answer)
        {
            chosen = answer;
            var before = near.Count;
            await board.Page.Run($"$('{field}').value={JsonSerializer.Serialize(written)};$('{button}').click()");
            await Until(() => near.Count > before);
            for (var i = 0; i < 100 && await board.Page.Run($"$('{button}').disabled") != "false"; i++) await Task.Delay(50);
            Assert.Equal("false", await board.Page.Run($"$('{button}').disabled"));
            return JsonSerializer.Deserialize<string>(await board.Page.Run($"$('{field}').value"))!;
        }
        await board.Page.Run("$('#pfree').click()");
        Assert.Equal("\"pf-pick\"", await board.Page.Run("document.activeElement.id"));
        Assert.Equal("", await Picks("#pf-pick", "#pf-path", "", ""));
        Assert.Equal(@"D:\Мой сад: ""2""", await Picks("#pf-pick", "#pf-path", here + @"\no such\folder", @"D:\Мой сад: ""2"""));
        Assert.Equal(["", here], near);
        Assert.Equal("[false,true]", await board.Page.Run("[$('#pf-pick').classList.contains('primary'),document.activeElement==$('#panel .primary')]"));
        Assert.Equal(@"D:\old", await Picks("#pf-pick", "#pf-path", @"D:\old", "?")); // The window has not opened: the page tells it.
        Assert.Equal("true", await board.Page.Run("$('#toast').innerText.includes(tr('folder_no_window'))"));
        await board.Page.Run("$('#panel').close();$('#pnew').click()");
        Assert.Equal(@"D:\projects\garden", await Picks("#pf-pick", "#pf-path", "", @"D:\projects\garden"));
        Assert.Equal("\"garden\"", await board.Page.Run("$('#pf-name').value"));
        await board.Page.Run("$('#panel').close();places=null;$('#new').click()"); // The list of an earlier opening is there at once, and the new one would come under the hands.
        for (var i = 0; i < 100 && await board.Page.Run("!!places&&$('#tp').options.length>1") != "true"; i++) await Task.Delay(50);
        await board.Page.Run("$('#tp').selectedIndex=1;chosen();dirs();$('#tfa').click()");
        Assert.Equal(@"D:\garden", await Picks("#tfc", "#tfp", "", @"D:\garden"));
        await board.Page.Run("$('#tfx').click()");
        // The folder is seen next to the button that starts the chat.
        await board.Page.Run("$('#tp').selectedIndex=0;$('#tp').onchange();$('#tf').selectedIndex=1;$('#tf').onchange()");
        Assert.Equal("true", await board.Page.Run("$('#tf').options.length==2&&!$('#twhere').hidden&&$('#twhere code').textContent==$('#tf').selectedOptions[0].text&&$('#twhere code').textContent.endsWith(' 2')"));
        // A Linux that sleeps is offered beside Windows. It has no projects here even after its start, and the way back is one press.
        Assert.Equal("[2,\"true\",true]", await board.Page.Run("[$('#tl').children.length,$('#tl').children[0].getAttribute('aria-pressed'),$('#tl').children[1].textContent.includes('Ubuntu')]"));
        await board.Page.Run("$('#tl').children[1].click()");
        for (var i = 0; i < 100 && await board.Page.Run("$('#tnote').textContent==tr('where_empty')") != "true"; i++) await Task.Delay(50);
        Assert.Equal("[0,true,false]", await board.Page.Run("[$('#tp').options.length,$('#go').disabled,$('#tnote').hidden]"));
        await board.Page.Run("$('#tl').children[0].click()");
        Assert.Equal("[true,false,true]", await board.Page.Run("[$('#tp').options.length>1,$('#go').disabled,$('#tnote').hidden]"));
        await board.Page.Run("$('#task').close()");

        // A chat goes to a window of its own and back. Nothing but the few known words is heard.
        foreach (var wrong in new[] { "detach:../../etc", "detach:demo-1')//", "detach:", "open:demo-1", "DETACH:demo-1" }) await board.Page.Run($"HOST.postMessage(\"{wrong}\")");
        await board.Page.Run("tell('detach','demo-1')");
        await Until(() => app.LastChat?.Page.Ready == true);
        var chat = app.LastChat!;
        Assert.Equal(["demo-1"], app.Away);
        await board.Page.Run("tell('detach','demo-1')"); // It is there already.
        await board.Page.Run("tell('add','demo-2')");
        await Until(() => app.Away.Count() == 2);
        Assert.Same(chat, app.LastChat);
        Assert.Equal(["demo-1", "demo-2"], chat.Keys);
        chat.Page.Stop(); // The new page takes both from its address.
        chat.ShowState();
        await Until(() => chat.Page.Ready);
        Assert.Equal("2", await chat.Page.Run("document.querySelectorAll('#chats>.chat .fh h2').length"));
        await chat.Page.Run("leave('drop','demo-1')");
        await Until(() => app.Away.Count() == 1);
        await chat.Page.Run("leave('back','demo-2')");
        await Until(() => app.LastChat == null);
        for (var i = 0; i < 100 && await board.Page.Run("beside.cur?.id") != "\"demo-2\""; i++) await Task.Delay(50);
        Assert.Equal("\"demo-2\"", await board.Page.Run("beside.cur?.id"));
        // One main button at a time: none beside an open chat until there is something to send, and the usual one without it.
        const string main = "(a=>[...document.querySelectorAll('button,a.btn')].filter(b=>b.checkVisibility()&&getComputedStyle(b).backgroundColor==a).map(b=>b.textContent).join())((d=>{d.style.background='var(--accent)';document.body.append(d);const c=getComputedStyle(d).backgroundColor;d.remove();return c})(document.createElement('i')))";
        Assert.Equal("\"\"", await board.Page.Run(main));
        await board.Page.Run("(q=>{q.value='yes';q.oninput()})($('#feed textarea'))");
        Assert.Equal(await board.Page.Run("tr('send')"), await board.Page.Run(main));
        await board.Page.Run("(q=>{q.value='';q.oninput()})($('#feed textarea'))");
        await board.Page.Run("hide()");
        Assert.Equal(await board.Page.Run("tr('new_task')"), await board.Page.Run(main));

        // A chat in the background is seen in its terminal, and what is typed there goes to it; Escape belongs to the terminal, not to the panel.
        await board.Page.Run("show(find('demo-4'))");
        await Shows("!!document.querySelector('#feed .xterm-rows')?.textContent.includes('❯')&&!$('#feed .fl').checkVisibility()");
        await board.Page.Run("(t=>{const d=new DataTransfer();d.setData('text/plain','Privet');t.focus();t.dispatchEvent(new ClipboardEvent('paste',{clipboardData:d,bubbles:true,cancelable:true}));t.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',keyCode:27,bubbles:true}))})(document.querySelector('#feed .xterm-helper-textarea'))");
        await Shows("document.querySelector('#feed .xterm-rows').textContent.includes('Privet')");
        await board.Page.Run("show(find('demo-1'))"); // A closed one has none until it is opened.
        await Shows("!document.querySelector('#feed .scr')&&document.querySelectorAll('#feed .fl .it').length>0");
        await board.Page.Run("document.querySelector('#feed .does [data-k=open]').click()");
        await Shows("!!document.querySelector('#feed .xterm-rows')?.textContent.includes('❯')");
        await board.Page.Run("hide()");
        await Shows("!document.querySelector('.scr')");

        // The page takes the pair of colors the person chooses.
        const string accent = "getComputedStyle(document.documentElement).getPropertyValue('--accent').trim()";
        var pair = app.Theme.Pair.Id;
        app.Theme.ChoosePair("sea");
        await Shows($"['#006D66','#5FD6C5'].includes({accent})");
        app.Theme.ChoosePair(pair);
        await Shows($"!['#006D66','#5FD6C5'].includes({accent})");
        await Until(() => board.Page.Ready && !board.Page.Loading);
        await board.Page.Run("tell('detach','demo-1')"); // It is still open at the exit.
        await Until(() => app.LastChat?.Page.Ready == true);

        await Flash.Watch(app, board, settings);
        await Keyboard.Walk(app, board, settings);
        await Until(() => board.Page.Ready);

        // The usual settings come back, and what is not a choice stays.
        settings.Section = 1;
        (app.Settings.CheckUpdates, app.Settings.Pair, app.Settings.Theme, app.Settings.Animation, app.WithWindows, app.Settings.Adopted) = (false, "berry", "Dark", false, true, true);
        Press("Reset settings");
        await Pictures.Settle();
        Press("Cancel");
        Assert.False(app.Settings.CheckUpdates);
        Press("Reset settings");
        await Pictures.Settle();
        Press("Reset");
        Assert.Equal(JsonSerializer.Serialize(new AppSettings { Adopted = true }), JsonSerializer.Serialize(AppSettings.Load()));
        Assert.Equal((ThemeChoice.System, LanguageChoice.System, false), (app.Theme.Choice, Speech.Choice, app.WithWindows));
        Animations.User = false;

        // The cross hides both windows, the page comes back with the window; the exit closes everything.
        board.Close();
        settings.Close();
        await Pictures.Settle();
        Assert.False(board.IsVisible || settings.IsVisible);
        Speech.Choose(LanguageChoice.Russian);
        board.Show();
        await Until(() => board.Page.Ready);
        Assert.Equal("Очанка", board.Title);
        app.End("person");
        Assert.Empty(app.Windows);

        string[] Seen() => [.. Parts<TextBlock>(board).Where(block => block.IsVisible).Select(block => block.Text)];

        void Press(string name) => Parts<Button>(settings).Single(button => button.IsVisible && button.Content as string == name)
            .RaiseEvent(new RoutedEventArgs(ButtonBase.ClickEvent));

        async Task Shows(string what)
        {
            for (var i = 0; i < 200 && await board.Page.Run(what) != "true"; i++) await Task.Delay(50);
            Assert.Equal("true", await board.Page.Run(what));
        }

        static async Task Until(Func<bool> done)
        {
            for (var i = 0; i < 200 && !done(); i++) await Task.Delay(50);
            Assert.True(done());
        }
    }

    internal static IEnumerable<T> Parts<T>(DependencyObject root) where T : DependencyObject
    {
        for (var i = 0; i < VisualTreeHelper.GetChildrenCount(root); i++)
        {
            var child = VisualTreeHelper.GetChild(root, i);
            if (child is T part) yield return part;
            foreach (var inner in Parts<T>(child)) yield return inner;
        }
    }
}
