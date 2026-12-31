using System.ComponentModel;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Text.RegularExpressions;
using BusyGarden.Wpf;

namespace BusyEyebright;

/// <summary>
/// Architects whose tools still run from the folder of the program: an older version has begun them. An update replaces that folder and would take the tools away.
/// Newer ones live among the data, board/lodging.py, and do not mind. installer/processes.ps1 looks for the same.
/// </summary>
internal static partial class Architects
{
    /// <summary>Their names, as the board shows them.</summary>
    /// <param name="python">Python of the installed program.</param>
    internal static string[] Old(string python)
    {
        var found = new List<string>();
        foreach (var process in Process.GetProcessesByName(Path.GetFileNameWithoutExtension(python)))
            using (process)
                try
                {
                    if (string.Equals(process.MainModule?.FileName, python, StringComparison.OrdinalIgnoreCase) && Paper(Command(process.Handle)) is { } paper) found.Add(Name(paper));
                }
                catch (Exception error) when (error is Win32Exception or InvalidOperationException) { } // It is gone, or it is not ours.
        return [.. found.Distinct().Order(StringComparer.CurrentCulture)];
    }

    /// <summary>The paper of an architect from the command its server was started with, null for any other program.</summary>
    internal static string? Paper(string command) => Server().Match(command) is { Success: true } match ? match.Groups[1].Value : null;

    /// <summary>The paper is named by the beginning of the word its architect has, and lies beside the list of all of them.</summary>
    internal static string Name(string paper)
    {
        try
        {
            using var all = JsonDocument.Parse(File.ReadAllText(Path.Combine(Path.GetDirectoryName(Path.GetDirectoryName(paper))!, "board-leads.json")));
            foreach (var lead in all.RootElement.EnumerateArray())
                if (lead.GetProperty("token").GetString()!.StartsWith(Path.GetFileNameWithoutExtension(paper), StringComparison.Ordinal)) return lead.GetProperty("title").GetString()!;
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or JsonException or InvalidOperationException or KeyNotFoundException or ArgumentException or NullReferenceException) { }
        return Speech.Text("architects.nameless");
    }

    private static string Command(nint process)
    {
        const int commandLine = 60;
        var room = Marshal.AllocHGlobal(70_000); // The longest command of Windows is 32 767 letters.
        try
        {
            return NtQueryInformationProcess(process, commandLine, room, 70_000, out _) == 0 ? Marshal.PtrToStringUni(Marshal.ReadIntPtr(room, IntPtr.Size), (ushort)Marshal.ReadInt16(room) / 2) : "";
        }
        finally { Marshal.FreeHGlobal(room); }
    }

    [GeneratedRegex(@"[\\/]architect\.py""?\s+""?([^""]+\.json)""?\s*$")]
    private static partial Regex Server();

    [DllImport("ntdll")]
    private static extern int NtQueryInformationProcess(nint process, int what, nint into, int size, out int need);
}
