using System.IO;
using System.Runtime.InteropServices;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using BusyGarden.Wpf;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;

namespace BusyEyebright;

/// <summary>The page of the board. Only the address of the board opens here; the rest goes to the browser, and only after a click.</summary>
internal sealed class PageView : Border
{
    private readonly DispatcherTimer later = new() { Interval = TimeSpan.FromSeconds(2) };
    private WebView2? view;
    private CoreWebView2? core;
    private Uri? wanted, going;
    private bool making, awake, ready;

    internal PageView()
    {
        later.Tick += (_, _) => { later.Stop(); going = null; Follow(); };
    }

    /// <summary>Windows has no WebView2, or it does not start.</summary>
    internal bool Unable { get; private set; }

    /// <summary>The page is there and can be seen.</summary>
    internal bool Ready => ready && wanted != null && !Unable;

    /// <summary>The page is being opened again, for example in another theme. The old one is seen until then.</summary>
    internal bool Loading { get; private set; }

    /// <summary>For pictures and tests: why there is no page.</summary>
    internal string Trouble { get; private set; } = "";

    /// <summary>Opens a link outside the window; the tests put their own here.</summary>
    internal Func<string, bool> Open { get; set; } = Links.Open;

    internal event Action? Changed;
    internal event Action<Exception>? Failed;

    /// <param name="page">Null while there is no board.</param>
    internal void Show(Uri? page)
    {
        if (page != null && page.Authority != going?.Authority) ready = false; // The board has started again at another port.
        wanted = page;
        Paint();
        Place();
        Follow();
    }

    /// <summary>In a hidden window the page sleeps: no timers and almost no memory.</summary>
    internal async void Wake(bool on)
    {
        if (awake == on) return;
        awake = on;
        if (on && Unable) Unable = false; // Perhaps the user has installed it meanwhile.
        Place();
        Follow();
        if (core == null) return;
        try
        {
            if (on)
            {
                core.Resume();
                await core.ExecuteScriptAsync("typeof load=='function'&&load()"); // Or the first seconds would show the old cards.
                return;
            }
            await Dispatcher.InvokeAsync(() => { }, DispatcherPriority.ApplicationIdle);
            if (!awake) await core.TrySuspendAsync();
        }
        catch (Exception error) when (error is COMException or InvalidOperationException) { }
    }

    internal void Stop()
    {
        later.Stop();
        wanted = null;
        Forget();
    }

    /// <summary>For pictures: WPF cannot draw a page, the page draws itself.</summary>
    internal async Task<byte[]> Picture()
    {
        using var memory = new MemoryStream();
        await core!.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png, memory);
        return memory.ToArray();
    }

    /// <summary>For pictures and tests.</summary>
    internal Task<string> Run(string script) => core!.ExecuteScriptAsync(script);

    private async void Follow()
    {
        if (wanted == null || !awake || Unable) return;
        if (core == null)
        {
            if (making) return;
            making = true;
            try { await Make(); }
            catch (Exception error) when (error is WebView2RuntimeNotFoundException or COMException or IOException or UnauthorizedAccessException or InvalidOperationException or ArgumentException)
            {
                Trouble = error.ToString();
                Failed?.Invoke(error);
                Forget();
                Unable = true;
                Changed?.Invoke();
            }
            finally { making = false; }
            if (core == null || wanted == null) return;
        }
        if (going == wanted) return;
        // The same board in another language or theme opens at the same tab.
        var tab = going?.Authority == wanted.Authority && Uri.TryCreate(core.Source, UriKind.Absolute, out var now) ? now.Fragment : "";
        going = wanted;
        Loading = true;
        core.Navigate(wanted + tab);
    }

    private async Task Make()
    {
        var environment = await CoreWebView2Environment.CreateAsync(null, OwnFolder(AppFolder.Of("webview")));
        Child = view = new WebView2();
        Paint();
        Place();
        await view.EnsureCoreWebView2Async(environment);
        core = view.CoreWebView2;
        Paint();
        var settings = core.Settings;
        (settings.AreDevToolsEnabled, settings.IsStatusBarEnabled, settings.AreBrowserAcceleratorKeysEnabled) = (false, false, false);
        (settings.AreHostObjectsAllowed, settings.IsWebMessageEnabled) = (false, false);
        (settings.IsPasswordAutosaveEnabled, settings.IsGeneralAutofillEnabled, settings.IsReputationCheckingRequired) = (false, false, false); // The last one would ask Microsoft about the address.
        core.NavigationStarting += (_, e) => e.Cancel = Refuse(e.Uri, e.IsUserInitiated);
        core.FrameNavigationStarting += (_, e) => e.Cancel = Refuse(e.Uri, e.IsUserInitiated);
        core.NewWindowRequested += (_, e) =>
        {
            e.Handled = true;
            if (e.IsUserInitiated) Open(e.Uri);
        };
        core.LaunchingExternalUriScheme += (_, e) => e.Cancel = Refuse(e.Uri, e.IsUserInitiated); // Such as codex: they do not come to NavigationStarting.
        core.AddWebResourceRequestedFilter("*", CoreWebView2WebResourceContext.All);
        core.WebResourceRequested += (_, e) =>
        {
            if (e.Request.Uri.StartsWith("data:", StringComparison.OrdinalIgnoreCase) || Links.Inside(e.Request.Uri, wanted ?? going)) return;
            e.Response = environment.CreateWebResourceResponse(null, 403, "Forbidden", "");
        };
        core.PermissionRequested += (_, e) => e.State = CoreWebView2PermissionState.Deny;
        core.DownloadStarting += (_, e) => e.Cancel = true;
        core.ContextMenuRequested += (_, e) =>
        {
            for (var i = e.MenuItems.Count - 1; i >= 0; i--)
                if (e.MenuItems[i].Name is not ("copy" or "cut" or "paste" or "selectAll")) e.MenuItems.RemoveAt(i);
            e.Handled = e.MenuItems.Count == 0;
        };
        core.NavigationCompleted += (_, e) =>
        {
            (Loading, Trouble) = (false, e.WebErrorStatus.ToString());
            ready = e.IsSuccess || ready && e.WebErrorStatus == CoreWebView2WebErrorStatus.OperationCanceled; // A refused link leaves the page as it is.
            if (!ready) later.Start();
            Place();
            Changed?.Invoke();
        };
        core.ProcessFailed += (_, e) => Dispatcher.BeginInvoke(() =>
        {
            if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited) Forget();
            else if (e.ProcessFailedKind is not (CoreWebView2ProcessFailedKind.RenderProcessExited or CoreWebView2ProcessFailedKind.RenderProcessUnresponsive)) return; // It restores the others itself.
            (ready, going) = (false, null);
            later.Start();
            Changed?.Invoke();
        });
    }

    /// <summary>
    /// Its own folder for every start. When the program is killed, its browser goes on for some seconds, and a new view in the same folder would wait for it without end.
    /// Nothing is lost: the page keeps nothing there that the window does not tell it.
    /// </summary>
    private static string OwnFolder(string folder)
    {
        var own = Path.Combine(folder, Guid.NewGuid().ToString("N"));
        Task.Run(() =>
        {
            if (!Directory.Exists(folder)) return;
            foreach (var old in Directory.GetDirectories(folder))
                try { if (old != own) Directory.Delete(old, true); }
                catch (Exception error) when (error is IOException or UnauthorizedAccessException) { } // Still in use: next time.
        });
        return own;
    }

    private bool Refuse(string address, bool clicked)
    {
        if (Links.Inside(address, wanted ?? going)) return false;
        if (clicked) Open(address);
        return true;
    }

    private void Forget()
    {
        Child = null;
        view?.Dispose();
        (view, core, going, ready) = (null, null, null, false);
    }

    // A hidden view still loads its page.
    private void Place()
    {
        if (view != null) view.Visibility = awake && Ready ? Visibility.Visible : Visibility.Hidden;
    }

    private void Paint()
    {
        if (view == null || TryFindResource("Surface") is not SolidColorBrush { Color: var color }) return;
        view.DefaultBackgroundColor = System.Drawing.Color.FromArgb(255, color.R, color.G, color.B);
        if (core != null) core.Profile.PreferredColorScheme = Theme.Current?.Dark == true ? CoreWebView2PreferredColorScheme.Dark : CoreWebView2PreferredColorScheme.Light;
    }
}
