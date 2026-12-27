namespace BusyEyebright;

/// <summary>Settings, the journal and everything the board keeps. It lives outside the program: an update replaces that folder.</summary>
internal static class AppFolder
{
    /// <summary>Of the usual program, also while a trial works in a folder of its own.</summary>
    internal static string Usual { get; set; } = System.IO.Path.Combine(
        Environment.GetEnvironmentVariable("LOCALAPPDATA") ?? System.IO.Path.GetTempPath(), "busy-eyebright"); // The test of the installer gives its own folder.

    internal static string Path { get; set; } = Usual;

    internal static string Of(string name) => System.IO.Path.Combine(Path, name);
}
