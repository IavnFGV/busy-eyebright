using System.IO;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Text.RegularExpressions;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Threading;
using BusyGarden.Motion.Data;
using BusyGarden.Wpf;
using Microsoft.Web.WebView2.Core;
using Microsoft.Web.WebView2.Wpf;
using Microsoft.Win32;

namespace BusyEyebright;

/// <summary>The page of the board. Only the address of the board opens here; the rest goes to the browser, and only after a click.</summary>
internal sealed partial class PageView : Border
{
    /// <summary>What the page may ask about one chat: to move it between the board and a window.</summary>
    [GeneratedRegex("^\"(detach|add|show|back|drop):([0-9a-z-]{5,36})\"$")]
    private static partial Regex Request();
    private static Task<CoreWebView2Environment>? shared; // One browser for all the windows.

    private const string Throwing = "\"throws\""; // A chat begins: the flower of the window has its part in it.
    private const string Calling = "\"calls\""; // An agent asks the person about something before its chat begins.
    private const string Drawn = "\"drawn\""; // All that the page can tell besides the requests about a chat and for a folder: its cards are there.
    private readonly DispatcherTimer later = new() { Interval = TimeSpan.FromSeconds(2) }, patience = new() { Interval = TimeSpan.FromSeconds(15) }, soon = new() { Interval = TimeSpan.FromSeconds(1) };
    private WebView2? view;
    private CoreWebView2? core;
    private Uri? wanted, going;
    private ulong opening; // The last navigation that was let through,
    private string opened = ""; // and its address.
    private bool making, awake, ready, leaving, stale;
    private long began; // When the browser or the page was asked for.

    internal PageView()
    {
        later.Tick += (_, _) => { later.Stop(); going = null; Follow(); };
        soon.Tick += (_, _) => Refreshed(); // The old cards are better than none.
        patience.Tick += (_, _) =>
        {
            (Late, ready) = (true, false);
            Did?.Invoke("page_late", core == null ? "NoBrowser" : "NoCards", Environment.TickCount64 - began);
            Place();
            Watch();
            Changed?.Invoke();
        };
    }

    /// <summary>Windows has no WebView2, or it does not start.</summary>
    internal bool Unable { get; private set; }

    /// <summary>The page has not drawn its cards for a long time. It may still do it.</summary>
    internal bool Late { get; private set; }

    /// <summary>What the window does before the page takes its place: the flower goes out.</summary>
    internal Func<Task> Leave { get; set; } = () => Task.CompletedTask;

    /// <summary>The page is there with its cards and can be seen.</summary>
    internal bool Ready => ready && wanted != null && !Unable;

    /// <summary>The page is being opened again, for example in another theme. The old one is seen until then.</summary>
    internal bool Loading { get; private set; }

    /// <summary>For pictures and tests: without the video card. Its driver sometimes keeps a new browser waiting for half a minute, see issue #61.</summary>
    internal static bool Plain { get; set; }

    /// <summary>Only on a stand.</summary>
    internal static int DebugPort { get; set; }

    /// <summary>For pictures and tests: why there is no page.</summary>
    internal string Trouble { get; private set; } = "";

    /// <summary>Opens a link outside the window; the tests put their own here.</summary>
    internal Func<string, bool> Open { get; set; } = Links.Open;

    /// <summary>The end of the address at the first opening.</summary>
    internal string Tab { get; set; } = "";

    internal event Action<string, string>? Asked;
    internal event Action? Throws;
    internal event Action? Calls;

    /// <summary>What the page asks about the terminal of a chat.</summary>
    internal event Action<TerminalAsk>? Terminal;

    /// <summary>The page has gone or fallen asleep: nobody looks at its terminals. It asks for them again when it is back.</summary>
    internal event Action? Emptied;
    internal event Action<string>? Titled;
    internal event Action? Changed;
    internal event Action<Exception>? Failed;

    /// <summary>For the journal: what the browser did, a word about the trouble and how long it took.</summary>
    internal event Action<string, string?, long>? Did;
    /// <summary>Asks the person for a folder; an empty word when they have changed their mind. The tests answer instead.</summary>
    internal Func<Window?, string, string> Pick { get; set; } = PickFolder;

    /// <param name="page">Null while there is no board.</param>
    internal void Show(Uri? page)
    {
        if (page != null && page.Authority != going?.Authority) ready = false; // The board has started again at another port.
        wanted = page;
        if (page == null) Late = false;
        Paint();
        Place();
        Watch();
        Follow();
    }

    /// <summary>The user does not want to wait for the page any more.</summary>
    internal void Again()
    {
        (Late, going) = (false, null);
        Watch();
        Changed?.Invoke();
        Follow();
    }

    /// <summary>Tells the page something as an object of JSON. A page that is not there does not hear it.</summary>
    internal void Post(string json)
    {
        try { core?.PostWebMessageAsJson(json); }
        catch (Exception error) when (error is COMException or InvalidOperationException) { }
    }

    /// <summary>In a hidden window the page sleeps: no timers and almost no memory.</summary>
    internal async void Wake(bool on)
    {
        if (awake == on) return;
        awake = on;
        if (on && Unable) Unable = false; // Perhaps the user has installed it meanwhile.
        stale = on && core != null && Ready; // Its cards are from the time when the window was hidden.
        soon.IsEnabled = stale;
        Late = false;
        Place();
        Watch();
        Follow();
        if (!on) Emptied?.Invoke();
        if (core is not { } page) return;
        try
        {
            if (on)
            {
                page.Resume();
                if (core != page || !awake) return; // Resume lets other events in: the window may have closed, or the browser has gone.
                await page.ExecuteScriptAsync("typeof load=='function'&&void load()"); // It tells when the new cards are there.
                return;
            }
            await Dispatcher.InvokeAsync(() => { }, DispatcherPriority.ApplicationIdle);
            if (!awake && core == page) await page.TrySuspendAsync(); // The window may have been closed meanwhile.
        }
        catch (Exception error) when (error is COMException or InvalidOperationException)
        {
            Did?.Invoke("page_wake", error.GetType().Name, 0);
        }
    }

    internal void Stop()
    {
        later.Stop();
        wanted = null;
        Forget();
        Watch();
    }

    /// <summary>For pictures: WPF cannot draw a page, the page draws itself.</summary>
    internal async Task<byte[]> Picture()
    {
        using var memory = new MemoryStream();
        await core!.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Png, memory);
        return memory.ToArray();
    }

    /// <summary>For pictures and tests: where the page stands.</summary>
    internal async Task<string> Facts()
    {
        var told = $"making {making}, core {core != null}, awake {awake}, ready {ready}, loading {Loading}, late {Late}, unable {Unable}, wanted {wanted}, going {going}, opening {opening} {opened}, source {core?.Source}, trouble {Trouble}";
        if (core == null) return told;
        const string page = "[document.readyState,document.hidden,typeof D,document.querySelectorAll('.card').length,document.querySelectorAll('.card.on').length,document.querySelectorAll('.fl .it').length,document.querySelector('#lost')?.hidden,location.href,Math.round(performance.now()),performance.getEntriesByType('resource').map(x=>x.name.slice(-30)+' '+Math.round(x.startTime)+'+'+Math.round(x.duration)).join(',').slice(-900)].join(' | ')";
        var asked = core.ExecuteScriptAsync(page);
        return told + Environment.NewLine + (await Task.WhenAny(asked, Task.Delay(3000)) == asked ? await asked : "The page does not answer.");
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
            began = Environment.TickCount64;
            try
            {
                await Make();
                Did?.Invoke("browser_start", null, Environment.TickCount64 - began);
            }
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
        var tab = going?.Authority == wanted.Authority && Uri.TryCreate(core.Source, UriKind.Absolute, out var now) ? now.Fragment : Tab;
        going = wanted;
        Loading = true;
        Watch();
        (opening, began) = (0, Environment.TickCount64);
        core.Navigate(wanted + tab);
    }

    /// <summary>A page without cards must not keep the flower for ever.</summary>
    private void Watch()
    {
        var waits = awake && wanted != null && !Unable && !Late && (!ready || Loading);
        if (waits != patience.IsEnabled) patience.IsEnabled = waits;
    }

    private void Refreshed()
    {
        soon.Stop();
        if (!stale) return;
        stale = false;
        Place();
    }

    private async void Told(string source)
    {
        if (going == null || !source.StartsWith(going.AbsoluteUri, StringComparison.Ordinal)) return; // The page before this one.
        later.Stop(); // It is here, there is nothing to open again.
        Refreshed();
        if (leaving || ready && !Loading) return;
        Loading = false;
        Did?.Invoke("page_open", null, Environment.TickCount64 - began);
        var (page, fresh) = (going, !ready);
        if (fresh)
        {
            leaving = true;
            try { await Leave(); }
            finally { leaving = false; }
            if (core == null || going != page || Loading) return; // Another one is on its way and will tell about itself.
        }
        (ready, Late, Trouble) = (true, false, "");
        Place();
        Watch();
        Changed?.Invoke();
        try { await core!.ExecuteScriptAsync($"appear({(fresh && Animations.Allowed ? (int)(Timings.Get("load-fade").Seconds * 1000) : 0)})"); }
        catch (Exception error) when (error is COMException or InvalidOperationException) { }
    }

    /// <summary>The path written in the page when it asks for the window to choose a folder; null for any other word.</summary>
    internal static string? Wanted(string json)
    {
        if (!json.StartsWith("\"pick:", StringComparison.Ordinal)) return null;
        try { return JsonSerializer.Deserialize<string>(json)![5..]; }
        catch (JsonException) { return null; }
    }

    // The page hears nothing but the path, and only this very page.
    private void Choose(string near)
    {
        var (page, began, answer, problem) = (going, Environment.TickCount64, "failed:", (string?)null);
        try { answer = "folder:" + Pick(Window.GetWindow(this), Near(near)); }
        catch (Exception error) when (error is COMException or InvalidOperationException or ArgumentException or IOException) { problem = error.GetType().Name; }
        Did?.Invoke("pick_folder", problem, Environment.TickCount64 - began);
        if (core == null || going != page) return;
        try { core.PostWebMessageAsString(answer); }
        catch (Exception error) when (error is COMException or InvalidOperationException) { }
    }

    /// <summary>The written folder or the closest one above it that is there. Only on a disk of this computer: another one may keep the window waiting.</summary>
    internal static string Near(string path)
    {
        if (path.StartsWith(@"\\wsl.localhost\", StringComparison.OrdinalIgnoreCase)) return Above(path); // A Linux of this computer. The page asks only for one that already runs.
        if (path.Length < 3 || !char.IsAsciiLetter(path[0]) || path[1] != ':' || path[2] is not ('\\' or '/')) return "";
        if (new DriveInfo(path[..1]).DriveType is not (DriveType.Fixed or DriveType.Removable)) return "";
        return Above(path.Replace('/', '\\'));
    }

    private static string Above(string path)
    {
        for (var folder = path; !string.IsNullOrEmpty(folder); folder = Path.GetDirectoryName(folder))
            if (Directory.Exists(folder)) return folder;
        return "";
    }

    private static string PickFolder(Window? owner, string near)
    {
        var dialog = new OpenFolderDialog { Title = Speech.Text("page.folder"), InitialDirectory = near };
        return dialog.ShowDialog(owner) == true ? dialog.FolderName : "";
    }

    private async Task Make()
    {
        if (shared is null or { IsFaulted: true }) shared = CoreWebView2Environment.CreateAsync(null, OwnFolder(AppFolder.Of("webview")), new() { AdditionalBrowserArguments = "--disable-renderer-backgrounding" + (Plain ? " --disable-gpu" : "") + (DebugPort > 0 ? $" --remote-debugging-port={DebugPort}" : "") }); // The page draws its cards unseen, and with the lowest priority a busy computer would not let it.
        var environment = await shared;
        Child = view = new WebView2();
        Paint();
        Place();
        await view.EnsureCoreWebView2Async(environment);
        core = view.CoreWebView2;
        Paint();
        var settings = core.Settings;
        (settings.AreDevToolsEnabled, settings.IsStatusBarEnabled, settings.AreBrowserAcceleratorKeysEnabled) = (false, false, false);
        (settings.AreHostObjectsAllowed, settings.IsWebMessageEnabled) = (false, true); // Only for the few words below.
        (settings.IsPasswordAutosaveEnabled, settings.IsGeneralAutofillEnabled, settings.IsReputationCheckingRequired) = (false, false, false); // The last one would ask Microsoft about the address.
        core.NavigationStarting += (_, e) =>
        {
            e.Cancel = Refuse(e.Uri, e.IsUserInitiated);
            if (e.Cancel) return;
            (opening, opened) = (e.NavigationId, e.Uri);
            Emptied?.Invoke();
        };
        core.FrameNavigationStarting += (_, e) => e.Cancel = Refuse(e.Uri, e.IsUserInitiated);
        core.NewWindowRequested += (_, e) =>
        {
            e.Handled = true;
            if (e.IsUserInitiated) Open(e.Uri);
        };
        core.LaunchingExternalUriScheme += (_, e) => e.Cancel = Refuse(e.Uri, e.IsUserInitiated); // Such as codex: they do not come to NavigationStarting.
        // Requests of the page itself to other addresses are forbidden by the policy that the board sends with it.
        core.PermissionRequested += (_, e) => e.State = CoreWebView2PermissionState.Deny;
        core.DownloadStarting += (_, e) => e.Cancel = true;
        core.ContextMenuRequested += (_, e) =>
        {
            for (var i = e.MenuItems.Count - 1; i >= 0; i--)
                if (e.MenuItems[i].Name is not ("copy" or "cut" or "paste" or "selectAll")) e.MenuItems.RemoveAt(i);
            e.Handled = e.MenuItems.Count == 0;
        };
        core.WebMessageReceived += (_, e) => { 
            if (!Links.Inside(e.Source, going)) return;
            if (e.WebMessageAsJson == Drawn) Told(e.Source);
            else if (e.WebMessageAsJson == Throwing) Dispatcher.BeginInvoke(() => Throws?.Invoke());
            else if (e.WebMessageAsJson == Calling) Dispatcher.BeginInvoke(() => Calls?.Invoke());
            else if (TerminalAsk.Read(e.WebMessageAsJson) is { } ask)
            {
                if (ask.Do == "files") ask = ask with { Files = [.. e.AdditionalObjects.OfType<CoreWebView2File>().Select(file => file.Path).Where(path => path.Length > 0)] };
                Dispatcher.BeginInvoke(() => Terminal?.Invoke(ask));
            }
            else if (Wanted(e.WebMessageAsJson) is { } near) Dispatcher.BeginInvoke(() => Choose(near));
            else if (Request().Match(e.WebMessageAsJson) is { Success: true } asked) Dispatcher.BeginInvoke(() => Asked?.Invoke(asked.Groups[1].Value, asked.Groups[2].Value)); // Not from inside its own event: the window may close.
        };
        core.DocumentTitleChanged += (_, _) => Titled?.Invoke(core?.DocumentTitle ?? "");
        core.NavigationCompleted += (_, e) =>
        {
            if (e.NavigationId != opening) return; // A refused link, or a page that has given way to the next one, as when the theme and the language change together.
            if (going != null && !opened.StartsWith(going.AbsoluteUri, StringComparison.Ordinal)) return; // The same, but the next one has not even begun yet: opened again two seconds later, it would lose what the user has done.
            if (e.IsSuccess) return; // An empty page yet: it tells when its cards are there.
            Trouble = e.WebErrorStatus.ToString();
            Did?.Invoke("page_open", Trouble, Environment.TickCount64 - began);
            (Loading, ready) = (false, false);
            later.Start();
            Place();
            Watch();
            Changed?.Invoke();
        };
        core.ProcessFailed += (_, e) => Dispatcher.BeginInvoke(() =>
        {
            Did?.Invoke("browser_failed", e.ProcessFailedKind.ToString(), Environment.TickCount64 - began);
            if (e.ProcessFailedKind == CoreWebView2ProcessFailedKind.BrowserProcessExited) { shared = null; Forget(); }
            else if (e.ProcessFailedKind is not (CoreWebView2ProcessFailedKind.RenderProcessExited or CoreWebView2ProcessFailedKind.RenderProcessUnresponsive)) return; // It restores the others itself.
            (ready, going, Loading) = (false, null, false);
            later.Start();
            Watch();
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
        Emptied?.Invoke();
        Child = null;
        view?.Dispose();
        (view, core, going, ready, Loading, stale) = (null, null, null, false, false, false);
    }

    // A hidden view still loads its page.
    private void Place()
    {
        if (view != null) view.Visibility = awake && Ready && !stale ? Visibility.Visible : Visibility.Hidden;
    }

    private void Paint()
    {
        if (view == null || TryFindResource("Surface") is not SolidColorBrush { Color: var color }) return;
        view.DefaultBackgroundColor = System.Drawing.Color.FromArgb(255, color.R, color.G, color.B);
        if (core != null) core.Profile.PreferredColorScheme = Theme.Current?.Dark == true ? CoreWebView2PreferredColorScheme.Dark : CoreWebView2PreferredColorScheme.Light;
    }
}
