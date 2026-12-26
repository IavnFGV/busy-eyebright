namespace BusyEyebright;

internal static class Program
{
    [STAThread]
    public static int Main(string[] arguments)
    {
        var demo = arguments.Contains("--demo");
        if (demo) AppFolder.Path = AppFolder.Of("demo");
        if (arguments is ["--shot", var folder, ..]) return Pictures.Make(folder);

        if (Freedom.Lacks && !arguments.Contains(Freedom.Again) && Freedom.Start([.. arguments, Freedom.Again])) return 0;

        // One program near the clock. A second start shows the window of the first.
        using var show = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\BusyEyebright.Show" + (demo ? ".Demo" : ""), out var first);
        if (!first) { show.Set(); return 0; }
        // The installer asks for this before it replaces the files.
        using var leave = new EventWaitHandle(false, EventResetMode.AutoReset, $@"Local\BusyEyebright.Exit.{Environment.ProcessId}");
        var app = new App(demo, arguments.Contains("--updated"));
        var shown = ThreadPool.RegisterWaitForSingleObject(show, (_, _) => app.Dispatcher.BeginInvoke(app.ShowBoard), null, Timeout.Infinite, false);
        var left = ThreadPool.RegisterWaitForSingleObject(leave, (_, _) => app.Dispatcher.BeginInvoke(app.End), null, Timeout.Infinite, true);
        try { return app.Run(); }
        finally { shown.Unregister(null); left.Unregister(null); }
    }
}
