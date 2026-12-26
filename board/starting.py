"""New chats of Claude Code from the board: `claude --bg` keeps them in a service of its own, so no window has to stay open.

The approach and the traps come from Mizar and CodeShellManager, see issue #25. Python 3.8+, no packages.
"""
import json
import re
import subprocess
from pathlib import Path

import mark
import texts

LONGEST = 200_000       # letters of a task
STARTED = re.compile(r"backgrounded\W+([0-9a-f]{8})\b")
COLORS = re.compile(r"\x1b\[[0-9;]*m")


def root(path):
    """The main folder of a project by any folder inside it or inside its work trees; None outside `projects`."""
    name = mark.folder(path)
    head = re.match(r".*?(?:^|[\\/])projects[\\/]+", str(path or ""), re.I)
    if not name or not head:
        return None
    # Windows calls the same disk both d: and D:, for Claude these are two folders.
    return re.sub(r"^[a-z](?=:)", lambda m: m[0].upper(), head[0]) + name


def trusted(settings):
    """Folders where the person has already let Claude work, by the settings of an account."""
    try:
        known = json.loads(Path(settings).read_text(encoding="utf-8")).get("projects") or {}
        return [path for path, about in known.items() if isinstance(about, dict) and about.get("hasTrustDialogAccepted")]
    except (OSError, ValueError, AttributeError):
        return []


def arguments(copy):
    return ["--bg", "--settings", json.dumps({"worktree": {"bgIsolation": "worktree" if copy else "none"}})]


def launch(run, claude, text, copy):
    """Start a chat and return its short number and, when Claude tells it, the full one. claude(args) gives what to run and how."""
    def ask(args, given=b""):
        start, options = claude(args)
        try:
            done = run(start, input=given, capture_output=True, timeout=60, **options)
        except FileNotFoundError:
            raise texts.Refusal("board.no_claude") from None
        return done.returncode, *(COLORS.sub("", (part or b"").decode("utf-8", "replace")) for part in (done.stdout, done.stderr))

    # The task goes through the input: on a command line quotes, & and a dash at the beginning would mean something.
    code, out, err = ask(arguments(copy), text.encode("utf-8", "replace"))
    job = STARTED.search(out)
    if code or not job:
        said = " ".join((err.strip() or out.strip()).split())
        if "not trusted" in said:
            raise texts.Refusal("board.not_trusted")
        if "unknown option" in said:
            raise texts.Refusal("board.old_claude")
        raise texts.Refusal("board.not_started", error=said[:300] or code)
    try:
        code, out, _ = ask(["agents", "--json"])
        full = next((x["sessionId"] for x in json.loads(out) if x.get("id") == job[1]), None)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError):
        full = None         # the chat runs all the same, the board will see it a little later
    return job[1], full
