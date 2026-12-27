"""What is left of the limits, asked from the programs themselves: claude, codex and agy. None of the questions reaches a model.

Every program answers for its own sign-in; the keys are never read here. An account of Claude is asked in its own folder,
and its numbers are taken only when the answer names the same e-mail as the folder. Python 3.8+, no packages.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

WIN = os.name == "nt"
WAIT = 40                       # seconds for one program
OFTEN, SELDOM = 300, 600        # while somebody works, and when nobody does
RENEWED = 15                    # so long after a limit renews it is asked again
WEEK, HOURS = 10080, 300        # the two windows, in minutes
# Every flag keeps the question free: no chat is kept, no tools, no settings and hooks of the person, no money to spend.
FREE = ["--no-session-persistence", "--safe-mode", "--tools", "", "--max-budget-usd", "0.0001"]
CLAUDE = ["-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", *FREE]
# /usage also tells what the limit went to, and reads all chats of the last week for it: gigabytes. Only for a version that does not know the question above.
SLOW, SLOWLY = ["-p", "/usage", "--output-format", "json", *FREE], 1800
AGY = ["usage", "--output-format", "json"]
# These would win over the sign-in in the folder and show the limits of somebody else.
FOREIGN = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN")
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


class NoAnswer(Exception):
    """Nothing is known this time; the last numbers stay with their time."""


class SignedOut(Exception):
    """There is nobody to have numbers."""


def program(name):
    """A program installed a minute ago may not be in the PATH of the board yet."""
    local, home = os.environ.get("LOCALAPPDATA") or "", Path.home()
    usual = [Path(local, "Programs", "OpenAI", "Codex", "bin"), Path(local, "agy", "bin"), Path(local, "Microsoft", "WinGet", "Links")] if local else []
    return shutil.which(name) or shutil.which(name, path=os.pathsep.join(map(str, [*usual, home / ".local" / "bin"])))


def parsed(text):
    try:
        found = json.loads(text)
    except (ValueError, RecursionError):
        return {}
    return found if isinstance(found, dict) else {}


def number(value):
    return value if type(value) in (int, float) and value == value else None


def window(minutes, used, renews):
    used = number(used)
    return None if used is None or not 0 <= used <= 100 else [minutes, used, number(renews)]


def renewal(text, now):
    """"Dec 17, 9:50pm", "Dec 22 at 9pm" or "1:30am", in local time."""
    found = re.fullmatch(r"(?:([a-z]{3})[a-z]* (\d+)(?:,| at) )?(\d+)(?::(\d\d))?([ap])m", re.sub(r"\s+", " ", text).strip().lower())
    if not found:
        return None
    month, day, hour, minute, half = found.groups()
    today = datetime.fromtimestamp(now)
    hour = int(hour) % 12 + (12 if half == "p" else 0)
    try:
        if not month:
            at = today.replace(hour=hour, minute=int(minute or 0), second=0, microsecond=0).timestamp()
            return at if at >= now - 300 else at + 86400
        for year in (today.year, today.year + 1):       # in December it may be January of the next year
            at = datetime(year, MONTHS.index(month) + 1, int(day), hour, int(minute or 0)).timestamp()
            if at >= now - 60 * 86400:
                return at
    except ValueError:
        pass
    return None


def of_claude(text, now):
    found = []
    for minutes, title in ((HOURS, "Current session"), (WEEK, r"Current week \(all models\)")):
        line = re.search(rf"^{title}\s*:\s*(\d+(?:\.\d+)?)% used(?:.*?resets ([^(\r\n]+))?", text, re.M)
        found.append(line and window(minutes, float(line[1]), renewal(line[2], now) if line[2] else None))
    return [w for w in found if w]


def of_usage(limits):
    found = []
    for minutes, name in ((HOURS, "five_hour"), (WEEK, "seven_day")):
        w = limits.get(name) if isinstance(limits, dict) else None
        if isinstance(w, dict):
            try:
                at = datetime.fromisoformat(w["resets_at"].replace("Z", "+00:00")).timestamp()
            except (KeyError, AttributeError, ValueError):
                at = None
            found.append(window(minutes, w.get("utilization"), at))
    return [w for w in found if w]


def of_codex(limits):
    found = {}
    for name in ("primary", "secondary"):               # plans differ in what is primary, so the length decides
        w = limits.get(name) if isinstance(limits, dict) else None
        if isinstance(w, dict) and w.get("windowDurationMins") in (HOURS, WEEK):
            found[w["windowDurationMins"]] = window(w["windowDurationMins"], w.get("usedPercent"), w.get("resetsAt"))
    return [w for _, w in sorted(found.items()) if w]


def of_agy(answer):
    """Its own models and those of other companies are counted apart."""
    found = {"Gemini": {}, "Claude + GPT": {}}
    try:
        buckets = [b for group in answer["command"]["data"]["groups"] for b in group["buckets"]]
    except (KeyError, TypeError):
        return {}
    for b in buckets:
        try:
            minutes, at = {"5h": HOURS, "weekly": WEEK}[b["window"]], b.get("reset_time")
            at = datetime.fromisoformat(at.replace("Z", "+00:00")).timestamp() if at else None
            w = window(minutes, round((1 - b["remaining_fraction"]) * 100, 1), at)
            if w:
                found["Gemini" if b["id"].startswith("gemini") else "Claude + GPT"][minutes] = w
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
    return {group: [w for _, w in sorted(windows.items())] for group, windows in found.items() if windows}


class Asker:
    """Keeps the last answer of every account."""

    def __init__(self, folder, find=program):
        self.folder, self.find = Path(folder), find
        self.guard = self.folder / "limits-spent.json"  # versions of programs that took the question for work
        self.lock, self.known, self.next = threading.Lock(), {}, 0
        self.slowly = {}                                # when an account was asked in the slow way

    def rows(self):
        with self.lock:
            return [dict(row) for _, rows in sorted(self.known.items()) for row in rows]

    def due(self, now):
        return now >= self.next

    def refresh(self, place, busy=False, now=None):
        """Asks everybody at this computer, one after another: every question starts a program."""
        now = now or time.time()
        self.next = now + (OFTEN if busy else SELDOM)
        emails, questions = set(), [((0, ""), lambda: self.codex(place)), ((2, ""), lambda: self.agy(place))]
        for file, folder in place.settings():
            email = place.owner(file)
            if email and email.lower() not in emails and (folder / ".credentials.json").is_file():
                emails.add(email.lower())
                questions.append(((1, email), lambda folder=folder, email=email: self.claude(place, folder, email)))
        with self.lock:
            self.known = {key: rows for key, rows in self.known.items() if key in dict(questions)}
        for key, ask in sorted(questions, key=lambda q: q[0]):
            try:
                rows = ask()
            except SignedOut:
                rows = []
            except (NoAnswer, OSError, ValueError, subprocess.SubprocessError):
                continue
            with self.lock:
                self.known[key] = rows
        names = [email.split("@")[0] for email in emails]
        with self.lock:
            for (kind, email), rows in self.known.items():
                for row in rows if kind == 1 else []:
                    name = email.split("@")[0]
                    row["account"] = name if names.count(name.lower()) < 2 else email
            ends = [w[2] + RENEWED for rows in self.known.values() for row in rows for w in row["windows"] if w[2] and w[2] > now]
        self.next = max(now + 60, min([self.next, *ends]))

    # ---- the programs

    def start(self, place, name, config=None):
        path = self.find(name)
        if not path:
            raise SignedOut(name)
        self.folder.mkdir(parents=True, exist_ok=True)
        _, options = place.claude([], str(self.folder), config, False)      # an environment without the variables of a chat or of a launcher
        env = {k: v for k, v in options["env"].items() if k.upper() not in FOREIGN}
        return path, {"env": env, "cwd": str(self.folder), "creationflags": 0x08000000 if WIN else 0}

    def run(self, place, name, args, config=None):
        path, options = self.start(place, name, config)
        done = subprocess.run([path, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=WAIT, **options)
        return done.stdout.decode("utf-8", "replace"), done.stderr.decode("utf-8", "replace")

    def version(self, name):
        path = self.find(name)
        if not path:
            raise SignedOut(name)
        info = os.stat(path)
        return f"{path}|{info.st_size}|{int(info.st_mtime)}"

    def spends(self, name):
        try:
            return parsed(self.guard.read_text(encoding="utf-8")).get(name) == self.version(name)
        except OSError:
            return False

    def free(self, name, answer):
        """If some version takes the question for work, it would spend the limit every time. One such answer is enough."""
        if not (number(answer.get("num_turns")) or number(answer.get("total_cost_usd"))):
            return
        try:
            told = parsed(self.guard.read_text(encoding="utf-8"))
        except OSError:
            told = {}
        self.guard.write_text(json.dumps({**told, name: self.version(name)}), encoding="utf-8")
        raise SignedOut(name)

    def claude(self, place, folder, email):
        """One start for both: whose sign-in it is and what is left."""
        with self.talk(place, "claude", CLAUDE, place.config(folder)) as (say, lines):
            def ask(name, **more):
                say({"type": "control_request", "request_id": name, "request": {"subtype": name, **more}})
                for line in lines:
                    reply = parsed(line).get("response")
                    if isinstance(reply, dict) and reply.get("request_id") == name:
                        return reply.get("response") if reply.get("subtype") == "success" else None
            started = ask("initialize")
            told = ask("get_usage", skip_behaviors=True) if isinstance(started, dict) else None
        if not isinstance(told, dict):
            return self.slow_claude(place, folder, email)
        owner = started.get("account")
        owner = owner.get("email") if isinstance(owner, dict) else None
        if not owner or str(owner).lower() != email.lower():
            raise SignedOut(email)          # never the numbers of one account under the name of another
        return self.of_account(email, of_usage(told.get("rate_limits")))

    def slow_claude(self, place, folder, email):
        if self.spends("claude"):
            raise SignedOut("claude")
        if time.time() - self.slowly.get(email, 0) < SLOWLY:
            raise NoAnswer(email)
        self.slowly[email], config = time.time(), place.config(folder)
        answer = parsed(self.run(place, "claude", SLOW, config)[0])
        self.free("claude", answer)
        windows = of_claude(str(answer.get("result") or ""), time.time())
        owner = parsed(self.run(place, "claude", ["auth", "status"], config)[0])
        if owner.get("loggedIn") is False or owner.get("email") and str(owner["email"]).lower() != email.lower():
            raise SignedOut(email)
        if not owner.get("email"):
            raise NoAnswer(email)
        return self.of_account(email, windows)

    @staticmethod
    def of_account(email, windows):
        if not windows:
            raise NoAnswer(email)
        return [{"service": "claude", "account": email.split("@")[0], "email": email, "group": None, "at": time.time(), "windows": windows}]

    def agy(self, place):
        if self.spends("agy"):
            raise SignedOut("agy")
        output, errors = self.run(place, "agy", AGY)
        answer = parsed(output)
        self.free("agy", answer)
        found, at = of_agy(answer), time.time()
        if not found:
            raise SignedOut("agy") if "sign in" in errors.lower() else NoAnswer("agy")
        return [{"service": "antigravity", "account": None, "group": group, "at": at, "windows": windows} for group, windows in found.items()]

    def codex(self, place):
        with self.talk(place, "codex", ["app-server"]) as (say, lines):
            say({"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "busy-eyebright", "version": "1"}}})
            for line in lines:
                reply = parsed(line)
                if "method" in reply or reply.get("id") not in (1, 2):
                    continue
                if "error" in reply:
                    raise SignedOut("codex") if re.search(r"auth|log ?in", str(reply["error"]), re.I) else NoAnswer("codex")
                if reply["id"] == 1:
                    say({"method": "initialized"})
                    say({"id": 2, "method": "account/rateLimits/read"})
                    continue
                windows = of_codex((reply.get("result") or {}).get("rateLimits"))
                if windows:
                    return [{"service": "codex", "account": None, "group": None, "at": time.time(), "windows": windows}]
                break
        raise NoAnswer("codex")

    @contextmanager
    def talk(self, place, name, args, config=None):
        """Questions and answers line by line with one program."""
        path, options = self.start(place, name, config)
        talk = subprocess.Popen([path, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **options)
        late = threading.Timer(WAIT, talk.kill)
        late.start()

        def say(line):
            talk.stdin.write(json.dumps(line).encode() + b"\n")
            talk.stdin.flush()
        try:
            yield say, talk.stdout
        finally:
            try:
                talk.stdin.close()          # it ends by itself then
                talk.wait(3)
            except (OSError, subprocess.TimeoutExpired):
                talk.kill()
                talk.wait()
            late.cancel()
            talk.stdout.close()
