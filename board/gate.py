"""Lets a chat of Claude Code that an architect leads finish its work with a pull request: a PreToolUse hook, see starting.by_itself and docs/architect.md

The mode dontAsk refuses everything that is not in starting.ALLOWED. A pattern there cannot say "not into main", "only here" or "only after green checks", so these few commands
are read here word by word. What is not known here gets no answer, and Claude refuses it as before; the same when this file is missing or fails.
Python 3.8+, no packages. Alone, without the rest of the board.
"""
import json
import os
import re
import subprocess
import sys

MAIN = ("main", "master")
BRANCH = re.compile(r"(?!.*(?:\.\.|//|@\{|\.lock$|/$|\.$))[A-Za-z0-9][A-Za-z0-9._/-]{0,120}")
HOME = re.compile(r"(?:https://(?:[^@/]+@)?github\.com/|(?:ssh://)?git@github\.com[:/])([A-Za-z0-9-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?")
PLAIN = re.compile(r"[A-Za-z0-9_./:=+-]")
KNOWN = "git fetch origin main; git switch -c <branch> [origin/main]; git push -u origin HEAD; gh issue create --title '…' --body '…'; gh pr create --title '…' --body '…' [--base main] [--draft]; " \
        "gh issue view N; gh pr view N; gh pr checks N [--watch]; gh run view N [--log-failed]; gh pr merge N --merge|--squash|--rebase --match-head-commit <SHA>"


class No(Exception):
    """A command of ours, but not now or not so: the chat hears why."""


def words(command, shell):
    """The command as separate words, or None when a shell could make anything else of it: a second command, a variable, a file."""
    found, now, quote, ended = [], None, None, False
    if shell == "PowerShell" and re.search("[\u2018-\u201f\\\\]", command):         # it takes curly quotes for quotes, and a \ before a quote changes the words
        return None
    for c in command.strip():
        if quote:
            if c == quote:
                quote, ended = None, True
            elif quote == '"' and c in "$`\\" or shell == "PowerShell" and c == '"' or c == "\0":
                return None
            else:
                now += c
        elif c == " ":
            if now is not None:
                found.append(now)
            now, ended = None, False
        elif ended:             # 'a''b' is not the same in every shell
            return None
        elif c in "'\"":
            now, quote = now or "", c
        elif PLAIN.fullmatch(c):
            now = (now or "") + c
        else:
            return None
    if quote:
        return None
    return found if now is None else [*found, now]


def options(given, flags=(), values=()):
    """(plain words, {option: value}); None when there is anything unknown or said twice. values: {short or long name: long name}."""
    rest, found, given = [], {}, list(given)
    while given:
        word = given.pop(0)
        name, equals, value = word.partition("=")
        if not word.startswith("-"):
            rest.append(word)
            continue
        if name in values:
            name = values[name]
            if not equals:
                if not given:
                    return None
                value = given.pop(0)
        elif word in flags:
            value = True
        else:
            return None
        if name in found:
            return None
        found[name] = value
    return rest, found


class Gate:
    def __init__(self, folder, run=subprocess.run):
        self.folder, self.run, self.known = folder, run, None

    def ask(self, *args, codes=(0,)):
        try:
            done = self.run(list(args), cwd=self.folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=40, creationflags=0x08000000 if sys.platform == "win32" else 0)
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

    def origin(self):
        """The address must be the only one: otherwise a push or gh could choose another."""
        if self.ask("git", "remote").split() != ["origin"]:
            raise No("The project must have one remote, origin.")
        there, back = (self.ask("git", "remote", "get-url", *way, "--all", "origin").splitlines() for way in ((), ("--push",)))
        if len(there) != 1 or there != back:
            raise No("origin must have one address.")
        return there[0]

    def home(self):
        """OWNER/NAME on GitHub and its main branch."""
        if self.known:
            return self.known
        found = HOME.fullmatch(self.origin())
        if not found or any(os.environ.get(x) for x in ("GH_REPO", "GH_HOST")):
            raise No("origin is not a repository on github.com.")
        about = self.json("gh", "repo", "view", found[1], "--json", "isFork,defaultBranchRef,nameWithOwner")
        if about["isFork"]:         # gh would write to the one it is made from
            raise No("The project is a fork, a pull request would go to somebody else.")
        self.known = about["nameWithOwner"], about["defaultBranchRef"]["name"]
        return self.known

    def branch(self):
        now = self.ask("git", "symbolic-ref", "--short", "HEAD", codes=(0, 128))
        main = self.ask("git", "symbolic-ref", "--short", "refs/remotes/origin/HEAD", codes=(0, 128)).partition("/")[2]
        if not BRANCH.fullmatch(now) or now in (*MAIN, main):
            raise No("Work in a branch of its own first: git switch -c <branch>.")
        return now

    def number(self, rest, kind):
        """A number, or a link into this very repository."""
        if len(rest) != 1:
            return False
        link = re.fullmatch(rf"https://github\.com/([^/]+/[^/]+)/{kind}/\d+", rest[0])
        if link and link[1].lower() != self.home()[0].lower():
            raise No("Only this project may be read.")
        return bool(link or rest[0].isdigit())

    def said(self, found):
        return bool((found.get("--title") or "").strip() and (found.get("--body") or "").strip())

    def may(self, given):
        """True: let it through. None: not known here."""
        if given[:2] == ["git", "fetch"]:
            return given[2:] in (["origin"], *(["origin", x] for x in MAIN)) and bool(self.origin()) or None
        if given[:3] in (["git", "switch", "-c"], ["git", "checkout", "-b"]):
            name, start = given[3:4], given[4:]
            return bool(name and BRANCH.fullmatch(name[0]) and name[0] not in MAIN and start in ([], *([f"origin/{x}"] for x in MAIN), *([x] for x in MAIN))) or None
        if given[:2] == ["git", "push"]:
            rest = given[3:] if given[2:3] in (["-u"], ["--set-upstream"]) else given[2:]
            if len(rest) != 2 or rest[0] != "origin":
                return None
            now = self.branch()
            if rest[1] not in ("HEAD", now):
                return None
            self.origin()
            if self.ask("git", "config", "--get", "push.followTags", codes=(0, 1)) not in ("", "false"):
                raise No("git is set to send tags along (push.followTags).")
            return True
        return self.github(given[1:3], given[3:]) if given[:1] == ["gh"] else None

    def github(self, what, rest):
        texts = {"-t": "--title", "--title": "--title", "-b": "--body", "--body": "--body"}
        if what == ["issue", "create"]:
            found = options(rest, values=texts)
            return found and not found[0] and self.said(found[1]) and bool(self.home()) or None
        if what == ["pr", "create"]:
            found = options(rest, ("--draft", "-d"), {**texts, "-B": "--base", "--base": "--base", "-H": "--head", "--head": "--head"})
            if not found or found[0] or not self.said(found[1]):
                return None
            now, main = self.branch(), self.home()[1]
            if found[1].get("--base", main) != main or found[1].get("--head", now) != now or now == main:
                raise No(f"A pull request goes from this branch, {now}, into {main}.")
            return True
        if what in (["issue", "view"], ["pr", "view"]):
            found = options(rest, ("--comments", "-c"), {"--json": "--json"})
            return found and self.number(found[0], "issues" if what[0] == "issue" else "pull") and bool(self.home()) or None
        if what == ["pr", "checks"]:
            found = options(rest, ("--watch", "--fail-fast", "--required"), {"--interval": "--interval", "-i": "--interval", "--json": "--json"})
            return found and (not found[0] or self.number(found[0], "pull")) and bool(self.home()) or None
        if what == ["run", "view"]:
            found = options(rest, ("--log", "--log-failed"), {"--job": "--job", "-j": "--job"})
            return found and len(found[0]) < 2 and all(x.isdigit() for x in (*found[0], *filter(None, [found[1].get("--job")]))) and bool(found[0] or found[1].get("--job")) and bool(self.home()) or None
        if what == ["pr", "merge"]:
            return self.merge(rest)
        return None

    def merge(self, rest):
        ways = {"--merge", "--squash", "--rebase"}
        found = options(rest, ways, {"--match-head-commit": "--match-head-commit"})
        if not found or len(found[0]) != 1 or not found[0][0].isdigit() or len(ways & set(found[1])) != 1:
            return None
        number, sha = found[0][0], found[1].get("--match-head-commit", "")
        if not re.fullmatch(r"[0-9a-f]{40}", sha):
            raise No("Name the commit that was checked: --match-head-commit <the whole SHA>.")
        home, main = self.home()
        pr = self.json("gh", "pr", "view", number, "-R", home, "--json", "state,isDraft,isCrossRepository,baseRefName,headRefName,headRefOid,reviewDecision")
        if pr["state"] != "OPEN" or pr["isDraft"] or pr["isCrossRepository"] or pr["baseRefName"] != main:
            raise No(f"Only an open pull request of this project into {main} may be merged.")
        if pr["reviewDecision"] in ("CHANGES_REQUESTED", "REVIEW_REQUIRED"):
            raise No("The pull request waits for a review.")
        if pr["headRefOid"] != sha:
            raise No("The pull request has another last commit.")
        if self.ask("git", "rev-parse", "--verify", "--quiet", f"refs/heads/{pr['headRefName']}", codes=(0, 1)) != sha:
            raise No("This pull request was not made here: there is no such branch with this commit.")
        checks = self.json("gh", "pr", "checks", number, "-R", home, "--json", "name,bucket", codes=(0, 1, 8))
        bad = [x["name"] for x in checks if x["bucket"] not in ("pass", "skipping")]
        # Right after a push GitHub names only some of the checks, so the runs of this very commit must be there and over.
        last = {}
        for run in self.json("gh", "run", "list", "-R", home, "--commit", sha, "--limit", "50", "--json", "workflowName,status,conclusion,createdAt"):
            last[run["workflowName"]] = max(run, last.get(run["workflowName"], run), key=lambda x: x["createdAt"])
        bad += [x["workflowName"] for x in last.values() if x["status"] != "completed" or x["conclusion"] not in ("success", "skipped", "neutral")]
        if bad:
            raise No("Checks are not green: " + ", ".join(sorted(set(bad)))[:200])
        if not any(x["bucket"] == "pass" for x in checks) or not any(x["conclusion"] == "success" for x in last.values()):
            raise No("There are no green checks of this commit.")
        return True


def answer(asked, run=subprocess.run):
    """What Claude hears, None when it decides without us."""
    given = words(str((asked.get("tool_input") or {}).get("command") or ""), asked.get("tool_name"))
    if asked.get("tool_name") not in ("Bash", "PowerShell") or not given or given[0] not in ("git", "gh"):
        return None
    try:
        if not Gate(asked.get("cwd") or None, run).may(given):
            return None
        decision, why = "allow", "Eyebright: the usual way of a pull request"
    except No as no:
        decision, why = "deny", f"Eyebright: {no}"
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": decision, "permissionDecisionReason": why}}


if __name__ == "__main__":
    told = answer(json.load(sys.stdin))
    if told:
        print(json.dumps(told))
