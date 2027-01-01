"""Builds on GitHub are waited for by the board, not by the chat that has begun them. docs/builds.md

A chat says what runs with `mark.py build` and ends its turn. Here plain code asks gh, rarely and only while there is something to wait for. What fails is written
to the chat that has made it; what the person has to know is left in `call`. Nothing is asked from a model. Python 3.8+, no packages.
"""
import json
import os
import re
import secrets
import shutil
import subprocess
import threading
import time
from calendar import timegm
from pathlib import Path

import keeping
import texts

FIRST = 20              # seconds after the word of the chat: GitHub must notice the push first
PAUSE, BLIND = 60, 300  # between two looks; the same when GitHub cannot be seen
EMPTY = 300             # no check and no run has appeared for so long: there will be none
LONGEST = 86400         # a build that goes on so long is not waited for any more
SHOWN = 86400           # a build that is over stays on the board so long
NEWS = 7 * 86400        # a word older than this is no news: the board was away for too long
KEPT = 14 * 86400
TRIES, CHECK, PATIENCE = 3, 120, 600    # letters that did not come; when to look whether one has come; how long a chat may refuse one
RED_ROW = 2             # so many failures in a row, and the chat is not woken any more
SEEN = 900              # the computer stays on so long for a build that cannot be seen
LINES, LETTERS = 60, 3000       # of the log of a failed check
GOOD, GONE = {"success", "neutral", "skipped"}, {"cancelled", "stale"}
REPO, FLOW = re.compile(r"[\w.-]+/[\w.-]+"), re.compile(r"[\w. -]+\.ya?ml")
NOISE = re.compile(r"\x1b\[[\d;]*[A-Za-z]|^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ?", re.M)


class Unseen(Exception):
    """GitHub could not be asked. why: no_gh, login, net or gone; only the last one is an answer."""


def moment(text):
    try:
        return timegm(time.strptime(text, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return 0


def told(path):
    """What the chats have said, in the order they said it."""
    found = []
    for line in Path(path).read_text(encoding="utf-8").splitlines() if Path(path).is_file() else ():
        try:
            one = json.loads(line)
            right = isinstance(one["id"], str) and isinstance(one["at"], (int, float)) and REPO.fullmatch(one["repo"]) and isinstance(one.get("title"), str)
            aim = [k for k in ("pr", "run") if isinstance(one.get(k), int)] + (["workflow"] if FLOW.fullmatch(one.get("workflow") or "") else [])
            if right and len(aim) == 1 and all(isinstance(w, str) for w in one.get("what") or []):
                found.append(one)
        except (ValueError, KeyError, TypeError):
            continue
    return found


class GitHub:
    """What is asked from gh. ask(build) gives {state: goes, green, red or off, url, ...}."""

    def __init__(self, run=subprocess.run):
        self.run = run

    def gh(self, *args):
        program = shutil.which("gh") or next((p for p in [os.path.join(os.environ.get("ProgramFiles", ""), "GitHub CLI", "gh.exe")] if os.path.isfile(p)), None)
        if not program:
            raise Unseen("no_gh")
        try:
            done = self.run([program, *args], stdin=subprocess.DEVNULL, capture_output=True, timeout=60, creationflags=0x08000000 if os.name == "nt" else 0,
                            env={**os.environ, "GH_PROMPT_DISABLED": "1", "NO_COLOR": "1"})
        except (OSError, subprocess.SubprocessError):
            raise Unseen("net") from None
        said = done.stderr.decode("utf-8", "replace")
        if done.returncode == 0:
            return done.stdout.decode("utf-8", "replace")
        if done.returncode == 4 or "gh auth login" in said or "HTTP 401" in said:
            raise Unseen("login")
        raise Unseen("gone" if "HTTP 404" in said or "Could not resolve to a" in said else "net")

    def json(self, *args):
        try:
            return json.loads(self.gh(*args))
        except ValueError:
            raise Unseen("net") from None

    def ask(self, build, now):
        return self.pull(build, now) if "pr" in build else self.started(build, now)

    def pull(self, build, now):
        repo = build["repo"]
        pr = self.json("pr", "view", str(build["pr"]), "-R", repo, "--json", "state,headRefOid,url,statusCheckRollup")
        seen = {"url": pr["url"]}
        if build.get("commit") and pr["headRefOid"] != build["commit"]:
            return {**seen, "state": "off", "why": "replaced"}
        checks = [(c.get("name") or c.get("context") or "?", (c.get("conclusion") or "").lower() if c.get("status", "COMPLETED") == "COMPLETED" and "state" not in c
                   else {"SUCCESS": "success", "FAILURE": "failure", "ERROR": "failure"}.get(c.get("state"), ""), c.get("detailsUrl") or c.get("targetUrl") or "") for c in pr.get("statusCheckRollup") or []]
        found = self.verdict(repo, checks)
        if found:
            return {**seen, **found}
        if pr["state"] == "CLOSED":
            return {**seen, "state": "off", "why": "closed"}
        if any(not how for _, how, _ in checks):
            return {**seen, "state": "goes"}
        # A job that waits for another one is no check yet, but its run is known to go on.
        runs = self.json("run", "list", "-R", repo, "-c", pr["headRefOid"], "--json", "status,conclusion")
        if any(r["status"] != "completed" for r in runs):
            return {**seen, "state": "goes"}
        if any(how in GONE for _, how, _ in checks) or any(r["conclusion"] in GONE for r in runs):
            return {**seen, "state": "off", "why": "cancelled"}
        if checks:
            return {**seen, "state": "green"}
        return {**seen, "state": "goes"} if now - build["at"] < EMPTY else {**seen, "state": "off", "why": "none"}

    def verdict(self, repo, checks):
        """A failure is told at once, whatever still goes on."""
        bad = [(name, url) for name, how, url in checks if how and how not in GOOD | GONE]
        if not bad:
            return None
        job = re.search(r"/job/(\d+)", bad[0][1])
        return {"state": "red", "failed": [name for name, _ in bad], "log": self.log(repo, job[1]) if job else ""}

    def log(self, repo, job):
        """The end of what a failed job has printed: up to the last error, the cleaning after it tells nothing."""
        where = f"repos/{repo}/actions/jobs/{job}/logs"
        for more in (["--allow-escape-sequences"], []):         # a new gh gives no colors without it, an old one does not know it
            try:
                lines = NOISE.sub("", self.gh("api", *more, where)).splitlines()
            except Unseen:
                continue
            last = max((i for i, line in enumerate(lines) if line.startswith("##[error]")), default=len(lines) - 1)
            return "\n".join(lines[max(0, last + 1 - LINES):last + 1])[-LETTERS:]
        return ""

    def started(self, build, now):
        repo, key = build["repo"], build.get("follows") or build.get("run")
        if not key:
            runs = self.json("run", "list", "-R", repo, "--workflow", build["workflow"], "-e", "workflow_dispatch", "-L", "20", "--json", "databaseId,createdAt,headBranch")
            own = [r for r in runs if moment(r["createdAt"]) >= build["at"] - 120 and r["headBranch"] == (build.get("ref") or r["headBranch"])]
            if not own:
                return {"state": "goes"} if now - build["at"] < EMPTY else {"state": "off", "why": "none"}
            key = min(own, key=lambda r: r["createdAt"])["databaseId"]
        run = self.json("run", "view", str(key), "-R", repo, "--json", "status,conclusion,url,event,createdAt,updatedAt,jobs,workflowDatabaseId,headBranch")
        seen = {"url": run["url"], "follows": key}
        found = self.verdict(repo, [(j["name"], j["conclusion"], j["url"]) for j in run["jobs"]])
        if found:
            return {**seen, **found}
        if run["status"] != "completed":
            return {**seen, "state": "goes"}
        if run["conclusion"] in GONE:
            return {**seen, "state": "off", "why": "cancelled"}
        if run["conclusion"] not in GOOD:
            return {**seen, "state": "red", "failed": [run["conclusion"]], "log": ""}
        after = self.next(repo, key, run) if run["event"] == "workflow_dispatch" else None
        if after:
            return {**seen, "state": "goes", "follows": after}
        return {**seen, "state": "green", **self.release(repo, run.get("headBranch") or "")}

    def release(self, repo, tag):
        """The page of what has come out, when the run was on a tag that has one."""
        if not re.fullmatch(r"v?\d[\w.+-]*", tag):
            return {}
        try:
            made = self.json("release", "view", tag, "-R", repo, "--json", "url,isDraft")
        except Unseen:
            return {}           # the build itself is good all the same
        return {} if made["isDraft"] else {"url": made["url"], "out": True}

    def next(self, repo, key, run):
        """A release may put its tag and start itself again on it: the first run is over in seconds, and the build has only begun."""
        found = self.json("api", f"repos/{repo}/actions/runs?event=workflow_dispatch&per_page=20&created=%3E%3D{run['createdAt']}")["workflow_runs"]
        own = [r["id"] for r in found if r["id"] != key and r["workflow_id"] == run["workflowDatabaseId"] and (r.get("triggering_actor") or {}).get("login") == "github-actions[bot]"
               and moment(r["created_at"]) <= moment(run["updatedAt"]) + 60]
        return min(own) if own else None


class Builds:
    """A build: what the chat has said, and {state, url, seen, blind: [why, since], fails, letter, call, over}.
    state: goes; green; red; off – neither, `why` tells: replaced, cancelled, closed, none, gone, long. call: why the person is called: twice, limit, stopped, lost, refused."""

    def __init__(self, board, folder, github=None):
        self.board, self.file, self.github = board, folder / "board-builds.json", github or GitHub()
        self.lock, self.working, self.next = threading.RLock(), False, {}        # next: {build: when to look again}
        self.view, self.folded = folder / "board-builds-view.json", False         # folded: the person has folded the list over the board
        self.begin = lambda job: threading.Thread(target=job, daemon=True).start()
        try:
            self.all = [b for b in keeping.read(self.file, list) if isinstance(b, dict) and b.get("id") and b.get("state")]
            if not self.file.exists():
                self.keep()             # by this file mark.py knows that somebody watches
            self.folded = keeping.read(self.view, dict).get("folded") is True
        except (OSError, texts.Refusal):
            self.all = []

    def keep(self):
        keeping.write(self.file, self.all)

    def hear(self, said, now):
        """New words of the chats. The same aim said again takes the place of the earlier one: the chat has corrected it."""
        known, changed = {b["id"] for b in self.all}, False
        for one in sorted(said, key=lambda b: b["at"]):
            if one["id"] in known or one["at"] < now - NEWS:
                continue
            row = next((b for b in reversed(self.all) if b.get("session") and b.get("session") == one.get("session") and b["repo"] == one["repo"] and b["state"] in ("red", "green")), None)
            for old in self.all:
                if old["repo"] == one["repo"] and old["state"] in ("goes", "red") and not old.get("over") and (
                        one.get("pr") and old.get("pr") == one["pr"] or one.get("session") and old["state"] == "red" and old.get("session") == one["session"]):
                    old["over"] = now
            self.all.append({**one, "state": "goes", "fails": row["fails"] if row and row["state"] == "red" else 0})
            changed = True
        kept = [b for b in self.all if b["at"] > now - KEPT]
        if changed or len(kept) != len(self.all):
            self.all = kept
            self.keep()

    def fold(self, on):
        self.folded = on
        keeping.write(self.view, {"folded": on})

    def shown(self, now):
        """The rows for the page: of every chat and repository the last one, a finished one for a day."""
        last = {}
        for b in self.all:
            last[b.get("session") or b["id"], b["repo"]] = b
        rows = []
        for b in last.values():
            if b.get("over") or not self.waits(b) and now - b.get("ended", b["at"]) > SHOWN:
                continue
            kind = "call" if b.get("call") else {"red": "fix", "goes": "blind" if b.get("blind") else "goes"}.get(b["state"], b["state"])
            rows.append({"id": b["id"], "kind": kind, "why": b.get("call") or b.get("why") or (b.get("blind") or [None])[0], "title": b["title"], "what": b.get("what") or [], "failed": b.get("failed") or [], "fails": b["fails"],
                         "out": bool(b.get("out")), "url": b["url"] if str(b.get("url")).startswith("https://github.com/") else None, "at": b["at"], "ended": b.get("ended"), "session": b.get("session"),
                         **{k: b.get(k) for k in ("project", "cwd", "place")}})
        return sorted(rows, key=lambda r: ({"call": 0, "fix": 1, "goes": 2, "blind": 2}.get(r["kind"], 3), -(r["ended"] or r["at"])))

    @staticmethod
    def news(rows, told):
        """What is said near the clock, each once: a good build and one that only the person can help. told: the names of what was said."""
        found = [{"id": f"build|{r['id']}|{r['kind']}", "why": "build-bad" if r["kind"] == "call" else "build-out" if r["out"] else "build-good", "at": r["ended"] or r["at"],
                  "project": r["shown"], "title": r["title"], "more": "\n".join(r["failed"][:5] if r["kind"] == "call" else ["• " + w for w in r["what"][:5]]), "url": r["url"] or ""} for r in rows if r["kind"] in ("green", "call")]
        return [x for x in found if x["id"] not in told]

    @staticmethod
    def waits(build):
        return build["state"] == "goes" and not build.get("over")

    @staticmethod
    def owes(build):
        """Its chat does not know yet that it has failed."""
        return build["state"] == "red" and not build.get("over") and not build.get("call") and not build.get("told")

    def pending(self, now):
        """Something will still come of a build: the computer must not be turned off."""
        return any(self.owes(b) or self.waits(b) and not (b.get("blind") and now - b["blind"][1] > SEEN) for b in list(self.all))

    def step(self, said, cards, now):
        """One look of the board. gh and the letters go beside it."""
        with self.lock:
            self.hear(said, now)
            if self.working:
                return
            look = [b for b in self.all if self.waits(b) and now >= max(self.next.get(b["id"], 0), b["at"] + FIRST)]
            write = [(b, self.card(b, cards)) for b in self.all if self.owes(b) and now >= self.next.get(b["id"], 0)]
            if not look and not write:
                return
            self.working = True

        def work():
            try:
                for build in look:
                    self.look(build, now)
                for build, card in write:
                    self.write(build, card, now)
            finally:
                self.working = False
        self.begin(work)

    def change(self, build, **what):
        with self.lock:
            build.update(what)
            self.keep()

    def look(self, build, now):
        try:
            found = self.github.ask(build, now)
            found["state"]
        except Unseen as error:
            why = str(error)
            if why == "gone":
                return self.change(build, state="off", why=why, ended=now)
            self.next[build["id"]] = now + BLIND
            if (build.get("blind") or [None])[0] != why:
                self.change(build, blind=[why, (build.get("blind") or [None, now])[1]])
            return
        except (KeyError, TypeError, IndexError, AttributeError):       # gh of another age answers otherwise
            self.next[build["id"]] = now + BLIND
            return self.change(build, blind=["net", (build.get("blind") or [None, now])[1]])
        self.next[build["id"]] = now + PAUSE
        if found["state"] == "goes" and now - build["at"] > LONGEST:
            found = {**found, "state": "off", "why": "long"}
        if found["state"] != "goes":
            found["ended"] = now
            del self.next[build["id"]]          # a letter about it does not wait
        if found["state"] == "red":
            found["fails"] = build["fails"] + 1
            if found["fails"] >= RED_ROW:
                found["call"] = "twice"
        if build.get("blind") or any(build.get(k) != v for k, v in found.items()):
            self.change(build, **found, blind=None)

    @staticmethod
    def card(build, cards):
        return next((c for c in cards if build.get("session") and c.get("session") == build["session"]), None)

    def letter(self, build):
        aim = f"PR {build['pr']}" if "pr" in build else build.get("workflow") or f"run {build['run']}"
        log = f"\n\n```\n{build['log']}\n```" if build.get("log") else ""
        return texts.say("board.build_red", title=build["title"], repo=build["repo"], aim=aim, failed=", ".join(build["failed"]), url=build.get("url") or "", log=log)

    def write(self, build, card, now):
        """Wake the chat, or call the person when it must not or cannot be woken."""
        letter, sender = build.get("letter"), self.board.sender
        if letter:          # the board was closed while it wrote, or could not see whether the letter had come
            if sender.came(build["session"], letter["text"], since=letter["since"]):
                return self.change(build, told=now)
            if now - letter["at"] < CHECK:
                return
            return self.change(build, letter=None, **({"call": "refused"} if build.get("tries", 0) >= TRIES else {}))
        how = ((card or {}).get("reply") or {}).get("how")
        if not card or card.get("lost"):
            return self.change(build, call="lost")
        if how == "limit":
            return self.change(build, call="limit")
        if card.get("works"):
            return              # it will be over, or the chat has seen the failure itself
        if card["col"] == "stuck":
            return self.change(build, call="stopped")
        if how == "no" or self.board.waits(build["session"]):        # open in a window of the person, or in the middle of a question about a permission
            if not build.get("refused"):
                return self.change(build, refused=now)
            return self.change(build, call="refused") if now - build["refused"] > PATIENCE else None
        text = self.letter(build)
        self.change(build, letter={"text": text, "since": sender.size(build["session"]), "at": now}, tries=build.get("tries", 0) + 1)       # first written down, then sent
        try:
            state = sender.reply({"session": build["session"], "text": text, "key": "build-" + secrets.token_hex(8)})["state"]
        except (ValueError, KeyError):          # surely nothing was sent
            self.next[build["id"]] = now + PAUSE
            return self.change(build, letter=None, **({"call": "refused"} if build["tries"] >= TRIES else {}))
        except Exception:
            return              # whether it has come, its log will tell
        if state != "unknown":
            self.change(build, told=time.time())
