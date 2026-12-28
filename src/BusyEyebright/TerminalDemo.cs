using System.Text;
using BusyEyebright.Keeping;
using BusyGarden.Wpf;

namespace BusyEyebright;

/// <summary>A terminal for made-up chats: it starts nothing and only repeats what is typed.</summary>
internal sealed class TerminalDemo : ITerminal
{
    private const string Dim = "\e[90m", Plain = "\e[0m", Orange = "\e[38;2;232;145;111m", Green = "\e[38;2;31;224;172m", Bold = "\e[1m";
    private readonly Action<byte, byte[]> heard;

    private TerminalDemo(Action<byte, byte[]> heard)
    {
        this.heard = heard;
        string[] lines = Speech.Russian
            ? ["Собери список покупок из трёх рецептов", "Прочитаю рецепты и сложу одинаковые продукты.", "Прочитано 42 строки", "Тесты прошли. Складываю одинаковые продукты: помидоры", "встретились в трёх рецептах, сметана в двух.", "Раскладываю по отделам…"]
            : ["Make a shopping list from three recipes", "I will read the recipes and add up the same products.", "Read 42 lines", "The tests pass. Adding up the same products: tomatoes", "are in three recipes, sour cream is in two.", "Sorting by department…"];
        Say($"""
            {Orange}✻{Plain} {Bold}Claude Code{Plain}
            {Dim}  C:\demo\recipes{Plain}

            {Dim}❯{Plain} {lines[0]}

            {Green}●{Plain} {lines[1]}

            {Green}●{Plain} {Bold}Read{Plain}(borsch.md)
            {Dim}  ⎿  {lines[2]}{Plain}

            {Green}●{Plain} {Bold}Bash{Plain}(python -m unittest)
            {Dim}  ⎿  Ran 12 tests in 0.4s
                 OK{Plain}

            {Green}●{Plain} {lines[3]}
              {lines[4]}

            {Orange}✽ {lines[5]}{Plain}

            ❯ 
            """);
    }

    internal static ITerminal Make(string key, Action<byte, byte[]> heard) => new TerminalDemo(heard);

    private void Say(string text) => heard(Wire.Said, Encoding.UTF8.GetBytes(text.ReplaceLineEndings("\r\n")));

    public void Type(byte[] keys)
    {
        var text = Encoding.UTF8.GetString(keys);
        if (text == "\r") Say("\n❯ ");
        else if (text == "\x7f") Say("\b \b");
        else if (!text.StartsWith('\e')) Say(text);
    }

    public void Size(int cols, int rows) { }
    public void End() { }
    public void Dispose() { }
}
