using System.Windows;
using System.Windows.Controls;
using BusyGarden.Wpf;

namespace BusyEyebright;

/// <summary>Chats taken off the board: one or several, side by side. Closing it stops no chat.</summary>
internal sealed class ChatWindow : Window
{
    private const double Column = 1080, Step = 32; // 120 letters of a terminal in a row.
    private readonly App app;
    private readonly PageView page = new();
    private readonly List<string> keys;
    private readonly TextBlock words = new() { TextWrapping = TextWrapping.Wrap, Margin = new Thickness(24), VerticalAlignment = VerticalAlignment.Center };

    internal ChatWindow(App app, string key, int before)
    {
        (this.app, keys) = (app, [key]);
        (Width, Height, MinWidth, MinHeight) = (Math.Min(Column, SystemParameters.WorkArea.Width * .9), Math.Min(780, SystemParameters.WorkArea.Height * .9), 340, 320);
        (WindowStartupLocation, UseLayoutRounding) = (WindowStartupLocation.CenterScreen, true);
        SetResourceReference(BackgroundProperty, "Surface");
        SetResourceReference(ForegroundProperty, "Ink");
        SetResourceReference(FontFamilyProperty, "TextFont");
        SetResourceReference(FontSizeProperty, "TextSize");
        WindowFrame.Follow(this);
        // The next window does not cover the one before it.
        if (!app.Still && app.Settings.ChatPlace is [var left, var top, var width, var height]
            && BoardWindow.Seen(new Rect(left + before * Step, top + before * Step, Math.Max(width, MinWidth), Math.Max(height, MinHeight))) is { } at)
            (WindowStartupLocation, Left, Top, Width, Height) = (WindowStartupLocation.Manual, at.Left, at.Top, at.Width, at.Height);
        words.SetResourceReference(StyleProperty, "BodyText");
        Content = new Grid { Children = { words, page } };

        page.Tab = Tab();
        page.Asked += app.Ask;
        app.Terminals.Serve(page);
        page.Titled += title => Title = title;
        page.Changed += ShowState;
        page.Failed += error => app.Diary.Failed("page", error);
        page.Did += (what, problem, took) => app.Diary.Often($"{what}|chat", what, problem, took, ("window", "chat"));
        app.Theme.Changed += ShowState;
        Speech.Changed += ShowState;
        IsVisibleChanged += (_, _) => Wake();
        StateChanged += (_, _) => Wake();
        Closing += (_, _) => Remember();
        Closed += (_, _) =>
        {
            app.Theme.Changed -= ShowState;
            Speech.Changed -= ShowState;
            page.Stop();
            app.Terminals.Leave(page);
        };
        Title = Phrases.Name;
        ShowState();
    }

    internal PageView Page => page;
    internal IReadOnlyList<string> Keys => keys;

    internal void ShowState()
    {
        page.Show(app.State is { Stage: BoardStage.Works, Reading: false, Address: { } address } ? Links.Chats(address, Speech.Russian, app.Theme.Dark, app.Theme.Pair.Id) : null);
        words.Text = page.Unable ? Speech.Text("page.unable") : page.Late ? Speech.Text("page.late") : Speech.Text("board.starting");
        words.Visibility = page.Ready ? Visibility.Collapsed : Visibility.Visible;
    }

    /// <summary>One more chat beside those that are here.</summary>
    internal async void Take(string key)
    {
        keys.Add(key);
        page.Tab = Tab();
        if (WindowState == WindowState.Normal && !app.Still)
        {
            Width = Math.Max(Width, Math.Min(keys.Count * Column * .8, SystemParameters.WorkArea.Width));
            Left = Math.Max(SystemParameters.VirtualScreenLeft, Math.Min(Left, SystemParameters.VirtualScreenLeft + SystemParameters.VirtualScreenWidth - Width));
        }
        Come();
        if (!page.Ready) return; // It will take them from the address.
        try { await page.Run($"chats([{string.Join(',', keys.Select(each => $"'{each}'"))}])"); }
        catch (Exception error) when (error is System.Runtime.InteropServices.COMException or InvalidOperationException or NullReferenceException) { }
    }

    /// <summary>The page has already taken the chat away. A window without chats is not needed.</summary>
    internal void Leave(string key)
    {
        keys.Remove(key);
        page.Tab = Tab();
        if (keys.Count == 0) Close();
    }

    internal void Come()
    {
        if (WindowState == WindowState.Minimized) SystemCommands.RestoreWindow(this);
        if (!app.Still) Activate();
    }

    private string Tab() => "#!" + string.Join(',', keys);

    private void Wake() => page.Wake(IsVisible && WindowState != WindowState.Minimized);

    private void Remember()
    {
        if (app.Still || RestoreBounds is not { IsEmpty: false } at) return;
        app.Settings.ChatPlace = [at.Left, at.Top, at.Width, at.Height];
        app.Keep();
    }
}
