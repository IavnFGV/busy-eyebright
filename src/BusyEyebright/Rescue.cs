using System.Windows;
using BusyGarden.Motion;
using BusyGarden.Wpf;
using BusyGarden.Wpf.Pages;

namespace BusyEyebright;

/// <summary>The window after a failure, or when the first copy does not answer. Nothing of the program itself is loaded: no settings, no icon near the clock, no board.</summary>
internal static class Rescue
{
    internal static int Run(bool demo, bool hung, EventWaitHandle leave)
    {
        var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
        app.Startup += (_, _) =>
        {
            Speech.Load(typeof(Rescue).Assembly);
            Theme.Attach(app, "eyebright");
            var window = Make(new Services(demo, () => false), hung, () => app.Shutdown());
            window.Closed += (_, _) => app.Shutdown();
            window.Show();
        };
        var left = ThreadPool.RegisterWaitForSingleObject(leave, (_, _) => app.Dispatcher.BeginInvoke(() => app.Shutdown()), null, Timeout.Infinite, true);
        try { return app.Run(); }
        finally { left.Unregister(null); }
    }

    internal static RescueWindow Make(Services services, bool hung, Action close) => new(Phrases.Name,
        new UpdateSource(services.App, services.Checker) { Download = services.Download, Install = services.Install, Installing = Peeking.Movie(), Close = () => { close(); return Task.CompletedTask; } },
        services.Feedback, Speech.Text("feedback.journal"), hung)
    {
        Icon = IconPicture.ForWindow(EyePainter.Icon(Theme.Current!.Flower, () => EyePose.Calm)),
    };
}
