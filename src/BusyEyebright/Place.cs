using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Windows;
using BusyGarden.Wpf;
using Microsoft.Web.WebView2.Core;
using Microsoft.Win32;

namespace BusyEyebright;

/// <summary>Where the program works and what happens around it. No names, no paths.</summary>
internal static class Place
{
    internal static (string, object?)[] Now(Theme theme, bool installed) =>
    [
        ("windows", Environment.OSVersion.Version.ToString(3)), ("windows_language", CultureInfo.InstalledUICulture.Name), ("language", CultureInfo.CurrentUICulture.Name),
        ("screens", Screens()), ("dark", theme.Dark), ("dark_taskbar", Theme.TaskbarDark), ("contrast", theme.Contrast), ("windows_animation", SystemParameters.ClientAreaAnimation),
        ("disk_free_gb", Free()), ("remote", SystemParameters.IsRemoteSession), ("power", SystemParameters.PowerLineStatus.ToString()), ("webview", WebView()), ("installed", installed),
    ];

    /// <summary>Size and scale of every screen, the main one first: 3840x2160@200, 1920x1080@100.</summary>
    internal static string Screens()
    {
        var found = new List<(bool Second, string Text)>();
        EnumDisplayMonitors(0, 0, (nint screen, nint _, ref Edges at, nint _) =>
        {
            var scale = GetDpiForMonitor(screen, 0, out var dpi, out _) == 0 ? dpi * 100 / 96 : 0;
            found.Add(((at.Left, at.Top) != (0, 0), $"{at.Right - at.Left}x{at.Bottom - at.Top}@{scale}"));
            return true;
        }, 0);
        return string.Join(", ", found.OrderBy(one => one.Second).Take(8).Select(one => one.Text));
    }

    private static long? Free()
    {
        try { return new DriveInfo(Path.GetPathRoot(Path.GetFullPath(AppFolder.Path))!).AvailableFreeSpace / 1_000_000_000; }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or ArgumentException) { return null; }
    }

    /// <summary>It shows the board. Its version is not a secret, unlike the folder it lies in.</summary>
    private static string WebView()
    {
        try { return CoreWebView2Environment.GetAvailableBrowserVersionString(); }
        catch (Exception error) when (error is WebView2RuntimeNotFoundException or COMException or IOException) { return "no"; }
    }

    /// <summary>Windows says nothing about who has started a program. The one in Run comes right after the shell.</summary>
    internal static string StartedBy(bool updated)
    {
        if (updated) return "update";
        if (!StartupRegistration.IsEnabled()) return "person";
        using var own = Process.GetCurrentProcess();
        foreach (var shell in Process.GetProcessesByName("explorer"))
            using (shell)
                try
                {
                    if (shell.SessionId == own.SessionId && (own.StartTime - shell.StartTime).Duration() < TimeSpan.FromMinutes(3)) return "windows";
                }
                catch (Exception error) when (error is Win32Exception or InvalidOperationException) { }
        return "person";
    }

    /// <summary>After sleep, a lock or another screen the program and Windows behave in another way.</summary>
    /// <returns>Ends the listening.</returns>
    internal static Action Follow(Diary diary)
    {
        void Session(object _, SessionSwitchEventArgs e) => diary.Changed("session", ("what", e.Reason.ToString()));
        void Power(object _, PowerModeChangedEventArgs e)
        {
            if (e.Mode != PowerModes.StatusChange) diary.Changed("sleep", ("what", e.Mode.ToString()));
        }
        void Shown(object? _, EventArgs e) => diary.Changed("screens", ("screens", Screens()));
        SystemEvents.SessionSwitch += Session;
        SystemEvents.PowerModeChanged += Power;
        SystemEvents.DisplaySettingsChanged += Shown;
        return () =>
        {
            SystemEvents.SessionSwitch -= Session;
            SystemEvents.PowerModeChanged -= Power;
            SystemEvents.DisplaySettingsChanged -= Shown;
        };
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct Edges { public int Left, Top, Right, Bottom; }
    private delegate bool Told(nint screen, nint canvas, ref Edges at, nint data);
    [DllImport("user32.dll")] private static extern bool EnumDisplayMonitors(nint canvas, nint clip, Told told, nint data);
    [DllImport("shcore.dll")] private static extern int GetDpiForMonitor(nint screen, int kind, out uint x, out uint y);
}
