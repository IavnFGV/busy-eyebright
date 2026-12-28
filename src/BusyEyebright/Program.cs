using System.Runtime.InteropServices;
using System.Windows.Threading;
using BusyGarden.Support;

namespace BusyEyebright;

internal static class Program
{
    private static readonly TimeSpan Patience = TimeSpan.FromSeconds(15); // The first copy may still be opening.

    [STAThread]
    public static int Main(string[] arguments)
    {
        if (arguments is [Keepers.Argument, var pipe, var friend])
        {
            new Keeping.Keeper(pipe, path => string.Equals(path, friend, StringComparison.OrdinalIgnoreCase), TimeSpan.FromSeconds(20)).Live().Wait();
            return 0;
        }
        var (demo, rescue) = (arguments.Contains("--demo"), arguments.Contains(Crash.Argument));
        var stand = arguments is ["--stand", var place, ..] ? Stand.Read(AppFolder.Path = AppFolder.Usual = System.IO.Path.GetFullPath(place)) : null;
        if (demo) AppFolder.Path = AppFolder.Of("demo");
        if (arguments is ["--shot", var folder, ..]) return Pictures.Make(folder);

        var (updated, apart) = (arguments.Contains("--updated"), demo || stand != null);
        var diary = new Diary(Services.About(), stand != null ? "stand" : demo ? "demo" : rescue ? "rescue" : updated ? "updated" : "usual");
        Crash.Watch(diary.Journal, apart || rescue ? null : Crash.Restart);
        if (!rescue && Freedom.Lacks && !arguments.Contains(Freedom.Again) && Freedom.Start([.. arguments, Freedom.Again])) return 0;
        // Until the messages go round, an answer to await would come to another thread.
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(Dispatcher.CurrentDispatcher));

        // The installer asks for this before it replaces the files.
        using var leave = new EventWaitHandle(false, EventResetMode.AutoReset, $@"Local\BusyEyebright.Exit.{Environment.ProcessId}");
        if (rescue)
        {
            diary.Start("failure");
            return Rescue.Run(diary, apart, hung: false, leave, stand);
        }

        // One program near the clock. A second start shows the window of the first.
        var name = stand != null ? ".Stand." + Stand.NameOf(AppFolder.Path) : demo ? ".Demo" : "";
        using var show = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\BusyEyebright.Show" + name, out var first);
        if (!first)
        {
            if (Answers(show, @"Local\BusyEyebright.Shown" + name, Patience)) return 0;
            diary.Hung();
            return Rescue.Run(diary, apart, hung: true, leave, stand);
        }
        // Not of one use: two impatient clicks wait for the same answer.
        using var answer = new EventWaitHandle(false, EventResetMode.ManualReset, @"Local\BusyEyebright.Shown" + name);
        diary.Start(apart ? "person" : Place.StartedBy(updated));
        var app = new App(diary, demo, updated, stand);
        // The thread of the windows answers: a hung one must not say that all is well.
        var shown = ThreadPool.RegisterWaitForSingleObject(show, (_, _) => app.Dispatcher.BeginInvoke(() => { app.ShowBoard(); answer.Set(); }), null, Timeout.Infinite, false);
        var left = ThreadPool.RegisterWaitForSingleObject(leave, (_, _) => app.Dispatcher.BeginInvoke(() => app.End("installer")), null, Timeout.Infinite, true);
        try { return app.Run(); }
        finally { shown.Unregister(null); left.Unregister(null); }
    }

    /// <summary>Asks the first copy to show itself. A build that cannot answer is believed.</summary>
    internal static bool Answers(EventWaitHandle show, string name, TimeSpan patience)
    {
        AllowSetForegroundWindow(-1); // Or Windows only flashes the button on the taskbar instead of showing the window over the others.
        if (!EventWaitHandle.TryOpenExisting(name, out var answer))
        {
            show.Set();
            return true;
        }
        using (answer)
        {
            answer.Reset();
            show.Set();
            return answer.WaitOne(patience);
        }
    }

    [DllImport("user32.dll")]
    private static extern bool AllowSetForegroundWindow(int process);
}
