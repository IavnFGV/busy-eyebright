using System.ComponentModel;
using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Media.Animation;
using BusyGarden.Motion;
using BusyGarden.Motion.Data;
using BusyGarden.Wpf;

namespace BusyEyebright;

/// <summary>The board of the chats. A large window for work with the ordinary frame of Windows; also a page cannot be shown in a transparent one.</summary>
internal sealed class BoardWindow : Window
{
    private const string WebViewPage = "https://developer.microsoft.com/microsoft-edge/webview2/";
    private readonly App app;
    private readonly PageView page = new();
    private readonly TextBlock state = Block("SectionText"), title = Block("PageText"), about = Block("BodyText"), detail = Block("NoteText");
    private readonly Button settings = new(), main = new(), other = new();
    private readonly StackPanel message, words;
    private readonly FlowerUpdate flower = new(RayMotion.Current); // Its search is used: the eye looks to the sides until there is an answer.
    private readonly FlowerSign sign;
    private readonly Throwing throwing;
    private readonly UIElement light = Throwing.Light();
    private readonly TextBlock noteText = Block("BodyText");
    private readonly Button noteRead = new() { Margin = new Thickness(12, 0, 0, 0), VerticalAlignment = VerticalAlignment.Center };
    private readonly Border note = new() { Margin = new Thickness(20, 0, 20, 10) };
    private Action? mainAction, otherAction;
    private bool ending;
    private long? since; // The flower is on the screen from this moment.
    private BoardStage? pressed; // Its button has been pressed: the buttons of that stage stay while the work goes on.

    internal BoardWindow(App app)
    {
        this.app = app;
        (Width, Height, MinWidth, MinHeight) = (Math.Min(1240, SystemParameters.WorkArea.Width * .92), Math.Min(820, SystemParameters.WorkArea.Height * .92), 760, 460);
        (WindowStartupLocation, UseLayoutRounding) = (WindowStartupLocation.CenterScreen, true);
        SetResourceReference(BackgroundProperty, "Surface");
        SetResourceReference(ForegroundProperty, "Ink");
        SetResourceReference(FontFamilyProperty, "TextFont");
        SetResourceReference(FontSizeProperty, "TextSize");
        WindowFrame.Follow(this);
        if (!app.Still) Place();

        throwing = new(app.Eyes.Window);
        sign = new FlowerSign { Width = 34, Height = 34, BloomOnHover = true, Stage = throwing };
        var flowerPlace = new Grid { Width = 34, Height = 34, Margin = new Thickness(0, 0, 12, 0), Children = { light, sign } };
        DockPanel.SetDock(flowerPlace, Dock.Left);
        DockPanel.SetDock(settings, Dock.Right);
        BusyGarden.Wpf.Sign.SetIcon(settings, "settings");
        settings.Click += (_, _) => app.ShowSettings(settings);
        state.VerticalAlignment = VerticalAlignment.Center;
        AutomationProperties.SetLiveSetting(state, AutomationLiveSetting.Polite);
        var header = new DockPanel { Margin = new Thickness(20, 8, 14, 8), Children = { flowerPlace, settings, state } };
        DockPanel.SetDock(header, Dock.Top);

        main.SetResourceReference(StyleProperty, "Primary");
        (main.Padding, other.Margin) = (new Thickness(18, 0, 18, 0), new Thickness(6, 4, 0, 4));
        (about.Margin, detail.Margin) = (new Thickness(0, 6, 0, 0), new Thickness(0, 8, 0, 0));
        main.Click += (_, _) => Press(mainAction);
        other.Click += (_, _) => Press(otherAction);
        AutomationProperties.SetLiveSetting(title, AutomationLiveSetting.Polite);
        words = new StackPanel { Children = { title, about, detail } };
        message = new StackPanel
        {
            MaxWidth = 520, Margin = new Thickness(24), VerticalAlignment = VerticalAlignment.Center,
            Children =
            {
                new FlowerSign { Width = 112, Height = 112, Margin = new Thickness(0, 0, 0, 16), HorizontalAlignment = HorizontalAlignment.Left, Stage = flower },
                words, new WrapPanel { Margin = new Thickness(0, 16, 0, 0), Children = { main, other } },
            },
        };
        var scroll = new ScrollViewer { Content = message, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Focusable = false };
        noteRead.Click += (_, _) => app.Forgive();
        noteText.VerticalAlignment = VerticalAlignment.Center;
        DockPanel.SetDock(noteRead, Dock.Right);
        note.SetResourceReference(StyleProperty, "MessageBar");
        note.Child = new DockPanel { Children = { noteRead, noteText } };
        DockPanel.SetDock(note, Dock.Top);
        Content = new DockPanel { Children = { header, note, new Grid { Children = { scroll, page } } } };

        page.Changed += Tell;
        page.Changed += TellAway;
        page.Asked += app.Ask;
        app.Terminals.Serve(page);
        page.Throws += Throw;
        page.Calls += () => { if (!app.Still) Calling.Flash(this); };
        page.Leave = Leave;
        page.Failed += error => app.Diary.Failed("page", error);
        page.Did += (what, problem, took) => app.Diary.Often($"{what}|board", what, problem, took, ("window", "board"));
        app.Theme.Changed += ShowState;
        Speech.Changed += ShowState;
        IsVisibleChanged += (_, _) => Wake();
        StateChanged += (_, _) => Wake();
        Activated += (_, _) => { if (page.Unable) { page.Wake(false); page.Wake(true); ShowState(); } }; // The user may have installed what was missing.
        Closed += (_, _) =>
        {
            app.Theme.Changed -= ShowState;
            Speech.Changed -= ShowState;
            page.Stop();
            app.Terminals.Leave(page);
        };
        ShowState();
    }

    internal PageView Page => page;

    /// <summary>The page marks the chats that are in windows of their own.</summary>
    internal void TellAway()
    {
        if (page.Ready && !page.Loading) _ = Told($"away([{string.Join(',', app.Away.Select(key => $"'{key}'"))}])");
    }

    /// <summary>A chat comes back from its window. The keys are checked by the page view: letters, digits and dashes.</summary>
    internal void Back(string key) => _ = Told($"back('{key}')");

    /// <summary>A chat begins. The page hears whether it may move and where the flame flies from; its pixels are the units of the window.</summary>
    private void Throw()
    {
        var from = sign.TranslatePoint(new Point(sign.ActualWidth / 2, sign.ActualHeight / 2), page);
        if (Animations.Allowed)
        {
            throwing.Throw(Animations.Now);
            Throwing.Shine(light);
        }
        _ = Told(FormattableString.Invariant($"BIRTH.throws({(Animations.Allowed ? "true" : "false")},{from.X:0},{from.Y:0})"));
    }

    private async Task Told(string script)
    {
        try { await page.Run(script); }
        catch (Exception error) when (error is System.Runtime.InteropServices.COMException or InvalidOperationException or NullReferenceException) { }
    }

    private void Place()
    {
        if (app.Settings.BoardPlace is [var left, var top, var width, var height] && Seen(new Rect(left, top, Math.Max(width, MinWidth), Math.Max(height, MinHeight))) is { } at)
            (WindowStartupLocation, Left, Top, Width, Height) = (WindowStartupLocation.Manual, at.Left, at.Top, at.Width, at.Height);
        // After the window has its place, or it would cover another screen.
        if (app.Settings.BoardMaximized) SourceInitialized += (_, _) => WindowState = WindowState.Maximized;
    }

    /// <summary>Null when the screen it was on is gone: the header has to be in reach.</summary>
    internal static Rect? Seen(Rect place)
    {
        var screens = new Rect(SystemParameters.VirtualScreenLeft, SystemParameters.VirtualScreenTop, SystemParameters.VirtualScreenWidth, SystemParameters.VirtualScreenHeight);
        var header = Rect.Intersect(screens, new Rect(place.X, place.Y, place.Width, 40));
        return !header.IsEmpty && header.Width >= 200 && header.Height >= 20 ? place : null;
    }

    private void Remember()
    {
        if (app.Still || !IsVisible || WindowState == WindowState.Minimized || RestoreBounds is not { IsEmpty: false } at) return;
        (app.Settings.BoardMaximized, app.Settings.BoardPlace) = (WindowState == WindowState.Maximized, [at.Left, at.Top, at.Width, at.Height]);
        app.Keep();
    }

    internal void ShowState()
    {
        Title = Phrases.Name;
        settings.Content = Speech.Text("menu.settings");
        var now = app.State;
        page.Show(now is { Stage: BoardStage.Works, Reading: false, Address: { } address } ? Links.Page(address, Speech.Russian, app.Theme.Dark, app.Theme.Pair.Id) : null);
        (noteText.Text, noteRead.Content) = (app.Problem, Speech.Text("board.read"));
        note.Visibility = app.Problem != "" && now.Stage is not (BoardStage.Moving or BoardStage.NotMoved) ? Visibility.Visible : Visibility.Collapsed;
        Tell();
    }

    /// <summary>Out of the icon near the clock.</summary>
    internal void Open() => FrameFlight.Open(this, sign, app.NearClock);

    internal void CloseForGood()
    {
        ending = true;
        Close();
    }

    protected override void OnClosing(CancelEventArgs e)
    {
        base.OnClosing(e);
        Remember();
        if (e.Cancel || ending) return;
        e.Cancel = true; // The cross only hides the window.
        Dispatcher.BeginInvoke(() => FrameFlight.Hide(this, sign, app.NearClock));
    }

    private void Wake()
    {
        var on = IsVisible && WindowState != WindowState.Minimized;
        since = on && !page.Ready ? since ?? Environment.TickCount64 : null;
        page.Wake(on);
        Tell();
    }

    /// <summary>The page is drawn. A flower that has only just come would flash, so it stays for a moment, then goes out.</summary>
    private async Task Leave()
    {
        if (!Animations.Allowed || since is not { } from) return;
        var hold = Timings.Get("load-hold").Seconds * 1000 - (Environment.TickCount64 - from);
        if (hold > 0) await Task.Delay((int)hold);
        if (since == null) return; // The window is hidden: nobody sees it.
        var fade = TimeSpan.FromSeconds(Timings.Get("load-fade").Seconds);
        message.BeginAnimation(OpacityProperty, new DoubleAnimation(0, fade));
        await Task.Delay(fade);
    }

    /// <summary>The words that stand in the place of the page while it is not there.</summary>
    private void Tell()
    {
        message.Visibility = page.Ready ? Visibility.Collapsed : Visibility.Visible;
        if (page.Ready)
        {
            since = null;
            message.BeginAnimation(OpacityProperty, null);
        }
        else if (IsVisible && WindowState != WindowState.Minimized) since ??= Environment.TickCount64;
        var now = app.State;
        var waits = !page.Ready && !page.Unable && !page.Late && now.Stage is BoardStage.Moving or BoardStage.Starting or BoardStage.Works;
        // The board may know already that nobody waits, but its page is not here yet.
        Moves.Words(state, waits && now is { Stage: BoardStage.Works, Reading: false, Waits.Count: 0 } ? Speech.Text("board.starting") : Phrases.State(now));
        if (waits) flower.Check(Animations.Now);
        else flower.Answer(page.Ready ? true : null, Animations.Now);
        if (!waits)
        {
            pressed = null;
            words.MinHeight = 0;
        }
        if (page.Ready) return;
        var (say, more) = now switch
        {
            { Stage: BoardStage.Moving } => (Speech.Text("board.moving"), Speech.Text("board.moving-more")),
            { Stage: BoardStage.NotMoved } => (Speech.Text("board.not-moved"), Speech.Text("board.not-moved-more")),
            { Stage: BoardStage.Broken } => (Speech.Text("board.broken"), Speech.Text("board.broken-more")),
            { Stage: BoardStage.Failed } => (Speech.Text("board.failed"), Speech.Text("board.failed-more")),
            { Stage: BoardStage.Works } when page.Unable => (Speech.Text("page.unable"), Speech.Text("page.unable-more")),
            { Stage: BoardStage.Works } when page.Late => (Speech.Text("page.late"), Speech.Text("page.late-more")),
            { Stage: BoardStage.Works, Reading: true } => (Speech.Text("board.reading"), Speech.Text("board.reading-more")),
            _ => (Speech.Text("board.starting"), Speech.Text("board.starting-more")),
        };
        (title.Text, about.Text, detail.Text) = (say, more, now switch
        {
            { Stage: BoardStage.NotMoved } => app.Problem,
            { Stage: BoardStage.Works, Reading: true, Read: var (done, all) } => Speech.Text("board.reading-done", done, all),
            _ => "",
        });
        detail.Visibility = detail.Text == "" ? Visibility.Collapsed : Visibility.Visible;
        Offer(pressed ?? now.Stage);
        (main.IsEnabled, other.IsEnabled) = (!waits, !waits);
    }

    /// <summary>What can be done at this stage.</summary>
    private void Offer(BoardStage stage)
    {
        (string Text, Action Act)? first = null, second = null;
        switch (stage)
        {
            case BoardStage.NotMoved:
                (first, second) = ((Speech.Text("board.again"), app.Adopt), (Speech.Text("board.without-old"), app.StartWithoutOld));
                break;
            case BoardStage.Broken:
                first = (Speech.Text("board.releases"), () => Links.Open($"https://github.com/{app.Services.App.Repo}/releases"));
                break;
            case BoardStage.Failed:
                (first, second) = ((Speech.Text("board.again"), app.Retry), (Speech.Text("sections.write"), () => app.ShowSettings(other, SettingsWindow.Write)));
                break;
            case BoardStage.Works when page.Unable:
                (first, second) = ((Speech.Text("page.browser"), () => { if (app.State.Address is { } address) Links.Open(address.AbsoluteUri); }), (Speech.Text("page.webview"), () => Links.Open(WebViewPage)));
                break;
            case BoardStage.Works when page.Late || pressed == BoardStage.Works:
                first = (Speech.Text("board.again"), page.Again);
                break;
        }
        (main.Content, mainAction, main.Visibility) = (first?.Text, first?.Act, first == null ? Visibility.Collapsed : Visibility.Visible);
        (other.Content, otherAction, other.Visibility) = (second?.Text, second?.Act, second == null ? Visibility.Collapsed : Visibility.Visible);
    }

    /// <summary>The words that come next may be shorter: the button must not move from under the mouse.</summary>
    private void Press(Action? act)
    {
        (pressed, words.MinHeight) = (app.State.Stage, words.ActualHeight);
        act?.Invoke();
    }

    private static TextBlock Block(string style)
    {
        var block = new TextBlock { TextWrapping = TextWrapping.Wrap };
        block.SetResourceReference(StyleProperty, style);
        return block;
    }
}
