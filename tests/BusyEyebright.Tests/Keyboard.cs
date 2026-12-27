using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Automation.Peers;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Interop;
using BusyGarden.Wpf;
using Xunit;
using Keys = System.Windows.Input.Keyboard;

namespace BusyEyebright.Tests;

/// <summary>
/// Goes through the settings, the menu and the messages of the board with real keys. The window has to be the active one for this,
/// so it is done on GitHub and never on the computer of a person: it would take the keyboard away.
/// </summary>
internal static class Keyboard
{
    internal static async Task Walk(App app, BoardWindow board, SettingsWindow settings)
    {
        List<string> problems = [];
        var list = Tests.Parts<ListBox>(settings).First();
        settings.Section = 0;
        await Active(settings);
        Assert.True(((ListBoxItem)list.SelectedItem).Focus());
        await Press(Key.Down); // The frame comes only to what was reached with a key.
        await Press(Key.Up);
        foreach (var section in Enumerable.Range(0, settings.Count))
        {
            if (section > 0) await Press(Key.Down);
            Assert.Equal(section, settings.Section);
            problems.AddRange(await Around(settings, $"section {section}"));
        }

        // The question: Esc leaves everything and goes back to the button.
        settings.Section = 1;
        await Pictures.Settle();
        for (var i = 0; i < 60 && Focused() != "Reset settings"; i++) await Press(Key.Tab);
        await Press(Key.Enter);
        Assert.Equal("Cancel", Focused());
        problems.AddRange(await Around(settings, "question"));
        await Press(Key.Escape);
        Assert.Equal(("Reset settings", true), (Focused(), settings.IsVisible));

        var menu = app.Menu!;
        (menu.Left, menu.Top) = (settings.Left, 0);
        menu.Show();
        await Active(menu);
        Tests.Parts<Button>(menu).First().Focus(); // As the menu does when it opens by the icon.
        await Pictures.Settle();
        problems.AddRange(await Around(menu, "menu"));
        await Press(Key.Escape);
        Assert.False(menu.IsVisible);

        var works = app.State;
        app.Pretend(new(BoardStage.Failed));
        await Active(board);
        await Press(Key.Tab);
        problems.AddRange(await Around(board, "board"));
        app.Pretend(works);
        Assert.True(problems.Count == 0, string.Join("\n", problems));
    }

    /// <summary>Tab until it comes back to where it started.</summary>
    private static async Task<List<string>> Around(Window window, string where)
    {
        List<string> problems = [];
        List<FrameworkElement> seen = [];
        while (seen.Count < 60 && Keys.FocusedElement is FrameworkElement now && !seen.Contains(now))
        {
            seen.Add(now);
            if (string.IsNullOrWhiteSpace(UIElementAutomationPeer.CreatePeerForElement(now)?.GetName())) problems.Add($"{where}: no name, {Tell(now)}");
            if (!Framed(now)) problems.Add($"{where}: no frame, {Tell(now)}");
            await Press(Key.Tab);
        }
        if (Keys.FocusedElement != seen.FirstOrDefault()) problems.Add($"{where}: Tab does not come back to the beginning");
        problems.AddRange(Tests.Parts<Control>(window)
            .Where(part => part is ButtonBase or TextBoxBase && part is { IsVisible: true, IsEnabled: true, TemplatedParent: null or Window } && !seen.Contains(part))
            .Select(part => $"{where}: Tab does not reach {Tell(part)}"));
        return problems;
    }

    // The frame is an adorner; a field changes its own edge.
    private static bool Framed(FrameworkElement element) => element is TextBoxBase
        ? Tests.Parts<Border>(element).Any(border => border.BorderBrush == element.FindResource("Accent"))
        : AdornerLayer.GetAdornerLayer(element)?.GetAdorners(element)?.Any(adorner => adorner.GetType().Name == "FocusVisualAdorner") == true;

    private static string Focused() => (Keys.FocusedElement as ContentControl)?.Content as string ?? "";

    private static string Tell(FrameworkElement element) =>
        string.Join(" ", new[] { element.GetType().Name, element.Name, (element as ContentControl)?.Content as string }.Where(part => !string.IsNullOrEmpty(part)));

    private static bool Taken => GetWindowThreadProcessId(GetForegroundWindow(), out var owner) != 0 && owner == Environment.ProcessId;

    private static async Task Active(Window window)
    {
        window.Activate();
        SetForegroundWindow(new WindowInteropHelper(window).Handle);
        await Pictures.Settle();
        Assert.True(window.IsActive && Taken, $"{window.Title} is not active, {window.IsActive}, {Taken}");
    }

    private static async Task Press(Key key)
    {
        Assert.True(Taken, $"Another program has the keyboard before {key}");
        var code = (byte)KeyInterop.VirtualKeyFromKey(key);
        var extended = key is Key.Down or Key.Up ? 1u : 0;
        keybd_event(code, 0, extended, 0);
        keybd_event(code, 0, extended | 2, 0);
        await Pictures.Settle();
    }

    [DllImport("user32.dll")] private static extern nint GetForegroundWindow();
    [DllImport("user32.dll")] private static extern bool SetForegroundWindow(nint window);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(nint window, out int process);
    [DllImport("user32.dll")] private static extern void keybd_event(byte key, byte scan, uint flags, nint extra);
}
