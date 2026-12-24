namespace BusyEyebright;

/// <summary>Settings, the journal and everything the board keeps. It lives outside the program: an update replaces that folder.</summary>
internal static class AppFolder
{
    internal static string Path { get; set; } = System.IO.Path.Combine(
        Environment.GetEnvironmentVariable("LOCALAPPDATA") ?? System.IO.Path.GetTempPath(), "busy-eyebright"); // The test of the installer gives its own folder.

    internal static string Of(string name) => System.IO.Path.Combine(Path, name);
}
