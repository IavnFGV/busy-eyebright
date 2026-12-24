using System.Diagnostics;
using System.IO;
using BusyGarden.Support;

namespace BusyEyebright;

/// <summary>Updates, the journal and messages to the developer.</summary>
internal sealed class Services : IDisposable
{
    private readonly Journal journal;
    private readonly UpdateSchedule schedule;

    internal AppInfo App { get; }
    internal UpdateChecker Checker { get; }
    internal UpdateDownload Download { get; }
    internal UpdateInstall Install { get; }
    internal Feedback Feedback { get; }

    /// <summary>It has become known whether there is a new version.</summary>
    internal event Action? Checked;

    /// <summary>The program has asked by itself, so the page does not know the answer yet.</summary>
    internal event Action? Found;

    /// <param name="daily">Whether the program may look for a new version by itself.</param>
    internal Services(bool demo, Func<bool> daily)
    {
        var folder = Path.TrimEndingDirectorySeparator(AppContext.BaseDirectory);
        App = AppInfo.From(typeof(Services).Assembly, "busy-eyebright", "IavnFGV/busy-eyebright", "BusyEyebright", AppFolder.Path, "{6E1D4C52-9A37-4B0F-8D26-73C5E0B1F9A4}") with
        {
            ReportSettings = Path.Combine(folder, "report-hub.json"),
            InstallRoot = Path.GetDirectoryName(folder) ?? folder,
            ExeName = "BusyEyebright.exe",
        };
        journal = new Journal(App);
        Checker = new UpdateChecker(App);
        schedule = new UpdateSchedule(Checker, daily);
        schedule.Checked += Find;
        Download = new UpdateDownload(App, journal);
        Install = new UpdateInstall(App, journal, demo);
        Feedback = new Feedback(App, journal);
    }

    internal bool HasUpdate => Checker.State == UpdateState.Available;

    /// <summary>After the start and then once a day, without words if there is no network.</summary>
    internal void Start()
    {
        if (App.Version.Released) schedule.Start();
    }

    internal void Find()
    {
        Found?.Invoke();
        Told();
    }

    internal void Told() => Checked?.Invoke();

    public void Dispose() => schedule.Dispose();

    /// <param name="problem">A word of the program, never a text from outside: that one may hold a path or the name of a chat.</param>
    internal void Log(string operation, string? problem = null) => journal.Add(new JournalEvent(Guid.NewGuid().ToString(), problem == null ? "succeeded" : "failed",
        operation, problem == null ? null : new EventError(problem, null, null)));

    /// <summary>The kind of the error and the place in the code.</summary>
    internal void Log(string operation, Exception error)
    {
        var places = new StackTrace(error).GetFrames().Select(frame => frame.GetMethod()).Where(method => method != null)
            .Select(method => $"   at {method!.DeclaringType?.FullName}.{method.Name}");
        journal.Add(new JournalEvent(Guid.NewGuid().ToString(), "failed", operation, new EventError(error.GetType().FullName, null, string.Join("\n", places))));
    }
}
