"""What is left of the limits, asked from the programs themselves: claude, codex and agy. None of the questions reaches a model.

Every program answers for its own sign-in; the keys are never read here. An account of Claude is asked in its own folder,
and its numbers are taken only when the answer names the same e-mail as the folder. Python 3.8+, no packages.

Every question is a new start, and nothing stays open: an open claude loads megabytes from the network by itself.
Codex writes what is left into its logs, the board reads them anyway; the program itself is asked seldom.
Nobody works with a service - it is not asked: only once after the work and once after a limit renews.
What is known is also written to limits.json for other programs, so that nobody asks the same twice: docs/limits.md.
"""
import contextlib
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
# How often codex, claude and agy are asked while somebody works with them. Codex writes what is left into its logs itself, and one start of it reads 18 MB.
EVERY = (10800, 300, 900)
REST = 43200                    # nobody works: only so that the number does not get older than a day and leave the board
AGAIN, TRIES = 600, 3           # no answer: so many times more; also how often new accounts and programs are looked for
STALE = 1200                    # somebody has worked since the number was measured, and it is older than this
RENEWED = 15                    # so long after a limit renews it is asked again
WEEK, HOURS = 10080, 300        # the two windows, in minutes
# Every flag keeps the question free: no chat is kept, no tools, no settings and hooks of the person, no money to spend.
FREE = ["--no-session-persistence", "--safe-mode", "--tools", "", "--max-budget-usd", "0.0001"]
CLAUDE = ["-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", *FREE]
# /usage also tells what the limit went to, and reads all chats of the last week for it: gigabytes. Only for a version that does not know the question above.
SLOW, SLOWLY = ["-p", "/usage", "--output-format", "json", *FREE], 1800
# Nine tenths of what a start of claude sends and loads. The numbers stay fresh, unlike with CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC.
QUIET = {"DISABLE_TELEMETRY": "1", "DISABLE_ERROR_REPORTING": "1"}
AGY = ["usage", "--output-format", "json"]
# These would win over the sign-in in the folder and show the limits of somebody else.
FOREIGN = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN")
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


class NoAnswer(Exception):
    """Nothing is known this time; the last numbers stay with their time."""


class SignedOut(Exception):
    """There is nobody to have numbers."""


class Absent(SignedOut):
    """There is no such program here. To look again costs nothing."""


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
    """A program that answers line by line. It ends by itself when the board is gone: its input closes."""

    def __init__(self, path, args, options):
        self.number = 0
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

    def end(self):
        try:
            self.talk.stdin.close()
            self.talk.wait(3)
        except (OSError, subprocess.TimeoutExpired):
            stop(self.talk)
            self.talk.wait()

    def close(self):
        self.end()
        self.talk.stdout.close()


def metered():
    if not WIN:
        return False
    import ctypes as c
    from uuid import UUID

    def method(obj, index, *types):
        table = c.cast(obj, c.POINTER(c.POINTER(c.c_void_p))).contents
        return c.WINFUNCTYPE(c.c_long, c.c_void_p, *types)(table[index])

    # INetworkListManager default instance, queried for INetworkCostManager.
    ole = c.windll.ole32
    initialized = ole.CoInitializeEx(None, 0)
    manager = c.c_void_p()
    try:
        cls = UUID("dcb00c01-570f-4a9b-8d69-199fdba5723b").bytes_le
        iid = UUID("dcb00008-570f-4a9b-8d69-199fdba5723b").bytes_le
        if ole.CoCreateInstance(cls, None, 1, iid, c.byref(manager)):
            return False
        cost = c.c_ulong()
        get_cost = method(manager, 3, c.c_void_p, c.c_void_p)
        return get_cost(manager, c.byref(cost), None) == 0 and bool(cost.value & 6)
    except OSError:
        return False
    finally:
        if manager:
            method(manager, 2)(manager)
        if initialized >= 0:
            ole.CoUninitialize()


def resources(handle):
    if not WIN:
        return {}
    import ctypes as c
    kernel = c.windll.kernel32
    handle = c.c_void_p(int(handle))
    times = (c.c_ulonglong * 4)()
    io = (c.c_ulonglong * 6)()
    memory = (c.c_size_t * 12)()
    result = {}
    if kernel.GetProcessTimes(handle, *(c.byref(times, i * 8) for i in range(4))):
        result["cpu"] = (times[2] + times[3]) / 10000000
    if kernel.GetProcessIoCounters(handle, c.byref(io)):
        result.update(read=io[3], written=io[4])
    if kernel.K32GetProcessMemoryInfo(handle, c.byref(memory), c.sizeof(memory)):
        result["peak"] = memory[8 // c.sizeof(c.c_size_t)]
    return result


class Asker:
    """Keeps the last answer of every account."""

    def __init__(self, folder, find=program):
        self.folder, self.find = Path(folder), find
        self.guard = self.folder / "limits-spent.json"  # versions of programs that took the question for work
        self.lock, self.known = threading.Lock(), {}    # known: the last answers, by accounts
        self.asked, self.busy, self.failed = {}, {}, {}  # when an account was asked, when somebody last worked with it, how many times in a row it gave no answer
        self.absent, self.signed = set(), {}            # no such program; the file of a sign-in and its time at the last question
        self.main, self.looked = None, 0                # the account of a chat that does not name its own; when the accounts were looked for
        self.talking, self.session, self.over = threading.Lock(), None, False
        self.file, self.told = self.folder / "limits.json", 0
        self.published = None
        self.round, self.stats = threading.Lock(), threading.Lock()
        self.checked, self.paid = float("-inf"), False
        self.ledger = self.folder / "limits-cost.json"
        self.day, self.cost = "", {}
        try:
            saved = json.loads(self.ledger.read_text(encoding="utf-8"))
            self.day, self.cost = saved["day"], saved["cost"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        if self.file.is_file():
            self.restore()
        self.slowly = {}                                # when an account was asked in the slow way

    def restore(self):
        # Keep the measurement time when the board starts with checks disabled.
        def stamp(value):
            return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp() if value else None

        try:
            data = json.loads(self.file.read_text(encoding="utf-8"))
            if self.enabled() and data.get("watching", True):
                return
            for saved in data["services"]:
                kind = ("codex", "claude", "antigravity").index(saved["service"])
                email = saved["account"] or ""
                row = dict(service=saved["service"], account=email or None, email=email or None, group=saved["group"], at=stamp(saved["measured_utc"]),
                           windows=[[HOURS if w["name"] == "5h" else WEEK, 100 - w["left_percent"], stamp(w["resets_utc"])] for w in saved["windows"]])
                if "credits" in saved:
                    row["credits"] = saved["credits"]
                self.known.setdefault((kind, email), []).append(row)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
            pass

    def enabled(self):
        try:
            return json.loads((self.folder / "settings.json").read_text(encoding="utf-8-sig")).get("WatchLimits", True)
        except (OSError, ValueError, AttributeError):
            return True

    def reason(self):
        return "off" if not self.enabled() else "metered" if self.paid else None

    def today(self):
        day = time.strftime("%Y-%m-%d")
        if day != self.day:
            self.day, self.cost = day, {}
        return self.cost

    def heavy(self):
        return sum(row["kb"] for row in self.today().values()) > 10240

    def count(self, name, args, process):
        kb = 320 if args == SLOW else {"codex": 276, "agy": 186, "claude": 28}[name]
        with self.stats:
            row = self.today().setdefault(name, {"starts": 0, "kb": 0})
            row["starts"] += 1
            row["kb"] += kb
            for key, value in resources(process._handle if WIN else None).items():
                row[key] = max(row.get(key, 0), value) if key == "peak" else row.get(key, 0) + value

    def details(self):
        with self.stats:
            rows = {k: dict(v) for k, v in self.today().items()}
            if WIN:
                import ctypes
                rows["board"] = resources(ctypes.windll.kernel32.GetCurrentProcess())
            return {"cost": rows, "heavy": self.heavy(), "why": self.reason(), "asking": self.round.locked()}

    def rows(self):
        with self.lock:
            return [dict(row) for _, rows in sorted(self.known.items()) for row in rows]

    @staticmethod
    def time_of(file):
        try:
            return os.stat(file).st_mtime
        except OSError:
            return None

    @staticmethod
    def codex_file():
        return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex", "auth.json")

    def moved(self, key):
        """Somebody has signed in. Claude renews its file by itself, so there it matters only while nothing is known."""
        file, at = self.signed.get(key, (None, None))
        return file is not None and self.time_of(file) != at and (key[0] == 0 or not self.known.get(key))

    def heard(self, at, windows):
        """What Codex wrote into its log."""
        key = (0, "")
        with self.lock:
            row = next(iter(self.known.get(key, ())), None)
            if key not in self.asked or self.moved(key) or at <= max(self.signed[key][1] or 0, row["at"] if row else 0):
                return
            self.known[key] = [{**(row or {"service": "codex", "account": None, "group": None}), "at": at, "windows": windows}]
            self.busy[key] = max(at, self.busy.get(key, 0))

    def when(self, key, now):
        """The time to ask this account."""
        asked = self.asked.get(key)
        if asked is None or asked > now or self.moved(key):
            return now
        if key in self.absent:
            return asked + AGAIN * (4 if self.heavy() else 1)
        at = asked + (EVERY[key[0]] if self.busy.get(key, 0) > asked else REST)
        if 0 < self.failed.get(key, 0) <= TRIES:
            at = min(at, asked + AGAIN)
        # A full limit has nothing to get back.
        ends = [w[2] + RENEWED for row in self.known.get(key, ()) for w in row["windows"] if w[2] and w[1] and w[2] + RENEWED > asked]
        at = min([at, *(max(end, asked + (EVERY[0] if key[0] == 0 else 60)) for end in ends)])
        return asked + (at - asked) * (4 if self.heavy() else 1)

    def due(self, now, works=()):
        """works: pairs of a service and an account with a working chat, the account is only of Claude."""
        with self.lock:
            for service, email in works:
                email = (email or self.main or "").lower() if service == "claude" else ""
                for key in self.asked:
                    if key[0] == ("codex", "claude", "antigravity").index(service) and key[1].lower() == email:
                        self.busy[key] = now
            ready = not self.asked or not self.looked <= now < self.looked + AGAIN or any(self.when(key, now) <= now for key in self.asked)

        if ready and self.enabled() and not self.round.locked():
            if not self.checked <= now < self.checked + 60:
                self.paid, self.checked = metered(), now
            return not self.paid
        return False

    def stale(self, row, now):
        """Has it been spent since? While nobody works, the last number is still true."""
        key = ("codex", "claude", "antigravity").index(row["service"]), row.get("email") or ""
        return now - row["at"] > STALE and (bool(row.get("place")) or self.busy.get(key, 0) > row["at"])

    def refresh(self, place, now=None, due=False):
        """Asks everybody at this computer, one after another; with due only those whose time has come."""
        if not self.round.acquire(False):
            return False
        try:
            self.ask_all(place, now or time.time(), due)
            return True
        finally:
            self.round.release()

    def ask_all(self, place, now, due):
        emails, questions, files = set(), [((0, ""), lambda: self.codex(place)), ((2, ""), lambda: self.agy(place))], {(0, ""): self.codex_file()}
        self.main = None
        for file, folder in place.settings():
            email = place.owner(file)
            self.main = self.main or email
            if email and email.lower() not in emails and (folder / ".credentials.json").is_file():
                emails.add(email.lower())
                questions.append(((1, email), lambda folder=folder, email=email: self.claude(place, folder, email)))
                files[1, email] = folder / ".credentials.json"
        self.looked, keys = now, {key for key, _ in questions}
        with self.lock:
            for kept in (self.known, self.asked, self.busy, self.failed, self.signed):
                for key in set(kept) - keys:
                    del kept[key]
            questions = [q for q in questions if not due or self.when(q[0], now) <= now]
        accounts = sorted(keys)             # for the journal: an account is a number there
        for key, ask in sorted(questions, key=lambda q: q[0]):
            if due and self.reason():
                break
            service, rows = ("codex", "claude", "antigravity")[key[0]], None
            before = self.time_of(files[key]) if key in files else None
            self.absent.discard(key)
            try:
                with journal.asked("limits", often=True, service=service, account=accounts.index(key)):
                    with self.stats:
                        before_count = sum(r["starts"] for r in self.today().values())
                    try:
                        rows = ask()
                    finally:
                        with self.stats:
                            if sum(r["starts"] for r in self.today().values()) != before_count:
                                self.folder.mkdir(parents=True, exist_ok=True)
                                temp = self.ledger.with_suffix(".tmp")
                                temp.write_text(json.dumps(dict(day=self.day, cost=self.cost)), encoding="utf-8")
                                os.replace(temp, self.ledger)
            except SignedOut as error:
                rows = []
                if isinstance(error, Absent):
                    self.absent.add(key)
            except (NoAnswer, OSError, ValueError, subprocess.SubprocessError):
                pass
            with self.lock:
                self.asked[key], self.failed[key] = now, 0 if rows is not None else self.failed.get(key, 0) + 1
                if key in files:            # claude may have renewed its file while it answered
                    self.signed[key] = files[key], before if key[0] == 0 else self.time_of(files[key])
                if rows is not None:
                    self.known[key] = rows
        names = [email.split("@")[0] for email in emails]
        with self.lock:
            for (kind, email), rows in self.known.items():
                for row in rows if kind == 1 else []:
                    name = email.split("@")[0]
                    row["account"] = name if names.count(name.lower()) < 2 else email
        self.tell(now)

    def tell(self, now=None):
        """For the programs beside: the numbers, and by written_utc also that the board is alive."""
        now = now or time.time()
        utc = lambda at: at and datetime.fromtimestamp(at, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        rows = [{"service": r["service"], "account": r["email"] if r["service"] == "claude" else None, "group": r["group"], "measured_utc": utc(r["at"]),
                 "windows": [{"name": "5h" if m == HOURS else "week", "left_percent": round(100 - used, 1), "resets_utc": utc(at)} for m, used, at in r["windows"]],
                 **({"credits": r["credits"]} if r.get("credits") else {})} for r in self.rows()]
        why = self.reason()
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            new = self.file.with_suffix(".tmp")
            new.write_text(json.dumps({"format": 1, "watching": not why, "why": why, "written_utc": utc(now), "services": rows}, ensure_ascii=False), encoding="utf-8")
            os.replace(new, self.file)
            self.told, self.published = now, why
        except OSError:
            pass                            # somebody reads it just now: the next minute will do

    @contextlib.contextmanager
    def talk(self, place, name, args, config=None):
        """A program for one question: it is closed at once after it."""
        path, options = self.start(place, name, config)
        with self.talking:
            if self.over:
                raise NoAnswer(name)
            session = self.session = Session(path, args, options)
        try:
            yield session
        finally:
            self.session = None
            session.close()
            self.count(name, args, session.talk)

    def close(self):
        """The board is leaving: the program that is just being asked goes too, and nothing is started any more."""
        with self.talking:
            self.over, session = True, self.session
        if session:
            session.end()

    # ---- the programs

    def start(self, place, name, config=None):
        path = self.find(name)
        if not path:
            raise Absent(name)
        self.folder.mkdir(parents=True, exist_ok=True)
        _, options = place.claude([], str(self.folder), config, False)      # an environment without the variables of a chat or of a launcher
        env = {k: v for k, v in options["env"].items() if k.upper() not in FOREIGN}
        if name == "claude":
            env.update(QUIET)
        return path, {"env": env, "cwd": str(self.folder), "creationflags": 0x08000000 if WIN else 0}

    def run(self, place, name, args, config=None):
        path, options = self.start(place, name, config)
        with subprocess.Popen([path, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **options) as process:
            try:
                out, errors = process.communicate(timeout=WAIT)
            except BaseException:
                stop(process)
                process.wait()
                raise
            finally:
                self.count(name, args, process)
        return out.decode("utf-8", "replace"), errors.decode("utf-8", "replace")

    def version(self, name):
        path = self.find(name)
        if not path:
            raise Absent(name)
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
        """Whose sign-in it is and what is left."""
        with self.talk(place, "claude", CLAUDE, place.config(folder)) as session:
            def ask(name, **more):
                session.number += 1
                number = str(session.number)

                def answered(reply):
                    reply = reply.get("response")
                    if isinstance(reply, dict) and reply.get("request_id") == number:
                        return (reply.get("response") if reply.get("subtype") == "success" else None) or {}
                return session.ask({"type": "control_request", "request_id": number, "request": {"subtype": name, **more}}, answered)
            owner = ask("initialize").get("account")
            owner, told = owner.get("email") if isinstance(owner, dict) else None, ask("get_usage", skip_behaviors=True)
        if "rate_limits" not in told:
            return self.slow_claude(place, folder, email)
        if not owner or str(owner).lower() != email.lower():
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

    def codex(self, place):
        with self.talk(place, "codex", ["app-server"]) as session:
            def ask(method, **more):
                session.number += 1
                number = session.number
                reply = session.ask({"id": number, "method": method, **more}, lambda r: r if r.get("id") == number and "method" not in r else None)
                if "error" in reply:
                    raise SignedOut("codex") if re.search(r"auth|log ?in", str(reply["error"]), re.I) else NoAnswer("codex")
                return reply.get("result") or {}
            ask("initialize", params={"clientInfo": {"name": "busy-eyebright", "version": "1"}})
            session.say({"method": "initialized"})
            limits = ask("account/rateLimits/read").get("rateLimits")
        windows = of_codex(limits)
        if not windows:
            raise NoAnswer("codex")
        return [{"service": "codex", "account": None, "group": None, "at": time.time(), "windows": windows, "credits": credits(limits)}]
