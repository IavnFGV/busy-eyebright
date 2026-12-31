"""Keeps a chat of Claude Code that an architect leads from what cannot be taken back: a PreToolUse hook, see starting.by_itself and docs/architect.md

Such a chat works as it likes, in any folder its task names. Here stands only what needs the plain words of the person: releases, publishing, force, tags and pushes into the main
branch, deleting and settings of repositories, writing where the person may not write. A merge is let through when the commit, the review and the checks are right.
It guards against mistakes and is no sandbox: a program of the project can do anything the person can. When the gate itself fails, the command is refused (code 2).
Python 3.8+, no packages. Alone, without the rest of the board.
"""
import json
import os
import re
import subprocess
import sys
import time

MAIN = ("main", "master")
LONG = 140              # seconds for all questions together: Claude waits 170 for the gate, and then runs the command without it
HOME = re.compile(r"(?:https://(?:[^@/]+@)?github\.com/|(?:ssh://)?git@github\.com[:/])([A-Za-z0-9-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?")
MERGE = "gh pr merge N --merge|--squash|--rebase --match-head-commit <SHA>"
UNKNOWN = "\0"          # in a word: what only the shell knows
SHELLS = ("bash", "sh", "zsh", "dash", "pwsh", "powershell", "cmd", "eval", "iex", "invoke-expression")
BEFORE = ("if", "then", "else", "elif", "do", "while", "until", "!", "time", "command", "builtin", "exec", "nohup")     # what follows is a command like any other
AROUND = ("env", "sudo", "timeout", "nice", "xargs", "wsl", "npx", "uvx", "start")
OPENS, CLOSES = ["\0("], ["\0)"]         # a shell inside of the shell: its folder ends with it
PUBLISH = {**dict.fromkeys(("npm", "pnpm", "yarn", "cargo", "uv", "poetry", "hatch", "flit", "vsce"), "publish"), "twine": "upload", "nuget": "push", "dotnet": "push", "docker": "push", "podman": "push", "gem": "push"}
TURNS = re.compile(r"\b(GH_REPO|GH_HOST|GIT_DIR|GIT_WORK_TREE)\b\s*=|env:(GH|GIT)_", re.I)
LINK = re.compile(r"https://github\.com/([^/\s]+/[^/\s]+)/(?:issues|pull)/(\d+)\S*")
# What gh may do. READS changes nothing on GitHub, WRITES needs a repository the person may write to, all the rest is refused.
READS = {"issue": ("view", "list", "status"), "pr": ("view", "list", "status", "checks", "diff", "checkout"), "run": ("view", "list", "watch", "download"), "workflow": ("view", "list"), "repo": ("view", "list", "clone"),
         "release": ("view", "list", "download"), "label": ("list",), "cache": ("list",), "secret": ("list",), "variable": ("list", "get"), "gist": ("view", "list"), "auth": ("status",), "ruleset": ("view", "list", "check")}
ALONE = ("search", "status", "browse", "help", "version", "--version", "--help")
WRITES = {"issue": ("create", "edit", "comment", "close", "reopen", "develop"), "pr": ("create", "edit", "ready", "comment", "review", "close", "reopen", "update-branch"), "run": ("rerun",), "label": ("create", "edit")}


class No(Exception):
    """Not now or not so: the chat hears why."""


def heredocs(text):
    """The text of a here-document is no command, unless a shell reads it."""
    def left(found):
        begins = text[text.rfind("\n", 0, found.start()) + 1:found.start()]
        return found[3] + ("\n" + found[4] if re.search(r"(^|[\s;&|])(ba|z|da)?sh\b[^|;&]*$", begins) else "")
    return re.sub(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n(.*?)(?:\n)?^[ \t]*\2[ \t]*$", left, text, flags=re.S | re.M)


def commands(text, shell="Bash"):
    """Every command of a line as its words, those inside $( ) too. ValueError when a quote does not end."""
    power = shell == "PowerShell"
    text = re.sub(r"@(['\"])[ \t]*\r?\n.*?\n\1@", "''", text, flags=re.S) if power else heredocs(text)
    text, found, n, escape = text.replace("\r\n", "\n"), [], len(text), "`" if power else "\\"
    n = len(text)

    def inside(i):
        """A $( that begins at i: where it ends. Its commands are found on the way."""
        shut(OPENS)
        end = line(i + 2, True)
        shut(CLOSES)
        return end

    def shut(edge):
        if not power:           # there the folder stays changed
            found.append(edge)

    def variable(i):
        """Where a variable or a $( ) ends, None when it is only a sign."""
        if text.startswith("$(", i):
            return inside(i)
        known = re.compile(r"\$(\{[^}]*\}|[\w:]+|[?!@*#$])").match(text, i)
        return known.end() if known else None

    def line(i, nested):
        words, now, skip, inner = [], None, False, 0

        def over():
            nonlocal now, skip
            if now is not None and not skip:
                words.append(now)
            if now is not None:
                skip = False
            now = None

        def done():
            nonlocal words, skip
            over()
            skip = False
            if words:
                found.append(words)
            words = []
        while i < n:
            c = text[i]
            if c == escape and i + 1 < n:
                if text[i + 1] != "\n":
                    now = (now or "") + text[i + 1]
                i += 2
            elif c == "'" or power and c in "\u2018\u2019\u201a\u201b":
                end = i + 1
                now = now or ""
                while True:
                    if end >= n:
                        raise ValueError("a quote does not end")
                    if text[end] == "'" or power and text[end] in "\u2018\u2019\u201a\u201b":
                        if power and text[end + 1:end + 2] in ("'", "\u2018", "\u2019", "\u201a", "\u201b"):
                            now, end = now + "'", end + 2
                            continue
                        break
                    now, end = now + text[end], end + 1
                i = end + 1
            elif c == '"' or power and c in "\u201c\u201d\u201e":
                now, i = now or "", i + 1
                while True:
                    if i >= n:
                        raise ValueError("a quote does not end")
                    c = text[i]
                    if c == '"' or power and c in "\u201c\u201d\u201e":
                        i += 1
                        break
                    if c == escape and i + 1 < n and (power or text[i + 1] in '"\\$`\n'):
                        now, i = now + ("" if text[i + 1] == "\n" else text[i + 1]), i + 2
                    elif c == "$" and (end := variable(i)):
                        now, i = now + UNKNOWN, end
                    elif c == "`" and not power:
                        now, i = now + UNKNOWN, ticks(i)
                    else:
                        now, i = now + c, i + 1
            elif c == "$" and (end := variable(i)):
                now, i = (now or "") + UNKNOWN, end
            elif c == "`":
                now, i = (now or "") + UNKNOWN, ticks(i)
            elif c == "#" and now is None:
                i = text.find("\n", i) if "\n" in text[i:] else n
            elif c == ">" or c == "<" and not power:
                if now and re.fullmatch(r"\d+|\*", now):
                    now = None
                over()
                same = re.compile(r"[<>]{1,3}(&(\d+|-))?").match(text, i)
                skip, i = not same[1], same.end()
                if text[i:i + 1] == "&":
                    i += 1
            elif c == ")" and nested and not inner:
                done()
                return i + 1
            elif c in ";&|\n(){}":
                if c in "{}" and now is not None:         # origin/{a,b}, @{u}
                    now += c
                else:
                    done()
                    if c in "()":
                        shut(OPENS if c == "(" else CLOSES)
                        inner += 1 if c == "(" else -1
                i += 1
            elif c.isspace():
                over()
                i += 1
            else:
                now, i = (now or "") + c, i + 1
        if nested:
            raise ValueError("a parenthesis does not end")
        done()
        return i

    def ticks(i):
        end = text.find("`", i + 1)
        if end < 0:
            raise ValueError("a quote does not end")
        found.extend([OPENS, *commands(text[i + 1:end], shell), CLOSES])
        return end + 1
    line(0, False)
    return found


def program(word):
    name = re.split(r"[\\/]", word)[-1].lower()
    return re.sub(r"\.(exe|cmd|bat|ps1)$", "", name)


def option(words, *names):
    """The value of an option, None when it is not there."""
    for i, word in enumerate(words):
        name, equals, value = word.partition("=")
        if name in names:
            return value if equals else (words[i + 1] if i + 1 < len(words) else "")
        short = next((x for x in names if len(x) == 2 and word.startswith(x) and not word.startswith("--")), None)
        if short:
            return word[2:]
    return None


class Gate:
    def __init__(self, folder, run=subprocess.run):
        self.folder, self.run, self.until = folder or os.getcwd(), run, time.monotonic() + LONG
        self.now = None         # the branch this line has gone to: None while it has not, UNKNOWN when it is not clear
        self.turned = False     # variables of this line send git or gh somewhere else

    def ask(self, *args, codes=(0,)):
        left = self.until - time.monotonic()
        if left <= 0:
            raise No("GitHub answers too slowly, try again.")
        try:
            done = self.run(list(args), cwd=self.folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=min(40, left), creationflags=0x08000000 if sys.platform == "win32" else 0)
        except (OSError, subprocess.SubprocessError) as error:
            raise No(f"{args[0]}: {error}") from None
        if done.returncode not in codes:
            raise No(f"{' '.join(args[:3])}: {done.stderr.decode('utf-8', 'replace').strip()[:200] or done.returncode}")
        return done.stdout.decode("utf-8", "replace").strip()

    def json(self, *args, **more):
        try:
            return json.loads(self.ask(*args, **more) or "[]")
        except ValueError:
            raise No(f"{' '.join(args[:3])}: no answer") from None

    def move(self, where):
        """cd inside the line: what goes after it is about another folder."""
        self.now = None
        if UNKNOWN in where or where == "-":
            self.folder = None
        elif self.folder:
            drive = re.match(r"/(?:mnt/)?([a-zA-Z])(/.*|$)", where) if sys.platform == "win32" else None        # as Git Bash writes it
            where = f"{drive[1]}:{drive[2] or '/'}" if drive else os.path.expanduser(where)
            self.folder = os.path.join(self.folder, where)

    def branch(self):
        """The branch a command of this line will stand on."""
        if self.now == UNKNOWN:
            raise No("Not clear on which branch. Run this command by itself, after the one that changes the branch.")
        return self.now or self.ask("git", "symbolic-ref", "--short", "HEAD", codes=(0, 128))

    def look(self, text, shell, depth=0):
        self.turned, kept = self.turned or bool(TURNS.search(text)), []
        try:
            found = commands(text, shell)
        except ValueError:
            if re.search(r"\b(git\s.*\bpush|gh\s|publish)\b", text, re.S):
                raise No("This line cannot be read. Run the command of git or gh by itself, with a long text in a file.") from None
            return
        for words in found:
            if words == OPENS:
                kept.append((self.folder, self.now))
            elif words == CLOSES:
                if kept:
                    self.folder, self.now = kept.pop()
            else:
                self.command(words, shell, depth)

    def command(self, words, shell, depth):
        while words and (re.fullmatch(r"\w+=.*", words[0], re.S) or program(words[0]) in BEFORE):
            words = words[1:]
        if not words:
            return
        name = program(words[0])
        if name in AROUND:
            at = next((i for i, w in enumerate(words) if i and program(w) in ("git", "gh", *SHELLS, *PUBLISH)), None)
            if at is None:
                return
            words, name = words[at:], program(words[at])
        if re.fullmatch(r"py|python[\d.]*", name) and "-m" in words[:-1]:
            words = words[words.index("-m") + 1:]
            name = words[0]
        if name in ("cd", "chdir", "pushd", "set-location", "push-location", "sl"):
            self.move(next((w for w in words[1:] if not re.fullmatch(r"-(LiteralPath|Path|P|L)|/d", w, re.I)), "~"))
        elif name in ("popd", "pop-location"):
            self.move("-")
        elif name in SHELLS and depth < 3:
            at = 0 if name in ("eval", "iex", "invoke-expression") else next((i for i, w in enumerate(words) if re.fullmatch(r"-\w*c|-c\w*|/c", w, re.I) and i), None)
            if at is not None:
                was = self.folder, self.now
                self.look(" ".join(words[at + 1:]), "PowerShell" if name in ("pwsh", "powershell", "iex", "invoke-expression") else "Bash", depth + 1)
                if at:
                    self.folder, self.now = was
        elif name in PUBLISH and PUBLISH[name] in words[1:] and (name != "dotnet" or "nuget" in words):
            raise No("Publishing needs the plain words of the person.")
        elif name == "git":
            self.git(words[1:])
        elif name == "gh":
            self.github(words[1:])

    # git

    def git(self, words):
        was, elsewhere, turned = (self.folder, self.now), False, self.turned
        while words and words[0].startswith("-"):
            if words[0] == "-C" and len(words) > 1:
                self.move(words[1])
                words, elsewhere = words[2:], True
            elif words[0] in ("-c", "--git-dir", "--work-tree", "--namespace"):
                turned = turned or words[0] != "-c" or bool(re.match(r"(remote|url|push|branch|include)", (words[1:2] or [""])[0], re.I))
                words = words[2:]
            else:
                turned = turned or bool(re.match(r"--(git-dir|work-tree|namespace|config-env)=", words[0]))
                words = words[1:]
        do = words[0] if words else ""
        if do == "checkout" and "--" in words:          # only files, the branch stays
            do = ""
        if do == "push":
            if turned:
                raise No("git push without settings and variables that send it somewhere else.")
            self.push(words[1:])
        elif do == "remote" and "set-url" in words or do == "config" and any(re.match(r"(remote|url)\..*(url|insteadof|push)$", w, re.I) and w != words[-1] for w in words):
            raise No("The address of a repository is changed only by the person.")
        if elsewhere:
            self.folder, self.now = (was[0], UNKNOWN) if do in ("switch", "checkout") else was
        elif do in ("switch", "checkout"):
            made = option(words[1:], "-c", "-C", "--create", "--force-create") if do == "switch" else option(words[1:], "-b", "-B")
            self.now = made if made and re.fullmatch(r"[\w./-]+", made) and not made.startswith("-") else UNKNOWN
        elif do in ("symbolic-ref", "rebase", "worktree", "branch"):
            self.now = UNKNOWN

    def here(self):
        if not self.folder or not os.path.isdir(self.folder):
            raise No("Not clear in which folder. Go there with cd by itself first.")

    def push(self, words):
        self.here()
        bare = [w for w in words if not w.startswith("-")]
        if any(UNKNOWN in w for w in words):
            raise No("Name the branch in plain words: git push -u origin HEAD.")
        for w in words:
            if re.fullmatch(r"--(force.*|mirror|delete|tags|follow-tags|all|branches|prune|receive-pack.*|exec.*|repo.*)|-[a-zA-Z]*[fd][a-zA-Z]*", w):
                raise No(f"git push {w} cannot be taken back or takes more than your branch.")
        if "-o" in words or "--push-option" in words:
            raise No("git push without options of the server.")
        if len(bare) < 2 or bare[0] != "origin":           # the settings of a branch may send it to another repository or into the main branch
            raise No("Say where to, and only to origin: git push -u origin HEAD.")
        there, back = (self.ask("git", "remote", "get-url", *way, "--all", "origin").splitlines() for way in ((), ("--push",)))
        if len(there) != 1 or there != back:
            raise No("origin must have one address.")
        now = self.branch()
        main = (*MAIN, self.ask("git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD", codes=(0, 128)).partition("/")[2])
        for ref in bare[1:]:
            source, _, target = ref.partition(":")
            if ref.startswith("+") or not source:
                raise No("Force and deleting a branch need the plain words of the person.")
            source = now if source in ("HEAD", "@") else re.sub("^(refs/)?heads/", "", source)
            target = re.sub("^(refs/)?heads/", "", target or source)
            if not source or not target or target in main or re.match("(refs|heads|tags)/", target) or target == "HEAD":
                raise No("Push a branch of its own, not the main one: git switch -c <branch>.")
            if source != now and not self.ask("git", "rev-parse", "--verify", "--quiet", f"refs/heads/{source}", codes=(0, 1)):
                raise No(f"{source} is not a branch. Tags are pushed only by the plain words of the person.")
        if self.ask("git", "config", "--get", "push.followTags", codes=(0, 1)) not in ("", "false"):
            raise No("git is set to send tags along (push.followTags).")

    # GitHub

    def github(self, words):
        what, do = (words + ["", ""])[:2]
        if not what or what in ALONE or do in ("--help", "-h", ""):
            return
        if what == "api":
            return self.api(words[1:])
        if what == "auth" and any(re.match("--show-token|-[a-z]*t", w) for w in words):
            raise No("The key of the person is not shown.")
        if do in READS.get(what, ()):
            if do == "checkout":
                self.now = UNKNOWN
            return
        if self.turned:
            raise No("Name the repository with -R, not with a variable.")
        if what == "pr" and do == "merge":
            return self.merge(words[2:])
        if do not in WRITES.get(what, ()):
            raise No(f"gh {what} {do} needs the plain words of the person.")
        self.writable(words[2:], what == "pr" and do == "create")

    @staticmethod
    def api(words):
        """Reading only: what is written has commands of its own, and they are looked at."""
        method = option(words, "-X", "--method")
        fields = any(re.match(r"(-f|-F|--field|--raw-field|--input)", w) for w in words)
        asks = "graphql" in words and method in (None, "POST") and not any(w.startswith("--input") or "mutation" in w or "=@" in w or UNKNOWN in w for w in words)
        if not asks and (method.upper() != "GET" if method is not None else fields):
            raise No("gh api only reads. To write there are gh issue and gh pr.")

    def about(self, words):
        """The repository a command is about, as GitHub knows it."""
        if any(w.startswith(UNKNOWN) and (not i or not words[i - 1].startswith("-") or "=" in words[i - 1]) for i, w in enumerate(words)):
            raise No("Write the number or the link in plain words.")
        links = [link[1] for link in map(LINK.fullmatch, words) if link]           # gh takes a link before -R, and wherever it stands
        named = [*links, *(option(words[i:], "-R", "--repo") for i, w in enumerate(words) if re.match(r"-R|--repo(=|$)", w))]
        if named:
            return [self.repository(x) for x in dict.fromkeys(named)][0]
        self.here()
        found = HOME.fullmatch(self.ask("git", "remote", "get-url", "origin"))
        if not found or any(os.environ.get(x) for x in ("GH_REPO", "GH_HOST")):
            raise No("origin is not a repository on github.com.")
        return self.repository(found[1], True)

    def repository(self, named, origin=False):
        named = re.sub(r"^(https://)?github\.com/", "", named)
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", named):
            raise No("Name the repository in plain words: -R OWNER/NAME.")
        about = self.json("gh", "repo", "view", named, "--json", "isFork,defaultBranchRef,nameWithOwner,viewerPermission")
        if origin and about["isFork"]:         # gh would write to the one it is made from
            raise No("The project is a fork. Name the repository: -R OWNER/NAME.")
        if about["viewerPermission"] not in ("ADMIN", "MAINTAIN", "WRITE"):
            raise No(f"{about['nameWithOwner']} belongs to somebody else. Writing there needs the plain words of the person.")
        return about

    def writable(self, words, creates=False):
        about = self.about(words)
        if creates and option(words, "-H", "--head") is None:
            self.here()
            if self.branch() in ("", *MAIN, about["defaultBranchRef"]["name"]):
                raise No("Work in a branch of its own first: git switch -c <branch>.")

    def merge(self, words):
        sha = option(words, "--match-head-commit") or ""
        number = words[0] if words else ""
        link = LINK.fullmatch(number)
        number = link[2] if link else number
        if not number.isdigit() or any(re.match(r"--(admin|auto|disable-auto)", w) for w in words):
            raise No(f"Write it so: {MERGE}")
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise No(f"Name the commit that was checked: {MERGE}")
        about = self.about(words)
        home, main = about["nameWithOwner"], about["defaultBranchRef"]["name"]
        pr = self.json("gh", "pr", "view", number, "-R", home, "--json", "state,isDraft,isCrossRepository,baseRefName,headRefName,headRefOid,reviewDecision")
        if pr["state"] != "OPEN" or pr["isDraft"] or pr["isCrossRepository"] or pr["baseRefName"] != main:
            raise No(f"Only an open pull request of this project into {main} may be merged.")
        if pr["reviewDecision"] in ("CHANGES_REQUESTED", "REVIEW_REQUIRED"):
            raise No("The pull request waits for a review.")
        if pr["headRefOid"] != sha:
            raise No("The pull request has another last commit.")
        self.here()
        if self.ask("git", "rev-parse", "--verify", "--quiet", f"refs/heads/{pr['headRefName']}", codes=(0, 1)) != sha:
            raise No("This pull request was not made here: there is no such branch with this commit in this folder.")
        checks = self.json("gh", "pr", "checks", number, "-R", home, "--json", "name,bucket", codes=(0, 1, 8))
        bad = [x["name"] for x in checks if x["bucket"] not in ("pass", "skipping")]
        # Right after a push GitHub names only some of the checks, so the runs of this very commit must be there and over.
        last = {}
        for run in self.json("gh", "run", "list", "-R", home, "--commit", sha, "--limit", "50", "--json", "workflowName,status,conclusion,createdAt"):
            last[run["workflowName"]] = max(run, last.get(run["workflowName"], run), key=lambda x: x["createdAt"])
        bad += [x["workflowName"] for x in last.values() if x["status"] != "completed" or x["conclusion"] not in ("success", "skipped", "neutral")]
        if bad:
            raise No("Checks are not green: " + ", ".join(sorted(set(bad)))[:200])
        if not checks and not last and not self.json("gh", "workflow", "list", "-R", home, "--json", "name"):
            return          # the project has no checks at all
        if not any(x["bucket"] == "pass" for x in checks) or not any(x["conclusion"] == "success" for x in last.values()):
            raise No("There are no green checks of this commit.")


def answer(asked, run=subprocess.run):
    """What Claude hears, None when nothing is against it."""
    if asked.get("tool_name") not in ("Bash", "PowerShell"):
        return None
    try:
        Gate(asked.get("cwd"), run).look(str((asked.get("tool_input") or {}).get("command") or ""), asked["tool_name"])
    except No as no:
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": f"Refused by Eyebright, not by Claude or the system: {no}"}}
    return None


if __name__ == "__main__":
    try:
        told = answer(json.load(sys.stdin))
    except Exception as error:          # 2 refuses the command, with any other code it would run
        print(f"The gate of Eyebright has failed: {type(error).__name__}: {error}", file=sys.stderr)
        sys.exit(2)
    if told:
        print(json.dumps(told))
