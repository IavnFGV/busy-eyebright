using System.Runtime.InteropServices;
using System.Text;
using System.Windows;
using System.Windows.Interop;
using System.Windows.Media;
using BusyGarden.Wpf;
using Xunit;

namespace BusyEyebright.Tests;

/// <summary>
/// Films the screen while a dark window opens: not one frame may be white. An eye misses such a flash.
/// Only on GitHub: the windows are really on the screen here.
/// </summary>
internal static class Flash
{
    private const int Wide = 1000, High = 740;

    internal static async Task Watch(App app, BoardWindow board, SettingsWindow settings)
    {
        app.Theme.Choose(ThemeChoice.Dark);
        // Something calm behind, so that every bright point is ours.
        var back = new Window { WindowStyle = WindowStyle.None, ResizeMode = ResizeMode.NoResize, Background = Brushes.SteelBlue, Left = 0, Top = 0, Width = Wide, Height = High, ShowActivated = false, ShowInTaskbar = false, Topmost = true };
        back.Show();
        (board.Width, board.Height, settings.Width, settings.Height) = (900, 640, 792, 592);
        foreach (var window in new Window[] { board, settings })
        {
            window.Hide();
            (window.Left, window.Top, window.Topmost) = (40, 30, true);
        }
        await Pictures.Settle();
        for (var i = 0; i < 120 && White() >= .02; i++) await Task.Delay(500); // A message of Windows may lie over everything, it goes away by itself.
        Assert.True(White() < .02, $"Something else is on the screen, {White():P1} of it is white. {Above(new WindowInteropHelper(back).Handle)}");

        board.Page.Stop(); // As at the first start: the browser is made anew.
        await Film("the board, the first time", () => { board.Show(); board.ShowState(); }, () => board.Page.Ready);
        board.Hide();
        await Film("the board again", board.Show, () => board.Page.Ready);
        board.Hide();
        await Film("the settings", settings.Show, () => true);
        settings.Hide();
        Animations.User = true;
        await Film("the settings from the clock", () => settings.OpenFrom(new Rect(900, 680, 24, 24)), () => true);
        Animations.User = false;

        foreach (var window in new Window[] { board, settings }) (window.Left, window.Topmost) = (-20000, false);
        back.Close();
        board.Show();
        settings.Show();
        app.Theme.Choose(ThemeChoice.System);
        await Pictures.Settle();
    }

    private static async Task Film(string what, Action open, Func<bool> done)
    {
        using var stop = new CancellationTokenSource();
        var film = Task.Run(() =>
        {
            var frames = new List<double>();
            while (!stop.IsCancellationRequested) frames.Add(White());
            return frames;
        });
        await Task.Delay(100);
        open();
        for (var i = 0; i < 300 && !done(); i++) await Task.Delay(100);
        await Task.Delay(1500);
        stop.Cancel();
        var frames = await film;
        Console.WriteLine($"{what}: {frames.Count} frames, white at most {frames.Max():P1}, at the end {frames[^1]:P1}");
        Assert.True(done(), $"{what}: has not opened");
        Assert.True(frames.Count > 10, $"{what}: only {frames.Count} frames");
        Assert.NotEqual(frames[0], frames[^1]); // The window has come.
        Assert.True(frames.Max() < frames[^1] + .03, $"{what}: a white flash, {frames.Max():P1} of the screen");
    }

    /// <summary>The visible windows that lie over the given one: whose they are is not seen from the share of white.</summary>
    private static string Above(nint back)
    {
        var found = new List<string>();
        for (var window = GetWindow(back, 3); window != 0; window = GetWindow(window, 3)) // GW_HWNDPREV
        {
            if (!IsWindowVisible(window)) continue;
            var (name, title) = (new StringBuilder(200), new StringBuilder(200));
            GetClassName(window, name, 200);
            GetWindowText(window, title, 200);
            GetWindowRect(window, out var at);
            GetWindowThreadProcessId(window, out var process);
            found.Add($"{name} \"{title}\" of process {process} at {at.Left},{at.Top}-{at.Right},{at.Bottom}");
        }
        return $"We are process {Environment.ProcessId}. Over it: {string.Join("; ", found)}";
    }

    /// <summary>The share of nearly white points of the screen.</summary>
    private static double White()
    {
        var screen = GetDC(0);
        var memory = CreateCompatibleDC(screen);
        var bitmap = CreateCompatibleBitmap(screen, Wide, High);
        var old = SelectObject(memory, bitmap);
        BitBlt(memory, 0, 0, Wide, High, screen, 0, 0, 0x40CC0020); // SRCCOPY with the transparent windows.
        SelectObject(memory, old);
        var header = new Header { Size = 40, Width = Wide, Height = -High, Planes = 1, Bits = 32 };
        var points = new uint[Wide * High];
        GetDIBits(memory, bitmap, 0, High, points, ref header, 0);
        DeleteObject(bitmap);
        DeleteDC(memory);
        ReleaseDC(0, screen);
        return points.Count(point => (point & 0xFF) > 235 && (point >> 8 & 0xFF) > 235 && (point >> 16 & 0xFF) > 235) / (double)points.Length;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct Header { public int Size, Width, Height; public short Planes, Bits; public int Compression, Image, X, Y, Used, Important; }

    [StructLayout(LayoutKind.Sequential)]
    private struct Edges { public int Left, Top, Right, Bottom; }

    [DllImport("user32.dll")] private static extern nint GetWindow(nint window, uint which);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(nint window);
    [DllImport("user32.dll")] private static extern bool GetWindowRect(nint window, out Edges at);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(nint window, out uint process);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetClassName(nint window, StringBuilder text, int most);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetWindowText(nint window, StringBuilder text, int most);
    [DllImport("user32.dll")] private static extern nint GetDC(nint window);
    [DllImport("user32.dll")] private static extern int ReleaseDC(nint window, nint canvas);
    [DllImport("gdi32.dll")] private static extern nint CreateCompatibleDC(nint canvas);
    [DllImport("gdi32.dll")] private static extern nint CreateCompatibleBitmap(nint canvas, int width, int height);
    [DllImport("gdi32.dll")] private static extern nint SelectObject(nint canvas, nint thing);
    [DllImport("gdi32.dll")] private static extern bool BitBlt(nint to, int x, int y, int width, int height, nint from, int left, int top, uint how);
    [DllImport("gdi32.dll")] private static extern int GetDIBits(nint canvas, nint bitmap, uint first, uint count, [Out] uint[] points, ref Header header, uint usage);
    [DllImport("gdi32.dll")] private static extern bool DeleteObject(nint thing);
    [DllImport("gdi32.dll")] private static extern bool DeleteDC(nint canvas);
}
