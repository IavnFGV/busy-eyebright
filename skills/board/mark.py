#!/usr/bin/env python3
"""Marks for the board of agents: what waits for the person, what is postponed, what is done. Python 3.8+, no packages.

mark.py ask   --title T --q "Question?" [--q ...] [--why W] [--advice A] [--link FILE-OR-ADDRESS]
mark.py hand  --title T [--note N]      the person has to check or do it
mark.py later --title T [--note N] [--wait]      it is left to do; --wait: the person asked not to begin yet
mark.py done  --title T [--note N]
mark.py close ID [--note N]             answered or finished, in any chat
mark.py list  [--project P] [--all]
"""
import argparse
import json
import os
import random
import re
import sys
import time
from pathlib import Path

COLUMN = {"ask": "ask", "hand": "hand", "later": "later", "done": "ok"}
SHOWN = re.compile(r"\.(html?|md|txt|pdf|png|jpe?g|gif|webp|svg)$", re.I)       # files the board opens by a click
NAMES = {"ask": "Ждёт ответа", "hand": "Проверить", "later": "Осталось", "ok": "Готово"}
CLOSED = {"replaced": "заменена новой", "updated": "уже обновлено", "unwanted": "не нужно"}       # what has closed a mark by itself
BUILD = r"(?:build|сборк\w*)[\s.№#-]*(\d+)"
VERSION = re.compile(rf"(?<![\w.-])(?:v?(\d+\.\d+\.\d+)(?:[\s,(-]*{BUILD}\)?)?|{BUILD})(?!\w|[.+-]\w)", re.I)
# "Check on Python 3.12.1": the version is of something else, and another one is another check.
FOREIGN = re.compile(r"\b(?:на|под|в|во|с|со|из|on|in|with|under|from) (?:(?!до\b|to\b)[^\s#]+ ){1,3}#")


def folder(cwd):
    """The project folder of a path: work trees (name-wt/branch) belong to their project."""
    parts = [p for p in str(cwd or "").replace("\\", "/").split("/") if p]
    low = [p.lower() for p in parts]
    # ~/.claude/projects is where the logs lie; projects/x/.claude/worktrees/y is a separate copy of x.
    if "projects" not in low or ".claude" in low[:low.index("projects")]:
        return ""
    rest = parts[low.index("projects") + 1:]
    if not rest:
        return ""
    return rest[0][:-3] if rest[0].endswith("-wt") else rest[0]


def data():
    """Where the board of this computer keeps its files: in Windows the folder of the app once the marks have moved there, else the old one."""
    local = os.environ.get("LOCALAPPDATA") if os.name == "nt" else None
    if local and (Path(local) / "busy-eyebright" / "board.jsonl").is_file():
        return Path(local) / "busy-eyebright"
    return Path.home() / ".claude" / "support-kit"


def store(home=None):
    """The marks of this computer, or of another home: a Linux inside Windows always keeps its own."""
    return (Path(home) / ".claude" / "support-kit" if home else data()) / "board.jsonl"


def read(path):
    """Items by id, every event laid over the previous one."""
    items = {}
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except OSError:
        return items
    for line in lines:
        try:
            event = json.loads(line)
            item = items.setdefault(event["id"], {})
            if "col" in event:
                item.pop("closed", None)        # it was about the last move
                if event["col"] in ("hand", "later") and "at" in event:
                    item.setdefault("born", event["at"])        # when it has come to what is left to do; later moves do not change it
            item.update(event)
        except (ValueError, KeyError, TypeError):
            continue
    # One line of another program or a half of an item must not stop the whole board.
    return {i: x for i, x in items.items() if x.get("col") in NAMES and isinstance(x.get("at"), (int, float)) and isinstance(x.get("title"), str)}


def write(path, event):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(event, ensure_ascii=False) + "\n")


def subject(title):
    """What a title is about, with # in place of its version, and the version: ((1, 7, 0), 15), either part may be None. ("", None) when there is not exactly one."""
    found = list(VERSION.finditer(title))
    if len(found) != 1:
        return "", None
    whole, build, alone = found[0].groups()
    if whole and re.search(r"\b(19|20)\d\d\b|^\d\d\.\d\d\.\d\d$", whole):
        return "", None         # a date
    rest = " ".join((title[:found[0].start()] + " # " + title[found[0].end():]).lower().replace("ё", "е").split()).rstrip(" .!")
    if FOREIGN.search(rest) or not re.search(r"[^\W\d_]", rest):
        return "", None
    build = build or alone
    return rest, (tuple(map(int, whole.split("."))) if whole else None, int(build) if build else None)


def newer(one, two):
    """Whether the first version is surely newer. A build number alone and a version alone cannot be compared."""
    (a, m), (b, n) = one, two
    if (a is None) != (b is None):
        return False
    builds = m is not None and n is not None
    return a > b and not (builds and m < n) if a != b else builds and m > n


def replaced(items, new):
    """Ids of the open marks that this one takes the place of: the same project, column and title, only of an older version. In doubt a mark stays."""
    rest, version = subject(new["title"])
    if not version or not new.get("project") or new["col"] == "ok":
        return []
    asks = lambda x: [VERSION.sub("#", q) for q in x.get("q") or []]
    found = []
    for i, x in items.items():
        if i != new["id"] and not i.startswith("s:") and x["col"] == new["col"] and x.get("project") == new["project"] and asks(x) == asks(new):
            other, old = subject(x["title"])
            if other == rest and newer(version, old):
                found.append(i)
    return found


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=[*COLUMN, "close", "list"])
    parser.add_argument("id", nargs="?")
    parser.add_argument("--title")
    parser.add_argument("--q", action="append")
    parser.add_argument("--why")
    parser.add_argument("--advice")
    parser.add_argument("--note")
    parser.add_argument("--link", help="a page or a file to look at: https://... or a path")
    parser.add_argument("--wait", action="store_true", help="for later: the person asked not to begin it yet")
    parser.add_argument("--project", help="folder name, by default from the current folder")
    parser.add_argument("--all", action="store_true")
    a = parser.parse_args(argv)
    path, items = store(), read(store())
    project = a.project if a.project is not None else folder(os.getcwd())
    if a.what == "list":
        for i, x in items.items():
            if (a.all or x.get("col") != "ok") and (not project or x.get("project") == project):
                told = [CLOSED.get(x.get("closed")) and CLOSED[x["closed"]] + (f": {x['reason']}" if x.get("reason") else "")] if x["col"] == "ok" else \
                    [x.get("wait") and "человек просил подождать", x.get("planned") and "запланировано", x.get("bug") and f"не работает: {x['bug']}"]
                print(f"{i}  {NAMES.get(x.get('col'), '?')}  {x.get('project') or '-'}: {x.get('title')}" + "".join(f" ({t})" for t in told if t) + "".join(f"\n      {q}" for q in x.get("q") or []))
        return 0
    if a.what == "close":
        if a.id not in items:
            parser.error(f"no item {a.id}, see: list --all")
        write(path, {"id": a.id, "col": "ok", "at": time.time(), **({"note": a.note} if a.note else {})})
        print(f"closed {a.id}")
        return 0
    if not a.title or (a.what == "ask" and not a.q):
        parser.error("--title is needed" if not a.title else "--q is needed")
    new = "".join(random.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(5))
    event = {"id": new, "col": COLUMN[a.what], "at": time.time(), "project": project, "cwd": os.getcwd(), "title": a.title, "q": a.q,
             "why": a.why, "advice": a.advice, "note": a.note, "session": os.environ.get("CLAUDE_CODE_SESSION_ID"), "wait": True if a.wait and a.what == "later" else None}
    if a.link and re.match(r"https?://[^\s/]", a.link):
        event["link"] = a.link
    elif a.link:
        event["link"] = os.path.abspath(a.link)
        if not SHOWN.search(a.link) or not os.path.isfile(a.link):
            parser.error(f"--link {a.link}: an address, or a file that is there: html, md, txt, pdf, a picture")
    event = {k: v for k, v in event.items() if v is not None}
    write(path, event)
    print(f"marked {new}")
    for old in replaced(items, event):
        write(path, {"id": old, "col": "ok", "at": time.time(), "closed": "replaced", "by": new})
        print(f"closed {old}, replaced by {new}: {items[old]['title']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
