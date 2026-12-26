#!/usr/bin/env python3
"""Marks for the board of agents: what waits for the person, what is postponed, what is done. Python 3.8+, no packages.

mark.py ask   --title T --q "Question?" [--q ...] [--why W] [--advice A] [--link FILE-OR-ADDRESS]
mark.py hand  --title T [--note N]      the person has to check or do it
mark.py later --title T [--note N]      nobody works on it now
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
NAMES = {"ask": "Ждёт ответа", "hand": "Проверить", "later": "Отложено", "ok": "Готово"}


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
            items.setdefault(event["id"], {}).update(event)
        except (ValueError, KeyError, TypeError):
            continue
    # One line of another program or a half of an item must not stop the whole board.
    return {i: x for i, x in items.items() if x.get("col") in NAMES and isinstance(x.get("at"), (int, float)) and isinstance(x.get("title"), str)}


def write(path, event):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(event, ensure_ascii=False) + "\n")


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
    parser.add_argument("--project", help="folder name, by default from the current folder")
    parser.add_argument("--all", action="store_true")
    a = parser.parse_args(argv)
    path, items = store(), read(store())
    project = a.project if a.project is not None else folder(os.getcwd())
    if a.what == "list":
        for i, x in items.items():
            if (a.all or x.get("col") != "ok") and (not project or x.get("project") == project):
                print(f"{i}  {NAMES.get(x.get('col'), '?')}  {x.get('project') or '-'}: {x.get('title')}" + "".join(f"\n      {q}" for q in x.get("q") or []))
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
             "why": a.why, "advice": a.advice, "note": a.note, "session": os.environ.get("CLAUDE_CODE_SESSION_ID")}
    if a.link and re.match(r"https?://[^\s/]", a.link):
        event["link"] = a.link
    elif a.link:
        event["link"] = os.path.abspath(a.link)
        if not SHOWN.search(a.link) or not os.path.isfile(a.link):
            parser.error(f"--link {a.link}: an address, or a file that is there: html, md, txt, pdf, a picture")
    write(path, {k: v for k, v in event.items() if v is not None})
    print(f"marked {new}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
