"""New chats from the board. Claude Code: `claude --bg` keeps them in a service of its own, so no window has to stay open.
Codex and Antigravity begin in a terminal, inside the program or in a window of their own, and live as long as it does.

The approach and the traps come from Mizar and CodeShellManager, see issue #25. Python 3.8+, no packages.
"""
import json
import re
import subprocess
from pathlib import Path

import gate
import mark
import texts

LONGEST = 200_000       # letters of a task
LINE = 30_000           # of a task that goes to a program as its argument: Windows takes 32767 for the whole line
OTHERS = {"codex": "codex", "antigravity": "agy"}       # the agents that begin in a terminal, and their programs
TASK, PICTURES = "EYEBRIGHT_TASK", "EYEBRIGHT_PICTURES"
RUN, WITH = "EYEBRIGHT_RUN", "EYEBRIGHT_WITH"           # a program for a window and its arguments
# The window goes with the program; after an error it stays, so that the error can be read. The command line comes in variables: nothing of it is
# read as commands. PowerShell and not cmd.exe, which takes 8191 letters at most.
KEEPER = (f"$i = New-Object Diagnostics.ProcessStartInfo $env:{RUN}, $env:{WITH}; $i.UseShellExecute = $false; Remove-Item env:{RUN}, env:{WITH} -ErrorAction Ignore; "
          "try { $p = [Diagnostics.Process]::Start($i); $p.WaitForExit(); $code = $p.ExitCode } "
          "catch { Write-Host $_.Exception.GetBaseException().Message; $code = 1 }; if ($code) { cmd.exe /k }; exit 0")
STAY = "{ bash; exit 0; }"      # the same in a Linux: its own shell stays, and the window does not ask again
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


def stamp(file):
    try:
        about = Path(file).stat()
        return about.st_mtime_ns, about.st_size
    except OSError:
        return None


def close(window):
    """End what the board itself has opened. With the code 0: after any other the terminal of Windows leaves its tab open."""
    if window.poll() is None:
        try:
            import _winapi
            _winapi.TerminateProcess(int(window._handle), 0)
        except (ImportError, OSError, AttributeError):
            window.terminate()


def direct(name, find):
    """How to run a program without cmd.exe, which would take & and % of a task for commands: npm installs Codex as a .cmd around a script. None when it is not here."""
    path = find(name)
    if not path:
        return None
    path = Path(path)
    if path.suffix.lower() not in (".cmd", ".bat", ".ps1") and not path.with_name(path.name + ".cmd").is_file():
        return [str(path)]
    script, node = path.parent / "node_modules" / "@openai" / "codex" / "bin" / "codex.js", path.parent / "node.exe"
    node = str(node) if node.is_file() else find("node")
    return [node, str(script)] if name == "codex" and node and script.is_file() else None


def fits(start):
    """The command line, when Windows takes it: quotes make a task longer."""
    line = subprocess.list2cmdline(start[1:])
    if len(line.encode("utf-16-le")) // 2 + len(start[0]) > LINE + 2000:
        raise texts.Refusal("board.too_long")
    return line


def kept(start, env):
    """How to run a program in a window of Windows that closes by itself, unless something went wrong."""
    line = fits(start)
    return ["powershell.exe", "-NoLogo", "-NoProfile", "-Command", KEEPER], {**env, RUN: start[0], WITH: line}


def task_arguments(agent, text, pictures=()):
    """A task that begins with a dash stays a task. Codex sees pictures only when they are named apart, the others by their paths in the task."""
    return [] if not text else [*(f"--image={p}" for p in pictures), "--", text] if agent == "codex" else ["--prompt-interactive", text]


CAREFUL = ["-c", 'sandbox_mode="workspace-write"', "-c", 'approval_policy="never"']      # of Codex without a terminal: nobody could answer it


def model_arguments(model):
    """Every program names it alike."""
    return ["--model", model] if model else []


def linux_script(agent, model=None):
    """The task comes in a variable: on the way through wsl.exe a command line would be taken apart once more."""
    program = OTHERS[agent]
    alone = 'alone=; command codex --help 2>/dev/null | grep -q -e --no-daemon && alone=--no-daemon; ' if agent == "codex" else ""
    run = 'command codex $alone' if agent == "codex" else f"command {program}"
    run += f" --model {model}" if model else ""         # only letters, digits and . - _ : see leading.PLAIN
    first = " ".join(task_arguments(agent, '"$task"'))
    if agent == "codex":        # a path a line
        alone += f'seen=(); while IFS= read -r one; do [ -n "$one" ] && seen+=("--image=$one"); done <<< "${PICTURES}"; unset {PICTURES}; '
        first = '"${seen[@]}" ' + first
    return f'task="${TASK}"; unset {TASK}; {alone}if [ -n "$task" ]; then {run} {first}; else {run}; fi || {STAY}'


# Of Claude Code that an architect leads, or that is one: nobody would answer its question. In the mode dontAsk it is refused all that is not named here, and says so in words.
# Nothing here publishes or deletes by itself. Tests are programs of the project though: what they do is not looked at. The way of a pull request goes through board/gate.py, it looks at the
# branch, the address and the checks. docs/architect.md
CHECKS = ("python -m unittest", "python -X utf8 -m unittest", "python -m pytest", "pytest", "npm test", "dotnet test", "cargo test", "go test")
COMMANDS = ("git add", "git commit", *CHECKS)
WHOLE = ("python check.py",)            # exactly so, without anything behind
LOOKS = ("git status", "git diff", "git log")
ALLOWED = ["Edit(./**)", *(f"Bash({c})" for c in WHOLE), *(f"Bash({c} *)" for c in (*LOOKS, *COMMANDS)),
           *(f"PowerShell({c})" for c in WHOLE), *(f"PowerShell({c}{end})" for c in (*LOOKS, *COMMANDS) for end in ("", " *"))]           # there " *" does not mean the bare command
UNASKED = ["--permission-mode=dontAsk", "--disallowedTools=AskUserQuestion"]


def may(language):
    """The same in words: a helper that does not know it glues commands together, and Claude refuses the whole of them."""
    return texts.say("board.lead_allowed", language, commands=", ".join((*LOOKS, *COMMANDS, *WHOLE)), way=gate.KNOWN)


def by_itself(program):
    """Settings of such a chat. program: how to start the gate, see lodging.gate."""
    return {"permissions": {"allow": ALLOWED}, "hooks": {"PreToolUse": [{"matcher": "Bash|PowerShell", "hooks": [{"type": "command", **program, "timeout": 170}]}]}}


def arguments(copy, alone=None):
    """alone: how to start the gate of a chat without the person. copy: None when it is not known how the chat was started. Claude takes the settings only once, so all of them stand together."""
    settings = {**({} if copy is None else {"worktree": {"bgIsolation": "worktree" if copy else "none"}}), **(by_itself(alone) if alone else {})}
    return ["--settings", json.dumps(settings), *(UNASKED if alone else [])]


def launch(run, claude, text, copy, find=None, more=(), alone=None):
    """Start a chat and return its short number and, when it is known, the full one. claude(args) gives what to run and how,
    find(job) looks for the full number where asking Claude again is slow."""
    def ask(args, given=b""):
        start, options = claude(args)
        try:
            done = run(start, input=given, capture_output=True, timeout=120, **options)
        except FileNotFoundError:
            raise texts.Refusal("board.no_claude") from None
        return done.returncode, *(COLORS.sub("", (part or b"").decode("utf-8", "replace")) for part in (done.stdout, done.stderr))

    # The task goes through the input: on a command line quotes, & and a dash at the beginning would mean something.
    code, out, err = ask(["--bg", *arguments(copy, alone), *more], text.encode("utf-8", "replace"))
    job = STARTED.search(out)
    if code or not job:
        if code == 127:
            raise texts.Refusal("board.no_claude")
        # A shell of Linux without a terminal complains about that before anything else.
        err = "\n".join(line for line in err.splitlines() if not line.startswith("bash: "))
        said = " ".join((err.strip() or out.strip()).split())
        if "not trusted" in said:
            raise texts.Refusal("board.not_trusted")
        if "unknown option" in said:
            raise texts.Refusal("board.old_claude")
        raise texts.Refusal("board.not_started", error=said[:300] or code)
    if find:
        return job[1], find(job[1])
    try:
        code, out, _ = ask(["agents", "--json"])
        full = next((x["sessionId"] for x in json.loads(out) if x.get("id") == job[1]), None)
    except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError):
        full = None         # the chat runs all the same, the board will see it a little later
    return job[1], full
