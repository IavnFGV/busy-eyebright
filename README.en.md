<p align="center"><img src="docs/images/flower.png" alt="" height="200"></p>
<h1 align="center">Busy Eyebright</h1>
<p align="center"><a href="README.md">Русский</a> · <b>English</b></p>

Busy Eyebright starts chats of AI agents and watches over them: which one waits for your answer, which one is stuck, which one works, and what is left to do. A Windows program that lives as a flower near the clock. It sees Claude Code chats of all accounts, Codex and Antigravity chats, in Windows and in WSL. It used to be called `claude-board`.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/window-dark-en.png">
  <img src="docs/images/window-light-en.png" alt="The window of Busy Eyebright: a board with made-up chats" width="792">
</picture>

## How to use it

**The eye is open: someone waits for you. It dozes: all is quiet.**

- A double click on the flower near the clock opens the board, a single click opens the menu.
- The window opens over the whole screen. Make it smaller, and it remembers its size and place.
- The cross only hides the window. "Exit" in the menu closes the program for good.
- A card shows the project, a plate with the account and the agent, what the chat is doing or asking, and for how long: "working 25 min" since your last message, or "waiting 7 min". When the title does not say it, the card reminds you why the chat was started and what it does now. Click it, and the chat itself opens beside the board.
- **One chat is one card.** What the chat asks you to check, what is left to do and what is done is written inside it. The card of a finished chat stays for one more day, and what is not done is gathered on the ["Left to do"](#left-to-do) tab.
- **What is done and read is folded** into the line "More done: 40" under the "Done" column; click it to unfold. What you have not read stays in sight.
- **Outdated notes close by themselves:** "Update Iris to 0.9.0" replaces the same note about 0.8.0, and a request to update Eyebright itself goes away once that version is installed. Everything else is closed only by you.
- **The "New" sign** stays on a card until you have read the last words of the agent. Open the conversation, and the sign goes out, while a line shows where to read from. The sign does not move the cards.
- **Eyebright itself notices that something is wrong with a chat:** the model has not answered for a long time, a command runs unusually long, a helper has gone silent, the chat has long been waiting for you, or it has finished and left its changes out of git. The reason and the time stand on the card, and one message appears near the clock; it can be turned off in the settings. It does not stop the chats, unless you have turned on the [night watch](#night-watch). [By which rules](docs/watching.md) (in Russian).
- **A silent WSL does not hold the others:** Windows chats are updated as usual, and a chat inside it does not count as finished. Its card tells how long it has been out of sight. [How it works](docs/observing.md) (in Russian).
- **Eyebright waits for a build on GitHub, not the chat.** The chat has started a release, tells Eyebright about it and is free. Its card and the line "Builds" over the board show what is being built and what goes into it; the line can be folded. Released: one message near the clock with a link and the list of changes. Failed: Eyebright writes to the same chat what has failed, and it goes on. Failed twice in a row: it calls you. A chat may also allow the rest in advance: then Eyebright merges the good pull request itself and puts what is ready in several chats into one release. To wait with a release, tell any chat of that project. This needs the program [`gh`](https://cli.github.com), signed in. [How it works](docs/builds.md).
- **In the "Working" column the cards keep their places.** A chat that is silent while its command goes on in the background is there too. A new chat comes to the bottom. You can move a card yourself: drag it, or right-click it.
- **When a project, an agent or an account is chosen,** a column tells how much it does not show: "Hidden by the filter: 2. Show all". In "Planned" the tasks and the things to do are counted the same way. A chat that asked a question and works on stands in "Waiting for you" with the mark "Working".
- When a chat asks about a mockup, a picture or a page and has given a link to it, the card has a "Look" button.
- "Open the chat" opens its terminal right inside Eyebright, in the right folder, system and account. Chats of the Codex app open by a link in the app itself.
- Reply [right from the board](#inside-a-chat) or in the chat: after that the question leaves the board. "Done" and "Later" move a card by hand. "Done" does not close the things of a chat: what is left to do and what waits for your check stays in ["Left to do"](#left-to-do) until you close each one itself.
- **The buttons above a conversation keep their places** whatever the chat is doing. What is not possible now is dimmed, and its tip says why.
- A chat that is open in another window is not opened twice: two windows spoil one log. Type `/bg` in it, and you can enter it from the board.

<img src="docs/images/menu-en.png" alt="The menu near the clock: waiting for you, open the board, settings, exit" width="300">

### Inside a chat
Click a card, and the real terminal of the chat opens on the right: the same Claude, Codex or Antigravity as in a usual window, with all its commands and keys.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/chat-dark-en.png">
  <img src="docs/images/chat-light-en.png" alt="The terminal of a chat beside the board" width="792">
</picture>

- A Claude chat that works in the background is seen in its terminal at once. A closed one is opened by "Open the chat" and goes on from the same place.
- **The terminal does not depend on the window.** Close the chat, the board or all of Eyebright, or update it: the agent goes on, and the terminal opens again where it was. Two buttons stand above a chat: "To background" puts it out of sight, "End" stops the agent and keeps the conversation. A closed chat of Claude goes on in the background, like one begun from the board.
- **Text is selected with the mouse,** a double click selects a word. `Ctrl+C` copies what is selected, and goes to the agent when nothing is; `Ctrl+V` pastes. The right button has both too. `Shift+Enter` starts a new line.
- **A picture or a file can be given to the agent right in the terminal:** a screenshot with `Ctrl+V`, a file by dragging, which pastes its path. A chat in WSL gets the path as Linux writes it.
- The width is chosen for you: up to 120 letters in a line, and in a narrow window the letters get smaller so that 80 fit.
- A terminal that has closed with an error is seen on the card.
- Marks, helpers and spending are in the line "Actions and details" above the terminal.

**The conversation is shown instead of the terminal** when it cannot or need not be opened: the chat is open somewhere else, has ended, or belongs to a helper. It has your messages, the answers and the questions of the agent, and new ones appear by themselves. The board in a browser shows the same: only the window of Eyebright has a terminal.

- What the agent does is folded into a line, such as "Files read: 2". Click it, or turn on "Show every action".
- A long conversation opens at its end; "Show earlier" goes back to the beginning.
- The output of commands and the text of edits are not shown here, they are in the chat itself.
- **The answers of the agent are laid out:** tables, lists with check boxes, headings, quotes and code look as in a document. A wide table scrolls by itself, and a selected one is pasted into Excel by columns. Eyebright loads no pictures from the network, there is a link in their place. Your messages are shown as you wrote them.
- **Helpers of the chat** stand above the conversation: subagents of Claude and Codex, and also Codex and Antigravity that a Claude chat has called by a command. You see who does what, for how long and whether it has finished; "Look" opens the conversation of the helper. The card tells how many of them work now.
- **Links in a conversation open by a click:** addresses in the browser, and pages, pictures, texts and PDFs from the folder of the chat in their own program. Eyebright does not open programs or files on other computers.
- It works for Claude, Codex and Antigravity chats. `Esc` closes the conversation; the chat goes on.

**You can reply to a chat** right under the conversation too, with no terminal.

- `Enter` sends, `Shift+Enter` starts a new line. An unfinished reply is kept while you look at another chat.
- **Files can be attached:** a screenshot with `Ctrl+V`, by dragging, or with the paper clip button. Up to 10 files, 30 MB each.
- Under the message you see whether it was delivered. If Eyebright is not sure, it says so and does not send it twice by itself.
- A working chat reads the reply after its current step, a closed one goes on in the background.
- Some chats cannot be written to from here, for example when they are open in a terminal window. Then you see the reason instead of the field.

**A chat can be detached** into a window of Eyebright of its own, for example on another screen; its terminal goes there with it: the "Detach" button above it, or a right click on the card.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/chats-dark-en.png">
  <img src="docs/images/chats-light-en.png" alt="The terminal and the conversation of two chats in one separate window" width="792">
</picture>

- One window can hold several chats side by side: right-click a card, "Add to the open window".
- A click on the card of a detached chat shows its window, "To the board" brings the chat back. Closing the window does not stop the chat.
- The cards of open chats are outlined; a click on such a card brings its window up.

### Left to do
Agents write down what they have not finished and what only you can check. All of it is on a tab of its own, project by project.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/left-dark-en.png">
  <img src="docs/images/left-light-en.png" alt="The Left to do tab: things by projects, some of them ticked" width="792">
</picture>

- **"An agent can":** tick what you want or press "Select all". "Give to an agent" opens the window of a new task with everything you have ticked already written there. Change the text if you need to and press "Start". Close the window and nothing starts, the ticks stay.
- **What you asked to wait with** is left out by "Select all". You can tick it yourself.
- **"Needs your hands":** check it and answer "It is done", "It does not work" or "Not wanted". If it does not work, say what is wrong, and it goes to what an agent can do.
- **"Not wanted"** asks why. The next chat of the project sees the reason and does not offer the same again.
- **"Plan"** moves the chosen things to the board, into the "Planned" column. From there you start them one by one or all of a project at once. While nothing is planned, the board has no such column.
- What you gave to a chat leaves the list when the chat has begun, and its card tells how much is done. If the chat ends and leaves something open, it comes back to the list with a note.
- **On the right you see which account the chat worked under and when the thing was added:** the day, the time and how long ago. New ones are on top.
- **When you tick things of different accounts,** you see next to "Give to an agent" how many belong to each. In the window of a new task the account with the most of them is chosen, and each one says "Worked on here: 2 of 3". You can choose another.
- "It is done", "Not wanted" and "Plan" can be taken back at once with "Undo".

### A new task
The "New task" button above the board starts a Claude Code, Codex or Antigravity chat: choose a project and who works, write what should be done and press "Start".

While an agent is starting, a flower charges in its new card: a flame from the header of the window has lit it. When the agent speaks, the flower opens its eye and turns to golden dust that wakes the card: five different ways take turns, and at the end the card flashes in the color of your palette. When the chat has not started, it withers or falls to ash. The start does not wait for this, and animation can be switched off in the settings.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/task-dark-en.png">
  <img src="docs/images/task-light-en.png" alt="The window of a new task: Windows or WSL, a project, its folder, who works, an account with what is left of its limit" width="792">
</picture>

- A Claude chat works in the background, no terminal is needed: its window and Eyebright itself may be closed. "Start and open" shows its terminal beside the board at once; later a click on the card does it.
- **A picture or a file can go with the task:** paste a screenshot with `Ctrl+V`, drop a file on the window or press "Attach". Up to 10 files, 30 MB each. The chat gets them with its first message.
- **A task can be prepared beforehand:** "Plan" puts it into the "Planned" column with all its settings and files. Later "Start" on the card begins the chat without filling anything in again, and "Change" opens the same window. If the start fails, the task stays and its card tells why.
- **“Do not release a version, only merge”**: the agent does it all, checks it and merges it, and you release the version yourself when you decide to. One phrase is added to the task, and you see it in the chat. Without the tick there is no phrase, and the agent goes by your common rules.
- **Windows or WSL:** when the computer has WSL, there is a switch "Where" above the list of projects. Eyebright never wakes WSL by itself, because it takes memory. Choose it, and it starts in a few seconds. The same happens when the project chosen on the board lies in a WSL that sleeps.
- The account with the most left of its limit is chosen for you. For things from "Left to do" it is the one they were worked on under.
- When a chat already works in the project, Eyebright suggests a separate copy for Claude (a git worktree), so that they do not change the same files.
- **A new folder is one question, and you will not miss it.** If the account has not worked in the folder yet, Claude asks whether to trust it. The question opens inside Eyebright, over the board, and says who waits and for what; no separate terminal window appears. Agree, and the chat starts by itself. "Answer later" leaves a yellow line over every tab and a card with "Answer" in "Waiting for you". The task is not lost, even after a restart.
- The list has the projects whose chats are on the board and the folders inside `projects` that you have agreed to trust in Claude. A new folder is added on the [Projects](#projects) tab.
- **A project has moved or lies in several folders:** in the same window "Change the path" tells the new place, and "Add a folder" one more working folder, outside `projects` too. The chats and the spending of the old folder stay in the project. Eyebright moves and deletes nothing on the disk. A new chat begins in the folder you added or chose last: it is written next to the button that starts it.
- While chats work, the computer does not fall asleep by itself; the screen goes dark as usual. After you exit Eyebright the chats go on, but nothing keeps the computer awake for them.
- **Codex and Antigravity chats** begin inside Eyebright too: the card is there at once, a click on it opens the terminal, and the window of Eyebright may be closed. Eyebright tells about their question on a new folder in the same way, at once. Until the chat has begun, a minute of silence is a reason to look there, and the card says so. If the terminal closes before that, the task is not lost: "Open" starts it again. From a page in a browser these chats open in a terminal window of their own.

### An architect
Many things or one big task: give them to an architect. It starts chats of other models by itself, checks their work and returns mistakes. It calls you only when you have to decide.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/lead-dark-en.png">
  <img src="docs/images/lead-light-en.png" alt="An architect over the board: four jobs, one accepted, one returned, one in work" width="792">
</picture>

- **"How to work" in the window of a new task:** "Do it itself" is one chat that does and checks everything, faster and cheaper for small things. "Lead as an architect" means others do the work, it hands it out and checks. When you choose several things, Eyebright offers an architect at once.
- **"Only split into tasks":** the chat looks into the task and puts smaller ones into "Left to do" without doing any. Look through the list, drop what you do not want and hand the rest to another architect.
- **You choose the models:** for the chat itself and for those the architect may use, account by account. It cannot take others.
- **Everything is seen over the board:** who has which job, what each one does right now, what is accepted and how it was checked, what is being corrected, for which time and why, how long a finished job waits to be checked. Only what is stuck or stopped is red. Any helper can be opened, corrected or stopped, and "Stop everyone" stops the architect too.
- **While the helpers work, the architect spends no limit:** it hands out the jobs and ends its turn, and Eyebright calls it when somebody is done, asks or is stuck. Its chat may be open with a draft in its line: that does not matter, and the draft stays. If it cannot be called, the reason stands over the board and Eyebright keeps trying.
- **You can write at any moment:** to the architect and to any helper. While the chat is busy, your letter says "Will be read when the turn is over", then "Read", and you can take it back before it goes. Your words matter more than the architect's plan, and it cannot finish without reading them.
- **You may finish a job with its helper directly:** go on in its chat, even when the job is accepted. Once the talk has been quiet for 10 minutes, the architect gets your words and the result.
- **Helpers do not wait for your permission:** how to work is up to them. Claude may do what your usual chat in the mode auto may: files, commands and the network, in neighbouring projects too. Codex works in its sandbox with the network, and what the sandbox refuses, a commit for one, is looked at by its own reviewer, not by you. Your own settings of the sandbox stay. When you have allowed it, a helper brings the job to a pull request and merges it once all checks are green. At the end the architect has one common version released without asking, unless you have asked to wait. Their rules forbid spending money, deleting what belongs to others and sending private things out without your plain words.
- **If it has questions, the architect asks them at the start, in its own chat.** Its block says "It has questions, answer in its chat". Answer there or change the task.
- **Write to it after the end and it is at work again:** the block says "Works again", and what it had said before stays in sight.
- **When it is done, you see what waits for you:** "4 ready, 2 wait for you" at the top, and for every job what to check or why it is not done. "It works" accepts the job, "It does not work" returns only that one to the architect. Eyebright does not let you close it all unchecked without a warning.
- **Another chat of Codex has written to the architect and opened it in its own window:** the architect is without the commands of Eyebright for that turn only. Then Eyebright brings them back, if need be in a new chat with the same talk, plan and helpers.
- **It has stopped or run out of its limit:** "Go on…" gives it to another model, nothing done is lost.
- **An architect and its chats stand on the board like all others.** The card of an architect has a touch of the theme colour: "Architect · 4 chats". Click it, and over the talk you see its chats: who works, who got the work back, what is ready. Click a chat in the list and the board shows its card. The line "Helps:" on a helper leads back to the architect.
- **Press "It is done" or "Put away"** and the block and the helpers go, while the chat of the architect stays in sight in "Done" for another day, even when read. You can go on in it and open any helper from its list.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/kids-dark-en.png">
  <img src="docs/images/kids-light-en.png" alt="The chat of an architect beside the board: its chats are listed over the talk, its helpers stand on the board" width="792">
</picture>

- **You can update Eyebright while an architect works:** it and its helpers go on, and their tools wait for the new version. Architects begun in 1.26.1 or earlier are named by the update, which offers to wait for them.
- Claude and Codex can lead, Antigravity can help too. There is no architect for projects in WSL yet. [How it works](docs/architect.md) (in Russian).

### Projects
The Projects tab shows where every project lies, who has already worked in it and who can start.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/projects-dark-en.png">
  <img src="docs/images/projects-light-en.png" alt="The Projects tab: the list on the left, on the right the folders of a project, who can work and the last chats" width="792">
</picture>

- **"New project":** "Choose a folder…" opens the usual window of Windows, and the name is filled in by itself. For a brand new project write the path of a folder that is not there yet: Eyebright makes it. For a project in WSL there is the same switch "Where", and the path begins in the home folder of Linux.
- **"Chat in a folder without a project"** starts a chat in any folder on the disk. On the board it is among "General chats", and a project can take the folder later.
- **A project may have several folders,** outside `projects` too: add one, take it out, change the path, start a chat in the one you need. Eyebright moves and deletes nothing on the disk.
- **Everyone who can work is there:** what is left of the limit, how many chats they had in this project and whether they will ask to trust the folder.
- **"Continue with another"** helps when an account has run out of its limit. A new chat begins, and its task already has extracts from the old one: how it began, the last messages, the changed files. You see them and can edit them. The old chat stays as it is.
- **WSL is not running** – a line above the list says that its projects are not seen, with a button to start it.
- "Rename" changes only the name on the board.
- **"Archive"** takes a project you do not need off the list and out of "New task". The folder, the chats and the spending stay. Bring it back from "Archive" at the end of the list; it also comes back by itself when you write in a chat of this project again.

### Night watch
The button "Night watch" always stands above the board. If nobody works, Eyebright says so. Press it while chats work: Eyebright writes down how each chat ends, and in the morning "Summary of the night" stands in its place: who is done and with what report, who waits for an answer, who has stopped.

- **Chats that have stopped can be continued.** After a hang or a break at most twice a chat, after a limit when it renews. A chat with a command or a helper still running and a chat in a terminal window of yours are left alone.
- **The computer can be turned off when nobody works any more.** Tick the box and leave. Questions, errors and a used-up limit do not keep it on: in the morning they are on the board and first in the summary. A chat that has put a question on the board and works on is waited for. With a command still running in the background, a restart to come, a chat that is strangely quiet or not seen, the computer stays on. 5 minutes before it turns off the board opens with the button "Keep it on".
- **It can be turned off in any case.** There is a box of its own for that. The chats go as far as they can, but one that is not seen any more, or has been silent for an hour together with its helpers and commands, is not waited for, and after 16 hours nobody is. Programs are closed by force, and unsaved work in them is lost. The warning 5 minutes ahead stays. Without the next box programs with unsaved work are not closed by force.
- Eyebright never answers the questions of chats for you. Chats begun later are watched too.
- The window may be closed, but do not exit Eyebright itself: the watch would break off. Then the chats that are not done have the button "Continue" in the summary.

### Spending
The Spending tab shows what the same requests would cost at API prices: a chart, projects, agents, accounts, the most expensive chats. It is not a bill: with a subscription it shows where the limit goes. The history stays when old logs are deleted.

### Limits
Above the board every limit has its own plate: whose limit it is and two halves, 5 hours and the week. In large figures: how soon the limit renews and how many percent are left, with the time of the renewal under the plate. The bar at the bottom, in the colour of the chosen theme, is what is left, and the mark across it is what would be left if you spent evenly. When the bar does not reach the mark, you spend faster: it is yellow, and the excess is striped. Red means less than 10% is left. Point at a plate, and the card from the Limits tab opens: it also tells when the limit runs out at this pace. You can hide the limits you do not need: clear “Show on the board” on that tab, and the limit leaves the board and the New task window. Eyebright asks Claude, Codex and Antigravity themselves: Claude every 5 minutes and only the account you work with, Antigravity every 15, and what is left of Codex comes from its own log. When nobody works, almost nobody is asked: once after the work, once after a limit renews and once in 12 hours. It spends nothing of the limit. All Claude accounts from `~/.claude` and `~/.claude-accounts` on this computer are shown, each with a sign of two letters and the start of its name or e-mail; the whole e-mail is on the card that opens. You can give one a short name, such as “Studio”, on the Limits tab. When you have worked on since the numbers were measured and they are older than 20 minutes, the bars are paler. The time is on the Limits tab and on the card; those older than a day are not shown.

### Marks
Eyebright finds questions, limits and errors by itself. Chats add the meaning with the `board` skill: what to decide, what to check by hand, what is left to do. The skill comes with the program.

## Installation

Download `BusyEyebright-…-win-x64-setup.exe` from [Releases](https://github.com/IavnFGV/busy-eyebright/releases) and run it. Windows 10 or 11 (x64) is needed. No administrator rights; .NET and Python are inside.

If you had the `claude-board` board, the installer moves the marks and the history of spending and removes the old autostart. The old data stays where it was, with a backup beside it.

The board without a window, for WSL or Linux, is described there too, at the end.

## Settings

"Watch the limits" is on at first. In a metered network the limits are not asked about by themselves. The "Limits" tab shows what today's questions have cost and has "Ask now", which works with the watching off too. When the questions have taken over 10 MB a day, the board asks four times less often.

Start with Windows, messages about chats that something is wrong with, light or dark look, colors, language, animation, looking for a new version. "Reset" brings back the settings of the first start and does not touch marks and spending.

Settings and data are in `%LOCALAPPDATA%\busy-eyebright`. They stay when the program is updated or removed. Names of projects are changed on the Projects tab and kept in `board-projects.json` there, in lines like `"folder": "Name"`. Plans of architects and the night are in the database `board-state.db`; the earlier files stay beside it, so an earlier release goes on from the same place. Before going back to one, take the [short check](docs/storing.md#безопасный-порядок-отката) (in Russian). When the disk is full, a line over the board says so, and the chats go on.

## Updates and feedback

- **Update:** the installed version, the new one and what has changed, with a button to update. The program asks about a new version once a day and when you open this page; the daily check can be turned off. It downloads only when you press the button. While the new version is being installed, you see the percentage, and the petals of the eyebright open one by one. If the installation fails, the old version opens and offers to send a report.
- **A failure is not silent:** if Eyebright crashes or hangs, a window says what has happened and what to do. You can update or write to the developer from there.
- **A failure can be repeated:** the journal remembers what was chosen, whom Eyebright asked and how long the answer took. It has no names or text of chats, no folders or email addresses. More in [docs/journal.md](docs/journal.md) (in Russian).
- **Write to the developer:** a message is sent only by the button, and you see all of it before that. If it cannot be sent, an archive is saved to the disk.

## What it sees and what goes to the network

- Eyebright only reads the logs of chats. What is left of the limits it asks from the programs `claude`, `codex` and `agy`: it starts them for a second or two and closes them at once ([how it works](docs/limits.md), in Russian), and they ask their services. It does not read the keys of the sign-ins. Chats, questions and spending stay on this computer, and a new task is handed to the program you choose: `claude`, `codex` or `agy`. "Continue with another" adds extracts from the old chat to the task: you see them before it starts. An architect passes jobs and answers only to the models you have ticked. Once a day Eyebright asks `agy` for the list of Antigravity models. The page of the board opens only on it.
- While a build goes on that a chat has told about, Eyebright asks GitHub about it once a minute through your program `gh`. The end of the log of a failed check goes to the same chat. It merges a pull request and starts a release only when a chat has allowed that.
- On the network it asks GitHub for a new version, the price pages of [Anthropic](https://platform.claude.com/docs/en/about-claude/pricing.md), [OpenAI](https://developers.openai.com/api/docs/pricing.md) and [Google](https://ai.google.dev/gemini-api/docs/pricing) once a day, and the feedback server of the author when you press "Send".
- If the window cannot show the board, the "WebView2 page" button opens the [Microsoft page](https://developer.microsoft.com/microsoft-edge/webview2/) with WebView2 in the browser. Nothing goes there without your press.
- Links on the board and in conversations are opened by you, with a click, and in the browser. Eyebright itself does not go there.

## Why Eyebright

The Russian name, *ochanka*, comes from an old word for eyes, and the English one speaks for itself. The Greek name, *euphrasia*, is probably related to Euphrosyne, one of the three Graces, and means "joy". The program keeps an eye on things for you: which agent works, which one is stuck and which one waits for an answer. Its hero is the eye in the middle of the flower, with a lid above it: when all is quiet, it dozes.

Eyebright grows in the [Busy Garden](https://github.com/IavnFGV/busy-garden). Behind my grandmother's fence there were both flowers and cucumbers. It is the same here: small programs I have grown for myself, and all of them are busy.

How to build it is told in the [Russian README](README.md#разработка).

License: [AGPL-3.0](LICENSE). How to start chats in the background was learned from [Mizar](https://github.com/Przemotar/mizar) and [CodeShellManager](https://github.com/umage-ai/CodeShellManager). The approach to terminals is taken from [VS Code](https://github.com/microsoft/vscode), and [xterm.js](https://github.com/xtermjs/xterm.js) draws them. Third-party libraries are listed in [THIRD-PARTY.md](THIRD-PARTY.md).
