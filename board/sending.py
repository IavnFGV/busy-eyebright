"""An answer to a chat right from the board, with files. Each agent and each state of a chat has its own way, and where there is no sure one the answer is a refusal.

Claude Code: a closed chat is woken by `claude --bg --resume`, one in the background is typed into through a hidden console. Codex: an open chat has a queue,
a closed one goes on by `codex exec resume`, an architect that another program holds without its tools by `codex exec fork`. Antigravity: only a closed chat, by `agy --print`. "Came" is said only when the message is in the log of the chat.
The words of the person never stand on a command line. How it was found out: issue #25. Python 3.8+, no packages.
"""
import codecs
import contextlib
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import unicodedata
import uuid
from pathlib import Path

import feed
import keeping
import starting
import texts

WIN = os.name == "nt"
HIDDEN = 0x08000000 if WIN else 0
LONGEST = 20_000        # letters of an answer
TYPED = 8_000           # of one that is typed into a console: longer ones were not tried
FILE, FILES = 30_000_000, 10
UNSENT, SENT = 86400, 30 * 86400        # how long files are kept: a chat may come back to one it has got
LEAVES = 60             # seconds a program has to leave after its answer
PIECE = 400             # letters pasted at once: Claude folds a long paste into a note about it
COLS, ROWS = 140, 45
BEGIN, END = "\x1b[200~", "\x1b[201~"
PICTURES = ((b"\x89PNG\r\n", ".png"), (b"\xff\xd8\xff", ".jpg"), (b"GIF8", ".gif"))
OFFICE = (".docx", ".xlsx", ".pptx")
CODE = re.compile(r"\x1b\[([<=>?]?)([\d;:]*)[ -/]*([@-~])|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[()].|\x1b.|([\x00-\x1f])|([^\x00-\x1f]+)", re.S)


def clean(text):
    """Only what a person can type: an escape code inside would end the paste, and the rest would be read as keys."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cs")).strip()


def harmless(text):
    """An exclamation mark at the beginning runs a command of the shell and a slash one of the agent; here both are only words."""
    while text and (text[0].isspace() or unicodedata.category(text[0]) == "Cf"):
        text = text[1:]
    return " " + text if text[:1] == "!" else ". " + text if text[:1] == "/" else text


def squeezed(text):
    return " ".join(str(text or "").split())


NEW = re.compile(r'"(?:thread_id|conversation_id)":\s*"([0-9a-f-]{36})"')        # Codex and Antigravity name a new chat so


def tidy(name):
    """The name of a file without anything that means something to a disk, a shell or a chat."""
    name = "".join("_" if c in '<>:"/\\|?*`$%' or unicodedata.category(c)[0] == "C" else c for c in re.split(r"[\\/]", str(name))[-1])
    name = " ".join(name.split()).strip(". ")
    stem, dot, end = name.rpartition(".")
    if not dot or len(end) > 10:
        stem, dot, end = name, "", ""
    stem = stem.strip(". ")[:80] or "file"
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", stem, re.I):
        stem = "_" + stem
    return stem + dot + end


def kind(file):
    """picture, text, pdf or office by what is inside; None for what a chat cannot read."""
    with open(file, "rb") as body:
        head = body.read(65536)
    if any(head.startswith(sign) for sign, _ in PICTURES) or head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "picture"
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"PK\3\4"):
        return "office" if Path(file).suffix.lower() in OFFICE else None
    if head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "text"
    return None if any(c < 32 and c not in b"\t\n\r\f\x1b" for c in head) else "text"


class Files:
    """What the person has attached, in the folder of the board. The page knows only a number, never a path."""

    def __init__(self, folder, held=lambda: ()):
        """held: the numbers that tasks still waiting for their start need."""
        self.folder, self.held = Path(folder) / feed.ATTACHED, held

    def put(self, name, body, size):
        """body(n) gives the next bytes. Kept in pieces: the memory does not hold a whole file."""
        if not size:
            raise texts.Refusal("board.file_empty")
        if size > FILE:
            raise texts.Refusal("board.file_big")
        self.sweep()
        key = secrets.token_hex(16)
        home = self.folder / key
        home.mkdir(parents=True)
        try:
            with open(home / tidy(name), "wb") as out:
                while size:
                    piece = body(min(size, 65536))
                    if not piece:
                        raise ValueError("the file has not come whole")
                    out.write(piece)
                    size -= len(piece)
        except BaseException:
            shutil.rmtree(home, ignore_errors=True)
            raise
        return key

    def get(self, key):
        """The file by its number, and nothing outside the folder."""
        if not isinstance(key, str) or not re.fullmatch(r"[0-9a-f]{32}", key):
            raise ValueError("wrong request")
        try:
            return next(f for f in (self.folder / key).iterdir() if f.is_file())
        except (OSError, StopIteration):
            raise texts.Refusal("board.file_gone") from None

    def sent(self, files):
        for file in files:
            (self.folder / (file.parent.name + ".sent")).touch()

    def sweep(self, now=None):
        now, held = now or time.time(), set(self.held())
        try:
            homes = [h for h in self.folder.iterdir() if re.fullmatch(r"[0-9a-f]{32}", h.name) and h.name not in held]
        except OSError:
            return
        for home in homes:
            mark = self.folder / (home.name + ".sent")
            try:
                if now - (mark.stat().st_mtime if mark.exists() else home.stat().st_mtime) > (SENT if mark.exists() else UNSENT):
                    shutil.rmtree(home, ignore_errors=True)
                    if mark.exists() and not home.exists():
                        mark.unlink()
            except OSError:
                continue


def pieces(text):
    """The keys that type a text: every line is pasted, the break between them is Ctrl+J, not Enter."""
    found = []
    for number, line in enumerate(text.split("\n")):
        if number:
            found.append("\n")
        found += [BEGIN + line[i:i + PIECE] + END for i in range(0, len(line), PIECE)]
    return found


def picture(data, cols=COLS, rows=ROWS):
    """What stands on the screen after these bytes: rows of (letter, whether it is a pale hint)."""
    empty = (" ", False)
    cells, x, y, pale = [[empty] * cols for _ in range(rows)], 0, 0, False

    def down():
        nonlocal y
        if y == rows - 1:
            cells.append([empty] * cols)
            del cells[0]
        else:
            y += 1
    for code in CODE.finditer(data):
        private, given, final, control, words = code.groups()
        if words:
            for c in words:
                wide = 2 if unicodedata.east_asian_width(c) in "WF" else 1
                if unicodedata.combining(c) or unicodedata.category(c) == "Cf":
                    continue
                if x + wide > cols:
                    x = 0
                    down()
                cells[y][x] = (c, pale)
                if wide == 2:
                    cells[y][x + 1] = ("", pale)
                x += wide
        elif control:
            if control == "\r":
                x = 0
            elif control == "\n":
                down()
            elif control == "\b":
                x = max(0, x - 1)
        elif final and not private:
            n = [int(p) if p else 0 for p in re.split("[;:]", given)]
            step = max(1, n[0])
            if final in "Hf":
                y, x = min(rows, step) - 1, min(cols, max(1, n[1] if len(n) > 1 else 1)) - 1
            elif final == "A":
                y = max(0, y - step)
            elif final == "B":
                y = min(rows - 1, y + step)
            elif final == "C":
                x = min(cols - 1, x + step)
            elif final == "D":
                x = max(0, x - step)
            elif final == "G":
                x = min(cols, step) - 1
            elif final == "d":
                y = min(rows, step) - 1
            elif final == "X":
                cells[y][x:x + step] = [empty] * len(cells[y][x:x + step])
            elif final in "KJ":
                left, right = (0 if n[0] else x), (min(x + 1, cols) if n[0] == 1 else cols)
                cells[y][left:right] = [empty] * (right - left)
                if final == "J":
                    for line in (range(y + 1, rows) if n[0] == 0 else range(y) if n[0] == 1 else range(rows)):
                        cells[line] = [empty] * cols
            elif final == "m":
                if n[:2] == [38, 2] and len(n) >= 5:
                    pale = n[2] == n[3] == n[4] < 200
                elif n[0] == 2:
                    pale = True
                elif n[0] in (0, 22, 39):
                    pale = False
    return cells


def words(row, pale=True):
    return "".join(c for c, faint in row if pale or not faint).replace("\xa0", " ").rstrip()


def box(cells, pale=False):
    """What is typed in the line of Claude Code, None when the line is not there. A pale hint is not typed by anybody."""
    rows = [words(row) for row in cells]
    for i in range(len(rows) - 1, 0, -1):
        if rows[i].startswith("❯") and rows[i - 1].startswith("──"):
            end = next((j for j in range(i + 1, len(rows)) if rows[j].startswith("──")), None)
            if end:
                return "\n".join([words(cells[i][1:], pale), *(words(cells[j], pale) for j in range(i + 1, end))]).strip()
            return None
        if re.match("─+ ↑ \\d+ more ─", rows[i - 1]) and not rows[i].startswith("──"):         # a long text: only its end is seen, without the sign of its beginning
            end = next((j for j in range(i, len(rows)) if rows[j].startswith("──")), None)
            return "\n".join(words(cells[j], pale) for j in range(i, end)).strip() if end else None
    return None


def choice(cells):
    """The question of Claude Code: free when its own answer is not begun, else what is typed there. None when there is no question, or more than one."""
    rows = [words(row) for row in cells]
    keys = next((row for row in rows if "esc to cancel" in row and "enter to" in row), "to switch")
    if "to switch" in keys:         # several questions at once: Enter would answer only the first
        return None
    if any(re.match(r"\s*(❯\s*)?\d+\. Type something", row) for row in rows):
        return ""
    at = next((i for i, row in enumerate(rows) if re.match(r"\s*❯\s*\d+\. ", row)), None)
    return "\n".join(rows[at:]) if at is not None and any("enter to submit" in row for row in rows) else None


def letters(text):
    return "".join(c for c in text if c.isalnum())


def programs():
    """The command lines of what runs on this computer, as far as this user may see them. Asking PowerShell takes three seconds."""
    import ctypes
    from ctypes import wintypes as w
    kernel, inner = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
    kernel.K32EnumProcesses.argtypes = [ctypes.c_void_p, w.DWORD, ctypes.c_void_p]
    kernel.OpenProcess.argtypes, kernel.OpenProcess.restype, kernel.CloseHandle.argtypes = [w.DWORD, w.BOOL, w.DWORD], w.HANDLE, [w.HANDLE]
    inner.NtQueryInformationProcess.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.ULONG, ctypes.c_void_p]
    numbers, size, found = (w.DWORD * 16384)(), w.DWORD(), []
    if not kernel.K32EnumProcesses(numbers, ctypes.sizeof(numbers), ctypes.byref(size)):
        raise ctypes.WinError()
    for number in numbers[:size.value // 4]:
        process = kernel.OpenProcess(0x1000, False, number)
        if process:
            body = ctypes.create_string_buffer(70000)       # a UNICODE_STRING, and its letters after it
            if not inner.NtQueryInformationProcess(process, 60, body, len(body), None):
                line = w.USHORT.from_buffer(body).value
                at = ctypes.c_void_p.from_buffer(body, ctypes.sizeof(ctypes.c_void_p)).value
                if line and at:
                    found.append(ctypes.string_at(at, line).decode("utf-16-le", "replace"))
            kernel.CloseHandle(process)
    return "\n".join(found)


class Console:
    """A program in a console without a window. Only Windows."""

    def __init__(self, args, env, cwd=None):
        import ctypes
        from ctypes import wintypes as w
        self.c, self.k = ctypes, ctypes.WinDLL("kernel32", use_last_error=True)
        k, pointer, size = self.k, ctypes.c_void_p, ctypes.c_size_t

        class Startup(ctypes.Structure):
            _fields_ = [("cb", w.DWORD), ("a", pointer * 3), ("numbers", w.DWORD * 7), ("flags", w.DWORD), ("show", w.WORD), ("more", w.WORD), ("b", pointer),
                        ("handles", w.HANDLE * 3), ("attributes", pointer)]

        class Process(ctypes.Structure):
            _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]
        k.CreatePseudoConsole.argtypes = [w.DWORD, w.HANDLE, w.HANDLE, w.DWORD, pointer]
        k.CreatePseudoConsole.restype = ctypes.c_long
        k.ClosePseudoConsole.argtypes, k.ClosePseudoConsole.restype = [pointer], None
        k.InitializeProcThreadAttributeList.argtypes = [pointer, w.DWORD, w.DWORD, pointer]
        k.UpdateProcThreadAttribute.argtypes = [pointer, w.DWORD, size, pointer, size, pointer, pointer]
        k.CreateProcessW.argtypes = [w.LPCWSTR, w.LPWSTR, pointer, pointer, w.BOOL, w.DWORD, pointer, w.LPCWSTR, pointer, pointer]
        k.CreatePipe.argtypes = [pointer, pointer, pointer, w.DWORD]
        k.ReadFile.argtypes = k.WriteFile.argtypes = [w.HANDLE, pointer, w.DWORD, pointer, pointer]
        k.CloseHandle.argtypes, k.WaitForSingleObject.argtypes, k.TerminateProcess.argtypes = [w.HANDLE], [w.HANDLE, w.DWORD], [w.HANDLE, w.UINT]
        ref = ctypes.byref
        theirs, self.keys, self.shown, screen = (w.HANDLE() for _ in range(4))
        self.console, self.process, self.out, self.last, self.lock = pointer(), Process(), b"", time.time(), threading.Lock()
        if not k.CreatePipe(ref(theirs), ref(self.keys), None, 0) or not k.CreatePipe(ref(self.shown), ref(screen), None, 0):
            raise ctypes.WinError(ctypes.get_last_error())
        failed = k.CreatePseudoConsole(COLS | ROWS << 16, theirs, screen, 0, ref(self.console))
        k.CloseHandle(theirs)
        k.CloseHandle(screen)
        if failed:
            raise OSError(f"CreatePseudoConsole: {failed & 0xffffffff:#x}")
        need = size()
        k.InitializeProcThreadAttributeList(None, 1, 0, ref(need))
        self.attributes = ctypes.create_string_buffer(need.value)
        start = Startup()
        start.cb, start.flags, start.attributes = ctypes.sizeof(Startup), 0x100, ctypes.addressof(self.attributes)
        block = ctypes.create_unicode_buffer("".join(f"{a}={b}\0" for a, b in sorted(env.items(), key=lambda x: x[0].upper())) + "\0")
        done = (k.InitializeProcThreadAttributeList(self.attributes, 1, 0, ref(need))
                and k.UpdateProcThreadAttribute(self.attributes, 0, 0x20016, self.console, ctypes.sizeof(pointer), None, None)
                and k.CreateProcessW(None, ctypes.create_unicode_buffer(subprocess.list2cmdline(args)), None, None, False, 0x80400, block, cwd, ref(start), ref(self.process)))
        error = ctypes.get_last_error()
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()
        if not done:
            self.close()
            raise ctypes.WinError(error)

    def read(self):
        body, n = self.c.create_string_buffer(65536), self.c.c_ulong()
        while self.k.ReadFile(self.shown, body, 65536, self.c.byref(n), None) and n.value:
            with self.lock:
                self.out, self.last = self.out + body.raw[:n.value], time.time()

    def type(self, text):
        body, n = text.encode("utf-8"), self.c.c_ulong()
        while body:
            if not self.k.WriteFile(self.keys, body, len(body), self.c.byref(n), None):
                raise self.c.WinError(self.c.get_last_error())
            body = body[n.value:]

    def screen(self):
        with self.lock:
            out = self.out
        return picture(out.decode("utf-8", "replace"))

    def close(self):
        """The program sees its console gone and leaves; the chat behind it goes on."""
        self.k.ClosePseudoConsole(self.console)
        self.k.CloseHandle(self.keys)
        if self.process.process:
            if self.k.WaitForSingleObject(self.process.process, 3000):
                self.k.TerminateProcess(self.process.process, 1)
            self.k.CloseHandle(self.process.process)
            self.k.CloseHandle(self.process.thread)
        self.reader.join(3)
        if not self.reader.is_alive():
            self.k.CloseHandle(self.shown)


class Server:
    """`codex app-server`: questions and answers, a line of JSON each."""

    def __init__(self, popen, start, options):
        self.process = popen(start, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=HIDDEN, **options)
        self.said, self.number = queue.Queue(), 0
        threading.Thread(target=self.read, daemon=True).start()
        try:
            self.ask("initialize", clientInfo={"name": "busy-eyebright", "title": None, "version": "1"}, capabilities={"experimentalApi": True})
            self.tell({"method": "initialized"})
        except BaseException:
            self.close()
            raise

    def read(self):
        for line in self.process.stdout:
            try:
                self.said.put(json.loads(line))
            except ValueError:
                continue
        self.said.put(None)

    def tell(self, what):
        self.process.stdin.write((json.dumps(what) + "\n").encode())
        self.process.stdin.flush()

    def ask(self, method, **given):
        self.number += 1
        self.tell({"id": self.number, "method": method, "params": given})
        end = time.time() + 60          # the shell of a Linux may take twenty seconds to begin
        while True:
            try:
                told = self.said.get(timeout=max(0.01, end - time.time()))
            except queue.Empty:
                raise subprocess.TimeoutExpired("codex", 60) from None
            if told is None:
                raise OSError("codex app-server")
            if told.get("id") == self.number and "method" not in told:
                if "error" in told:
                    raise texts.Refusal("board.not_sent", error=squeezed(told["error"].get("message"))[:300])
                return told.get("result") or {}

    def close(self):
        try:
            self.process.stdin.close()
            self.process.wait(10)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()


HEARD = re.compile(r"Stop hook blocking error from command \"[^\"]*\": (.*?)\s*</system-reminder>", re.S)


def told(row, agent):
    """What the person says in a line of a log, every wording of it. A letter that came by the ear of a chat stands there as the word of its hook."""
    if agent == "codex":
        p = row.get("payload") or {}
        item = p if p.get("type") == "message" and p.get("role") == "user" else p.get("item") if (p.get("item") or {}).get("type") == "UserMessage" else {}
        content = item.get("content")
    elif agent == "antigravity":
        text = str(row.get("content") or "") if row.get("type") == "USER_INPUT" else ""
        found = re.search(r"<USER_REQUEST>(.*?)</USER_REQUEST>", text, re.S)
        return [found[1] if found else text]
    elif row.get("type") == "queue-operation" and row.get("operation") == "enqueue":
        content = row.get("content")
    elif row.get("type") == "user":
        content, result = (row.get("message") or {}).get("content"), row.get("toolUseResult")
        if isinstance(result, dict) and isinstance(result.get("answers"), dict):
            return list(result["answers"].values())
    else:
        return []
    if isinstance(content, str):
        heard = HEARD.search(content)
        return [content, heard[1]] if heard else [content]
    parts = [x.get("text") or "" for x in content or [] if isinstance(x, dict)]
    return ["\n".join(parts), *parts]


class Log:
    """What comes into the log of a chat from now on."""

    def __init__(self, find, agent):
        self.find, self.agent = find, agent
        self.path = find()
        self.at = os.path.getsize(self.path) if self.path else 0

    def has(self, text):
        self.path = self.path or self.find()
        if not self.path:
            return False
        text = squeezed(text)
        try:
            with open(self.path, "rb") as file:
                file.seek(self.at)
                for line in file:
                    try:
                        if line.endswith(b"\n") and any(squeezed(said) == text for said in told(json.loads(line), self.agent)):
                            return True
                    except (ValueError, TypeError, AttributeError):
                        continue
        except OSError:
            pass
        return False

    def wait(self, text, long, process=None):
        """Whether the text has come; the end of the process ends the waiting."""
        end = time.time() + long
        while True:
            over = process is not None and process.poll() is not None
            if self.has(text):
                return True
            if over or time.time() > end:
                return False
            time.sleep(0.25)


def readable(files):
    """What is inside every file, or a refusal: a chat must not begin with what it cannot read."""
    kinds = {}
    for file in files:
        kinds[file] = kind(file)
        if not kinds[file]:
            raise texts.Refusal("board.file_kind", name=file.name)
    return kinds


def signed(agent, text, paths):
    """The words of the person and under them the files, as each agent takes them."""
    return "\n".join([*([text] if text else []), *(f'{"@" if agent == "claude" else ""}"{path}"' for path in paths)])


def born(pid):
    """When a program of Windows has started, None when it is over. A number is given to other programs later, this tells them apart."""
    import ctypes
    if not hasattr(ctypes, "windll"):
        return None
    kernel = ctypes.windll.kernel32
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = ctypes.c_void_p(kernel.OpenProcess(0x1000, False, int(pid)))
    if not handle.value:
        return None
    try:
        code, times = ctypes.c_ulong(), (ctypes.c_ulonglong * 4)()
        if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value != 259 or not kernel.GetProcessTimes(handle, *(ctypes.byref(times, i * 8) for i in range(4))):
            return None
        return times[0]
    finally:
        kernel.CloseHandle(handle)


def since(at):
    """What born() says as usual seconds: Windows counts from the year 1601."""
    return at / 1e7 - 11644473600


class Left:
    """A program that was started before the board itself was started anew."""

    def __init__(self, pid, at):
        self.pid, self.at = pid, at
        self.since = since(at)

    def poll(self):
        return None if born(self.pid) == self.at else 0

    def wait(self, timeout):
        end = time.time() + timeout
        while self.poll() is None and time.time() < end:
            time.sleep(0.1)


class Sender:
    def __init__(self, board, folder, held=lambda: ()):
        self.board, self.files, self.console, self.programs = board, Files(folder, held), Console, programs
        self.lock, self.busy = threading.Lock(), set()          # chats that are being written to
        self.letters = {}       # by the key of the press: a second press gets the end of the first one
        self.store = Path(folder) / "board-answers.json"
        # Programs that a chat answers in: a second one beside would split it. They outlive the board.
        self.ended = {}         # when the person or an architect has stopped such a program
        self.running = {k: Left(*x) for k, x in keeping.read(self.store, dict).items() if isinstance(x, list) and len(x) == 2} if WIN else {}

    def finished(self, session, turned, last, now):
        """A program of Codex may stay after its answer for ever, and the chat would look at work. turned, last: when its last turn has begun and when it was over."""
        process = self.running.get(session)
        started = getattr(process, "since", None)
        if started and turned > started - 2 and now - last > LEAVES and self.answers(session):
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                self.kill(process)

    def runs(self, session, process):
        at = WIN and process.poll() is None and born(process.pid)
        process.since = since(at) if at else time.time()
        with self.lock:
            self.running[session] = process
            if WIN:
                alive = {k: [p.pid, born(p.pid)] for k, p in self.running.items() if p.poll() is None}
                with contextlib.suppress(OSError, texts.Refusal):      # the chat answers all the same
                    keeping.write(self.store, {k: x for k, x in alive.items() if x[1]})

    def answers(self, session):
        process = self.running.get(session)
        return bool(process) and process.poll() is None

    def how(self, place, chat, live, held=None):
        """What an answer will do to a chat, for the page."""
        how, key = self.way(place, chat, live, held)
        return {"how": how, "why": texts.say(key)} if key else {"how": how}

    def way(self, place, chat, live, held=None):
        """(how, why not), by what is known already: this is asked for every card every few seconds."""
        def no(key):
            return "no", key
        if self.answers(chat.session):
            return no("board.still_answers")
        limit = bool(re.search("limit|лимит", chat.error or "", re.I))
        if chat.agent_name == "claude":
            if not live:
                return no("board.elsewhere") if chat.entry not in (None, "cli") else ("limit" if limit else "closed", None)
            if not live["job"]:
                return no("board.already_open")
            if not WIN:
                return no("board.only_windows")
            if live["status"] == "waiting":
                if live.get("waits") != "input needed":
                    return no("board.permission")
                asked = chat.tool or {}
                return no("board.many_questions") if asked.get("many") or len(asked.get("q") or []) > 1 else ("wait", None)
            return "limit" if limit else "busy" if live["status"] == "busy" else "wait", None
        if chat.agent_name == "codex":
            if chat.app:
                return no("board.elsewhere")
            begun = chat.turn and (held or place.proc and time.time() - chat.last < 60)
            return "limit" if limit else "busy" if begun or held and chat.tool else "wait" if held else "closed", None
        if place.proc:
            return no("board.agy_linux")
        return no("board.already_open") if held else no("board.no_model") if not chat.model else ("limit" if limit else "closed", None)

    def begin(self, start, options, given):
        """A new chat of a program without a terminal: its number, which it tells first of all."""
        folder = self.files.folder.parent / "leads"
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.out"):
            with contextlib.suppress(OSError):          # one that is still written to stays
                if time.time() - old.stat().st_mtime > 86400:
                    old.unlink()
        file = folder / f"{uuid.uuid4().hex}.out"
        with open(file, "wb") as said:
            try:
                process, own = self.apart(start, {**options, "stdout": said}, given)
            except OSError as error:
                raise texts.Refusal("board.not_started", error=error) from None
            own.close()
        end = time.time() + 60
        while time.time() < end:
            over = process.poll() is not None
            text = file.read_bytes().decode("utf-8", "replace")
            found = NEW.search(text)
            if found:
                self.runs(found[1], process)
                return found[1]
            if over:
                raise texts.Refusal("board.not_started", error=squeezed(starting.COLORS.sub("", text))[-300:] or process.returncode)
            time.sleep(0.2)
        self.kill(process)
        raise texts.Refusal("board.not_started", error="60 s")

    def kill(self, process):
        if WIN:         # with all it has started
            self.board.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], stdin=subprocess.DEVNULL, capture_output=True, timeout=20, creationflags=HIDDEN)
        else:
            process.kill()
        process.wait(10)

    def end(self, session):
        """Stop a program that a chat answers in."""
        self.kill(self.running[session])
        self.ended[session] = time.time()

    def reply(self, given):
        """write() for the person and for an architect."""
        at, was = time.time(), self.board.answer(given["session"])["at"]
        told = self.write(given)
        if "session" not in told:       # a branch has nothing said before
            self.board.leads.touch(given["session"], asked=at, was=was, halted=None)        # what was said before is no answer to this
        return told

    def whole(self, place, agent, text, files):
        """A message as it stands in the log of the chat: with the paths of its files."""
        return signed(agent, harmless(clean(text)), [self.seen(place, agent, self.files.get(f)) for f in dict.fromkeys(files)])

    def size(self, session):
        """How long the log of a chat is now."""
        try:
            place, chat, _, _ = self.board.find(session)
            return os.path.getsize(self.log(place, chat))
        except (texts.Refusal, OSError, TypeError):
            return 0

    def came(self, session, text, files=(), since=0):
        """Whether a message is in the log of a chat. since: how long the log was before it, the same words may have been said earlier."""
        try:
            place, chat, _, _ = self.board.find(session)
            text = self.whole(place, chat.agent_name, text, files)
        except texts.Refusal:
            return False
        log = Log(lambda: self.log(place, chat), chat.agent_name)
        log.at = since
        return log.has(text)

    @staticmethod
    def right(given):
        session, text, files, key = given["session"], given.get("text", ""), given.get("files") or [], given["key"]
        if not (isinstance(session, str) and isinstance(text, str) and isinstance(files, list) and isinstance(key, str) and 8 <= len(key) <= 64 and len(files) <= FILES):
            raise ValueError("wrong request")
        return session, text, files, key

    def write(self, given):
        """{session, text, files, key, ours: these are not the words of the person} -> {state}: came, queued or unknown; session, when the chat goes on under another number. A refusal means that nothing was sent."""
        session, text, files, key = self.right(given)
        with self.lock:
            letter = self.letters.get(key)
            mine = letter is None
            if mine:
                if session in self.busy:
                    raise texts.Refusal("board.is_sending")
                letter = self.letters[key] = {"over": threading.Event(), "state": "unknown", "gone": False, "ours": bool(given.get("ours"))}
                self.busy.add(session)
                for old in [k for k, x in self.letters.items() if x["over"].is_set()][:-200]:
                    del self.letters[old]
        if not mine:
            letter["over"].wait(180)
            if letter.get("no"):
                raise letter["no"]
            return self.end_of(letter)
        try:
            letter["state"] = self.send(letter, session, harmless(clean(text)), [self.files.get(f) for f in dict.fromkeys(files)])
        except Exception as error:
            if not letter["gone"] or isinstance(error, texts.Refusal):
                letter["no"] = error if isinstance(error, (ValueError, KeyError)) else texts.Refusal("board.not_sent", error=squeezed(error)[:300] or type(error).__name__)
                with self.lock:         # nothing was sent: the same press may be tried again
                    del self.letters[key]
                raise letter["no"] from None
        finally:
            with self.lock:
                self.busy.discard(session)
            letter["over"].set()
        return self.end_of(letter)

    @staticmethod
    def end_of(letter):
        return {k: letter[k] for k in ("state", "session") if k in letter}

    def send(self, letter, session, text, files):
        if not text and not files:
            raise ValueError("wrong request")
        place, chat, live, config = self.board.find(session)
        if chat.agent_name == "claude":
            held = None
        else:
            live, held = None, (place.codex_open if chat.agent_name == "codex" else place.antigravity_open)(session)
        _, why = self.way(place, chat, live, held)
        if why:
            raise texts.Refusal(why)
        kinds = readable(files)
        seen = {file: self.seen(place, chat.agent_name, file) for file in files}
        text = signed(chat.agent_name, text, seen.values())
        most = TYPED if live else LONGEST
        if len(text) > most:
            raise texts.Refusal("board.long_reply", most=most)
        if not place.proc and not live and chat.home and not os.path.isdir(chat.home):
            raise texts.Refusal("board.no_folder", folder=chat.home)
        log = Log(lambda: self.log(place, chat), chat.agent_name)
        if chat.agent_name == "claude" and live and letter.get("ours") and not files and self.board.leads.ears.tell(session, text, log):
            letter["gone"], state = True, "came"
        elif chat.agent_name == "claude":
            state = self.type(letter, place, chat, live, config, text, log) if live else self.wake(letter, place, chat, config, text, log)
        elif chat.agent_name == "codex":
            state = self.codex(letter, place, chat, held, text, [seen[f] for f in files if kinds[f] == "picture"], log)
        else:
            state = self.antigravity(letter, place, chat, text, log)
        self.files.sent(files)
        return state

    def first(self, place, agent, text, keys):
        """Files for a chat that begins now: (its task with them, pictures as the chat reaches them, what to call when it has begun)."""
        files = [self.files.get(key) for key in dict.fromkeys(keys)]
        kinds = readable(files)
        seen = {file: self.seen(place, agent, file) for file in files}
        return signed(agent, text, seen.values()), [path for file, path in seen.items() if kinds[file] == "picture"], lambda: self.files.sent(files)

    def log(self, place, chat):
        if chat.agent_name == "antigravity":
            whole = Path(chat.path).with_name("transcript_full.jsonl")      # the other one cuts long words
            return str(whole) if whole.is_file() else chat.path
        if os.path.isfile(chat.path):
            return chat.path
        return next((str(f) for _, folder in place.settings() for f in (folder / "projects").glob(f"*/{chat.session}.jsonl")), None)

    def seen(self, place, agent, file):
        """The file as the chat reaches it."""
        if place.proc:
            path = str(file)
            path = f"/mnt/{path[0].lower()}{path[2:]}".replace("\\", "/")
            if self.board.run(["wsl.exe", "-d", place.name, "-u", place.home.name, "-e", "test", "-r", path], stdin=subprocess.DEVNULL, capture_output=True, timeout=60,
                              creationflags=HIDDEN).returncode:
                raise texts.Refusal("board.file_unseen", name=file.name)
            return path
        if WIN and agent == "codex":
            # The sandbox of Codex does not read the folder of the person. This copy alone is opened to it, by the group every user of this computer is in.
            self.board.run(["icacls", str(file), "/grant", "*S-1-5-32-545:R"], stdin=subprocess.DEVNULL, capture_output=True, timeout=20, creationflags=HIDDEN)
        return file.as_posix() if agent == "claude" else str(file)

    # Claude Code

    def background(self, place, chat, config, text=""):
        """A closed chat of Claude goes on in the background, under its own number and with its own settings: (its job or None, what Claude said). Without a text it only waits for one."""
        def claude(args, given=b""):
            start, options = place.claude(args, chat.home, config, False, whole="--bg" in args)
            done = self.board.run(start, input=given, capture_output=True, timeout=120, creationflags=HIDDEN, **options)
            return done.returncode, *(starting.COLORS.sub("", (part or b"").decode("utf-8", "replace")) for part in (done.stdout, done.stderr))
        before = {live["job"] for live in place.live().values()}
        more = [] if place.keeps(chat.session) else self.board.leads.arguments(chat.session, "claude")        # who is still kept has its own ones, and with any others Claude would begin a copy
        try:
            code, out, err = claude(["--bg", "--resume", chat.session, *more], text.encode("utf-8"))
        except FileNotFoundError:
            raise texts.Refusal("board.no_claude") from None
        job = starting.STARTED.search(out)
        if code == 127:
            raise texts.Refusal("board.no_claude")
        if code or not job:
            err = "\n".join(line for line in err.splitlines() if not line.startswith("bash: "))
            return None, squeezed(err or out)[:300] or code
        if job[1] != chat.session[:8] or "started a copy" in err:
            whose = self.board.wait(place, job[1])
            if whose and whose != chat.session and job[1] not in before:        # only the copy that was made just now is taken away
                claude(["stop", job[1]])
                claude(["rm", job[1]])
                raise texts.Refusal("board.copied")
        return job[1], ""

    def wake(self, letter, place, chat, config, text, log):
        if not log.path:            # it would go on, but remember nothing
            raise texts.Refusal("board.no_log")
        with self.board.resuming:
            if place.live().get(chat.session):          # it was opened a moment ago
                raise texts.Refusal("board.is_opening")
            letter["gone"] = True
            job, error = self.background(place, chat, config, text)
        if not job:
            if log.has(text):
                return "came"
            raise texts.Refusal("board.not_sent", error=error)
        return "came" if log.wait(text, 20) else "unknown"

    def attached(self, place, job, session):
        """Whether the chat is shown in a window of somebody: the typing would mix with theirs."""
        if place.proc:
            start = ["wsl.exe", "-d", place.name, "-u", place.home.name, "-e", "ps", "-eo", "args"]
            done = self.board.run(start, stdin=subprocess.DEVNULL, capture_output=True, timeout=60, creationflags=HIDDEN)
            if done.returncode:
                raise texts.Refusal("board.not_sent", error=squeezed(done.stderr.decode("utf-8", "replace"))[:300])
            lines = done.stdout.decode("utf-8", "replace")
        else:
            lines = self.programs()
        return re.search(rf"\battach\W+({re.escape(job)}|{re.escape(session)})\b", lines) is not None

    def type(self, letter, place, chat, live, config, text, log):
        """Type into a chat that lives in the background, as a person would, looking at the screen before every step."""
        asks = live["status"] == "waiting"
        line = choice if asks else box

        def same():
            """The chat is as it was a moment ago: Enter in a question about a permission would mean yes."""
            now = place.live().get(chat.session)
            return bool(now) and now["job"] == live["job"] and (now["status"] == "waiting") == asks and (not asks or now.get("waits") == "input needed")

        def until(good, long):
            """The screen when it has been good twice in a row, or None."""
            end, was = time.time() + long, None
            while time.time() < end:
                now = line(console.screen())
                if now is not None and now == was and good(now):
                    return now
                was = now
                time.sleep(0.4)
            return None
        if self.attached(place, live["job"], chat.session):
            raise texts.Refusal("board.has_window")
        start, options = place.claude(["attach", live["job"]], None, config, False)
        if not place.proc:
            start[0] = self.board.program("claude") or start[0]
        try:
            console = self.console(start, options["env"], options.get("cwd"))
        except OSError as error:
            raise texts.Refusal("board.not_sent", error=error) from None
        try:
            ready = until(lambda now: True, 40 if place.proc else 20)
            if ready is None and asks and same():
                raise texts.Refusal("board.many_questions")
            if ready is None or not same():
                raise texts.Refusal("board.not_ready")
            stands = not asks and len(letters(ready)) >= 20 and letters(text).endswith(letters(ready))         # typed the last time, and it was not seen then
            if ready and not stands:
                raise texts.Refusal("board.has_draft")
            for piece in [] if stands else pieces(text):
                console.type(piece)
                time.sleep(0.03)
            if not stands and text.endswith(("\\", '"')):       # before Enter the first would mean a new line, and after the name of a file a hint may be open
                console.type(BEGIN + " " + END)
            tail = letters(text)[-8:]
            whole = (lambda cells: box(cells, True)) if not asks else choice
            line = whole
            if until(lambda now: now and tail in letters(now), 10 + text.count("\n") / 5) is None or not same():
                raise texts.Refusal("board.left_typed")
            letter["gone"] = True
            console.type("\r")
            if log.wait(text, 5):
                return "came"
            if until(lambda now: now and tail in letters(now), 1.5) and same():        # all of it still stands in the line: Enter went to a hint
                console.type("\r")
            return "came" if log.wait(text, 12) else "unknown"
        finally:
            console.close()

    # The others

    def apart(self, start, options, given):
        """Run a program that outlives the request and the board. Files and not pipes: nobody has to stay at the other end, and they go away by themselves."""
        said, words = tempfile.TemporaryFile(), tempfile.TemporaryFile()
        with words:
            words.write(given)
            words.seek(0)
            how = {"stdin": words, "stdout": said, "stderr": subprocess.STDOUT, **options}
            if not WIN:
                return self.board.popen(start, start_new_session=True, **how), said
            try:
                return self.board.popen(start, creationflags=HIDDEN | 0x200 | 0x01000000, **how), said       # out of the job of the parent
            except PermissionError:
                return self.board.popen(start, creationflags=HIDDEN | 0x200, **how), said

    def follow(self, letter, chat, start, options, given, text, log):
        """Start the program that a chat answers in. Its state, or what the program has said when it left without taking the message."""
        letter["gone"] = True
        try:
            process, said = self.apart(start, options, given)
        except OSError as error:
            raise texts.Refusal("board.not_sent", error=error) from None
        self.runs(chat.session, process)
        with said:
            if log.wait(text, 60, process) or log.has(text):
                return "came", ""
            if not process.poll():
                return "unknown", ""
            said.seek(0)        # it has left: nobody else writes there now
            return None, starting.COLORS.sub("", said.read()[-4000:].decode("utf-8", "replace"))

    def program(self, place, agent, args, cwd):
        name = starting.OTHERS[agent]
        start, options = place.claude(args, cwd, None, False, name, whole=True)
        if not place.proc:
            program = starting.direct(name, self.board.program)
            if not program:
                raise texts.Refusal("board.no_program", name=name)
            start[:1] = program
        return start, options

    def branch(self, letter, place, chat, text, pictures):
        """An architect that another program holds, a window of another chat for one: the message would be answered there, without the tools of an architect, and that program takes none from outside.
        The same talk goes on in a branch of its own, which has them. docs/architect.md"""
        if chat.turn:
            raise texts.Refusal("board.still_answers")
        start, options = self.program(place, "codex", ["exec", "fork", "--json", "--skip-git-repo-check", *starting.careful(place.home), *self.board.leads.arguments(chat.session, "codex"), *(f"--image={p}" for p in pictures), chat.session, "-"], chat.home)
        letter["session"] = self.begin(start, options, text.encode("utf-8"))
        letter["gone"] = True
        self.board.leads.moved(chat.session, letter["session"])
        return "came"

    def codex(self, letter, place, chat, held, text, pictures, log):
        if held and self.board.leads.astray(chat.session):
            return self.branch(letter, place, chat, text, pictures)
        server = Server(self.board.popen, *self.program(place, "codex", ["app-server"], chat.home))
        try:
            if not held:
                if server.ask("thread/queue/list", threadId=chat.session).get("data"):
                    raise texts.Refusal("board.has_queue")          # it would be cut off by the new message and stay without an answer
                start, options = self.program(place, "codex", ["exec", "resume", "--skip-git-repo-check", *(starting.careful(place.home) if chat.hired else []), *self.board.leads.arguments(chat.session, "codex"), *(f"--image={p}" for p in pictures), chat.session, "-"], chat.home)
                state, said = self.follow(letter, chat, start, options, text.encode("utf-8"), text, log)
                if state:
                    return state
                if "active writer" not in said:
                    raise texts.Refusal("board.not_sent", error=squeezed(said)[-300:])
            mine = str(uuid.uuid4())
            letter["gone"] = True
            server.ask("thread/queue/add", threadId=chat.session, clientUserMessageId=mine,
                       input=[{"type": "text", "text": text, "text_elements": []}, *({"type": "localImage", "path": p} for p in pictures)])
            if log.wait(text, 3 if held and (chat.turn or chat.tool) else 15):         # a chat at work takes it when it is done
                return "came"
            try:
                waits = mine in json.dumps(server.ask("thread/queue/list", threadId=chat.session))
            except texts.Refusal:           # it is not a refusal to take the message
                waits = False
            return "came" if log.has(text) else "queued" if waits else "unknown"
        finally:
            server.close()

    def antigravity(self, letter, place, chat, text, log):
        start, options = self.program(place, "antigravity", ["--conversation", chat.session, "--model", chat.model, *(["--mode", "accept-edits"] if chat.hired else []), "--disable-slash-commands", "--input-format", "stream-json",
                                                             "--output-format", "stream-json", "--print="], chat.home)
        row = json.dumps({"event": "user", "message": {"role": "user", "content": text}}) + "\n"
        state, said = self.follow(letter, chat, start, options, row.encode(), text, log)
        if not state:
            raise texts.Refusal("board.not_sent", error=squeezed(said)[-300:])
        return state
