using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Media.Animation;
using System.Windows.Shapes;
using BusyGarden.Motion;
using BusyGarden.Motion.Data;
using BusyGarden.Wpf;

namespace BusyEyebright;

/// <summary>
/// The flower of the header begins a chat, the table BA in docs/motion.md: it shuts its eye, gathers light and throws a flame. The flame itself and the flower
/// that catches it are drawn by the page, board/birth.js. Then the eye shows again who waits.
/// </summary>
internal sealed class Throwing : IEyeStage
{
    private static readonly double Shut = Timings.Get("hover").Seconds, Gather = Timings.Get("hero-run").Seconds, Flight = Timings.Get("flight").Seconds;
    internal static readonly double Fire = Shut + Gather, Whole = Fire + Flight + Shut;
    private readonly IEyeStage work;
    private double began = double.NegativeInfinity;

    internal Throwing(IEyeStage work)
    {
        this.work = work;
        work.Changed += () => Changed?.Invoke();
    }

    public event Action? Changed;

    internal void Throw(double now)
    {
        began = now;
        Changed?.Invoke();
    }

    public bool Moving(double now) => now - began < Whole || work.Moving(now);

    public EyePose At(double now)
    {
        var (t, pose) = (now - began, work.At(now));
        return t >= Whole ? pose : EyePose.Mix(new(0), pose, t < Fire ? 1 - RaySignShape.Smooth(t / Shut) : RaySignShape.Smooth((t - Fire - Flight) / Shut));
    }

    /// <summary>The light around the flower: it grows while the eye is shut and leaves with the flame.</summary>
    internal static void Shine(UIElement light)
    {
        static TimeSpan At(double seconds) => TimeSpan.FromSeconds(seconds);
        light.BeginAnimation(UIElement.OpacityProperty, new DoubleAnimationUsingKeyFrames
        {
            FillBehavior = FillBehavior.Stop,
            KeyFrames =
            {
                new DiscreteDoubleKeyFrame(0, At(0)), new LinearDoubleKeyFrame(0, At(Shut)), new SplineDoubleKeyFrame(1, At(Fire), new(.4, 0, .6, 1)),
                new LinearDoubleKeyFrame(0, At(Fire + Flight)),
            },
        });
    }

    internal static Ellipse Light()
    {
        var color = Theme.Color(Theme.Current!.Flower.HeroColor!.Dark);
        var brush = new RadialGradientBrush(Color.FromArgb(200, color.R, color.G, color.B), Color.FromArgb(0, color.R, color.G, color.B));
        brush.Freeze();
        return new() { Width = 46, Height = 46, Margin = new Thickness(-6), Fill = brush, Opacity = 0, IsHitTestVisible = false };
    }
}
