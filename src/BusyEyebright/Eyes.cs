using BusyGarden.Motion;
using BusyGarden.Motion.Data;

namespace BusyEyebright;

/// <summary>
/// The eye of the window and the one near the clock. Both look straight ahead or doze: the window does not know where the page has put a card,
/// and near the clock there is nowhere to look.
/// </summary>
internal sealed class Eyes(Flower flower)
{
    internal EyeState Window { get; } = new(flower, RayMotion.Current);
    internal EyeState Clock { get; } = new(flower, RayMotion.Current);

    internal void Follow(IReadOnlyList<string> waits, double now)
    {
        foreach (var eye in new[] { Window, Clock })
        {
            // The new ones first, or the eye would doze off between an answer and the next question.
            foreach (var id in waits) eye.Waits(id, now);
            foreach (var id in eye.Waiting.Except(waits).ToArray()) eye.Answered(id, now);
        }
    }
}
