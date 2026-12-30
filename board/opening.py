"""Chats of Codex and Antigravity begun from here. Neither tells the number of a new chat, and its log comes only with the first message.

So a chat gets a number of ours at once. It stays the key of its card and of its terminal for good; when the log comes, the board learns which chat is behind it:
by the program, the place, the folder and the whole task, and a chat without a task by the moment Enter was pressed in its terminal. Python 3.8+, no packages.
"""
import json
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

import linking

KEPT = 7 * 86400
QUIET = 60              # seconds without a log: something in its terminal waits for the person
SOON = 12               # from Enter to the first line of the log
EARLY = 3               # the clock of a Linux and whole seconds of Antigravity
PRESSES = 20
LINES = 400             # of a log, the first message is among them


def same(text):
    """Programs change spaces and the ends of lines."""
    return " ".join(str(text or "").split())


def first(path):
    """(when, what) the person wrote first in a log, None while that is not there."""
    whole = Path(path).with_name("transcript_full.jsonl")       # the other one of Antigravity cuts long words
    try:
        with open(whole if whole.is_file() else path, encoding="utf-8", errors="replace") as log:
            for _, line in zip(range(LINES), log):
                if '"USER_INPUT"' not in line and '"UserMessage"' not in line:
                    continue
                try:
                    d = json.loads(line)
                    if d.get("type") == "USER_INPUT":
                        asked = re.search(r"<USER_REQUEST>\s*(.*?)\s*(</USER_REQUEST>|$)", d.get("content") or "", re.S)
                        at, text = d["created_at"], asked[1] if asked else d.get("content")
                    else:
                        item = d["payload"]["item"]
                        if item["type"] != "UserMessage":
                            continue
                        at, text = d["timestamp"], "\n".join(x.get("text") or "" for x in item.get("content") or [])
                    return datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp(), same(text)
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
    except OSError:
        pass
    return None


class Openings:
    def __init__(self, file, store):
        self.file, self.store, self.lock = Path(file), store, threading.Lock()
        self.windows, self.heads = {}, {}       # windows of their own, for a page that has no terminal; the first words of logs
        try:
            self.all = {str(k): {**x, "at": float(x["at"])} for k, x in json.loads(self.file.read_text(encoding="utf-8")).items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            self.all = {}

    def change(self, make):
        with self.lock:
            now = time.time()
            made = make({k: dict(x) for k, x in self.all.items()})
            self.all = {k: x for k, x in made.items() if now - max(x["at"], x.get("met") or 0) < KEPT}
            self.store(self.file, self.all)

    def add(self, agent, place, cwd, text, pictures, window, model=None):
        """window: its process, True when the terminal is inside the program."""
        key = str(uuid.uuid4())
        if window not in (True, None):
            self.windows[key] = window
        self.change(lambda all: {**all, key: {"agent": agent, "place": place, "cwd": cwd, "text": text, "pictures": list(pictures), "at": time.time(), "window": window is not True, **({"model": model} if model else {})}})
        return key

    def tell(self, key, **what):
        """Something new about a chat that has no log yet."""
        if key in self.all and not self.all[key].get("session"):
            self.change(lambda all: {**all, key: {**all[key], **what}} if key in all else all)

    def entered(self, key):
        self.tell(key, enters=[*(self.all.get(key) or {}).get("enters", []), time.time()][-PRESSES:])

    def closed(self, key):
        """Its terminal is over before the chat has begun. One without a task has nothing to lose."""
        x = self.all.get(key)
        if x and not x.get("session"):
            if x["text"]:
                self.tell(key, closed=time.time())
            else:
                self.change(lambda all: {k: v for k, v in all.items() if k != key})

    def behind(self, key):
        """The number of the chat itself."""
        return (self.all.get(key) or {}).get("session") or key

    def keys(self):
        """By the numbers of the chats, the keys of their cards."""
        return {x["session"]: k for k, x in self.all.items() if x.get("session")}

    def waiting(self):
        return {k: x for k, x in self.all.items() if not x.get("session")}

    def meet(self, chats):
        """chats: (number, agent, place, folder, log, when it spoke last). The older of two equal ones began first."""
        waits, taken = sorted(self.waiting().items(), key=lambda p: p[1]["at"]), set(self.keys())
        if not waits:
            self.heads = {}
            return
        found, near = {}, []
        for session, agent, place, folder, path, last in chats:
            if session in taken or not folder or last < waits[0][1]["at"] - EARLY:
                continue
            head = self.heads.get(path) or first(path)
            if head:
                self.heads[path] = head
                near.append((*head, session, (agent, place, linking.flat(folder))))
        near.sort()

        def take(fits):
            for key, x in waits:
                where = (x["agent"], x["place"], linking.flat(x["cwd"]))
                one = None if key in found else next((session for at, text, session, there in near if there == where and session not in found.values() and at >= x["at"] - EARLY and fits(x, at, text)), None)
                if one:
                    found[key] = one
        take(lambda x, at, text: x["text"] and same(x["text"]) == text)
        take(lambda x, at, text: any(-EARLY <= at - press <= SOON for press in x.get("enters", [])))
        if found:
            now = time.time()
            self.change(lambda all: {k: {"session": found[k], "at": x["at"], "met": now} if k in found else x for k, x in all.items()})
            for key in found:
                self.windows.pop(key, None)

    def stage(self, key, now):
        """How the start of a chat goes: begins, empty, quiet or closed."""
        x, window = self.all[key], self.windows.get(key)
        if x.get("closed") or window is not None and window.poll() is not None:
            return "closed"
        return "empty" if not x["text"] else "begins" if now - x["at"] <= QUIET else "quiet"
