using System.IO;
using System.Windows;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using BusyGarden.Motion;
using BusyGarden.Wpf;

namespace BusyEyebright;

/// <summary>--shot: every window in both languages and themes, and app.ico of the program itself. Nothing of the user is in them.</summary>
internal static class Pictures
{
    private const int Outside = -20000;

    /// <summary>What went wrong, for the tests.</summary>
    internal static Exception? Problem { get; private set; }

    /// <param name="then">The tests go on with the same windows: a process can have only one Application.</param>
    internal static int Make(string folder, Func<App, BoardWindow, SettingsWindow, BoardDemo, Task>? then = null)
    {
        AppFolder.Path = Path.Combine(Path.GetTempPath(), "busy-eyebright-pictures");
        Directory.CreateDirectory(folder);
        PageView.Plain = true;
        var app = new App(new Diary(Services.About(), "demo"), demo: true) { Still = true };
        var code = 0;
        app.Dispatcher.InvokeAsync(async () =>
        {
            try
            {
                Animations.User = false;
                var pages = BoardFiles.Find(Path.TrimEndingDirectorySeparator(AppContext.BaseDirectory)).Pages;
                using var demo = new BoardDemo(pages, () => Speech.Russian);
                var (board, settings) = await All(app, folder, demo);
                if (then != null) await then(app, board, settings, demo);
                else app.End("person");
            }
            catch (Exception error) { Console.Error.WriteLine(Problem = error); code = 1; }
            app.Dispatcher.InvokeShutdown();
        });
        Dispatcher.Run();
        return code;
    }

    private static async Task<(BoardWindow, SettingsWindow)> All(App app, string folder, BoardDemo demo)
    {
        var address = (await demo.Address)!;
        var works = new BoardState(BoardStage.Works, address, false, ["demo-3", "demo-2", "demo-1"]);
        app.Pretend(works);
        WriteIcon(Path.Combine(folder, "app.ico"), app.Theme);
        File.WriteAllBytes(Path.Combine(folder, "flower.png"), Draw(app.Theme, 400));
        var (board, settings) = app.Aside(Outside); // One for all: another language and theme come into the open windows.

        await Everywhere(async () =>
        {
            app.Pretend(works);
            await Paged("board");
            await board.Page.Run("tab('left')");
            await board.Page.Run("[...document.querySelectorAll('.lp')].sort((a,b)=>b.querySelectorAll('.piece.a').length-a.querySelectorAll('.piece.a').length)[0].querySelector('[id^=every]').click()");
            if (await board.Page.Run("document.querySelectorAll('#lefts .piece :checked').length>1&&!!document.querySelector('#lefts .primary:enabled')") != "true") throw new InvalidOperationException("Nothing can be chosen from the list of what is left.");
            await Paged("board-left");
            // The chosen things were worked on under two accounts: the one with the most of them is chosen, both are marked.
            await board.Page.Run("[...document.querySelectorAll('.lp')].find(b=>b.querySelector('.piece :checked')).querySelector('[id^=pick]:not(:checked)').click();document.querySelector('#lefts .primary:enabled').click()");
            await Shown("document.querySelectorAll('#ta .did-here').length==2&&document.querySelector('#ta [aria-pressed=true]').of.startsWith('anna')", "It is not seen whose the chosen things are.");
            await board.Page.Run("document.querySelector('#ta').scrollIntoView({block:'center'})");
            await Paged("board-give");
            await Shown("document.querySelector('#twy').children[1].getAttribute('aria-pressed')=='true'&&document.querySelectorAll('#tmy [aria-pressed=true]').length>1&&!document.querySelector('#go').disabled", "Several things are not offered to an architect.");
            await board.Page.Run("document.querySelector('#tway').scrollIntoView({block:'start'})");
            await Paged("board-architect");
            await board.Page.Run("document.querySelector('#task').close()");
            await board.Page.Run("sel.clear();tab('projects')");
            await Shown("document.querySelectorAll('#plist button').length>4", "The list of projects is empty.");
            await board.Page.Run("[...document.querySelectorAll('#plist button')].find(b=>PR.projects.some(p=>p.folders.length>1&&p.name==b.firstChild.textContent)).click()");
            await Shown("document.querySelectorAll('#pone .pr').length>6", "The project has no folders, accounts and chats.");
            await Paged("board-projects");
            await board.Page.Run("document.querySelector('#pb-add').click()");
            await Shown("document.querySelector('#panel').open&&!!document.querySelector('#pf-pick.primary')&&document.querySelectorAll('#panel .primary').length==1", "A folder cannot be chosen.");
            await Paged("board-folder");
            await board.Page.Run("document.querySelector('#panel').close()");
            await board.Page.Run("document.querySelector('#pone [id^=pb-hdemo]').click()");
            await Shown("document.querySelector('#task').open&&document.querySelector('#tq').value.length>50&&!document.querySelector('#go').disabled", "Another account cannot go on with a chat.");
            await Paged("board-handover");
            await board.Page.Run("document.querySelector('#task').close()");
            await board.Page.Run("tab('now');draw()");
            await board.Page.Run("document.querySelector('#new').click()");
            for (var i = 0; i < 100 && await board.Page.Run("document.querySelector('#tp').options.length>1&&!!places") != "true"; i++) await Task.Delay(100);
            await board.Page.Run($"document.querySelector('#tp').selectedIndex=1;dirs();document.querySelector('#tq').value='{(Speech.Russian ? "Добавь в список покупок отделы магазина" : "Group the shopping list by the sections of the shop")}';chosen()");
            if (await board.Page.Run("document.querySelector('#go').disabled||!document.querySelector('#ta [aria-pressed=true]')") != "false") throw new InvalidOperationException("The window of a new task has nothing to choose from.");
            // A sketch of a list, given as Ctrl+V gives it.
            await board.Page.Run("(()=>{const c=document.createElement('canvas'),g=c.getContext('2d');c.width=220;c.height=140;g.fillStyle='#fff';g.fillRect(0,0,220,140);for(let i=0;i<4;i++){g.fillStyle=['#2f9e6e','#d9822b','#4a62d8','#b8478f'][i];g.fillRect(18,18+i*29,18,18);g.fillStyle='#9a9a9a';g.fillRect(50,23+i*29,[130,90,150,110][i],8)}c.toBlob(b=>{const d=new DataTransfer();d.items.add(new File([b],'list.png',{type:'image/png'}));document.querySelector('#tq').dispatchEvent(new ClipboardEvent('paste',{clipboardData:d,bubbles:true,cancelable:true}))})})()");
            await Shown("document.querySelector('#tgot img')?.naturalWidth==220", "A pasted picture is not in the window of a new task.");
            await board.Page.Run("document.querySelector('#task').scrollTop=0"); // A pasted picture moves the window down, away from the project.
            await Paged("board-task");
            await board.Page.Run("TF.files=[];document.querySelector('#tq').value='';document.querySelector('#task').close()");
            demo.Led = true;
            await board.Page.Run("load()");
            await Shown("document.querySelectorAll('.lead .jobs li').length==4&&document.querySelectorAll('.card.arch .role').length==1&&document.querySelectorAll('.card .helps').length==2", "An architect and its chats are not seen on the board.");
            await board.Page.Run("document.querySelector('.lead').scrollIntoView({block:'start'})");
            await Paged("board-lead");
            await board.Page.Run("show(D.cards.find(c=>c.id=='demo-5'))");
            await Shown("document.querySelectorAll('#feed .kids li').length==2", "The chat of an architect does not list its chats.");
            await board.Page.Run("document.querySelector('#board').scrollIntoView({block:'start'})");
            await Paged("board-kids");
            await board.Page.Run("hide()");
            await board.Page.Run("scrollTo(0,0)");
            demo.Led = false;
            await board.Page.Run("load()");
            await board.Page.Run("show(D.cards.find(c=>c.id=='demo-4'))");
            await Shown("document.querySelector('#feed .xterm-rows')?.textContent.includes('Claude Code')", "The terminal of a chat is empty.");
            await Paged("board-terminal");
            await board.Page.Run("show(D.cards.find(c=>c.id=='demo-1'))"); // It is closed, so there is only what was said.
            await Shown("document.querySelectorAll('#feed .fl .it').length>0&&!document.querySelector('#feed .scr')", "The chat beside the board is empty.");
            await Paged("board-chat");
            await board.Page.Run("show(D.cards.find(c=>c.id=='demo-4'))");
            await Shown("!!document.querySelector('#feed .scr')", "The terminal has not come back.");
            await board.Page.Run("document.querySelector('#feed .top button').click()"); // Off the board, into a window of its own.
            var chat = await Chat(1);
            await board.Page.Run("tell('add','demo-1')");
            await Chat(2);
            (chat.Width, chat.Height) = (1000, 700);
            await Paged("chats", chat, chat.Page);
            await chat.Page.Run("leave('drop','demo-1')");
            await Chat(1);
            await chat.Page.Run("leave('back','demo-4')");
            for (var i = 0; i < 100 && (app.Away.Any() || await board.Page.Run("!beside.cur") != "false"); i++) await Task.Delay(100);
            if (app.LastChat != null || await board.Page.Run("beside.cur.id") != "\"demo-4\"") throw new InvalidOperationException("The chat has not come back to the board.");
            await board.Page.Run("hide()");
            await board.Page.Run("tab('limits')");
            await Paged("board-limits");
            await board.Page.Run("tab('now')");
            await board.Page.Run("document.querySelector('#lnow').lastChild.dispatchEvent(new MouseEvent('mouseover',{bubbles:true}))");
            await Shown("!document.querySelector('#pop').hidden", "A limit does not open its card.");
            await Paged("board-limit");
            await board.Page.Run("document.body.dispatchEvent(new MouseEvent('mouseover',{bubbles:true}))");
            (board.Width, board.Height) = (board.MinWidth, board.MinHeight);
            await Paged("board-narrow");
            (board.Width, board.Height) = (1240, 820);
            app.Pretend(works, Speech.Text("hint.not-moved-more")); // Any words of the board can stand there.
            await Paged("board-note");
            demo.Quiet = true;
            app.Pretend(works with { Waiting = [] });
            await board.Page.Run("load()");
            await Paged("board-quiet");
            await Small("quiet");
            demo.Quiet = false;
            app.Pretend(works);
            await board.Page.Run("load()");
            await Small("waits");
            foreach (var stage in new[] { BoardStage.Moving, BoardStage.NotMoved, BoardStage.Starting, BoardStage.Failed, BoardStage.Broken })
            {
                app.Pretend(new(stage));
                await Shoot(board, "board-" + stage.ToString().ToLowerInvariant());
            }
            app.Pretend(new(BoardStage.Works, address, Read: (120, 480)));
            await Shoot(board, "board-reading");
            app.Pretend(works);
            await Sections("section");
            settings.Section = 1;
            settings.AskReset(true);
            await Shoot(settings, "reset");
            settings.AskReset(false);
            await Helped(false);
            await Helped(true);
        });
        foreach (var choice in new[] { ThemeChoice.Light, ThemeChoice.Dark }) Installing(app.Theme, choice, folder);
        app.Services.Checker.UseDemoRelease();
        app.Services.Find();
        (settings.Width, settings.Height) = (settings.MinWidth, settings.MinHeight);
        await Everywhere(async () =>
        {
            await Sections("narrow"); // Also with a new version.
            settings.Section = 2;
            settings.WaitFor(Speech.Russian ? ["Полить сад", "Починить лейку"] : ["Water the garden", "Mend the can"]);
            await Shoot(settings, "update-waits");
            settings.WaitFor([]);
        });
        return (board, settings);

        string Name() => (Speech.Russian ? "" : "english-") + (app.Theme.Dark ? "dark" : "light");

        async Task Shown(string what, string problem)
        {
            for (var i = 0; i < 100 && await board.Page.Run(what) != "true"; i++) await Task.Delay(100);
            if (await board.Page.Run(what) != "true") throw new InvalidOperationException(problem);
        }

        async Task<ChatWindow> Chat(int count)
        {
            for (var i = 0; i < 300; i++)
            {
                if (app.LastChat is { Page: { Ready: true, Loading: false } } chat && await chat.Page.Run("document.querySelectorAll('#chats .xterm-rows').length>0&&cols.length") == $"{count}"
                    && await board.Page.Run("document.querySelectorAll('.card.on').length") == $"{count}") return chat;
                await Task.Delay(100);
            }
            throw new InvalidOperationException($"{count} chats have not come to the window: {(app.LastChat == null ? "no window" : await app.LastChat.Page.Facts())} board: {await board.Page.Facts()}");
        }

        async Task Everywhere(Func<Task> shoot)
        {
            foreach (var language in new[] { LanguageChoice.Russian, LanguageChoice.English })
                foreach (var choice in new[] { ThemeChoice.Light, ThemeChoice.Dark })
                {
                    app.Theme.Choose(choice);
                    Speech.Choose(language); // The last: the choices are drawn again after it.
                    await shoot();
                }
        }

        async Task Helped(bool hung)
        {
            var rescue = Rescue.Make(app.Services, hung, () => { });
            (rescue.WindowStartupLocation, rescue.Left, rescue.Top) = (WindowStartupLocation.Manual, Outside, 0);
            (rescue.ShowActivated, rescue.ShowInTaskbar, rescue.AppearOnShow) = (false, false, false);
            rescue.Show();
            await Shoot(rescue, hung ? "hung" : "crash");
            rescue.Close();
        }

        async Task Sections(string what)
        {
            foreach (var section in Enumerable.Range(0, settings.Count))
            {
                settings.Section = section;
                await Shoot(settings, $"{what}-{section}");
            }
        }

        async Task Small(string state)
        {
            var menu = app.Menu!;
            (menu.Left, menu.Top) = (Outside, 0);
            menu.Show();
            app.Hint!.Say(Speech.Text("hint.first"), Speech.Text("hint.first-more"), new System.Drawing.Rectangle(Outside, 0, 24, 24));
            await Shoot(menu, $"menu-{state}");
            await Shoot(app.Hint, $"hint-{state}");
            menu.Hide();
            app.Hint.Leave();
        }

        async Task Shoot(Window shown, string what)
        {
            await Settle();
            Save((Visual)VisualTreeHelper.GetChild(shown, 0), new Size(shown.ActualWidth, shown.ActualHeight), Path.Combine(folder, $"{what}-{Name()}.png"));
        }

        // The page is not a part of the picture of the window, so it is put in its place.
        async Task Paged(string what, Window? window = null, PageView? view = null)
        {
            var (shown, seen) = (window ?? board, view ?? board.Page);
            for (var i = 0; i < 300 && (!seen.Ready || seen.Loading); i++) await Task.Delay(100);
            if (!seen.Ready) throw new InvalidOperationException("The page has not opened: " + await seen.Facts());
            await Settle();
            await Task.Delay(700); // Its font may come after the cards.
            if (await seen.Run("document.querySelector('#lost').hidden") != "true") throw new InvalidOperationException("The page could not draw the board: " + what);
            using var stream = new MemoryStream(await seen.Picture());
            var page = BitmapFrame.Create(stream, BitmapCreateOptions.None, BitmapCacheOption.OnLoad);
            var root = (FrameworkElement)VisualTreeHelper.GetChild(shown, 0);
            var place = seen.TransformToAncestor(root).TransformBounds(new Rect(seen.RenderSize));
            var whole = new DrawingVisual();
            using (var canvas = whole.RenderOpen())
            {
                canvas.DrawRectangle(new VisualBrush(root) { Stretch = Stretch.None, ViewboxUnits = BrushMappingMode.Absolute, Viewbox = new Rect(root.RenderSize) }, null, new Rect(root.RenderSize));
                canvas.DrawImage(page, place);
            }
            Save(whole, root.RenderSize, Path.Combine(folder, $"{what}-{Name()}.png"));
        }
    }

    /// <summary>Frames of the installation in a row, for docs/motion.md: how it grows, and two of the waiting after it.</summary>
    private static void Installing(Theme theme, ThemeChoice choice, string folder)
    {
        const double side = 144, gap = 16;
        theme.Choose(choice);
        var movie = Peeking.Movie();
        Action<DrawingContext, Rect>[] frames = [.. new[] { 0, .2, .34, .5, .62, .8, 1 }.Select(share => new Action<DrawingContext, Rect>((canvas, box) => movie.Draw(canvas, box, share))),
            (canvas, box) => movie.Ready!(canvas, box, .2)];
        var visual = new DrawingVisual();
        var size = new Size(gap + frames.Length * (side + gap), side + 2 * gap);
        using (var canvas = visual.RenderOpen())
        {
            canvas.DrawRectangle((Brush)Application.Current.Resources["Raised"], null, new Rect(size));
            for (var i = 0; i < frames.Length; i++) frames[i](canvas, new Rect(gap + i * (side + gap), gap, side, side));
        }
        Save(visual, size, Path.Combine(folder, $"install-{(theme.Dark ? "dark" : "light")}.png"));
    }

    internal static async Task Settle()
    {
        await Task.Delay(100);
        await Dispatcher.CurrentDispatcher.InvokeAsync(() => { }, DispatcherPriority.ApplicationIdle);
    }

    private static void Save(Visual visual, Size size, string file)
    {
        const int scale = 2;
        var bitmap = new RenderTargetBitmap((int)Math.Ceiling(size.Width * scale), (int)Math.Ceiling(size.Height * scale), 96 * scale, 96 * scale, PixelFormats.Pbgra32);
        bitmap.Render(visual);
        File.WriteAllBytes(file, Png(bitmap));
    }

    private static byte[] Png(BitmapSource bitmap)
    {
        using var memory = new MemoryStream();
        new PngBitmapEncoder { Frames = { BitmapFrame.Create(bitmap) } }.Save(memory);
        return memory.ToArray();
    }

    /// <summary>Bright colors: they are seen on a light and on a dark taskbar or page.</summary>
    private static byte[] Draw(Theme theme, int size)
    {
        var flower = theme.Flower;
        var colors = new EyePainter.Colors(Theme.Color(theme.Pair.Icon.First), Theme.Color(theme.Pair.Icon.Second), Theme.Color(flower.HeroColor!.Icon), Theme.Color(theme.Pair.Icon.First), Theme.Color(flower.Eye!.Ink));
        var visual = new DrawingVisual();
        using (var canvas = visual.RenderOpen()) EyePainter.Draw(canvas, new Rect(0, 0, size, size), Eye.Of(flower)!.Draw(EyePose.Calm, size), colors);
        var bitmap = new RenderTargetBitmap(size, size, 96, 96, PixelFormats.Pbgra32);
        bitmap.Render(visual);
        return Png(bitmap);
    }

    private static void WriteIcon(string file, Theme theme)
    {
        int[] sizes = [16, 20, 24, 32, 40, 48, 64, 256];
        var pictures = sizes.Select(size => Draw(theme, size)).ToArray();
        using var writer = new BinaryWriter(File.Create(file));
        writer.Write((short)0); writer.Write((short)1); writer.Write((short)sizes.Length);
        var offset = 6 + 16 * sizes.Length;
        for (var i = 0; i < sizes.Length; i++)
        {
            writer.Write((byte)sizes[i]); writer.Write((byte)sizes[i]); writer.Write((short)0); // 256 is written as 0.
            writer.Write((short)1); writer.Write((short)32); writer.Write(pictures[i].Length); writer.Write(offset);
            offset += pictures[i].Length;
        }
        foreach (var picture in pictures) writer.Write(picture);
    }
}
