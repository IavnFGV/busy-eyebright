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

    internal static string Tip(BoardState state) => Speech.Text("tray.tip", Name, State(state));
}
