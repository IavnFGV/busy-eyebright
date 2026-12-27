"""What is left of the limits, asked from the programs themselves: claude, codex and agy. None of the questions reaches a model.

Every program answers for its own sign-in; the keys are never read here. An account of Claude is asked in its own folder,
and its numbers are taken only when the answer names the same e-mail as the folder. Python 3.8+, no packages.

Claude and Codex stay open and are asked again and again: almost everything they read, they read at the start.
What is known is also written to limits.json for other programs, so that nobody asks the same twice: docs/limits.md.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import journal

WIN = os.name == "nt"
WAIT = 40                       # seconds for one program
OFTEN, SELDOM = 60, 600         # while the service works, and when it does not
AGY_OFTEN = 300                 # it cannot stay open: every question starts it anew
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


def credits(limits):
    """What was bought besides the plan; it comes as a text."""
    found = limits.get("credits")
    try:
        return None if not isinstance(found, dict) or found.get("unlimited") is True else max(0.0, float(found.get("balance") or 0)) or None
    except (TypeError, ValueError):
        return None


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


def stop(process):
    """With everything it has started: codex from npm is a wrapper, and what is inside it would keep the answer open for ever."""
    if WIN and process.poll() is None:
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], stdin=subprocess.DEVNULL, capture_output=True, timeout=10, creationflags=0x08000000)
        except (OSError, subprocess.SubprocessError):
            pass
    process.kill()


class Session:
    """A program that stays open and answers line by line. It ends by itself when the board is gone: its input closes."""

    def __init__(self, path, args, options, stamp):
        self.stamp, self.number, self.owner = stamp, 0, None
        self.talk = subprocess.Popen([path, *args], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **options)

    def say(self, line):
        self.talk.stdin.write(json.dumps(line).encode() + b"\n")
        self.talk.stdin.flush()

    def ask(self, line, answered):
        """The first answer that fits. A program that is silent is stopped."""
        late = threading.Timer(WAIT, lambda: stop(self.talk))
        late.start()
        try:
            self.say(line)
            for reply in self.talk.stdout:
                reply = answered(parsed(reply))
                if reply is not None:
                    return reply
            raise NoAnswer("ended")
        finally:
            late.cancel()

    def close(self):
        try:
            self.talk.stdin.close()
            self.talk.wait(3)
        except (OSError, subprocess.TimeoutExpired):
            stop(self.talk)
            self.talk.wait()
        self.talk.stdout.close()


class Asker:
    """Keeps the last answer of every account."""

    def __init__(self, folder, find=program):
        self.folder, self.find = Path(folder), find
        self.guard = self.folder / "limits-spent.json"  # versions of programs that took the question for work
        self.lock, self.known, self.next = threading.Lock(), {}, {}     # next: when to ask, by accounts
        self.sessions, self.talking, self.over = {}, threading.Lock(), False
        self.file, self.told = self.folder / "limits.json", 0
        self.slowly = {}                                # when an account was asked in the slow way

    def rows(self):
        with self.lock:
            return [dict(row) for _, rows in sorted(self.known.items()) for row in rows]

    @staticmethod
    def step(key, works):
        service, often = (("codex", OFTEN), ("claude", OFTEN), ("antigravity", AGY_OFTEN))[key[0]]
        return often if service in works else SELDOM

    def due(self, now, works=()):
        """Also when a service has begun to work: it does not wait for its seldom time."""
        return not self.next or any(at <= now or at > now + self.step(key, works) for key, at in self.next.items())

    def refresh(self, place, works=(), now=None, due=False):
        """Asks everybody at this computer, one after another; with due only those whose time has come. works: services with a working chat."""
        now = now or time.time()
        emails, questions = set(), [((0, ""), lambda: self.codex(place, "codex" in works)), ((2, ""), lambda: self.agy(place))]
        for file, folder in place.settings():
            email = place.owner(file)
            if email and email.lower() not in emails and (folder / ".credentials.json").is_file():
                emails.add(email.lower())
                questions.append(((1, email), lambda folder=folder, email=email: self.claude(place, folder, email)))
        self.next = {key: self.next.get(key, now) for key, _ in questions}
        questions = [q for q in questions if not due or not now < self.next[q[0]] <= now + self.step(q[0], works)]
        for key in set(self.sessions) - set(self.next):
            self.leave(key)
        with self.lock:
            self.known = {key: rows for key, rows in self.known.items() if key in self.next}
        accounts = sorted(self.next)        # for the journal: an account is a number there
        for key, ask in sorted(questions, key=lambda q: q[0]):
            try:
                with journal.asked("limits", often=True, service=("codex", "claude", "antigravity")[key[0]], account=accounts.index(key)):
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
            for key, _ in questions:
                ends = [w[2] + RENEWED for row in self.known.get(key, ()) for w in row["windows"] if w[2] and w[2] > now]
                self.next[key] = max(now + 60, min([now + self.step(key, works), *ends]))
        self.tell(now)

    def tell(self, now=None):
        """For the programs beside: the numbers, and by written_utc also that the board is alive."""
        now = now or time.time()
        utc = lambda at: at and datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows = [{"service": r["service"], "account": r["email"] if r["service"] == "claude" else None, "group": r["group"], "measured_utc": utc(r["at"]),
                 "windows": [{"name": "5h" if m == HOURS else "week", "left_percent": round(100 - used, 1), "resets_utc": utc(at)} for m, used, at in r["windows"]],
                 **({"credits": r["credits"]} if r.get("credits") else {})} for r in self.rows()]
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            new = self.file.with_suffix(".tmp")
            new.write_text(json.dumps({"format": 1, "written_utc": utc(now), "services": rows}, ensure_ascii=False), encoding="utf-8")
            os.replace(new, self.file)
            self.told = now
        except OSError:
            pass                            # somebody reads it just now: the next minute will do

    # ---- the programs that stay open

    def session(self, key, place, name, args, signs, config=None):
        """The open one, or a new one: it has fallen, was updated, or somebody else has signed in."""
        try:
            stamp = self.version(name), os.stat(signs).st_mtime
        except OSError:
            stamp = self.version(name), None
        with self.talking:
            known = self.sessions.get(key)
            if known and known.stamp == stamp and known.talk.poll() is None:
                return known, False
            if known:
                self.sessions.pop(key).close()
            if self.over:
                raise NoAnswer(name)
            path, options = self.start(place, name, config)
            self.sessions[key] = Session(path, args, options, stamp)
            return self.sessions[key], True

    def leave(self, key):
        with self.talking:
            if key in self.sessions:
                self.sessions.pop(key).close()

    def close(self):
        self.over = True
        for key in list(self.sessions):
            self.leave(key)

    def held(self, key, question, *how):
        """Asks the open program. If it has fallen since the last time, a new one is asked at once."""
        for again in (True, False):
            session, new = self.session(key, *how)
            try:
                return question(session, new)
            except (NoAnswer, OSError, ValueError):
                self.leave(key)
                if new or not again:
                    raise
            except BaseException:
                self.leave(key)
                raise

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
        with subprocess.Popen([path, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options) as process:
            try:
                out, errors = process.communicate(timeout=WAIT)
            except BaseException:
                stop(process)
                raise
        return out.decode("utf-8", "replace"), errors.decode("utf-8", "replace")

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
        """Whose sign-in it is and what is left. The program stays open for the next time."""
        def question(session, new):
            def ask(name, **more):
                session.number += 1
                number = str(session.number)

                def answered(reply):
                    reply = reply.get("response")
                    if isinstance(reply, dict) and reply.get("request_id") == number:
                        return (reply.get("response") if reply.get("subtype") == "success" else None) or {}
                return session.ask({"type": "control_request", "request_id": number, "request": {"subtype": name, **more}}, answered)
            if new:
                owner = ask("initialize").get("account")
                session.owner = owner.get("email") if isinstance(owner, dict) else None
            return session.owner, ask("get_usage", skip_behaviors=True)
        owner, told = self.held((1, email), question, place, "claude", CLAUDE, folder / ".credentials.json", place.config(folder))
        if "rate_limits" not in told:
            self.leave((1, email))
            return self.slow_claude(place, folder, email)
        if not owner or str(owner).lower() != email.lower():
            self.leave((1, email))
            raise SignedOut(email)          # never the numbers of one account under the name of another
        return self.of_account(email, of_usage(told["rate_limits"]))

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

    def codex(self, place, works=False):
        """It stays open only while it works: an open program cannot be updated by npm."""
        def question(session, new):
            def ask(method, **more):
                session.number += 1
                number = session.number
                reply = session.ask({"id": number, "method": method, **more}, lambda r: r if r.get("id") == number and "method" not in r else None)
                if "error" in reply:
                    raise SignedOut("codex") if re.search(r"auth|log ?in", str(reply["error"]), re.I) else NoAnswer("codex")
                return reply.get("result") or {}
            if new:
                ask("initialize", params={"clientInfo": {"name": "busy-eyebright", "version": "1"}})
                session.say({"method": "initialized"})
            return ask("account/rateLimits/read").get("rateLimits")
        home = os.environ.get("CODEX_HOME") or Path.home() / ".codex"
        try:
            limits = self.held((0, ""), question, place, "codex", ["app-server"], Path(home, "auth.json"))
        finally:
            if not works:
                self.leave((0, ""))
        windows = of_codex(limits)
        if not windows:
            raise NoAnswer("codex")
        return [{"service": "codex", "account": None, "group": None, "at": time.time(), "windows": windows, "credits": credits(limits)}]
