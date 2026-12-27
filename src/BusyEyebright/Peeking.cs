using System.Windows;
using System.Windows.Media;
using BusyGarden.Motion;
using BusyGarden.Wpf;

namespace BusyEyebright;

/// <summary>
/// What is seen while an update is being installed, the table IN in docs/motion.md: the petals open one by one, and the impatient eye peeps out twice.
/// Then the whole flower looks around and blinks until the program opens.
/// </summary>
internal static class Peeking
{
    private static readonly (double X, double Y) Middle = (0, -.125); // Of the eye, in the units of the flower.

    /// <summary>A piece of a petal. From and To: how far from the eye it begins and ends, 0 to 1.</summary>
    private readonly record struct Piece((double X, double Y)[] Points, int Petal, double From, double To);

    internal static InstallMovie Movie()
    {
        var flower = Theme.Current!.Flower;
        var eye = Eye.Of(flower)!;
        return new((canvas, box, share) => Draw(canvas, box, Grow(eye.Draw(Pose(share), box.Width), share)))
        {
            Ready = (canvas, box, moment) => Draw(canvas, box, eye.Draw(EyebrightLife.Glance(flower, moment), box.Width)),
        };

        // The theme may change after the page has got the movie.
        void Draw(DrawingContext canvas, Rect box, EyePicture picture) =>
            EyePainter.Draw(canvas, box, picture, new(ColorOf("SignFirst"), ColorOf("SignSecond"), ColorOf("Hero"), ColorOf("Ink"), Theme.Color(flower.Eye!.Ink)));
        static Color ColorOf(string name) => ((SolidColorBrush)Application.Current.Resources[name]).Color;
    }

    /// <summary>Shut; at a third it peeps to the left, at two thirds to the right; it opens when everything is ready.</summary>
    internal static EyePose Pose(double share)
    {
        double Peep(double from, double to) => Part(share, from, from + .04) - Part(share, to - .04, to);
        var (left, right) = (Peep(.26, .42), Peep(.54, .7));
        return new(Math.Max(.5 * (left + right), Part(share, .88, 1)), right - left);
    }

    /// <summary>The petals one after another, clockwise from the top, each from the eye outwards.</summary>
    internal static EyePicture Grow(EyePicture whole, double share) => whole with
    {
        Lines = [.. whole.Lines.Select(line =>
        {
            var piece = Read(line.Points);
            var begin = .04 + .2 * piece.Petal;
            var (from, to) = (begin + .2 * piece.From, begin + .2 * piece.To);
            return Cut(piece.Points, (share - from) / Math.Max(.01, to - from)) is { } points ? line with { Points = points } : null;
        }).OfType<EyeLine>()],
    };

    private static Piece Read((double X, double Y)[] points)
    {
        double Far((double X, double Y) p) => Math.Sqrt((p.X - Middle.X) * (p.X - Middle.X) + (p.Y - Middle.Y) * (p.Y - Middle.Y));
        double Share(double far) => Math.Clamp((far / 1.1 - .3) / .7, 0, 1);
        if (Far(points[0]) > Far(points[^1])) points = [.. points.Reverse()];
        var middle = points[points.Length / 2];
        var turn = (Math.Atan2(middle.X - Middle.X, Middle.Y - middle.Y) / Math.Tau + 1) % 1; // 0 is up, then clockwise.
        return new(points, turn is < .12 or > .88 ? 0 : turn < .4 ? 1 : turn > .6 ? 3 : 2, Share(Far(points[0])), Share(Far(points[^1])));
    }

    /// <summary>The beginning of a line; null when there is nothing of it yet.</summary>
    private static (double X, double Y)[]? Cut((double X, double Y)[] points, double part)
    {
        if (part <= 0) return null;
        if (part >= 1) return points;
        var way = part * (points.Length - 1);
        var (a, b, rest) = (points[(int)way], points[(int)way + 1], way % 1);
        return [.. points[..((int)way + 1)], (a.X + (b.X - a.X) * rest, a.Y + (b.Y - a.Y) * rest)];
    }

    private static double Part(double share, double from, double to) => RaySignShape.Smooth(Math.Clamp((share - from) / (to - from), 0, 1));
}
