#!/usr/bin/env python3
"""Marks for the board of agents: what waits for the person, what is postponed, what is done. Python 3.8+, no packages.

mark.py ask   --title T --q "Question?" [--q ...] [--why W] [--advice A] [--link FILE-OR-ADDRESS]
mark.py hand  --title T [--note N]      the person has to check or do it
mark.py later --title T [--note N] [--wait]      it is left to do; --wait: the person asked not to begin yet
mark.py done  --title T [--note N]
mark.py build --pr N | --workflow F.yml [--ref B] | --run N    --title T [--what CHANGE ...]
                                        Eyebright waits for the build on GitHub instead of the chat
                                        --merge: merge it when it is good; --release F.yml: and release it then
mark.py hold | go                       the person wants to wait with releases of this project, or not any more
mark.py close ID [--note N]             answered or finished, in any chat
mark.py list  [--project P] [--all]
"""
import argparse
import errno
import json
import os
import random
import re
import secrets
import subprocess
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
    """Items by id, every event laid over the previous one. A torn letter spoils only itself, a torn line only its own event."""
    items = {}
    try:
        lines = Path(path).read_bytes().split(b"\n")          # not splitlines(): a title may hold other ends of lines
    except OSError:
        return items
    for line in lines:
        try:
            event = json.loads(line.decode("utf-8", "replace"))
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


def append(path, body):
    """Add the bytes to the end of the file as one action of the system: programs that write at once neither overwrite nor tear each other.
    There is no lock, so nobody waits for a program that has stopped. How many bytes were written."""
    if os.name == "nt":
        import _winapi
        # open(path, "a") goes to the end and then writes, and another program gets in between. With the right to append only, Windows finds the end itself.
        append_only, synchronize, share_read_write, open_always, normal = 0x4, 0x100000, 0x3, 4, 0x80
        try:
            handle = _winapi.CreateFile(str(path), append_only | synchronize, share_read_write, 0, open_always, normal, 0)
        except OSError as error:
            error.filename = str(path)
            raise
        try:
            return _winapi.WriteFile(handle, body)[0]
        finally:
            _winapi.CloseHandle(handle)
    file = os.open(str(path), os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o666)
    try:
        return os.write(file, body)
    finally:
        os.close(file)


WHOLE = {}          # {file: its size after a write of ours that nobody came between}: its end is known to be whole


def size(path):
    try:
        return os.stat(path).st_size
    except FileNotFoundError:
        return 0


def torn(path):
    """Whether the last line of a file that is not empty has no end: its writer was stopped, the disk was full, or in Linux it is being written at this moment."""
    with open(path, "rb") as file:
        file.seek(-1, os.SEEK_END)
        return file.read(1) != b"\n"


def write(path, event):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = (json.dumps(event, ensure_ascii=False) + "\n").encode("utf-8", "replace")
    # A look at the end costs 20-40 ms in Windows: the antivirus reads a changed file when it is opened for reading. The board writes many marks in a row.
    before = size(path)
    if before and before != WHOLE.get(str(path)) and torn(path):
        body = b"\n" + body         # the torn line stays alone; if it was whole after all, this leaves an empty line, and it is skipped
    if append(path, body) != len(body):
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC), str(path))
    WHOLE[str(path)] = before + len(body) if size(path) == before + len(body) else None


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


def asked(*command):
    """What git says here, or nothing."""
    try:
        return subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=20).stdout.decode("utf-8", "replace").strip()
    except (OSError, subprocess.SubprocessError):
        return ""


def build(a, parser, project):
    """Say what runs on GitHub: the board watches it, and the chat may end its turn."""
    if a.what != "build":
        a.title = a.what
    elif not a.title or sum(x is not None for x in (a.pr, a.workflow, a.run)) != 1:
        parser.error("build needs --title and one of --pr, --workflow, --run")
    if any(f and not re.fullmatch(r"[\w. -]+\.ya?ml", f) for f in (a.workflow, a.release)):
        parser.error("a workflow is the name of its file, such as release.yml")
    if a.merge and a.pr is None or a.release and not a.merge:
        parser.error("--merge needs --pr, --release needs --merge")
    repo = a.repo or (re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", asked("git", "remote", "get-url", "origin")) or [None, None])[1]
    if not repo or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        parser.error("no GitHub project here, name it: --repo owner/name")
    if os.name == "nt" and not (data() / "board-builds.json").is_file():
        print("Очанка здесь не следит за сборками: она не установлена или старая. Дождись сборки сам.")
        return 1
    if a.what != "build":
        write(store().with_name("builds.jsonl"), {"id": secrets.token_hex(4), "at": time.time(), "repo": repo, "hold": a.what == "hold"})
        print("Очанка подождёт с выпусками этого проекта, пока не скажут go." if a.what == "hold" else "Очанка снова выпускает этот проект.")
        return 0
    commit = (a.commit or asked("git", "rev-parse", "HEAD") or None) if a.pr is not None else None
    if a.merge and not re.fullmatch(r"[0-9a-f]{40}", commit or ""):
        parser.error("--merge needs the whole number of the commit: run it in the folder of the project or name --commit")
    event = {"id": secrets.token_hex(4), "at": time.time(), "project": project, "cwd": os.getcwd(), "session": a.session or os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CODEX_THREAD_ID"),
             "repo": repo, "pr": a.pr, "workflow": a.workflow, "ref": a.ref, "run": a.run, "commit": commit, "merge": a.merge or None, "release": a.release, "title": a.title, "what": a.what_in}
    write(store().with_name("builds.jsonl"), {k: v for k, v in event.items() if v is not None})
    print("Очанка следит за сборкой. Закончи ход, ждать не нужно: упадёт – она напишет сюда." if event["session"] else "Очанка следит за сборкой. Номер этого чата неизвестен: о поломке она скажет человеку.")
    return 0


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=[*COLUMN, "build", "hold", "go", "close", "list"])
    parser.add_argument("id", nargs="?")
    parser.add_argument("--title")
    parser.add_argument("--q", action="append")
    parser.add_argument("--why")
    parser.add_argument("--advice")
    parser.add_argument("--note")
    parser.add_argument("--link", help="a page or a file to look at: https://... or a path")
    parser.add_argument("--wait", action="store_true", help="for later: the person asked not to begin it yet")
    parser.add_argument("--pr", type=int, help="for build: the number of the pull request, its last commit is the one of this folder")
    parser.add_argument("--workflow", help="for build: a workflow just started by hand, such as release.yml")
    parser.add_argument("--ref", help="for build: the branch the workflow was started on")
    parser.add_argument("--run", type=int, help="for build: the number of a run")
    parser.add_argument("--merge", action="store_true", help="for build --pr: merge it when all its checks are good")
    parser.add_argument("--release", help="for build --merge: the workflow that releases, such as release.yml")
    parser.add_argument("--what", dest="what_in", action="append", help="for build: one change that goes into it")
    parser.add_argument("--repo", help="for build: owner/name, by default from git")
    parser.add_argument("--commit", help="for build: the whole number of the commit, by default the last one here")
    parser.add_argument("--session", help="for build: the chat to write to, by default this one")
    parser.add_argument("--project", help="folder name, by default from the current folder")
    parser.add_argument("--all", action="store_true")
    a = parser.parse_args(argv)
    path, items = store(), read(store())
    project = a.project if a.project is not None else folder(os.getcwd())
    if a.what in ("build", "hold", "go"):
        return build(a, parser, project)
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
