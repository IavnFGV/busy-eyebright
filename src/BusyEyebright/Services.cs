using System.IO;
using System.Net.Http;
using BusyGarden.Support;

namespace BusyEyebright;

/// <summary>Updates, the journal and messages to the developer.</summary>
internal sealed class Services : IDisposable
{
    private readonly Diary diary;
    private readonly Action gather = () => { };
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
    /// <param name="apart">A trial beside the working program: --demo and --stand.</param>
    internal Services(Diary diary, bool apart, Func<bool> daily, Stand? stand = null)
    {
        this.diary = diary;
        App = About();
        if (stand != null) App = App with { ReportSettings = null }; // Nothing is sent from there.
        HttpMessageHandler Ask(string what) => new Asking(diary, what, stand?.Network());
        var journal = diary.Journal;
        Checker = new UpdateChecker(App, Ask("update_check"));
        schedule = new UpdateSchedule(Checker, daily);
        schedule.Checked += Find;
        Download = new UpdateDownload(App, journal, Ask("update_request"));
        Install = new UpdateInstall(App, journal, apart);
        if (apart && stand == null)
        {
            var (usual, trial) = (AppFolder.Usual, AppFolder.Path);
            gather = () => Diary.Join(usual, trial);
            journal = new Journal(App with { DataFolder = Path.Combine(trial, "report") });
        }
        Feedback = new Feedback(App, journal, Ask("feedback_send"));
        Gather();
    }

    /// <summary>Before a report is looked at: a trial tells about the usual program too.</summary>
    internal void Gather() => gather();

    /// <summary>What Busy Garden has to know about the program.</summary>
    internal static AppInfo About()
    {
        var folder = Path.TrimEndingDirectorySeparator(AppContext.BaseDirectory);
        return AppInfo.From(typeof(Services).Assembly, "busy-eyebright", "IavnFGV/busy-eyebright", "BusyEyebright", AppFolder.Path, "{6E1D4C52-9A37-4B0F-8D26-73C5E0B1F9A4}") with
        {
            ReportSettings = Path.Combine(folder, "report-hub.json"),
            InstallRoot = Path.GetDirectoryName(folder) ?? folder,
            ExeName = "BusyEyebright.exe",
        };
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

    internal void Told()
    {
        diary.Changed("update_answer", ("state", Checker.State.ToString()), ("version", Checker.Newest?.Version.Tag));
        Checked?.Invoke();
    }

    public void Dispose() => schedule.Dispose();
}
