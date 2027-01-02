"""A made-up computer for the measurements of the core: a home with chats, a slow Linux, a clock that can be moved. docs/architecture.md

The real code of the board works here, and nothing outside: no program is started by it, nothing is asked from the network, and there is no way to turn the computer off.
"""
import builtins
import ctypes
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import sys
import threading
import time
import unittest.mock
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
WIN = os.name == "nt"


def load(root=ROOT):
    loader = importlib.machinery.SourceFileLoader("board", str(root / "bin" / "claude-board"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("board", loader))
    loader.exec_module(module)
    return module


def dressed(home):
    """The variables by which a program finds its home: the real one is never looked into."""
    return {"HOME": str(home), "USERPROFILE": str(home), "LOCALAPPDATA": str(Path(home) / "AppData" / "Local"), "APPDATA": str(Path(home) / "AppData" / "Roaming"), "CODEX_HOME": str(Path(home) / ".codex")}


def key(n):
    return str(uuid.UUID(int=n + 1))


def stamp(at):
    return datetime.fromtimestamp(at, timezone.utc).isoformat().replace("+00:00", "Z")


def row(session, n, at, kind, text, cwd, **more):
    return json.dumps({"timestamp": stamp(at), "uuid": f"{session}-{n}", "sessionId": session, "entrypoint": "cli", "cwd": cwd, "type": kind, **more,
                       "message": {**({"id": f"m{session}{n}", "model": "claude-opus-5-6", "usage": {"input_tokens": 10, "output_tokens": 200, "cache_read_input_tokens": 30000}} if kind == "assistant" else {}),
                                   "content": [{"type": "text", "text": text}]}}, ensure_ascii=False) + "\n"


def log(file, session, last, kb, cwd, title, ends="Готово."):
    """A person asks, the agent works until the log has its size. ends=None: it still works."""
    at, n, size, lines = last - 3600, 0, 0, [json.dumps({"type": "session-owner", "accountUuid": "u1"}) + "\n", json.dumps({"type": "ai-title", "aiTitle": title}) + "\n", row(session, 0, last - 3600, "user", "Полей сад", cwd)]
    with open(file, "w", encoding="utf-8", newline="\n") as out:
        out.writelines(lines)
        while size < kb * 1024:
            n, at = n + 1, min(last - 1, at + 5)
            line = row(session, n, at, "assistant", "Работаю над грядкой. " * 60, cwd, requestId=f"r{session}{n}")
            size += len(line.encode())
            out.write(line)
        out.write(row(session, n + 1, last, "assistant", ends or "Поливаю дальше.", cwd))
    os.utime(file, (last, last))


def home(folder, chats, kb=20, live=0, linux=False, first=0):
    """A home of one person. live: so many of its chats work now. linux: as it is seen from Windows, with its own list of programs."""
    root = Path(folder)
    place = root / "home" / "a" if linux else root
    projects = place / ".claude" / "projects"
    for each in (projects, place / ".claude" / "sessions", place / ".codex" / "sessions"):
        each.mkdir(parents=True, exist_ok=True)
    (place / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "u1", "emailAddress": "anna@example.com"}}), encoding="utf-8")
    now = time.time()
    for i in range(chats):
        name, session, works = f"garden-{i % 20}", key(first + i), i < live
        cwd = f"/home/a/projects/{name}" if linux else f"D:\\projects\\{name}"
        (projects / name).mkdir(exist_ok=True)
        log(projects / name / f"{session}.jsonl", session, now - (5 if works else 120 + i * 5 * 86400 / max(1, chats)), kb, cwd, f"Выдуманный чат {first + i}", None if works else "Готово.")
        if works:
            (place / ".claude" / "sessions" / f"{session}.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": session, "status": "busy", "cwd": cwd, "startedAt": int((now - 3600) * 1000)}), encoding="utf-8")
    if linux:
        (root / "proc" / str(os.getpid())).mkdir(parents=True, exist_ok=True)
    return place


def plans(n, jobs, chats):
    """Works of architects, finished and open, with the helpers among the first chats."""
    found = []
    for i in range(n):
        chat = lambda k: {"agent": "claude", "account": "anna@example.com", "model": "opus", "copy": False, "session": key((i * (jobs + 1) + k) % chats), "asked": time.time() - 7200}
        rows = []
        for j in range(jobs):
            rows.append({"id": str(j + 1), "title": f"Грядка {i}-{j}", "state": "given" if j % 2 else "ok", "said": "Проверено на грядке. " * 10, "chat": chat(j + 1), "past": []})
        found.append({"id": f"lead-{i:04}", "at": time.time() - i, "token": f"{i:032x}", "place": "Windows" if WIN else "Linux", "folder": "D:\\projects\\garden-0", "project": "garden-0", "git": False, "lang": "ru", "title": f"Большой сад {i}",
                      "text": "Полей весь сад и расскажи, как прошло. " * 50, "chat": chat(0), "may": [{"agent": "claude", "account": "anna@example.com", "model": "opus"}], "marks": [], "jobs": rows,
                      "split": False, "put": [], "over": None, "wakes": True, "heard": {}})
    return found


OPEN = []       # boards of the stand: Windows does not take away a folder while its database is open


def leave():
    while OPEN:
        OPEN.pop().ledger.close()


def refuse(*_, **__):
    raise OSError("the stand starts nothing")


def quiet(board, folder, places):
    """A board that cannot reach anything real."""
    made = board.Board(places, Path(folder) / "board-cache.json", Path(folder))
    made.run = made.popen = refuse
    made.program, made.awake, made.night.power = (lambda name: None), (lambda: None), None
    made.prices.due = lambda: []
    made.sender.write = lambda given: {"state": "came"}
    made.leads.step = made.builds.step = lambda *_: None
    made.leads.port = 1
    OPEN.append(made)
    return made


def answer(folder, chats, leads, jobs, lang="ru", live=4):
    """What the service says to the page about a made-up home and its works of architects. A home that is there already is taken as it is."""
    board, folder = load(), Path(folder)
    data, cache = folder / f"stand-{leads}-{jobs}", folder / "cache.json"
    if not (folder / ".claude").exists():
        home(folder, chats, 4, live)
    data.mkdir()
    if cache.exists():
        shutil.copy(cache, data / "board-cache.json")
    (data / "board-leads.json").write_text(json.dumps(plans(leads, jobs, chats), ensure_ascii=False), encoding="utf-8")
    made = quiet(board, data, [board.Place("Windows" if WIN else "Linux", folder)])
    try:
        made.refresh()
        if (data / "board-cache.json").exists():
            shutil.copy(data / "board-cache.json", cache)
        return json.loads(json.dumps(board.texts.translate(made.data, lang)))
    finally:
        OPEN.remove(made)
        made.ledger.close()


class Slow:
    """Every question to the disk under one folder takes longer, as through 9P into a busy Linux. gate: while it is shut, nothing answers; only: of these questions alone."""

    def __init__(self, under, delay=0.0, only=""):
        self.only = only
        self.under, self.delay, self.calls, self.gate, self.stalled = str(under).lower(), delay, 0, threading.Event(), threading.Event()
        self.gate.set()
        self.gone = False

    def wait(self, path):
        if not isinstance(path, (str, os.PathLike)) or not os.fspath(path).lower().startswith(self.under):
            return
        self.calls += 1
        if self.gone:
            raise FileNotFoundError(2, "the Linux is not seen", str(path))
        if not self.gate.is_set() and self.only in os.fspath(path):
            self.stalled.set()
            self.gate.wait(10)
        if self.delay:
            time.sleep(self.delay)

    @contextmanager
    def on(self):
        def slowed(real):
            def does(path=".", *a, **k):
                self.wait(path)
                return real(path, *a, **k)
            return does
        with unittest.mock.patch.object(os, "stat", slowed(os.stat)), unittest.mock.patch.object(os, "scandir", slowed(os.scandir)), unittest.mock.patch.object(os, "listdir", slowed(os.listdir)), \
                unittest.mock.patch.object(builtins, "open", slowed(open)), unittest.mock.patch.object(io, "open", slowed(io.open)):
            yield self


class Time:
    """The clock of the board, moved by hand."""

    def __init__(self):
        self.real, self.shift = time.time, 0.0

    @contextmanager
    def on(self):
        with unittest.mock.patch("time.time", lambda: self.real() + self.shift):
            yield self


def took(does, times=1):
    """Milliseconds of every run."""
    found = []
    for _ in range(times):
        began = time.perf_counter()
        does()
        found.append((time.perf_counter() - began) * 1000)
    return found


def part(numbers, share):
    numbers = sorted(numbers)
    return round(numbers[min(len(numbers) - 1, int(len(numbers) * share))], 2) if numbers else None


def middle(numbers):
    return part(numbers, .5)


def spread(numbers):
    return {"n": len(numbers), "p50": part(numbers, .5), "p95": part(numbers, .95), "max": part(numbers, 1)}


def weight(pid=None):
    """(memory in MB, seconds of the processor) of a process. Only Windows."""
    if not WIN:
        return None, sum(os.times()[:2])
    from ctypes import wintypes as w

    class Memory(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("faults", w.DWORD), *[(f"n{i}", ctypes.c_size_t) for i in range(8)]]
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype, kernel.OpenProcess.argtypes = w.HANDLE, [w.DWORD, w.BOOL, w.DWORD]
    kernel.K32GetProcessMemoryInfo.argtypes, kernel.GetProcessTimes.argtypes, kernel.CloseHandle.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD], [w.HANDLE] + [ctypes.c_void_p] * 4, [w.HANDLE]
    handle = kernel.OpenProcess(0x1000, False, pid or os.getpid())
    memory, times = Memory(), (ctypes.c_ulonglong * 4)()
    memory.cb = ctypes.sizeof(Memory)
    kernel.K32GetProcessMemoryInfo(handle, ctypes.byref(memory), memory.cb)
    kernel.GetProcessTimes(handle, *(ctypes.byref(times, i * 8) for i in range(4)))
    kernel.CloseHandle(handle)
    return round(memory.n1 / 1e6, 1), (times[2] + times[3]) / 1e7
