using System.IO;
using System.Text.Json;

namespace BusyEyebright;

/// <summary>The choices of the user.</summary>
public sealed class AppSettings
{
    /// <summary>Raised when an older version would read the file wrongly. A file without the number is as old as the first ones.</summary>
    internal const int Known = 1;
    public int Schema { get; set; } = Known;

    public string Theme { get; set; } = "System";
    public string? Pair { get; set; }
    public string Language { get; set; } = "System";
    public bool WatchLimits { get; set; } = true;
    public bool Animation { get; set; } = true;

    /// <summary>Look for a new version once a day.</summary>
    public bool CheckUpdates { get; set; } = true;

    /// <summary>Say near the clock when something is wrong with a chat.</summary>
    public bool TellTroubles { get; set; } = true;

    /// <summary>The window of the board opens over the whole screen until the user makes it smaller.</summary>
    public bool BoardMaximized { get; set; } = true;

    /// <summary>Left, top, width and height of that window when it is not over the whole screen.</summary>
    public double[]? BoardPlace { get; set; }

    /// <summary>The same of the last window with chats.</summary>
    public double[]? ChatPlace { get; set; }

    /// <summary>The limits over the board are folded away; they have a tab of their own.</summary>
    public bool LimitsFolded { get; set; }

    /// <summary>The data of the board from before the program are already here. Not a choice, so a reset keeps it.</summary>
    public bool Adopted { get; set; }

    /// <summary>Where these come from, for the journal: first, kept, broken, newer or unreadable.</summary>
    internal string Source { get; set; } = "first";

    /// <summary>False before the very first start.</summary>
    internal static bool Exist => File.Exists(AppFolder.Of("settings.json"));

    /// <summary>A file that cannot be understood, or is of a newer version, is put aside, or the next Save would wipe it.</summary>
    public static AppSettings Load()
    {
        var file = AppFolder.Of("settings.json");
        try
        {
            if (!Exist) return new();
            var source = "broken";
            try
            {
                var settings = JsonSerializer.Deserialize<AppSettings>(File.ReadAllText(file));
                if (settings is { Schema: >= 1 and <= Known })
                {
                    settings.Source = "kept";
                    return settings;
                }
                if (settings is { Schema: > Known }) source = "newer";
            }
            catch (JsonException) { }
            File.Move(file, AppFolder.Of("settings.broken.json"), overwrite: true);
            return new() { Source = source };
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { return new() { Source = "unreadable" }; }
    }

    /// <returns>False when the disk did not take it: the choice lasts until the program ends.</returns>
    public bool Save()
    {
        try
        {
            Directory.CreateDirectory(AppFolder.Path);
            var file = AppFolder.Of("settings.json");
            File.WriteAllText(file + ".new", JsonSerializer.Serialize(this, new JsonSerializerOptions { WriteIndented = true }));
            File.Move(file + ".new", file, overwrite: true);
            return true;
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { return false; }
    }

    internal static T Choice<T>(string? name) where T : struct, Enum => Enum.TryParse<T>(name, out var value) && Enum.IsDefined(value) ? value : default;
}
