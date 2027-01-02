"""Builds on GitHub are waited for by the board, not by the chat that has begun them. docs/builds.md

A chat may also allow in advance that a good pull request is merged and released: then everything that is ready in a repository goes into one release.

A chat says what runs with `mark.py build` and ends its turn. Here plain code asks gh, rarely and only while there is something to wait for. What fails is written
to the chat that has made it; what the person has to know is left in `call`. Nothing is asked from a model. Python 3.8+, no packages.
"""
import contextlib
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
TOGETHER = 1800         # a release waits so long for the builds of other chats that are to go into it
SEEN = 900              # the computer stays on so long for a build that cannot be seen
LINES, LETTERS = 60, 3000       # of the log of a failed check
GOOD, GONE = {"success", "neutral", "skipped"}, {"cancelled", "stale"}
REPO, FLOW = re.compile(r"[\w.-]+/[\w.-]+"), re.compile(r"[\w. -]+\.ya?ml")
NOISE = re.compile(r"\x1b\[[\d;]*[A-Za-z]|^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ?", re.M)


class Refused(Exception):
    """GitHub does not want to do it: its words."""


class Unseen(Exception):
    """GitHub could not be asked. why: no_gh, login, net or gone; only the last one is an answer."""


def moment(text):
    try:
        return timegm(time.strptime(text, "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError):
        return 0


def told(path):
    """What the chats have said, in the order they said it. A line with a torn letter is passed over whole: what it asks for is not surely what was said."""
    found = []
    for line in Path(path).read_bytes().split(b"\n") if Path(path).is_file() else ():
        try:
            one = json.loads(line.decode("utf-8"))
            right = isinstance(one["id"], str) and isinstance(one["at"], (int, float)) and REPO.fullmatch(one["repo"])
            if "hold" in one:
                if right and isinstance(one["hold"], bool):         # anything else would be taken for "go"
                    found.append(one)
                continue
            right = right and isinstance(one.get("title"), str) and (not one.get("merge") or "pr" in one and isinstance(one.get("commit"), str)) and (not one.get("release") or one.get("merge") and FLOW.fullmatch(one["release"]))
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

    def gh(self, *args, does=False):
        """does: it changes something, and a refusal is an answer."""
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
        if does and not re.search(r"dial tcp|proxyconnect|timeout|HTTP 5\d\d", said):
            raise Refused(NOISE.sub("", said).strip()[-500:])
        raise Unseen("gone" if "HTTP 404" in said or "Could not resolve to a" in said else "net")

    def json(self, *args):
        try:
            return json.loads(self.gh(*args))
        except ValueError:
            raise Unseen("net") from None

    def ask(self, build, now):
        if "pr" not in build or build.get("dispatched"):
            return self.started({**build, "workflow": build["release"], "at": build["dispatched"]} if build.get("dispatched") else build, now)
        return self.pull(build, now)

    def merge(self, build):
        """Put a pull request with good checks into the main branch: {merged: when}, {why: merge} while GitHub still thinks, or a refusal. No rule of the repository is passed over."""
        number, repo = str(build["pr"]), build["repo"]
        look = lambda: self.json("pr", "view", number, "-R", repo, "--json", "state,isDraft,mergeable,mergedAt,headRefOid")
        pr = look()
        if pr["state"] == "MERGED":
            return {"merged": moment(pr["mergedAt"])}
        if pr["headRefOid"] != build["commit"]:
            return {"state": "off", "why": "replaced"}
        if pr["state"] != "OPEN" or pr["isDraft"] or pr["mergeable"] == "CONFLICTING":
            raise Refused("the pull request is " + ("a draft" if pr["isDraft"] else "closed" if pr["state"] != "OPEN" else "in conflict with the main branch"))
        if pr["mergeable"] != "MERGEABLE":
            return {"why": "merge"}
        may = self.json("repo", "view", repo, "--json", "viewerDefaultMergeMethod,mergeCommitAllowed,squashMergeAllowed,rebaseMergeAllowed")
        ways = [w for w, key in (("merge", "mergeCommitAllowed"), ("squash", "squashMergeAllowed"), ("rebase", "rebaseMergeAllowed")) if may[key]]
        usual = (may.get("viewerDefaultMergeMethod") or "").lower()
        try:
            self.gh("pr", "merge", number, "-R", repo, "--" + (usual if usual in ways else ways[0]), "--match-head-commit", build["commit"], does=True)
        except Refused:
            if look()["state"] != "MERGED":
                raise
        pr = look()
        return {"merged": moment(pr["mergedAt"])} if pr["state"] == "MERGED" else {"why": "merge"}       # a queue of GitHub may take it later

    def releases(self, repo, workflow):
        """(the main branch, whether a release goes on, when the last one was begun from the main branch)."""
        branch = self.json("repo", "view", repo, "--json", "defaultBranchRef")["defaultBranchRef"]["name"]
        runs = self.json("run", "list", "-R", repo, "--workflow", workflow, "-L", "20", "--json", "status,createdAt,headBranch,conclusion")
        own = [moment(r["createdAt"]) for r in runs if r["headBranch"] == branch and (r["status"] != "completed" or r["conclusion"] in GOOD)]
        return branch, any(r["status"] != "completed" for r in runs), max(own, default=0)

    def start(self, repo, workflow, branch):
        self.gh("workflow", "run", workflow, "-R", repo, "--ref", branch, does=True)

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
        self.view, self.folded, self.holds = folder / "board-builds-view.json", False, {}         # folded: the person has folded the list over the board; holds: {repository: [when the person has said about its releases, whether to wait]}
        self.begin, self.trouble = lambda job: threading.Thread(target=job, daemon=True).start(), None          # trouble: why the last change is not on the disk
        try:
            self.all = [b for b in keeping.read(self.file, list) if isinstance(b, dict) and b.get("id") and b.get("state")]
            if not self.file.exists():
                self.keep()             # by this file mark.py knows that somebody watches
            view = keeping.read(self.view, dict)
            self.folded, self.holds = view.get("folded") is True, view.get("holds") or {}
        except (OSError, texts.Refusal):
            self.all = []

    def keep(self):
        try:
            keeping.write(self.file, self.all)
            self.trouble = None
        except texts.Refusal as error:
            self.trouble = error
            raise

    def hear(self, said, now):
        """New words of the chats. The same aim said again takes the place of the earlier one: the chat has corrected it."""
        known, changed = {b["id"] for b in self.all}, False
        for one in [s for s in said if "hold" in s]:
            if one["at"] > self.holds.get(one["repo"], [0])[0]:
                self.holds[one["repo"]] = [one["at"], one["hold"]]
                keeping.write(self.view, {"folded": self.folded, "holds": self.holds})
        for one in sorted((s for s in said if "hold" not in s), key=lambda b: b["at"]):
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
        keeping.write(self.view, {"folded": on, "holds": self.holds})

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
                         "out": bool(b.get("out")), "follows": b.get("follows"), "url": b["url"] if str(b.get("url")).startswith("https://github.com/") else None, "at": b["at"], "ended": b.get("ended"), "session": b.get("session"),
                         **{k: b.get(k) for k in ("project", "cwd", "place")}})
        return sorted(rows, key=lambda r: ({"call": 0, "fix": 1, "goes": 2, "blind": 2}.get(r["kind"], 3), -(r["ended"] or r["at"])))

    @staticmethod
    def news(rows, told):
        """What is said near the clock, each once: a good build and one that only the person can help. told: the names of what was said."""
        good, rest = {}, []
        for r in rows:          # one release of several chats is one piece of news
            if r["kind"] == "green" and r["follows"]:
                first = good.setdefault(r["follows"], {**r, "id": f"run|{r['follows']}", "what": []})
                first["what"] = [*first["what"], *(w for w in r["what"] if w not in first["what"])]
            else:
                rest.append(r)
        rows = [*rest, *good.values()]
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
        return any(self.owes(b) or self.waits(b) and b.get("why") != "hold" and not (b.get("blind") and now - b["blind"][1] > SEEN) for b in list(self.all))

    def step(self, said, cards, now):
        """One look of the board. gh and the letters go beside it."""
        with self.lock:
            with contextlib.suppress(texts.Refusal):        # the words of the chats stay in their own file: after a new start they are heard again
                self.hear(said, now)
                if self.trouble:
                    self.keep()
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
                self.gather(now)
                for build, card in write:
                    self.write(build, card, now)
            except texts.Refusal:
                pass                # not written down, not done: the next look begins with it
            finally:
                self.working = False
        self.begin(work)

    def change(self, build, **what):
        with self.noting(build):
            build.update(what)

    @contextlib.contextmanager
    def noting(self, *builds):
        """What could not be written down has not happened: nobody acts on it, and it is found out anew."""
        with self.lock:
            before = [(b, dict(b)) for b in builds]
            try:
                yield
                self.keep()
            except texts.Refusal:
                for b, was in before:
                    b.clear()
                    b.update(was)
                raise

    def look(self, build, now):
        try:
            if build.get("merged") and not build.get("dispatched"):
                self.next[build["id"]] = now + PAUSE        # gather() begins its release
                return
            found = self.github.ask(build, now)
            if found["state"] == "green" and build.get("merge") and not build.get("dispatched"):
                found = {**found, "state": "goes", **self.github.merge(build)}
                if found.get("merged"):
                    found.update({"why": "queue"} if build.get("release") else {"state": "green", "why": None})
            elif found["state"] == "off" and found["why"] == "none" and build.get("dispatched"):
                raise Refused("GitHub has not begun the release")
        except Unseen as error:
            why = str(error)
            if why == "gone":
                return self.change(build, state="off", why=why, ended=now)
            self.next[build["id"]] = now + BLIND
            if (build.get("blind") or [None])[0] != why:
                self.change(build, blind=[why, (build.get("blind") or [None, now])[1]])
            return
        except Refused as error:
            found = self.refusal(build, error)
        except (KeyError, TypeError, IndexError, AttributeError):       # gh of another age answers otherwise
            self.next[build["id"]] = now + BLIND
            return self.change(build, blind=["net", (build.get("blind") or [None, now])[1]])
        self.next[build["id"]] = now + PAUSE
        if found["state"] == "goes" and now - max(build["at"], build.get("dispatched") or 0) > LONGEST:
            found = {**found, "state": "off", "why": "long"}
        found.setdefault("why", None)
        if found["state"] != "goes":
            found["ended"] = now
            del self.next[build["id"]]          # a letter about it does not wait
        if found["state"] == "red" and build.get("with"):
            found["told"] = now         # another chat, whose work came last, mends the common release
        elif found["state"] == "red":
            found["fails"] = build["fails"] + 1
            if found["fails"] >= RED_ROW:
                found["call"] = "twice"
        if build.get("blind") or any(build.get(k) != v for k, v in found.items()):
            self.change(build, **found, blind=None)

    @staticmethod
    def refusal(build, error):
        return {"state": "red", "failed": [texts.say("board.build_no_release") if build.get("merged") else texts.say("board.build_no_merge")], "log": str(error), "why": None}

    def gather(self, now):
        """One release for everything that is merged and allowed to go out. It waits for a release that goes on, for others whose checks are about to end, and for the person."""
        for repo, flow in {(b["repo"], b["release"]) for b in self.all if self.waits(b) and b.get("merged") and not b.get("dispatched")}:
            ready = sorted((b for b in self.all if self.waits(b) and b["repo"] == repo and b.get("release") == flow and b.get("merged") and not b.get("dispatched")), key=lambda b: b["merged"])
            why = None
            if self.holds.get(repo, [0, False])[1]:
                why = "hold"
            elif now - ready[0]["merged"] < TOGETHER and any(self.waits(b) and b["repo"] == repo and b.get("release") == flow and not b.get("merged") and not b.get("blind") for b in self.all):
                why = "together"
            elif now < self.next.get((repo, flow), 0):
                continue
            else:
                self.next[repo, flow] = now + PAUSE
                try:
                    branch, goes, last = self.github.releases(repo, flow)
                    begun = last if last > ready[-1]["merged"] else 0        # somebody has released it already
                    if goes and not begun:
                        why = "queue"
                    else:
                        with self.noting(*ready):           # written first: after a fall it is looked for, not begun twice
                            for b in ready:
                                b.update(dispatched=begun or now, ref=branch, why=None, follows=None, blind=None, **({"with": ready[-1]["id"]} if b is not ready[-1] else {}))
                                self.next[b["id"]] = now + FIRST
                        if not begun:
                            self.github.start(repo, flow, branch)
                        continue
                except Unseen as error:
                    for b in ready:
                        if not b.get("blind"):
                            self.change(b, blind=[str(error), now])
                    continue
                except Refused as error:
                    for b in ready:
                        found = self.refusal(b, error)
                        self.change(b, **found, ended=now, **({"told": now} if b.get("with") else {"fails": b["fails"] + 1, **({"call": "twice"} if b["fails"] + 1 >= RED_ROW else {})}))
                    continue
            for b in ready:
                if b.get("why") != why or b.get("blind"):
                    self.change(b, why=why, blind=None)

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
