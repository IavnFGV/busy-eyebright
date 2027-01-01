using System.Diagnostics;
using System.IO;
using System.Windows;
using BusyGarden.Wpf;

namespace BusyEyebright;

/// <summary>The eye near the clock, its menu, the window of the board and the one of the settings, and the board they show.</summary>
/// <param name="stand">Plays everything outside to repeat a failure.</param>
internal sealed class App(Diary diary, bool demo = false, bool updated = false, Stand? stand = null) : Application
{
    private static readonly TimeSpan MovePatience = TimeSpan.FromMinutes(5);
    private readonly BoardFiles files = BoardFiles.Find(Path.TrimEndingDirectorySeparator(AppContext.BaseDirectory));
    private Board? board;
    private BoardState? before; // Until the board has been started.
    private TrayIcon? tray;
    private TrayMenu? menu;
    private TrayHint? hint;
    private BoardWindow? window;
    private readonly List<ChatWindow> chats = []; // The last one was used last.
    private SettingsWindow? settings;
    private bool closing, pretended;
    private Action? deaf;

    internal AppSettings Settings { get; private set; } = new();
    internal Services Services { get; private set; } = null!;
    internal Theme Theme { get; private set; } = null!;
    internal Eyes Eyes { get; private set; } = null!;
    internal Terminals Terminals { get; private set; } = null!;
    internal bool Demo => demo;
    internal Diary Diary => diary;
    private bool Apart => demo || stand != null || Still;

    internal string Python => files.Python;

    /// <summary>What is known about the board now.</summary>
    internal BoardState State => before ?? board?.State ?? new(BoardStage.Starting);

    /// <summary>What the board has said about the old data: why they did not come, or what to look at when they did.</summary>
    internal string Problem { get; private set; } = "";

    /// <summary>For tests: terminals of a made-up board are not made up.</summary>
    internal bool RealTerminals { get; init; }

    /// <summary>Only pictures are needed: no icon near the clock.</summary>
    internal bool Still { get; init; }

    protected override void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        ShutdownMode = ShutdownMode.OnExplicitShutdown;
        if (Still) return;
        var first = !AppSettings.Exist;
        Settings = AppSettings.Load();
        if (!AppSettings.Exist) Settings.Save(); // Also when a broken file was put aside.
        if (stand != null) (PageView.Plain, PageView.DebugPort) = (!stand.VideoCard, stand.DebugPort);
        Prepare();
        SessionEnding += (_, _) => diary.Exit("windows");
        Animations.User = Settings.Animation;
        DispatcherUnhandledException += (_, error) =>
        {
            if (tray == null) return; // It ends the program, and Crash.Watch writes it down.
            diary.Failed(BusyGarden.Support.Crash.Operation, error.Exception);
            error.Handled = true; // Once it lives near the clock, one failed action does not end it.
        };

        diary.Changed("place", Place.Now(Theme, Services.Install.CanInstall));
        Chosen();

        tray = new TrayIcon((_, _) => { }, Phrases.Tip(State));
        tray.Follow(Theme.Flower, Eyes.Clock);
        tray.MenuAsked += () => { hint?.Leave(); menu!.Toggle(tray.Bounds()); };
        tray.OpenAsked += () => { menu!.Dismiss(); ShowBoard(); };
        Services.Checked += Fill;
        Tell();
        Speech.Changed += Tell;

        string? failure = null;
        if (Services.Install.TakeResult(updated) is var (version, problem))
        {
            if (problem == null) Say(Speech.Text("hint.updated"), Speech.Text("hint.updated-more", version.Product, version.Build));
            failure = problem;
        }
        else if (first) Say(Speech.Text("hint.first"), Speech.Text("hint.first-more"));

        if (demo) StartBoard();
        else
        {
            StartLog();
            if (files.Whole && Adoption.Needed(Settings)) Adopt();
            else StartBoard();
        }
        if (demo) ShowBoard();
        if (failure != null)
        {
            (settings = MakeSettings()).UpdateFailed(failure); // The report is one press away, the log of the installer is in it.
            ShowSettings(null);
        }
        deaf = Place.Follow(diary);
        diary.Ready();
        if (stand?.Window == true) Play(stand);
        Services.Start();
    }

    /// <summary>The board is open outside the screens, so that it does not disturb the person, and goes away when it is told to.</summary>
    private void Play(Stand played)
    {
        window = MakeBoard();
        (window.WindowStartupLocation, window.Left, window.Top, window.ShowActivated, window.ShowInTaskbar) = (WindowStartupLocation.Manual, -20000, 0, false, false);
        window.Show();
        if (played.HideAfterS <= 0) return;
        var later = new System.Windows.Threading.DispatcherTimer { Interval = TimeSpan.FromSeconds(played.HideAfterS) };
        later.Tick += (_, _) => { later.Stop(); window.Close(); };
        later.Start();
    }

    /// <summary>Saves the settings after a choice and writes down what is chosen now.</summary>
    internal void Keep()
    {
        if (!Settings.Save()) diary.Asked("settings_save", "Refused", 0);
        Chosen();
    }

    /// <summary>What is chosen, every field by its name: another one in the file must not get into a report by itself.</summary>
    private void Chosen() => diary.Changed("state",
        ("with_windows", WithWindows), ("check_updates", Settings.CheckUpdates), ("theme", Theme.Choice.ToString()), ("pair", Theme.Pair.Id), ("language", Speech.Choice.ToString()),
        ("shown_in", Speech.Russian ? "ru" : "en"), ("animation", Settings.Animation), ("tell_troubles", Settings.TellTroubles), ("board_maximized", Settings.BoardMaximized), ("board_place", Settings.BoardPlace != null),
        ("chat_place", Settings.ChatPlace != null), ("adopted", Settings.Adopted), ("settings", Settings.Source));

    private void Prepare()
    {
        Speech.Load(typeof(App).Assembly);
        Speech.Choose(AppSettings.Choice<LanguageChoice>(Settings.Language));
        var pair = BusyGarden.Motion.Data.Colors.Current.Pairs.Any(pair => pair.Id == Settings.Pair) ? Settings.Pair : null;
        Theme = Theme.Attach(this, "eyebright", pair, AppSettings.Choice<ThemeChoice>(Settings.Theme));
        Services = new Services(diary, Apart, () => Settings.CheckUpdates, stand);
        Eyes = new Eyes(Theme.Flower);
        var keepers = new Keepers(Path.Combine(AppContext.BaseDirectory, "keeper", "BusyEyebright.Keeper.exe"), AppFolder.Path);
        Terminals = new Terminals(() => State.Address, keepers, Still ? null : diary, (demo || Still) && !RealTerminals ? TerminalDemo.Make : null) { Dress = stand == null ? null : stand.Dress };
    }

    private static string LogFile => AppFolder.Of("board.log");

    // One log for one life of the program.
    private static void StartLog()
    {
        try
        {
            Directory.CreateDirectory(AppFolder.Path);
            File.Delete(LogFile);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { }
    }

    /// <summary>Brings the old data, then starts the board.</summary>
    internal async void Adopt()
    {
        Tell(new(BoardStage.Moving));
        var clock = Stopwatch.StartNew();
        var result = await Adoption.Run(() => files.Command("--adopt", "--lang", Speech.Russian ? "ru" : "en"), MovePatience);
        if (closing) return;
        diary.Asked("adopt", result.Done ? null : "NotMoved", clock.ElapsedMilliseconds);
        Problem = result.Problem;
        if (result.Done) // It may have a word for the user all the same.
        {
            Finish();
            if (Problem != "" && window is not { IsVisible: true }) Say(Speech.Text("hint.moved"), Problem);
            return;
        }
        Tell(new(BoardStage.NotMoved));
        if (window is not { IsVisible: true }) Say(Speech.Text("board.not-moved"), Speech.Text("hint.not-moved-more"));
    }

    /// <summary>The user has decided to do without the old data.</summary>
    internal void StartWithoutOld()
    {
        Problem = "";
        Finish();
    }

    /// <summary>The user has read it.</summary>
    internal void Forgive()
    {
        Problem = "";
        window?.ShowState();
    }

    private void Finish()
    {
        Settings.Adopted = true;
        Keep();
        StartBoard();
    }

    internal void Retry() => board?.Retry();

    private void StartBoard()
    {
        if (board != null) return;
        board = new Board(demo ? () => new BoardDemo(files.Pages, () => Speech.Russian) { Led = true } : Child,
            (what, took) => diary.Often("board", what, what is "board_fell" or "board_missing" ? what : null, took),
            (problem, took) => diary.Often("board_answer", "board_answer", problem, took));
        board.Changed += () => Dispatcher.BeginInvoke(() => Tell(null));
        board.Troubled += troubles => Dispatcher.BeginInvoke(() => Warn(troubles));
        Tell(null);
        board.Start();
    }

    private ChildBoard Child()
    {
        // Only an installed program tells its version: by it the board closes requests to update.
        var start = files.Command(["--child", "--port", "0", .. !Apart && Services is { App.Version: { Released: true } version } ? ["--installed", version.Tag] : Array.Empty<string>()]);
        return new(stand?.Dress(start) ?? start, LogFile, diary.Board);
    }

    private void Tell(BoardState? now)
    {
        if (closing) return;
        before = now;
        Eyes.Follow(State.Waits, Animations.Now);
        tray?.Update(Phrases.Tip(State));
        menu?.SetState(Phrases.State(State));
        window?.ShowState();
        foreach (var each in chats) each.ShowState();
    }

    /// <summary>For pictures: the look, the services and a made-up state.</summary>
    internal void Pretend(BoardState state, string problem = "")
    {
        Problem = problem;
        if (Theme == null)
        {
            Prepare();
            Services!.Checked += Fill;
            Tell();
            Speech.Changed += Tell;
        }
        Tell(state);
    }

    /// <summary>The start together with Windows. A trial copy does not touch it.</summary>
    internal bool WithWindows
    {
        get => Apart ? pretended : StartupRegistration.IsEnabled();
        set
        {
            if (Apart) { pretended = value; return; }
            var clock = Stopwatch.StartNew();
            diary.Asked("autostart", StartupRegistration.SetEnabled(value) ? null : "Refused", clock.ElapsedMilliseconds, ("on", value));
        }
    }

    /// <summary>All settings as at the first start. The marks and the spending of the board stay.</summary>
    /// <returns>False when the disk did not take them.</returns>
    internal bool Reset()
    {
        Settings = new() { Adopted = Settings.Adopted, Source = "reset" };
        var saved = Settings.Save();
        if (WithWindows) WithWindows = false;
        Animations.User = Settings.Animation;
        Theme.Choose(ThemeChoice.System);
        Theme.ChoosePair(Theme.Flower.Pair ?? Theme.Flower.Id);
        Speech.Choose(LanguageChoice.System); // The last: the windows read everything again after it.
        Chosen();
        return saved;
    }

    /// <summary>The cross only hides the windows, so here everything is closed for good.</summary>
    internal void End(string why)
    {
        diary.Exit(why);
        closing = true;
        foreach (var each in chats.ToArray()) each.Close();
        window?.CloseForGood();
        settings?.CloseForGood();
        menu?.CloseForGood();
        hint?.Close();
        Shutdown();
    }

    protected override void OnExit(ExitEventArgs e)
    {
        closing = true;
        settings?.Stop();
        deaf?.Invoke();
        tray?.Dispose();
        board?.Dispose();
        Services?.Dispose();
        base.OnExit(e);
    }

    private string aim = ""; // What a click on the hint opens instead of the board.

    private void Say(string words, string more, string url = "")
    {
        aim = url;
        hint!.Say(words, more, tray!.Bounds(), longer: true);
    }

    /// <summary>One hint for everything that has gone wrong since the last look. Who has the board before the eyes reads it on the cards.</summary>
    private void Warn(IReadOnlyList<Trouble> troubles)
    {
        if (closing || hint == null) return;
        if (troubles.Any(trouble => trouble.Why == "night")) // The computer is about to be turned off: said in any case, with the button that stops it.
        {
            ShowBoard();
            troubles = [.. troubles.Where(trouble => trouble.Why == "night")];
        }
        else if (!Settings.TellTroubles || window is { IsActive: true }) return;
        var (words, more) = Phrases.Warning(troubles);
        Say(words, more, troubles is [{ Why: "build-out" or "build-good" } build] ? build.Url : ""); // What has failed is read on the board first.
    }

    /// <summary>The menu and the hint have their language from the beginning, so another one brings new ones.</summary>
    private void Tell()
    {
        if (closing) return;
        menu?.CloseForGood();
        hint?.Close();
        menu = new TrayMenu(Phrases.Name) { Unwatched = Still, Sign = new FlowerSign { Width = 30, Height = 30, Stage = Eyes.Window } };
        hint = new TrayHint(Phrases.Name) { Sign = new FlowerSign { Stage = Eyes.Window } };
        hint.Clicked += () => { if (aim == "" || !Links.Open(aim)) ShowBoard(); };
        menu.SetState(Phrases.State(State));
        tray?.Update(Phrases.Tip(State));
        Fill();
    }

    internal TrayMenu? Menu => menu;
    internal TrayHint? Hint => hint;

    private void Fill()
    {
        if (closing || menu == null) return;
        menu.Items =
        [
            new(Speech.Text("menu.open"), ShowBoard) { Icon = "view" },
            new(Speech.Text("menu.settings"), () => ShowSettings(null)) { Icon = "settings", Dot = Services.HasUpdate ? Speech.Text("menu.new-version") : null },
            new(Speech.Text("menu.exit"), () => End("person")) { Separated = true },
        ];
    }

    internal void ShowBoard()
    {
        if (tray == null || closing) return; // A second copy may ask before this one is ready.
        hint?.Leave();
        window ??= MakeBoard();
        if (window.WindowState == WindowState.Minimized) SystemCommands.RestoreWindow(window); // Also over the whole screen, if it was.
        window.Open();
    }

    /// <summary>The chats that are in windows of their own.</summary>
    internal IEnumerable<string> Away => chats.SelectMany(each => each.Keys);

    /// <summary>What a page asks about one chat.</summary>
    internal void Ask(string what, string key)
    {
        if (closing) return;
        var home = chats.Find(each => each.Keys.Contains(key));
        if (what is "back" or "drop")
        {
            home?.Leave(key);
            if (what == "back" && window is { } board)
            {
                ShowBoard();
                board.Back(key);
            }
        }
        else if (home != null) home.Come();
        else if (what == "add" && chats.Count > 0) chats[^1].Take(key);
        else if (what is "add" or "detach") MakeChat(key);
        window?.TellAway();
    }

    private void MakeChat(string key)
    {
        var made = Dress(new ChatWindow(this, key, chats.Count));
        chats.Add(made);
        made.Activated += (_, _) => { if (chats.Remove(made)) chats.Add(made); };
        made.Closed += (_, _) =>
        {
            chats.Remove(made);
            if (!closing) window?.TellAway();
        };
        if (Still) (made.WindowStartupLocation, made.Left, made.Top, made.ShowActivated, made.ShowInTaskbar) = (WindowStartupLocation.Manual, window!.Left, 0, false, false);
        made.Show();
    }

    /// <summary>For pictures and tests.</summary>
    internal ChatWindow? LastChat => chats.LastOrDefault();

    /// <param name="from">The button that asks; null is the menu near the clock.</param>
    internal void ShowSettings(FrameworkElement? from, int? section = null)
    {
        if (closing) return;
        hint?.Leave();
        settings ??= MakeSettings();
        if (section is { } chosen) settings.Section = chosen;
        if (settings.WindowState == WindowState.Minimized) settings.WindowState = WindowState.Normal;
        if (settings.IsVisible)
        {
            settings.Activate();
            return;
        }
        if (from != null) settings.OpenFrom(from);
        else settings.OpenFrom(NearClock);
    }

    /// <summary>Where the windows fly from and back to.</summary>
    internal Rect? NearClock() => tray?.Bounds() is { } at ? new Rect(at.X, at.Y, at.Width, at.Height) : null;

    /// <summary>For pictures: outside the screen.</summary>
    internal (BoardWindow Board, SettingsWindow Settings) Aside(int left)
    {
        (window, settings) = (MakeBoard(), MakeSettings());
        settings.AppearOnShow = false;
        foreach (var each in new Window[] { window, settings })
        {
            (each.WindowStartupLocation, each.Left, each.Top) = (WindowStartupLocation.Manual, left, 0);
            (each.ShowActivated, each.ShowInTaskbar) = (false, false);
            each.Show();
        }
        return (window, settings);
    }

    private BoardWindow MakeBoard() => Dress(new BoardWindow(this));
    private SettingsWindow MakeSettings() => Dress(new SettingsWindow(this));

    private T Dress<T>(T made) where T : Window
    {
        void Paint() => made.Icon = IconPicture.ForWindow(EyePainter.Icon(Theme.Flower, () => BusyGarden.Motion.EyePose.Calm));
        Paint();
        Theme.IconChanged += Paint;
        made.Closed += (_, _) => Theme.IconChanged -= Paint;
        return made;
    }
}
