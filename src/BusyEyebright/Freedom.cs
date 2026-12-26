using System.IO;
using System.Runtime.InteropServices;
using Microsoft.CSharp.RuntimeBinder;

namespace BusyEyebright;

/// <summary>
/// An installer may pass its guard to the program it starts: neither the program nor the chats begun from it then open folders that are links (junctions).
/// The guard cannot be taken off, so the desktop starts the program anew: what the desktop starts has no such guard.
/// </summary>
internal static class Freedom
{
    /// <summary>Only one more try: a program that is guarded again goes on as it is.</summary>
    internal const string Again = "--again";
    private const int RedirectionTrust = 16, Enforced = 1;

    internal static bool Lacks => GetProcessMitigationPolicy(-1, RedirectionTrust, out var flags, sizeof(int)) && (flags & Enforced) != 0;

    internal static bool Start(string[] arguments)
    {
        try
        {
            const int desktop = 8, needsDispatch = 1;
            dynamic windows = Activator.CreateInstance(Type.GetTypeFromCLSID(new("9BA05972-F6A8-11CF-A442-00A0C90A8F39"), true)!)!;
            object nowhere = 0, root = 0;
            var handle = 0;
            var shell = windows.FindWindowSW(ref nowhere, ref root, desktop, ref handle, needsDispatch);
            if (shell == null) return false;
            shell.Document.Application.ShellExecute(Environment.ProcessPath!, string.Join(' ', arguments), Path.GetDirectoryName(Environment.ProcessPath), "open", 1);
            return true;
        }
        catch (Exception error) when (error is COMException or RuntimeBinderException or InvalidCastException or MissingMemberException or ArgumentException) { return false; } // No desktop, for example.
    }

    [DllImport("kernel32")]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetProcessMitigationPolicy(nint process, int policy, out int flags, nint size);
}
