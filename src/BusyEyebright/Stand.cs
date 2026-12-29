using System.Diagnostics;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace BusyEyebright;

/// <summary>
/// --stand: a failure from a report is repeated here, beside the working program. Its folder has settings.json, stand.json, a home with made-up chats
/// and programs that play claude, codex and agy; scripts/stand.py makes it. GitHub is played too. Nothing outside is asked. See docs/journal.md.
/// </summary>
internal sealed class Stand
{
    private string folder = "";

    /// <summary>none, new or fails.</summary>
    public string Updates { get; set; } = "none";
    public int UpdatesMs { get; set; }

    /// <summary>For measuring: the board is open outside the screens, not only the flower near the clock.</summary>
    public bool Window { get; set; }
    public int HideAfterS { get; set; }

    /// <summary>False: the browser draws without the video card.</summary>
    public bool VideoCard { get; set; } = true;

    /// <summary>For driving the page from outside, by the protocol of Chrome; 0 when nobody does.</summary>
    public int DebugPort { get; set; }

    /// <summary>Only the window and its data are apart: the home, the programs, the Linux and the chats are the real ones. For trying a real agent.</summary>
    public bool Real { get; set; }

    internal static Stand Read(string folder)
    {
        var file = Path.Combine(folder, "stand.json");
        var stand = File.Exists(file) ? JsonSerializer.Deserialize<Stand>(File.ReadAllText(file), new JsonSerializerOptions { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower }) ?? new() : new();
        stand.folder = folder;
        return stand;
    }

    /// <summary>One copy for a folder, not for the computer.</summary>
    internal static string NameOf(string folder) =>
        Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(Path.TrimEndingDirectorySeparator(Path.GetFullPath(folder)).ToUpperInvariant())))[..12];

    /// <summary>The board sees the made-up home, and of programs only the played ones: the real claude is not on its way at all.</summary>
    internal ProcessStartInfo Dress(ProcessStartInfo start)
    {
        if (Real) return start;
        Dress(start.Environment);
        start.WorkingDirectory = start.Environment["HOME"];
        start.ArgumentList.Add("--stand");
        return start;
    }

    internal void Dress(IDictionary<string, string?> environment)
    {
        if (Real) return;
        var home = Directory.CreateDirectory(Path.Combine(folder, "home")).FullName;
        foreach (var name in new[] { "USERPROFILE", "HOME" }) environment[name] = home;
        environment["LOCALAPPDATA"] = Path.Combine(home, "AppData", "Local");
        environment["PATH"] = string.Join(Path.PathSeparator, Path.Combine(folder, "programs"), Environment.SystemDirectory);
        environment.Remove("CODEX_HOME");
    }

    /// <summary>GitHub with no releases, with a new one, or none at all. There is nothing to download from it.</summary>
    internal HttpMessageHandler Network() => new Played(this);

    private sealed class Played(Stand stand) : HttpMessageHandler
    {
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancel)
        {
            await Task.Delay(stand.UpdatesMs, cancel).ConfigureAwait(false);
            if (stand.Updates == "fails") throw new HttpRequestException(HttpRequestError.ConnectionError);
            if (request.RequestUri!.Host != "api.github.com") return new(HttpStatusCode.NotFound);
            const string name = "9.0.0-build.9999";
            var release = $$"""{"draft":false,"prerelease":false,"tag_name":"v{{name}}","body":"Stand","published_at":null,"assets":[{"name":"BusyEyebright-{{name}}-win-x64-setup.exe","state":"uploaded"}]}""";
            return new(HttpStatusCode.OK) { Content = new StringContent(stand.Updates == "new" ? $"[{release}]" : "[]") };
        }
    }
}
