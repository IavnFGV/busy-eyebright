using BusyGarden.Wpf;

namespace BusyEyebright;

/// <summary>What is said about the board in its window, in the menu and near the clock.</summary>
internal static class Phrases
{
    internal static string Name => Speech.Text("app.name");

    internal static string State(BoardState state) => state switch
    {
        { Waits.Count: > 0 } => Speech.Text("board.waits", state.Waits.Count),
        { Stage: BoardStage.Moving } => Speech.Text("board.moving"),
        { Stage: BoardStage.NotMoved } => Speech.Text("board.not-moved"),
        { Stage: BoardStage.Starting } => Speech.Text("board.starting"),
        { Stage: BoardStage.Failed or BoardStage.Broken } => Speech.Text("board.failed"),
        { Reading: true } => Speech.Text("board.reading"),
        _ => Speech.Text("board.quiet"),
    };

    /// <summary>What has gone wrong, and with which chat.</summary>
    internal static (string Words, string More) Warning(IReadOnlyList<Trouble> troubles)
    {
        var first = troubles[0];
        var words = first.Why switch
        {
            "command" => Speech.Text("trouble.command"),
            "request" => Speech.Text("trouble.request"),
            "helper" => Speech.Text("trouble.helper"),
            "silent" => Speech.Text("trouble.silent"),
            "unseen" => Speech.Text("trouble.unseen"),
            "no_log" => Speech.Text("trouble.no-log"),
            "begins" => Speech.Text("trouble.begins"),
            "waits" => Speech.Text("trouble.waits"),
            "git" => Speech.Text("trouble.git"),
            "board" => Speech.Text("trouble.board"),
            "part" => Speech.Text("trouble.part"),
            "night" => Speech.Text("trouble.night"),
            "build-out" => Speech.Text("trouble.build-out", first.Title),
            "build-good" => Speech.Text("trouble.build-good", first.Title),
            "build-bad" => Speech.Text("trouble.build-bad", first.Title),
            _ => Speech.Text("trouble.stopped"),
        };
        var more = first.Why == "night" ? Speech.Text("trouble.night-more") : first.Why == "build-bad" ? first.Project + "\n" + Speech.Text("trouble.build-failed", first.More.Replace("\n", ", "))
            : first.Why.StartsWith("build-") ? (first.Project + "\n" + first.More).TrimEnd()
            : first.Title == "" ? Speech.Text("trouble.board-more") : first.Project + ": " + first.Title;
        return (words, troubles.Count > 1 ? more + "\n" + Speech.Text("trouble.others", troubles.Count - 1) : more);
    }

    internal static string Tip(BoardState state) => Speech.Text("tray.tip", Name, State(state));
}
