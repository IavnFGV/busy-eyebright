namespace BusyEyebright.Keeping;

internal static class Program
{
    /// <param name="arguments">The name of the pipe and the path of the only program that may speak to it.</param>
    public static async Task<int> Main(string[] arguments)
    {
        if (arguments is not [var name, var friend]) return 2;
        await new Keeper(name, path => string.Equals(path, friend, StringComparison.OrdinalIgnoreCase), TimeSpan.FromSeconds(20)).Live();
        return 0;
    }
}
