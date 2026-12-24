using System.Diagnostics;
using System.IO;

namespace BusyEyebright;

/// <summary>Python and the program of the board: beside this program, or in the repository when it runs from the sources.</summary>
/// <param name="Python">It may be absent in the sources until installer/fetch-python.ps1 has run.</param>
internal sealed record BoardFiles(string Python, string Service)
{
    private string Program => Path.Combine(Service, "bin", "claude-board");
    internal string Pages => Path.Combine(Service, "board");
    internal bool Whole => File.Exists(Python) && File.Exists(Program);

    internal static BoardFiles Find(string folder)
    {
        for (var up = new DirectoryInfo(folder); up != null; up = up.Parent)
            if (!Directory.Exists(Path.Combine(folder, "service")) && File.Exists(Path.Combine(up.FullName, "bin", "claude-board")))
                return new(Path.Combine(up.FullName, "runtime", "python", "python.exe"), up.FullName);
        return new(Path.Combine(folder, "python", "python.exe"), Path.Combine(folder, "service"));
    }

    /// <summary>Without a window. The board opens terminals for chats, and they must not think they were started from inside another chat.</summary>
    /// <exception cref="FileNotFoundException">The program is not whole.</exception>
    internal ProcessStartInfo Command(params string[] arguments)
    {
        if (!Whole) throw new FileNotFoundException();
        var start = Quiet(Python, ["-B", Program, .. arguments, "--data", AppFolder.Path]);
        foreach (var name in start.Environment.Keys.Where(name => name.StartsWith("CLAUDE", StringComparison.OrdinalIgnoreCase)).ToArray()) start.Environment.Remove(name);
        if (start.Environment.TryGetValue("USERPROFILE", out var home) && Directory.Exists(home)) start.WorkingDirectory = home;
        return start;
    }

    internal static ProcessStartInfo Quiet(string program, IEnumerable<string> arguments) => new(program, arguments)
    {
        UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
        StandardOutputEncoding = System.Text.Encoding.UTF8, StandardErrorEncoding = System.Text.Encoding.UTF8,
    };
}
