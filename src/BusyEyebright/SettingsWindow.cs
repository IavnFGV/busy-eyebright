using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Shapes;
using System.Windows.Threading;
using BusyGarden.Wpf;
using BusyGarden.Wpf.Pages;

namespace BusyEyebright;

/// <summary>The start with Windows, the look, updates, messages to the developer and what the program is.</summary>
internal sealed class SettingsWindow : BusyGardenWindow
{
    /// <summary>The number of the section with messages to the developer.</summary>
    internal const int Write = 3;
    private readonly App app;
    private readonly ListBox sections = new();
    private readonly Grid pages = new() { Margin = new Thickness(22, 18, 14, 18) };
    private readonly UpdatePage updates = new();
    private readonly TextBlock waits = Block("NoteText");
    private readonly DockPanel updating;
    private readonly DispatcherTimer watch = new() { Interval = TimeSpan.FromSeconds(3) };
    private string[] architects = [];
    private readonly ListBoxItem update;
    private readonly Ellipse dot = new() { Width = 8, Height = 8, Margin = new Thickness(8, 0, 0, 0) };
    private readonly List<Action> drawn = []; // Every text and every choice, to draw them again in another language or after a reset.

    internal SettingsWindow(App app)
    {
        this.app = app;
        Draw(() => Title = Speech.Text("settings.title", Phrases.Name));
        (Width, Height, MinWidth, MinHeight) = (792, 592, 672, 492);
        WindowStartupLocation = WindowStartupLocation.CenterScreen;
        (CanHide, HideOnClose) = (true, true);
        Sign = new FlowerSign { BloomOnHover = true, Stage = app.Eyes.Window };

        sections.SetResourceReference(StyleProperty, "SectionList");
        Draw(() => AutomationProperties.SetName(sections, Speech.Text("sections.name")));
        sections.SelectionChanged += (_, e) => { if (e.Source == sections) Turn(); };
        Moves.SetPages(pages, true);

        var services = app.Services;
        (waits.Margin, waits.Visibility) = (new Thickness(0, 0, 0, 14), Visibility.Collapsed);
        AutomationProperties.SetLiveSetting(waits, AutomationLiveSetting.Polite);
        DockPanel.SetDock(waits, Dock.Top);
        updating = new() { Children = { waits, updates }, Margin = new Thickness(0, 0, 8, 0) };
        var feedback = new FeedbackPage();
        var source = new UpdateSource(services.App, services.Checker)
        {
            Download = services.Download, Install = services.Install, Installing = Peeking.Movie(),
            Daily = () => app.Settings.CheckUpdates, DailyChosen = on => { app.Settings.CheckUpdates = on; app.Keep(); },
            Busy = () => architects.Length > 0,
            Freeze = () => { LookForArchitects(); return architects.Length == 0; }, // One may have been woken since the last look.
            Close = () => { app.End("update"); return Task.CompletedTask; },
            Report = words =>
            {
                Section = Write;
                feedback.Problem(words);
            },
        };
        void Connect() => updates.Connect(source);
        watch.Tick += (_, _) => LookForArchitects();
        IsVisibleChanged += (_, _) => Watch();
        Connect();
        updates.Checked += services.Told;
        services.Found += Connect;
        services.Checked += Mark;
        Speech.Changed += Redraw;
        Closed += (_, _) =>
        {
            watch.Stop();
            services.Found -= Connect;
            services.Checked -= Mark;
            Speech.Changed -= Redraw;
        };
        Draw(() => feedback.Connect(services.Feedback, Speech.Text("feedback.journal")));

        Add("settings", () => Speech.Text("sections.work"), Scroll(Work()));
        Add("view", () => Speech.Text("sections.view"), Scroll(Look()));
        update = Add("update", () => Speech.Text("sections.update"), updating, dot);
        Add("write", () => Speech.Text("sections.write"), feedback);
        Add("about", () => Speech.Text("sections.about"), About(services));
        dot.SetResourceReference(Shape.FillProperty, "Accent");
        Draw(Mark);

        var version = Words(() => Speech.Text("app.version", UpdatePage.Title(services.App.Version)), "NoteText");
        version.Margin = new Thickness(10, 4, 10, 8);
        DockPanel.SetDock(version, Dock.Bottom);
        var border = new Border { Width = 200, BorderThickness = new Thickness(0, 0, 1, 0), Child = new DockPanel { Margin = new Thickness(8, 10, 8, 10), Children = { version, sections } } };
        border.SetResourceReference(Border.BorderBrushProperty, "Line");
        DockPanel.SetDock(border, Dock.Left);
        Content = new DockPanel { Children = { border, pages } };
        Section = 0;
    }

    internal int Count => pages.Children.Count;
    internal int Section { get => sections.SelectedIndex; set => sections.SelectedIndex = value; }

    private void Draw(Action draw)
    {
        drawn.Add(draw);
        draw();
    }

    private void Redraw() => drawn.ForEach(draw => draw());

    /// <summary>The program is open again, but it is still the old one: says why and offers a report.</summary>
    internal void UpdateFailed(string problem)
    {
        Section = pages.Children.IndexOf(updating);
        updates.Failed(problem);
    }

    /// <summary>The program ends: a download stops and goes on next time.</summary>
    internal void Stop() => updates.Stop();

    private ListBoxItem Add(string icon, Func<string> name, FrameworkElement page, FrameworkElement? mark = null)
    {
        var row = new DockPanel();
        if (mark != null) { DockPanel.SetDock(mark, Dock.Right); row.Children.Add(mark); }
        var text = new TextBlock { TextWrapping = TextWrapping.Wrap };
        row.Children.Add(text);
        var item = new ListBoxItem { Content = row };
        BusyGarden.Wpf.Sign.SetIcon(item, icon); // Sign alone is the flower of this window.
        Draw(() =>
        {
            text.Text = name();
            AutomationProperties.SetName(item, name());
        });
        sections.Items.Add(item);
        page.Visibility = Visibility.Collapsed;
        if (page is UserControl) page.Margin = new Thickness(0, 0, 8, 0);
        pages.Children.Add(page);
        return item;
    }

    private void Turn()
    {
        for (var i = 0; i < pages.Children.Count; i++) pages.Children[i].Visibility = i == Section ? Visibility.Visible : Visibility.Collapsed;
        Watch();
        if (pages.Children[Section] == updating && !app.Demo && !app.Still) updates.Begin();
    }

    /// <summary>Only while the page of updates is before the eyes.</summary>
    private void Watch()
    {
        watch.IsEnabled = IsVisible && Section >= 0 && pages.Children[Section] == updating && !app.Demo && !app.Still;
        if (watch.IsEnabled) LookForArchitects();
    }

    private void LookForArchitects() => WaitFor(Architects.Old(app.Python));

    /// <summary>Architects of an older version lose their tools when the program is replaced: the update names them and waits.</summary>
    internal void WaitFor(string[] names)
    {
        var changed = !names.SequenceEqual(architects);
        architects = names;
        TellArchitects();
        if (changed) updates.WorkChanged();
    }

    private void TellArchitects()
    {
        waits.Text = architects.Length == 0 ? "" : Speech.Text("architects.wait", string.Join(", ", architects.Select(name => Speech.Text("architects.name", name.Length > 40 ? name[..39] + "…" : name))));
        waits.Visibility = architects.Length > 0 && app.Services.HasUpdate ? Visibility.Visible : Visibility.Collapsed;
    }

    private void Mark()
    {
        Moves.SetDot(dot, app.Services.HasUpdate);
        TellArchitects();
        AutomationProperties.SetName(update, app.Services.HasUpdate ? Speech.Text("sections.update-new") : Speech.Text("sections.update"));
    }

    private static ScrollViewer Scroll(UIElement content) => new() { Content = content, VerticalScrollBarVisibility = ScrollBarVisibility.Auto, Focusable = false, Margin = new Thickness(-10, 0, 0, 0) };

    private StackPanel Work()
    {
        var panel = Page();
        Head(panel, () => Speech.Text("work.title"));
        Check(panel, () => Speech.Text("work.limits"), () => app.Settings.WatchLimits, on => app.Settings.WatchLimits = on);
        var start = Check(panel, () => Speech.Text("work.with-windows"), () => app.WithWindows, on => app.WithWindows = on);
        Check(panel, () => Speech.Text("work.troubles"), () => app.Settings.TellTroubles, on => app.Settings.TellTroubles = on);
        var note = Words(() => Speech.Text("work.about"), "NoteText");
        note.Margin = new Thickness(0, 8, 0, 0);
        panel.Children.Add(note);
        Activated += (_, _) => start.IsChecked = app.WithWindows; // It can be turned off in Windows too.
        return panel;
    }

    private StackPanel Look()
    {
        var panel = Page();
        Head(panel, () => Speech.Text("view.theme"));
        Choices(panel, "Themes", [(ThemeChoice.System, () => Speech.Text("view.as-windows")), (ThemeChoice.Light, () => Speech.Text("view.light")), (ThemeChoice.Dark, () => Speech.Text("view.dark"))],
            () => app.Theme.Choice, choice => { app.Settings.Theme = choice.ToString(); app.Theme.Choose(choice); });
        var colors = new Border { Margin = new Thickness(0, 6, 0, 0) };
        Draw(() =>
        {
            var pairs = new PairPicker(); // It has its language from the beginning.
            pairs.Chosen += id => { app.Settings.Pair = id; app.Keep(); };
            colors.Child = pairs;
        });
        panel.Children.Add(colors);

        Head(panel, () => Speech.Text("view.language"));
        Choices(panel, "Languages", [(LanguageChoice.System, () => Speech.Text("view.as-windows")), (LanguageChoice.Russian, () => "Русский"), (LanguageChoice.English, () => "English")],
            () => Speech.Choice, choice => { app.Settings.Language = choice.ToString(); Speech.Choose(choice); });
        Head(panel, () => Speech.Text("view.motion"));
        Check(panel, () => Speech.Text("view.animation"), () => app.Settings.Animation, on => Animations.User = app.Settings.Animation = on);
        AddReset(panel);
        return panel;
    }

    /// <summary>Asks whether to reset the settings, or takes the question away.</summary>
    internal Action<bool> AskReset { get; private set; } = null!;

    /// <summary>One question in the place of the button.</summary>
    private void AddReset(Panel panel)
    {
        var ask = MakeButton(() => Speech.Text("reset.ask"), "Quiet");
        (ask.HorizontalAlignment, ask.Margin) = (HorizontalAlignment.Left, new Thickness(-10, 20, 0, 0)); // The text and not the edge stands in line.
        var (yes, no) = (MakeButton(() => Speech.Text("reset.yes"), "Primary"), MakeButton(() => Speech.Text("reset.cancel")));
        (yes.Padding, no.Margin) = (new Thickness(18, 0, 18, 0), new Thickness(6, 4, 0, 4));
        var words = Words(() => Speech.Text("reset.question"), "BodyText");
        AutomationProperties.SetLiveSetting(words, AutomationLiveSetting.Assertive);
        var question = new StackPanel { Margin = new Thickness(0, 20, 0, 0), Children = { words, new WrapPanel { Margin = new Thickness(0, 8, 0, 0), Children = { yes, no } } } };
        var done = Block("NoteText");
        Draw(() => done.Text = ""); // Another language takes the old answer away.
        AutomationProperties.SetLiveSetting(done, AutomationLiveSetting.Polite);

        void Turn(bool asking)
        {
            (question.Visibility, ask.Visibility) = asking ? (Visibility.Visible, Visibility.Collapsed) : (Visibility.Collapsed, Visibility.Visible);
            done.Text = "";
            var next = asking ? no : ask;
            if (IsActive) next.Focus(); // A window for pictures must not take the keyboard from the user.
            if (!asking) return;
            question.UpdateLayout();
            question.BringIntoView();
        }
        question.Visibility = Visibility.Collapsed;
        AskReset = Turn;
        ask.Click += (_, _) => Turn(true);
        no.Click += (_, _) => Turn(false);
        yes.Click += (_, _) =>
        {
            var saved = app.Reset();
            Turn(false);
            done.Text = saved ? Speech.Text("reset.done") : Speech.Text("reset.unsaved");
            done.UpdateLayout();
            done.BringIntoView();
        };
        question.KeyDown += (_, e) => // Esc answers the question and does not hide the window.
        {
            if (e.Key != Key.Escape) return;
            e.Handled = true;
            Turn(false);
        };
        panel.Children.Add(ask);
        panel.Children.Add(question);
        panel.Children.Add(done);
    }

    private static StackPanel Page() => new() { Margin = new Thickness(10, 0, 8, 0) }; // At the left a frame of the focus has its place.

    private static TextBlock Block(string style)
    {
        var block = new TextBlock { TextWrapping = TextWrapping.Wrap };
        block.SetResourceReference(StyleProperty, style);
        return block;
    }

    private TextBlock Words(Func<string> text, string style)
    {
        var words = Block(style);
        Draw(() => words.Text = text());
        return words;
    }

    private void Head(Panel panel, Func<string> text)
    {
        var head = Words(text, "SectionText");
        head.Margin = new Thickness(0, panel.Children.Count == 0 ? 0 : 20, 0, 4);
        panel.Children.Add(head);
    }

    private Button MakeButton(Func<string> text, string? style = null)
    {
        var button = new Button();
        if (style != null) button.SetResourceReference(StyleProperty, style);
        Draw(() => button.Content = text());
        return button;
    }

    /// <param name="change">It may not work, so the tick shows what has come of it.</param>
    private CheckBox Check(Panel panel, Func<string> text, Func<bool> read, Action<bool> change)
    {
        var check = new CheckBox { Margin = new Thickness(0, 4, 0, 4) };
        Draw(() => (check.Content, check.IsChecked) = (text(), read()));
        void Take(bool on)
        {
            if (read() == on) return;
            change(on);
            app.Keep();
            check.IsChecked = read();
        }
        check.Checked += (_, _) => Take(true);
        check.Unchecked += (_, _) => Take(false);
        panel.Children.Add(check);
        return check;
    }

    private void Choices<T>(Panel panel, string group, (T Value, Func<string> Name)[] all, Func<T> read, Action<T> choose) where T : struct
    {
        var row = new WrapPanel();
        foreach (var (value, name) in all)
        {
            var button = new RadioButton { GroupName = group, Margin = new Thickness(0, 0, 6, 0) };
            button.SetResourceReference(StyleProperty, "PaletteChoice");
            Draw(() =>
            {
                button.Content = name();
                AutomationProperties.SetName(button, name());
                button.IsChecked = value.Equals(read());
            });
            button.Checked += (_, _) =>
            {
                if (value.Equals(read())) return;
                choose(value);
                app.Keep();
            };
            row.Children.Add(button);
        }
        panel.Children.Add(row);
    }

    private AboutPage About(Services services)
    {
        var page = new AboutPage();
        var sign = new FlowerSign { BloomOnHover = true, Stage = app.Eyes.Window };
        Draw(() => page.Connect(new AboutInfo(Speech.Text("app.own-name"), Speech.Text("about.purpose"), services.App.Version, Speech.Text("about.story"))
        {
            Network = Speech.Text("about.network"),
            Licenses = Speech.Text("about.licence"),
            Links = [(Speech.Text("about.source"), new Uri("https://github.com/" + services.App.Repo)), (Speech.Text("about.garden"), new Uri("https://github.com/IavnFGV/busy-garden"))],
        }, sign));
        return page;
    }
}
