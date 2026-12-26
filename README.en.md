<p align="center"><img src="docs/images/flower.png" alt="" height="200"></p>
<h1 align="center">Eyebright</h1>
<p align="center"><a href="README.md">Русский</a> · <b>English</b></p>

Watches over the chats of your AI agents: which one waits for your answer, which one is stuck, which one works, and what is left for later. A Windows program that lives as a flower near the clock. It sees Claude Code chats of all accounts and Codex chats, in Windows and in running WSL. It used to be called `claude-board`.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/window-dark-en.png">
  <img src="docs/images/window-light-en.png" alt="The window of Eyebright: a board with made-up chats" width="792">
</picture>

## How to use it

**The eye is open: someone waits for you. It dozes: all is quiet.**

- A double click on the flower near the clock opens the board, a single click opens the menu.
- The window opens over the whole screen. Make it smaller, and it remembers its size and place.
- The cross only hides the window. "Exit" in the menu closes the program for good.
- A card shows the project, the account, what the chat is doing or asking, and how long ago. Click it for all the questions, the model, the branch and the skills.
- "Open the chat" opens the conversation in a terminal, in the right folder, system and account. Chats of the Codex app open by a link in the app itself.
- Answer in the chat: after that the question leaves the board. "Done" and "Later" move a card by hand.
- A chat that is open in another window is not opened twice: two windows spoil one log. Type `/bg` in it, and you can enter it from the board.

<img src="docs/images/menu-en.png" alt="The menu near the clock: waiting for you, open the board, settings, exit" width="300">

### Spending
The Spending tab shows what the same requests would cost at API prices: a chart, projects, agents, accounts, the most expensive chats. It is not a bill: with a subscription it shows where the limit goes. The history stays when old logs are deleted.

### Limits
Above the board every limit has its own plate: whose limit it is and two halves, 5 hours and the week. A half is filled as far as there is something left, with the time of the renewal beside. The notches show how much of the time is left: a half that is not filled up to them turns yellow, you spend faster than evenly. While all is well it is grey and does not draw you away from the chats. Red means less than 10% is left. The Limits button folds the plates away, and the tab of the same name shows them in detail. Eyebright asks Claude, Codex and Antigravity themselves: every 5 minutes while somebody works, otherwise every 10. It spends nothing of the limit. All Claude accounts from `~/.claude` and `~/.claude-accounts` on this computer are shown, each with a sign of two letters and the start of its e-mail. You can give one a short name, such as “Studio”, on the Limits tab. When the numbers are older than 15 minutes, the halves are paler, and the time is on the Limits tab and in the tooltip; those older than a day are not shown.

### Marks
Eyebright finds questions, limits and errors by itself. Chats add the meaning with the `board` skill: what to decide, what to check by hand, what is put off. The skill comes with the program.

## Installation

Download `BusyEyebright-…-win-x64-setup.exe` from [Releases](https://github.com/IavnFGV/busy-eyebright/releases) and run it. Windows 10 or 11 (x64) is needed. No administrator rights; .NET and Python are inside.

If you had the `claude-board` board, the installer moves the marks and the history of spending and removes the old autostart. The old data stays where it was, with a backup beside it.

The board without a window, for WSL or Linux, is described there too, at the end.

## Settings

Start with Windows, light or dark look, colors, language, animation, looking for a new version. "Reset" brings back the settings of the first start and does not touch marks and spending.

Settings and data are in `%LOCALAPPDATA%\busy-eyebright`. They stay when the program is updated or removed. Names of projects instead of folder names go to `board-projects.json` there, in lines like `"folder": "Name"`.

## Updates and feedback

- **Update:** the installed version, the new one and what has changed, with a button to update. The daily check can be turned off. It downloads only when you press the button.
- **Write to the developer:** a message is sent only by the button, and you see all of it before that. If it cannot be sent, an archive is saved to the disk.

## What it sees and what goes to the network

- Eyebright only reads the logs of chats. What is left of the limits it asks from the programs `claude`, `codex` and `agy`, and they ask their services. It does not read the keys of the sign-ins. Chats, questions and spending stay on this computer, and the page of the board opens only on it.
- On the network it asks GitHub for a new version, the price pages of [Anthropic](https://platform.claude.com/docs/en/about-claude/pricing.md) and [OpenAI](https://developers.openai.com/api/docs/pricing.md) once a day, and the feedback server of the author when you press "Send".

## Why Eyebright

The Russian name, *ochanka*, comes from an old word for eyes, and the English one speaks for itself. The Greek name, *euphrasia*, is probably related to Euphrosyne, one of the three Graces, and means "joy". The program keeps an eye on things for you: which agent works, which one is stuck and which one waits for an answer. Its hero is the eye in the middle of the flower, with a lid above it: when all is quiet, it dozes.

Eyebright grows in the [Busy Garden](https://github.com/IavnFGV/busy-garden). Behind my grandmother's fence there were both flowers and cucumbers. It is the same here: small programs I have grown for myself, and all of them are busy.

How to build it is told in the [Russian README](README.md#разработка).

License: [AGPL-3.0](LICENSE). Third-party libraries are listed in [THIRD-PARTY.md](THIRD-PARTY.md).
