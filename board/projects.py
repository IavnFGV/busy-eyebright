"""The tab "Projects": who has worked where, and what a new chat has to know to go on with the work of another one. Python 3.8+, no packages.

A chat cannot read the log of another account: Codex is not let there, and Claude asks the person first. So the board takes the words out itself,
and they go into the task, where the person sees and corrects them.
"""
import feed
import texts

SHOWN = 8               # last chats of a project
READ = 6                # pieces of a log to look through for the last words
FIRST, LAST, EACH = 2500, 4000, 800         # letters: of the first request, of the last words, of a message before them
TALK, FILES = 10, 30
CHANGED = ("edit", "write", "delete")


def cut(text, size):
    text = str(text or "").strip()
    return text if len(text) <= size else text[:size].rstrip() + "…"


def first(path, agent, home):
    """What the person asked for at the very beginning."""
    with open(path, "rb") as file:
        for raw in file.read(feed.PIECE).splitlines():
            for i in feed.items(raw, agent, home):
                if i["kind"] == "me" and str(i["what"]).strip():
                    return i["what"]
    return ""


def tail(path, agent, home):
    """The last things said and done: enough of them to hold several messages, or all there is."""
    found, before = [], None
    for _ in range(READ):
        piece = feed.read(path, agent, home, before)
        found = piece["items"] + found
        if not piece["older"] or sum(i["kind"] in ("me", "say", "ask") for i in found) >= TALK:
            break
        before = piece["start"]
    return found


def brief(items, first, lang, title, who, folder, branch=None, log=None):
    """The task that hands the work over."""
    say = lambda key, **given: texts.say(key, lang, **given)
    talk = [i for i in items if i["kind"] in ("me", "say", "ask") and str(i["what"]).strip()][-TALK:]
    if not first and not talk:
        raise texts.Refusal("board.hand_empty")
    files = list(dict.fromkeys(i["what"][1] for i in items if i["kind"] == "did" and i["what"][0] in CHANGED and i["what"][1]))[-FILES:]
    parts = [say("board.hand_head", title=title, who=who, folder=folder) + (" " + say("board.hand_branch", branch=branch) if branch else ""), say("board.hand_how")]
    if first and not any(i["kind"] == "me" and i["what"].startswith(first[:80]) for i in talk):
        parts.append(say("board.hand_first") + "\n" + cut(first, FIRST))
    if talk:
        parts.append(say("board.hand_last") + "\n" + "\n\n".join((say("board.hand_me") if i["kind"] == "me" else say("board.hand_agent")) + " " + cut(i["what"], LAST if i is talk[-1] else EACH) for i in talk))
    if files:
        parts.append(say("board.hand_files") + "\n" + "\n".join("- " + f for f in files))
    if log:
        parts.append(say("board.hand_log", path=log))
    return "\n\n".join(parts)
