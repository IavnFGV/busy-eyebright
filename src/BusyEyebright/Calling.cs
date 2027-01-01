using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Interop;

namespace BusyEyebright;

/// <summary>The button of a window on the taskbar flashes until the person comes: something in it waits for an answer.</summary>
internal static class Calling
{
    private const uint All = 3, UntilSeen = 12; // FLASHW_ALL, FLASHW_TIMERNOFG

    [StructLayout(LayoutKind.Sequential)]
    private struct Flashing
    {
        public uint Size;
        public nint Window;
        public uint How, Times, Pause;
    }

    [DllImport("user32.dll")]
    private static extern bool FlashWindowEx(in Flashing how);

    internal static void Flash(Window window)
    {
        if (!window.IsActive) FlashWindowEx(new() { Size = (uint)Marshal.SizeOf<Flashing>(), Window = new WindowInteropHelper(window).Handle, How = All | UntilSeen });
    }
}
