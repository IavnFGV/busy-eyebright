using System.Windows.Threading;
using BusyGarden.Support;

namespace BusyEyebright;

internal static class Program
{
    private static readonly TimeSpan Patience = TimeSpan.FromSeconds(15); // The first copy may still be opening.

    [STAThread]
    public static int Main(string[] arguments)
    {
        var (demo, rescue) = (arguments.Contains("--demo"), arguments.Contains(Crash.Argument));
        if (demo) AppFolder.Path = AppFolder.Of("demo");
        if (arguments is ["--shot", var folder, ..]) return Pictures.Make(folder);

        var journal = new Journal(Services.About());
        Crash.Watch(journal, demo || rescue ? null : Crash.Restart);
        if (!rescue && Freedom.Lacks && !arguments.Contains(Freedom.Again) && Freedom.Start([.. arguments, Freedom.Again])) return 0;
        // Until the messages go round, an answer to await would come to another thread.
        SynchronizationContext.SetSynchronizationContext(new DispatcherSynchronizationContext(Dispatcher.CurrentDispatcher));

        // The installer asks for this before it replaces the files.
        using var leave = new EventWaitHandle(false, EventResetMode.AutoReset, $@"Local\BusyEyebright.Exit.{Environment.ProcessId}");
        if (rescue) return Rescue.Run(demo, hung: false, leave);

        // One program near the clock. A second start shows the window of the first.
        var name = demo ? ".Demo" : "";
        using var show = new EventWaitHandle(false, EventResetMode.AutoReset, @"Local\BusyEyebright.Show" + name, out var first);
        if (!first)
        {
            if (Answers(show, @"Local\BusyEyebright.Shown" + name, Patience)) return 0;
            journal.Add(new JournalEvent(Guid.NewGuid().ToString(), "failed", "start", new EventError("NotResponding", null, null)));
            return Rescue.Run(demo, hung: true, leave);
        }
        // Not of one use: two impatient clicks wait for the same answer.
        using var answer = new EventWaitHandle(false, EventResetMode.ManualReset, @"Local\BusyEyebright.Shown" + name);
        var app = new App(demo, arguments.Contains("--updated"));
        // The thread of the windows answers: a hung one must not say that all is well.
        var shown = ThreadPool.RegisterWaitForSingleObject(show, (_, _) => app.Dispatcher.BeginInvoke(() => { app.ShowBoard(); answer.Set(); }), null, Timeout.Infinite, false);
        var left = ThreadPool.RegisterWaitForSingleObject(leave, (_, _) => app.Dispatcher.BeginInvoke(app.End), null, Timeout.Infinite, true);
        try { return app.Run(); }
        finally { shown.Unregister(null); left.Unregister(null); }
    }

    /// <summary>Asks the first copy to show itself. A build that cannot answer is believed.</summary>
    internal static bool Answers(EventWaitHandle show, string name, TimeSpan patience)
    {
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
}
