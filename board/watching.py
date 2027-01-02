"""Whether something is wrong with a chat, by plain rules: nothing is asked from a model, and no chat is ever stopped from here.

judge() is only arithmetic over what helpers.py knows. The limits of time come from real logs, docs/watching.md tells how. Python 3.8+, no packages.
"""
import json
import os
import subprocess
import threading
import time
from pathlib import Path

MINUTE = 60
SOON = 5 * MINUTE           # a chat or a helper that wrote so lately works
ANSWER = 10 * MINUTE        # the model has never been silent for so long and answered; half of it is already strange
CALL = 15 * MINUTE          # a command the chat waits for: Claude itself ends it after 10 minutes
BACK = 60 * MINUTE          # a command in the background; one that prints is not late at all
PRINTS = 10 * MINUTE
HELPER = 15 * MINUTE        # a helper that writes nothing and runs nothing
SILENT = 20 * MINUTE        # a chat of which nothing more is known
NO_LOG, BEGINS = MINUTE, 2 * MINUTE
WAITS = 30 * MINUTE         # a question without an answer
STALE = 3 * MINUTE          # the board itself has not been read anew
SETTLED = 2 * MINUTE        # after the last word: who answers at once goes on with the same files
AWAKE = 4 * 3600            # a doubt older than this does not keep the computer awake
KEPT = 14 * 86400


def judge(facts, now, woke=0, printed=lambda file: 0):
    """How a chat that counts as busy goes: None when it works, else {level: doubt or stuck, why, at, what}.

    facts: last – when the chat itself wrote; asked – when the model was asked and has not answered; commands – that have not ended;
    helpers – the working ones, {last, commands} each. woke: when the computer woke up, the time before it does not count.
    printed(file): when a command in the background printed last."""
    def quiet(at):
        return now - max(at, woke)

    helpers = facts["helpers"]
    if any(quiet(at) < SOON for at in [facts["last"], *(h["last"] for h in helpers)]):
        return None
    commands = [c for c in [*facts["commands"], *(c for h in helpers for c in h["commands"])] if not (c.get("until") and now > c["until"])]
    for c in commands:
        if quiet(c["at"]) < (BACK if c["back"] else CALL) or c.get("file") and quiet(printed(c["file"])) < PRINTS:
            return None
    if any(quiet(h["last"]) < HELPER for h in helpers):
        return None
    if commands:
        last = max(commands, key=lambda c: c["at"])
        return {"level": "doubt", "why": "command", "at": last["at"], "what": last["what"]}
    if facts["asked"]:
        late = quiet(facts["asked"])
        return {"level": "stuck" if late > ANSWER else "doubt", "why": "request", "at": facts["asked"]} if late > SOON else None
    if helpers:
        return {"level": "doubt", "why": "helper", "at": max(h["last"] for h in helpers)}
    return {"level": "stuck", "why": "silent", "at": facts["last"]} if quiet(facts["last"]) > SILENT else None


def unborn(begins, at, now, woke=0):
    """A chat that works and has no log. begins: nothing at all is known about it yet."""
    if now - max(at, woke) <= (BEGINS if begins else NO_LOG):
        return None
    return {"level": "doubt", "why": "begins" if begins else "no_log", "at": at}


def settled(card, now, unsaved):
    """The mark of a card in its final column. unsaved(card): how many files the finished chat has left out of git."""
    column, watch = card["col"], card.get("watch")
    if card.get("stays"):       # its build has failed, and that is said already
        return None
    if column in ("now", "stuck") or column == "ask" and (card.get("trouble") or card.get("works") and watch):
        # Why a chat has stopped is written on its card already. One that works beside its question may go silent too.
        return watch or ({"level": "stuck", "why": "stopped", "at": card["at"]} if column == "stuck" and not card.get("old") and card["id"].startswith("s:") else None)
    if column == "ask" and not card.get("old") and now - card["at"] > WAITS:
        return {"level": "note", "why": "waits", "at": card["at"]}
    if column == "ok" and card.get("session") and now - card["at"] > SETTLED:
        left = unsaved(card)
        return {"level": "note", "why": "git", "at": card["at"], "n": left} if left else None
    return None


def name(card):
    """One trouble is one name, however often the board is read."""
    watch = card["watch"]
    return f"{card.get('session') or card['id']}|{watch['why']}" + ("" if watch["why"] == "git" else f"|{int(watch['at'])}")


class Told:
    """Troubles the person has been told about: every one once, also after the program is started anew."""

    def __init__(self, file):
        self.lock = threading.Lock()
        self.file, self.ids = Path(file), None      # None: the very first start, what is wrong by then is no news
        try:
            self.ids = {str(k): float(at) for k, at in json.loads(self.file.read_text(encoding="utf-8")).items()}
        except (OSError, ValueError, TypeError, AttributeError):
            pass

    def news(self, cards, now):
        found = [c for c in cards if c.get("watch")]
        if self.ids is None:
            self.add([name(c) for c in found], now)
        return [{"id": name(c), "why": c["watch"]["why"], "at": c["watch"]["at"], "project": c["project"], "title": c["title"]} for c in found if name(c) not in self.ids]

    def add(self, ids, now):
        with self.lock:
            old = self.ids
            self.ids = {k: at for k, at in {**(old or {}), **{i: now for i in ids}}.items() if at > now - KEPT}
            if old is None or set(self.ids) != set(old):
                self.keep()

    def forget(self, id):
        with self.lock:
            if self.ids and id in self.ids:
                self.ids = {k: at for k, at in self.ids.items() if k != id}
                self.keep()

    def keep(self):
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            new = self.file.with_suffix(".tmp")
            new.write_text(json.dumps(self.ids), encoding="utf-8")
            os.replace(new, self.file)
        except OSError:
            pass            # it lives until the board ends


def root_of(file):
    """The folder of the project copy a file lies in."""
    return next((str(p) for p in Path(file).parents if (p / ".git").exists()), None)


def trace(root):
    """Times that change when something is put into git."""
    git = Path(root, ".git")
    try:
        if git.is_file():       # another copy of the project
            git = Path(root, git.read_text(encoding="utf-8").split("gitdir:", 1)[1].strip())
        return [os.stat(git / f).st_mtime_ns if (git / f).exists() else 0 for f in ("index", "logs/HEAD")]
    except (OSError, IndexError, UnicodeDecodeError):
        return []


class Unsaved:
    """Files a finished chat has changed that are not in git. Git is asked once after every end of a chat, beside the board;
    again only when something has been put into it. Files changed by commands are not known, nor is a Linux looked into."""

    def __init__(self, run=subprocess.run):
        self.run, self.known, self.queue = run, {}, []      # known: {chat: [its last word, files, how many are left, {root: trace}]}
        self.lock, self.working = threading.Lock(), False
        self.begin = lambda: threading.Thread(target=self.work, daemon=True).start()

    def look(self, session, last, files):
        """How many are left as far as is known now; None before the answer."""
        known = self.known.get(session)
        if not files:
            return 0
        if not known or known[0] != last or known[2] and any(trace(root) != was for root, was in known[3].items()):
            with self.lock:
                if session not in [q[0] for q in self.queue]:
                    self.queue.append([session, last, list(files)])
                begin, self.working = not self.working, True
            if begin:
                self.begin()
        return known[2] if known and known[0] == last else None

    def work(self):
        while True:
            with self.lock:
                if not self.queue:
                    self.working = False
                    return
                session, last, files = self.queue[0]
            try:
                left, traces = self.ask(files)
            except Exception:       # a broken project must not stop the others
                left, traces = 0, {}
            with self.lock:
                self.known[session] = [last, files, left, traces]
                self.queue.pop(0)

    def ask(self, files):
        roots, left, traces = {}, 0, {}
        for file in files:
            root = root_of(file) if os.path.isabs(file) else None
            if root:
                roots.setdefault(root, []).append(os.path.relpath(file, root).replace("\\", "/"))
        for root, own in list(roots.items())[:5]:
            traces[root] = trace(root)
            # Nothing is written and no program of the project is started.
            done = self.run(["git", "--no-optional-locks", "--literal-pathspecs", "-c", "core.fsmonitor=false", "-C", root, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames", "--", *own],
                            stdin=subprocess.DEVNULL, capture_output=True, timeout=20, creationflags=0x08000000 if os.name == "nt" else 0)
            if done.returncode == 0:
                left += len([x for x in done.stdout.split(b"\0") if x])
        return left, traces


class Clock:
    """Tells a sleep of the computer from a silence: nobody has looked for a while, and that is nobody's fault."""

    def __init__(self, pause):
        self.pause, self.seen, self.slept, self.woke = pause, 0, 0, 0       # slept, woke: the last look before the last sleep and the first one after it

    def tick(self, now):
        if self.seen and now - self.seen > self.pause:
            self.slept, self.woke = self.seen, now
        self.seen = now
        return self.woke
