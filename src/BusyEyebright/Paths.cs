using System.Text.RegularExpressions;

namespace BusyEyebright;

/// <summary>Files dropped on a terminal, as the terminal of Windows writes them for the program in it.</summary>
internal static partial class Paths
{
    [GeneratedRegex(@"^\\\\(wsl\.localhost|wsl\$)\\[^\\]+", RegexOptions.IgnoreCase)]
    private static partial Regex Distribution();

    [GeneratedRegex("^[A-Za-z]:")]
    private static partial Regex Drive();

    [GeneratedRegex(@"^[\p{L}\p{N}_./+:@%,=-]+$")]
    private static partial Regex Simple(); // For a shell of Linux.

    internal static string Words(IEnumerable<string> paths, bool linux) => string.Join(' ', paths.Select(path => linux ? Shell(Linux(path)) : path.Contains(' ') ? $"\"{path}\"" : path));

    /// <summary>The same file as a Linux of this computer sees it.</summary>
    internal static string Linux(string path)
    {
        if (Distribution().Match(path) is { Success: true } at) path = path[at.Length..] is "" ? "/" : path[at.Length..];
        else if (Drive().IsMatch(path)) path = "/mnt/" + char.ToLowerInvariant(path[0]) + path[2..];
        else return path; // A folder of another computer has no place there.
        return path.Replace('\\', '/');
    }

    private static string Shell(string path) => Simple().IsMatch(path) ? path : "'" + path.Replace("'", @"'\''") + "'";
}
