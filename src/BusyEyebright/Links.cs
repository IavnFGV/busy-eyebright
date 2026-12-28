using System.ComponentModel;
using System.Diagnostics;

namespace BusyEyebright;

/// <summary>What may open inside the window and what goes to another program.</summary>
internal static class Links
{
    internal static bool Inside(string address, Uri? board) =>
        board != null && Uri.TryCreate(address, UriKind.Absolute, out var uri) && uri.Scheme == board.Scheme && uri.Host == board.Host && uri.Port == board.Port && uri.UserInfo == "";

    internal static bool Outside(string address) =>
        Uri.TryCreate(address, UriKind.Absolute, out var uri) && uri.Scheme is "http" or "https" or "codex";

    internal static Uri Page(Uri board, bool russian, bool dark, string pair) => new(board, $"/?app=1&lang={(russian ? "ru" : "en")}&theme={(dark ? "dark" : "light")}&pair={pair}");

    /// <summary>The same page with nothing but chats. Which ones, it takes from the end of the address.</summary>
    internal static Uri Chats(Uri board, bool russian, bool dark, string pair) => new(Page(board, russian, dark, pair).AbsoluteUri + "&chats=1");

    /// <returns>False when it is not allowed or nothing on the computer opens it.</returns>
    internal static bool Open(string address)
    {
        if (!Outside(address)) return false;
        try
        {
            using var _ = Process.Start(new ProcessStartInfo(new Uri(address).AbsoluteUri) { UseShellExecute = true });
            return true;
        }
        catch (Exception error) when (error is Win32Exception or InvalidOperationException) { return false; }
    }
}
