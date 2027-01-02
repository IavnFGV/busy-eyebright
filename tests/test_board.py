import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
import unittest.mock
import urllib.error
import urllib.request
import venv
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
loader = importlib.machinery.SourceFileLoader("board", str(ROOT / "bin" / "claude-board"))
board = importlib.util.module_from_spec(importlib.util.spec_from_loader("board", loader))
loader.exec_module(board)
board.storing.SYNC = "OFF"         # nobody pulls the plug here; test_storing.py turns it on again
mark, moving, opening, sending, showing, starting, texts = board.mark, board.moving, board.opening, board.sending, board.showing, board.starting, board.texts


class Case(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.local = self.home / "AppData" / "Local"
        trial = unittest.mock.patch.dict(os.environ, {"HOME": str(self.home), "USERPROFILE": str(self.home), "LOCALAPPDATA": str(self.local)})
        trial.start()
        self.addCleanup(trial.stop)
        (self.home / ".claude" / "projects" / "p").mkdir(parents=True)
        (self.home / ".claude" / "sessions").mkdir()
        (self.home / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "u1", "emailAddress": "anna@example.com"}}))
        self.now = time.time()
        self.board = board.Board([board.Place("Windows" if board.WIN else "Linux", self.home)], self.home / "cache.json", self.home)
        self.board.program = lambda name: None          # what is installed on this computer changes nothing
        self.addCleanup(lambda: self.board.ledger.close())

    def ran(self, args, options):
        """What a window runs, as one line. The program in it is never seen by a shell of Windows."""
        self.assertEqual(args[-1], starting.KEEPER)
        return subprocess.list2cmdline([options["env"][starting.RUN]]) + " " + options["env"][starting.WITH]

    def chat(self, key, *lines, entry="cli", cwd="D:\\projects\\garden"):
        """lines: (minutes ago, kind, text or tool or error)."""
        rows = [{"type": "session-owner", "accountUuid": "u1"}, {"type": "ai-title", "aiTitle": "Чат " + key}]
        for ago, kind, what in lines:
            at = datetime.fromtimestamp(self.now - ago * 60, timezone.utc).isoformat().replace("+00:00", "Z")
            row = {"type": "user" if kind == "user" else "assistant", "timestamp": at, "uuid": f"{key}{ago}", "entrypoint": entry, "cwd": cwd,
                   "message": {"model": "claude-x", "content": [{"type": "text", "text": what}]}}
            if kind == "tool":
                row["message"]["content"] = [{"type": "tool_use", **what}]
            if kind == "error":
                row["isApiErrorMessage"] = True
            rows.append(row)
        with open(self.home / ".claude" / "projects" / "p" / f"{key}.jsonl", "a", encoding="utf-8") as out:
            out.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))

    def live(self, key, status):
        (self.home / ".claude" / "sessions" / f"{key}.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": key, "status": status}))

    def cards(self):
        self.board.refresh()
        return {c["title"].replace("Чат ", ""): c for c in self.board.data["cards"]}

    def test_columns(self):
        self.chat("asks", (9, "user", "делай"), (8, "agent", "Готово.\n\nВыпустить 0.6.0?"))
        self.chat("waits", (9, "user", "делай"), (8, "agent", "Готово.\n\nЗавтра жду от вас «да» или правки по макету."))
        self.chat("limit", (9, "user", "делай"), (8, "error", "You've hit your 5-hour limit"))
        self.chat("cut", (9, "user", "делай"), (8, "tool", {"name": "Bash", "input": {}}))
        self.chat("works", (9, "user", "делай"), (1, "agent", "Собираю."))
        self.chat("silent", (99, "user", "делай"), (50, "agent", "Собираю."))
        self.chat("ends", (9, "user", "делай"), (8, "agent", "Всё готово.\n\nЕсли рамка останется, жду от вас снимок.\n\n### Ждёт твоего ответа"))
        self.chat("program", (9, "user", "ok"), (8, "agent", "Продолжать?"), entry="sdk-cli")
        self.live("works", "busy")
        self.live("silent", "busy")
        cards = self.cards()
        self.assertEqual({k: c["col"] for k, c in cards.items()},
                         {"asks": "ask", "waits": "ask", "limit": "stuck", "cut": "stuck", "works": "now", "silent": "stuck", "ends": "ok"})
        self.assertEqual(cards["asks"]["q"], ["Выпустить 0.6.0?"])
        self.assertEqual((cards["asks"]["account"], cards["asks"]["project"]), ("anna", "garden"))

    def test_a_chat_that_waits_for_its_command_works(self):
        """Claude Code calls a chat "shell" when its turn is over and a command in the background goes on."""
        self.chat("builds", (9, "user", "делай"), (8, "agent", "Проверка идёт, допишу после неё."))
        self.chat("asks", (9, "user", "делай"), (8, "agent", "Проверка идёт.\n\nВыпустить 0.6.0?"))
        self.live("builds", "shell")
        self.live("asks", "shell")
        cards = self.cards()
        self.assertEqual({k: (c["col"], c["works"]) for k, c in cards.items()}, {"builds": ("now", True), "asks": ("ask", False)})
        job = self.home / ".claude" / "jobs" / "0a1b2c3d"
        job.mkdir(parents=True)
        (job / "timeline.jsonl").write_text("")
        (self.home / ".claude" / "sessions" / "builds.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": "builds", "status": "shell", "kind": "bg", "jobId": "0a1b2c3d"}))
        for told, column in (("working", "now"), ("done", "ok")):       # done: only a server is left running
            (job / "state.json").write_text(json.dumps({"state": told, "updatedAt": "2026-12-28T22:09:25.196Z"}))
            self.assertEqual(self.cards()["builds"]["col"], column)

    def test_nobody_has_said_the_words_of_a_quiet_turn(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Выпустить?"))
        row = {"type": "assistant", "timestamp": datetime.fromtimestamp(self.now - 60, timezone.utc).isoformat().replace("+00:00", "Z"), "uuid": "q", "entrypoint": "cli",
               "message": {"model": "<synthetic>", "content": [{"type": "text", "text": "No response requested."}]}}
        with open(self.home / ".claude" / "projects" / "p" / "a.jsonl", "a", encoding="utf-8") as out:
            out.write(json.dumps(row) + "\n")
        self.assertEqual((self.cards()["a"]["col"], self.cards()["a"]["q"]), ("ask", ["Выпустить?"]))
        self.assertEqual([i["what"] for i in self.board.feed("a")["items"]], ["делай", "Выпустить?"])

    def test_question_tool_of_a_live_chat(self):
        self.chat("tool", (9, "user", "делай"), (8, "tool", {"name": "AskUserQuestion", "input": {"questions": [{"question": "Какой цвет?"}]}}))
        self.live("tool", "busy")
        self.assertEqual((self.cards()["tool"]["col"], self.cards()["tool"]["q"]), ("ask", ["Какой цвет?"]))

    def test_an_answer_takes_the_question_away(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Выпустить?"))
        self.assertEqual(self.cards()["a"]["col"], "ask")
        self.chat("a", (5, "user", "да"), (4, "agent", "Выпустил."))      # read on from the same place
        self.assertEqual(self.cards()["a"]["col"], "ok")

    def test_a_moved_question_stays_moved_until_the_next_one(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Выпустить?"))
        self.assertTrue(self.board.move(self.cards()["a"]["id"], "later"))
        self.assertEqual(self.cards()["a"]["col"], "later")
        self.assertFalse(self.board.move("nothing", "later"))
        self.chat("a", (5, "user", "нет"), (4, "agent", "А теперь выпустить?"))
        self.board.refresh()
        self.assertEqual([c["col"] for c in self.board.data["cards"]], ["ask"])        # one chat is one card

    def test_open_and_stop(self):
        key = "0a1b2c3d-0000-4000-8000-00000000000{}"
        closed, window, back, waits = (key.format(n) for n in range(4))
        for k in (closed, window, back, waits):
            self.chat(k, (9, "user", "делай"), (8, "agent", "Выпустить?"), cwd=str(self.home))
        self.live(window, "idle")
        self.live(waits, "waiting")
        (self.home / ".claude" / "sessions" / "b.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": back, "status": "idle", "kind": "bg", "jobId": "0a1b2c3d"}))
        started = []
        self.board.popen = lambda args, **o: started.append((args, o))
        self.board.run = lambda args, **o: (started.append((args, o)), subprocess.CompletedProcess(args, 0, b"", b""))[1]
        self.assertEqual(self.cards()[waits]["col"], "ask")
        with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board, "alive_windows", lambda pid: True), \
                unittest.mock.patch.dict(os.environ, {"CLAUDECODE": "1"}):
            self.board.open(closed)
            self.board.open(back)
            self.board.stop(back)
            for call, chat in ((self.board.open, window), (self.board.open, closed), (self.board.stop, window), (self.board.stop, closed), (self.board.open, "nobody")):
                self.assertRaises(ValueError, call, chat)
        self.assertEqual([(c["job"], c["live"]) for c in self.board.data["cards"] if c.get("session") == back], [(None, False)])
        self.assertEqual([self.ran(*w) for w in started[:-1]] + [started[-1][0]], [f"claude --resume {closed}", "claude attach 0a1b2c3d", ["claude", "stop", "0a1b2c3d"]])
        self.assertFalse([k for _, o in started for k in o["env"] if k.startswith("CLAUDE")])

    def test_the_window_of_the_program_gets_what_to_run_in_its_terminal(self):
        key = "0a1b2c3d-0000-4000-8000-00000000000{}"
        closed, window, back = (key.format(n) for n in range(3))
        for k in (closed, window, back):
            self.chat(k, (9, "user", "делай"), (8, "agent", "Выпустить?"), cwd=str(self.home))
        self.live(window, "idle")
        (self.home / ".claude" / "sessions" / "b.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": back, "status": "idle", "kind": "bg", "jobId": "0a1b2c3d"}))
        self.board.popen = lambda *a, **o: self.fail("the board itself opens no window")
        self.board.run = lambda args, **o: subprocess.CompletedProcess(args, 1, b"", b"Workspace not trusted.")       # Claude asks about it in its own terminal
        self.cards()
        ask = lambda k: self.board.terminal({"session": k, "start": ["calc.exe"], "folder": "C:/"})
        with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board, "alive_windows", lambda pid: True):
            ways = {k: ask(k) for k in (closed, back)}
            self.assertEqual(ask(closed), ways[closed])        # a look at it does not take the chat, so there is no waiting
            for wrong in (window, "nobody"):
                self.assertRaises(ValueError, ask, wrong)
            self.assertRaises(KeyError, self.board.terminal, {})
        self.assertEqual([(w["start"][1:], w["folder"], w["attach"]) for w in ways.values()], [(["--resume", closed], str(self.home), False), (["attach", "0a1b2c3d"], str(self.home), True)])
        self.assertTrue(all("claude" in w["start"][0] for w in ways.values()))
        self.assertFalse([k for w in ways.values() for k, v in w["environment"].items() if os.environ.get(k) == v])

    def test_a_closed_chat_goes_on_in_the_background(self):
        """Then it is like one begun from the board: the same number, account and folder, and Claude itself keeps it."""
        key, ran, answer = "0a1b2c3d-0000-4000-8000-000000000001", [], ["backgrounded · 0a1b2c3d (idle — send a prompt to start)"]
        self.chat(key, (9, "user", "делай"), (8, "agent", "Выпустить?"), cwd=str(self.home))
        self.cards()

        def run(args, input=b"", **options):
            ran.append((args[1:], input, options["cwd"]))
            if "--resume" in args and "0a1b2c3d" in answer[0]:
                (self.home / ".claude" / "sessions" / "b.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": key, "status": "idle", "kind": "bg", "jobId": "0a1b2c3d"}))
            return subprocess.CompletedProcess(args, 0, answer[0].encode(), b"")
        self.board.run = run
        with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board, "alive_windows", lambda pid: True):
            with self.assertRaises(ValueError) as ended:        # a look at its card does not wake it
                self.board.terminal({"session": key, "look": True})
            self.assertEqual((ended.exception.key, ran), ("board.ended", []))
            ways = [self.board.terminal({"session": key}) for _ in range(2)]
            self.assertEqual(self.board.terminal({"session": key, "look": True}), ways[0])
            self.assertEqual([(w["start"][1:], w["folder"], w["attach"]) for w in ways], [(["attach", "0a1b2c3d"], str(self.home), True)] * 2)
            self.assertEqual(ran, [(["--bg", "--resume", key], b"", str(self.home))])      # the second time it works already
            # A copy instead of the chat itself is taken away.
            (self.home / ".claude" / "sessions" / "b.json").unlink()
            answer[0], ran[:] = "backgrounded · 99999999 · чат", []
            self.board.wait = lambda place, job: "99999999-0000-4000-8000-000000000001"
            self.assertRaises(ValueError, self.board.terminal, {"session": key})
            self.assertEqual([a[0] for a in ran[1:]], [["stop", "99999999"], ["rm", "99999999"]])

    def test_the_terminal_waits_for_a_chat_that_is_being_born(self):
        """Claude tells the number of a new chat about a second before the chat itself is there."""
        key, naps = "0a1b2c3d-0000-4000-8000-000000000001", []
        self.board.refresh()
        self.board.begun[key] = {"job": "0a1b2c3d", "at": time.time(), "text": "Полей", "cwd": str(self.home), "place": self.board.fixed[0].name, "account": self.home / ".claude", "email": None}

        def nap(seconds):
            naps.append(seconds)
            if len(naps) == 3:
                (self.home / ".claude" / "sessions" / "a.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": key, "status": "busy", "kind": "bg", "jobId": "0a1b2c3d", "cwd": str(self.home)}))
        with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board, "alive_windows", lambda pid: True), unittest.mock.patch.object(board.time, "sleep", nap):
            self.assertEqual(self.board.terminal({"session": key})["start"][1:], ["attach", "0a1b2c3d"])
            self.assertEqual(len(naps), 3)
            self.assertRaises(ValueError, self.board.terminal, {"session": key[:-1] + "2"})        # nobody has begun it
            self.assertEqual(len(naps), 3)
            (self.home / ".claude" / "sessions" / "a.json").unlink()
            with unittest.mock.patch.object(board, "BIRTH", 0.05):
                self.assertRaises(ValueError, self.board.terminal, {"session": key})      # it has not come

    # New chats from the board.

    def project(self, name="garden", git=True):
        """A project the board has seen, and a Claude that only says it has started."""
        folder = self.home / "projects" / name
        (folder / ".git" if git else folder).mkdir(parents=True)
        self.chat("seen-" + name, (9, "user", "делай"), (8, "agent", "Готово."), cwd=str(folder / "src"))
        self.calls, self.windows, self.answer = [], [], (0, "backgrounded · 0a1b2c3d · x\n", "")
        full = "0a1b2c3d-0000-4000-8000-000000000001"

        def run(args, **o):
            self.calls.append((args, o))
            code, out, err = (0, json.dumps([{"id": "0a1b2c3d", "sessionId": full}]), "") if "agents" in args else self.answer
            return subprocess.CompletedProcess(args, code, out.encode(), err.encode())
        self.board.run, self.board.popen = run, lambda args, **o: self.windows.append((args, o))
        self.board.refresh()
        folder = self.board.choices()[0]["projects"][0]["folder"]
        return full, {"key": "press-0001", "place": next(iter(self.board.places)), "folder": folder, "agent": "claude", "account": "anna@example.com", "text": "Полей помидоры"}

    def test_root_of_a_project(self):
        for path, found in (("d:\\projects\\garden\\src", "D:\\projects\\garden"), ("D:/projects/garden-wt/new", "D:/projects/garden"), ("/home/a/projects/garden", "/home/a/projects/garden"),
                            ("D:\\projects", None), ("D:\\Downloads", None), ("", None), (None, None)):
            self.assertEqual(starting.root(path), found, path)

    def test_start(self):
        full, given = self.project()
        text = '--всё "сразу" & del | %PATH% $HOME `id`\nвторая строка'
        with unittest.mock.patch.dict(os.environ, {"CLAUDECODE": "1", "CLAUDE_CONFIG_DIR": "/other"}):
            told = self.board.start({**given, "text": text})
        self.assertEqual(told, {"job": "0a1b2c3d", "session": full})
        args, options = self.calls[0]
        self.assertEqual((args[-3:-1], json.loads(args[-1])), (["--bg", "--settings"], {"worktree": {"bgIsolation": "none"}}))
        self.assertEqual(options["input"].decode(), text)
        self.assertNotIn("del", " ".join(args))
        self.assertEqual(Path(options["cwd"]), Path(given["folder"]))
        self.assertFalse([k for k in options["env"] if k.startswith("CLAUDE")])
        card = next(c for c in self.board.data["cards"] if c.get("session") == full)
        self.assertEqual((card["col"], card["project"], card["account"], card["job"], card["title"]), ("now", "garden", "anna", "0a1b2c3d", board.short(text, 70)))
        self.assertTrue(card["begins"])
        self.assertEqual(self.board.start({**given, "text": text}), told)       # pressed twice
        self.assertEqual(len(self.calls), 2)
        self.board.refresh()
        self.assertIn(full, [c.get("session") for c in self.board.data["cards"]])
        self.chat(full, (1, "user", "Полей помидоры"), (0, "agent", "Полил. Удобрить?"), cwd=given["folder"])
        self.board.refresh()
        self.assertEqual([c["col"] for c in self.board.data["cards"] if c.get("session") == full], ["ask"])
        self.assertFalse(self.board.begun)

    def test_two_presses_at_once_start_one_chat(self):
        _, given = self.project()
        quick = self.board.run
        self.board.run = lambda *a, **o: (time.sleep(0.05), quick(*a, **o))[1]
        told = []
        threads = [threading.Thread(target=lambda: told.append(self.board.start(given))) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual((len(told), len(self.calls)), (4, 2))

    def test_start_without_a_task_and_in_a_copy(self):
        full, given = self.project()
        self.board.start({**given, "text": "  ", "copy": True})
        self.assertEqual((self.calls[0][1]["input"], json.loads(self.calls[0][0][-1])["worktree"]), (b"", {"bgIsolation": "worktree"}))
        self.assertEqual(next(c["col"] for c in self.board.data["cards"] if c.get("session") == full), "ask")
        # After the board starts anew it knows the chat only by the file of Claude.
        self.board.begun.clear()
        (self.home / ".claude" / "sessions" / "n.json").write_text(json.dumps(
            {"pid": os.getpid(), "sessionId": full, "status": "idle", "kind": "bg", "jobId": "0a1b2c3d", "cwd": given["folder"], "startedAt": self.now * 1000}))
        self.board.refresh()
        card = next(c for c in self.board.data["cards"] if c.get("session") == full)
        self.assertEqual((card["col"], card["project"], card["email"]), ("ask", "garden", "anna@example.com"))
        with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board, "alive_windows", lambda pid: True):
            self.board.open(full)
        self.assertEqual(self.ran(*self.windows[0]), "claude attach 0a1b2c3d")

    def test_start_and_open(self):
        _, given = self.project()
        with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board, "alive_windows", lambda pid: True):
            self.board.start({**given, "open": True})
            self.board.start({**given, "key": "press-0002", "window": True, "text": "& calc"})
        self.assertEqual([self.ran(*w) for w in self.windows], ["claude attach 0a1b2c3d", "claude "])
        self.assertEqual(len(self.calls), 2)        # a window starts nothing in the background

    def installed(self):
        """Codex as npm puts it in Windows and an Antigravity."""
        folder = self.home / "npm"
        script = folder / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
        script.parent.mkdir(parents=True)
        for file in (script, folder / "node.exe", folder / "codex.cmd", folder / "agy.exe"):
            file.touch()
        self.board.program = lambda name: str(folder / {"codex": "codex.cmd", "agy": "agy.exe"}[name])
        return str(folder / "node.exe"), str(script), str(folder / "agy.exe")

    def test_others_start_in_a_window(self):
        _, given = self.project()
        node, script, agy = self.installed()
        self.board.run = lambda args, **o: subprocess.CompletedProcess(args, 0, b"  --no-daemon\n", b"")
        text = '--всё "сразу" & del | %PATH% $HOME `id`\nвторая строка'
        with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board, "alive_windows", lambda pid: True), \
                unittest.mock.patch.dict(os.environ, {"CLAUDECODE": "1", "CODEX_THREAD_ID": "x"}):
            self.assertEqual(self.board.choices()[0]["agents"], ["claude", "codex", "antigravity"])
            for n, (agent, words) in enumerate((("codex", text), ("antigravity", text), ("codex", "  "), ("antigravity", ""))):
                press = {**given, "key": f"press-100{n}", "agent": agent, "account": None, "text": words}
                begun = self.board.start(press)
                self.assertEqual((self.board.start(press), list(begun)), (begun, ["session"]))          # pressed twice
            with self.assertRaises(texts.Refusal) as said:
                self.board.start({**given, "agent": "codex", "text": "я" * (starting.LINE + 1)})
            self.assertEqual(said.exception.key, "board.too_long")
            self.assertRaises(texts.Refusal, self.board.start, {**given, "agent": "codex", "folder": str(self.home)})
            self.board.run = lambda args, **o: subprocess.CompletedProcess(args, 0, b"an older one", b"")
            self.board.start({**given, "agent": "codex", "key": "press-2000", "text": "x"})
            self.board.program = lambda name: None
            self.assertEqual(self.board.choices()[0]["agents"], ["claude"])
            with self.assertRaises(texts.Refusal) as said:
                self.board.start({**given, "agent": "antigravity", "key": "press-2001"})
            self.assertEqual((said.exception.key, "agy" in str(said.exception)), ("board.no_program", True))
        self.assertEqual([self.ran(*w).rstrip() for w in self.windows], [subprocess.list2cmdline(line) for line in (
            [node, script, "--no-daemon", "--", text], [agy, "--prompt-interactive", text], [node, script, "--no-daemon"], [agy], [node, script, "--", "x"])])
        self.assertFalse([a for a, _ in self.windows if "сразу" in " ".join(a)])
        self.assertEqual({(Path(o["cwd"]), o["creationflags"]) for _, o in self.windows}, {(Path(given["folder"]), 0x10)})
        self.assertFalse([k for _, o in self.windows for k in o["env"] if k.startswith(("CLAUDE", "CODEX_"))])

    def test_others_start_inside_the_program(self):
        """The card is there at once, and the chat found by its log takes its place under the same key."""
        _, given = self.project()
        node, script, agy = self.installed()
        self.board.run, self.board.awake = lambda args, **o: subprocess.CompletedProcess(args, 0, b"", b""), lambda: None

        def cards():
            self.board.refresh()
            return {c["term"]: c for c in self.board.data["cards"] if c.get("term")}

        def begin(n, agent, text):
            key = self.board.start({**given, "key": f"press-300{n}", "agent": agent, "account": None, "text": text, "here": True})["session"]
            return key, self.board.terminal({"session": key})
        with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board, "alive_windows", lambda pid: True):
            one, way = begin(1, "codex", "Полей  помидоры\nи огурцы")
            self.assertEqual((way["start"], way["folder"], way["attach"]), ([node, script, "--", "Полей  помидоры\nи огурцы"], given["folder"], False))
            two, _ = begin(2, "codex", "Полей помидоры и перец")
            three, _ = begin(3, "codex", "")
            four, way = begin(4, "antigravity", "Полей помидоры")
            self.assertEqual(way["start"], [agy, "--prompt-interactive", "Полей помидоры"])
        self.assertEqual(self.windows, [])
        new = cards()
        self.assertEqual({k: (c["col"], c["begins"], c["opens"], c["project"]) for k, c in new.items()},
                         {one: ("now", True, "here", "garden"), two: ("now", True, "here", "garden"), three: ("ask", False, "here", "garden"), four: ("now", True, "here", "garden")})
        self.assertEqual(self.board.feed(one)["items"][0]["what"], "Полей  помидоры\nи огурцы")
        self.assertEqual([self.board.feed(one, after=self.board.feed(one)["end"])["items"], self.board.feed(three)["items"]], [[], []])
        # The second one has written first, and a chat of the person in a window of its own has the same folder.
        now, folder = time.time(), given["folder"]
        said = lambda n, text, at=now: self.codex(n, ((self.now - at) / 60, "user", text), cwd=folder)
        ids = [said(1, "Полей помидоры и перец"), said(2, "Совсем другое"), said(3, "Полей помидоры и огурцы", now - 3600)]
        new = cards()
        self.assertEqual((new[two]["session"], new[two]["begins"], new[one]["session"], new[three]["session"]), (ids[0], True, one, three))
        ids.append(said(4, "Полей помидоры и огурцы"))
        # A chat without a task is known by the Enter in its terminal.
        self.board.opening.tell(three, enters=[now + 30])
        ids.append(said(5, "Привет", now + 31))
        new = cards()
        self.assertEqual([new[k]["session"] for k in (one, two, three, four)], [ids[3], ids[0], ids[4], four])
        self.assertFalse(new[one].get("opens"))
        # All of it is remembered, and the terminal of the chat goes on under the old key.
        again = opening.Openings(self.board.opening.file, self.board.store)
        self.assertEqual((again.behind(one), again.keys()[ids[0]], list(again.waiting())), (ids[3], two, [four]))

    def test_a_chat_that_does_not_open(self):
        _, given = self.project()
        self.installed()
        self.board.run, self.board.awake = lambda args, **o: subprocess.CompletedProcess(args, 0, b"", b""), lambda: None

        def stage(key):
            self.board.refresh()
            return next(((c["col"], c["begins"], c.get("note")) for c in self.board.data["cards"] if c.get("term") == key), None)
        begin = lambda n, text, **how: self.board.start({**given, "key": f"press-400{n}", "agent": "codex", "account": None, "text": text, **how})["session"]
        with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board, "alive_windows", lambda pid: True):
            here, empty = begin(1, "делай", here=True), begin(2, "", here=True)
            self.board.popen = lambda args, **o: types.SimpleNamespace(poll=lambda: 0)
            window = begin(3, "делай")
            self.assertEqual(stage(window), ("stuck", False, texts.say("board.opens_shut")))
            self.board.opening.tell(here, at=time.time() - opening.QUIET - 1)
            self.assertEqual(stage(here), ("stuck", False, texts.say("board.opens_quiet")))
            self.board.asks({"session": here, "on": True})
            card = next(c for c in self.board.data["cards"] if c["session"] == here)
            self.assertEqual((card["col"], card["trust"], card["q"]), ("ask", True, [texts.say("board.opens_trust")]))
            self.board.asks({"session": here, "on": False})
            self.assertEqual(stage(here), ("stuck", False, texts.say("board.opens_quiet")))
            self.board.opening.closed(here), self.board.opening.closed(empty)
            self.assertEqual((stage(here), stage(empty)), (("stuck", False, texts.say("board.opens_closed")), None))
            self.assertEqual(self.board.terminal({"session": here})["start"][-1], "делай")          # the same task again
            self.assertEqual(stage(here)[:2], ("now", True))

    def test_others_start_in_a_window_of_a_linux(self):
        home = self.home / "home" / "a"
        (home / "projects" / "Tea").mkdir(parents=True)
        self.codex(1, (9, "user", "a"), (8, "end", "Готово."), cwd="/home/a/projects/Tea", home=home)
        self.board.fixed.append(board.Place("Ubuntu", home, "/proc"))
        self.board.refresh()
        opened, text = [], '"; rm -rf ~ #\nчай'
        self.board.popen = lambda args, **o: opened.append((args, o))
        with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.dict(os.environ, {"WSLENV": "OLD/p"}):
            self.assertEqual((self.board.choices()[1]["agents"], self.board.choices()[1]["accounts"]), (["codex"], {}))
            self.board.start({"key": "press-0001", "place": "Ubuntu", "folder": "/home/a/projects/Tea", "agent": "codex", "text": text})
        (args, options), = opened
        self.assertNotIn("rm -rf", self.ran(args, options))
        args = [options["env"][starting.RUN], *options["env"][starting.WITH].split()]
        self.assertEqual((args[:7], args[9:11]), (["wsl.exe", "-d", "Ubuntu", "-u", "a", "--cd", "/home/a/projects/Tea"], ["bash", "-lic"]))
        self.assertEqual((options["env"]["EYEBRIGHT_TASK"], options["env"]["WSLENV"]), (text, "OLD/p:EYEBRIGHT_TASK/u"))

    @unittest.skipUnless(board.WIN, "a window of Windows")
    def test_a_window_stays_only_after_an_error(self):
        text, told = '--всё "сразу" & del | %PATH% $HOME `id` \\"\nвторая строка', self.home / "told"
        for code, program in ((0, sys.executable), (3, sys.executable), (0, str(self.home / "none.exe"))):
            told.unlink(missing_ok=True)
            script = f"import json, os, sys; open({str(told)!r}, 'w').write(json.dumps([sys.argv[1], [k for k in os.environ if k.startswith('EYEBRIGHT_')]])); sys.exit({code})"
            args, env = starting.kept([program, "-c", script, text], dict(os.environ))
            done = subprocess.run(args, env=env, input=b"echo STAYS\r\n", capture_output=True, timeout=60)
            self.assertEqual((done.returncode, b"STAYS" in done.stdout), (0, bool(code) or "none" in program), done)
            if "none" not in program:
                self.assertEqual(json.loads(told.read_text()), [text, []])
        with self.assertRaises(texts.Refusal) as said:
            starting.kept(["agy.exe", '"' * starting.LINE], {})
        self.assertEqual(said.exception.key, "board.too_long")

    @unittest.skipIf(board.WIN or not shutil.which("bash"), "a shell of Linux")
    def test_a_window_of_a_linux_stays_only_after_an_error(self):
        bin = self.home / "bin"
        bin.mkdir()
        for code in (0, 3):
            for name in ("codex", "agy"):
                (bin / name).write_text(f"#!/bin/sh\n[ \"$1\" = --help ] || exit {code}\n")
                (bin / name).chmod(0o755)
            opened = board.Place("Ubuntu", self.home, "/proc").claude(["resume", "x"], "/p", None, True, "codex")[0]
            for line in (["bash", "-c", *opened[opened.index("-lic") + 1:]], *(["bash", "-c", starting.linux_script(agent)] for agent in starting.OTHERS)):
                done = subprocess.run(line, env={**os.environ, "PATH": f"{bin}:{os.environ['PATH']}", "EYEBRIGHT_TASK": "x"}, input=b"echo STAYS; exit 5\n", capture_output=True, timeout=20)
                self.assertEqual((done.returncode, b"STAYS" in done.stdout), (0, bool(code)), done)

    @unittest.skipIf(board.WIN or not shutil.which("bash"), "a shell of Linux")
    def test_the_script_of_a_linux_gives_the_task_whole(self):
        bin, text = self.home / "bin", '--"всё" $(id) `id` \\ \'x\'\nчай'
        bin.mkdir()
        for name in ("codex", "agy"):
            (bin / name).write_text('#!/bin/sh\n[ "$1" = --help ] && echo "  --no-daemon" && exit\nprintf "%s|" "$@" >> "$OUT"\necho "[$EYEBRIGHT_TASK]" >> "$OUT"\n')
            (bin / name).chmod(0o755)
        told = []
        for agent, words in (("codex", text), ("codex", ""), ("antigravity", text), ("antigravity", "")):
            out = self.home / "out"
            out.unlink() if out.exists() else None
            subprocess.run(["bash", "-c", starting.linux_script(agent)], env={**os.environ, "PATH": f"{bin}:{os.environ['PATH']}", "OUT": str(out), "EYEBRIGHT_TASK": words},
                           stdin=subprocess.DEVNULL, timeout=20)
            told.append(out.read_text())
        self.assertEqual(told, [f"--no-daemon|--|{text}|[]\n", "--no-daemon|[]\n", f"--prompt-interactive|{text}|[]\n", "|[]\n"])

    def test_start_takes_only_what_the_board_knows(self):
        _, given = self.project()
        self.project("plain", git=False)
        folders = {p["project"]: p["folder"] for p in self.board.choices()[0]["projects"]}
        for change, key in (({"folder": str(self.home)}, "unknown_folder"), ({"folder": given["folder"] + "/../plain"}, "unknown_folder"), ({"place": "Moon"}, "unknown_folder"),
                            ({"account": "eve@example.com"}, "unknown_account"), ({"text": "я" * (starting.LONGEST + 1)}, "too_long"), ({"folder": folders["plain"], "copy": True}, "no_copy")):
            with self.assertRaises(texts.Refusal) as said:
                self.board.start({**given, "folder": folders["garden"], **change})
            self.assertEqual(said.exception.key, "board." + key)
        for change in ({"agent": "calc"}, {"key": ""}, {"key": 5}, {"text": ["x"]}):
            self.assertRaises(ValueError, self.board.start, {**given, **change})
        self.assertEqual(self.calls, [])

    @unittest.mock.patch.object(board, "WIN", False)
    def test_start_tells_what_is_wrong(self):
        _, given = self.project()
        for answer, key in (((1, "", "Workspace not trusted. Run `claude` in x once"), "not_trusted"), ((1, "", "error: unknown option '--bg'"), "old_claude"),
                            ((1, "", "boom"), "not_started"), ((0, "something new", ""), "not_started")):
            self.answer = answer
            with self.assertRaises(texts.Refusal) as said:
                self.board.start(given)
            self.assertEqual(said.exception.key, "board." + key)
        self.answer = (0, "backgrounded · 0a1b2c3d · x", "")
        self.assertEqual(self.board.start(given)["job"], "0a1b2c3d")        # a failed press may be repeated

        def gone(*_, **__):
            raise FileNotFoundError(2, "no")
        self.board.run = gone
        with self.assertRaises(texts.Refusal) as said:
            self.board.start({**given, "key": "press-0002"})
        self.assertEqual(said.exception.key, "board.no_claude")

    @unittest.mock.patch.object(board, "WIN", True)
    def test_a_folder_new_to_the_account_is_asked_about_in_a_window(self):
        """The person agrees in the window of Claude, and the same press starts the chat with its task."""
        _, given = self.project()
        file, no = next(iter(self.board.places.values())).settings()[0][0], (1, "", "Workspace not trusted. Run `claude` in x once")

        class Window:
            code = None
            def poll(self):
                return self.code
            def terminate(self):
                self.code = 0
        window = Window()
        self.board.popen = lambda args, **o: self.windows.append((args, o)) or window
        self.answer = no
        self.assertEqual([self.board.start(given), self.board.start(given)], [{"waits": True}] * 2)
        self.assertEqual((len(self.windows), len(self.calls)), (1, 1))      # one window, and Claude is not tried in vain
        self.assertEqual((Path(self.windows[0][1]["cwd"]), self.windows[0][1]["creationflags"]), (Path(given["folder"]), 0x10))
        self.assertNotIn(given["text"], str(self.windows))
        os.utime(file, (1, 1))
        self.assertEqual(self.board.start(given), {"waits": True})          # Claude has written there something else
        os.utime(file, (2, 2))
        self.answer = (0, "backgrounded · 0a1b2c3d · x", "")
        self.assertEqual(self.board.start(given)["job"], "0a1b2c3d")
        self.assertEqual((window.code, self.board.agreeing), (0, {}))       # the board closes the window it has opened

        window.code, self.answer = None, no
        self.assertEqual(self.board.start({**given, "key": "press-0002"}), {"waits": True})
        window.code = 1
        with self.assertRaises(texts.Refusal) as said:
            self.board.start({**given, "key": "press-0002"})
        self.assertEqual((said.exception.key, said.exception.facts, self.board.agreeing), ("board.not_agreed", {"why": "closed"}, {}))

        window.code = None
        self.assertEqual(self.board.start({**given, "key": "press-0003"}), {"waits": True})
        self.board.agreeing["press-0003"]["until"] = 0
        with self.assertRaises(texts.Refusal) as said:
            self.board.start({**given, "key": "press-0003"})
        self.assertEqual((said.exception.facts, self.board.agreeing), ({"why": "late"}, {}))

    @unittest.skipUnless(os.name == "nt", "only Windows spells one folder in two ways")
    def test_a_folder_may_be_spelled_anew_when_the_person_agrees(self):
        """Claude writes D:/a into its settings where the window of the board has D:\\a."""
        _, given = self.project()
        file = self.home / ".claude.json"
        linked, plain = self.folder("projects", "garden-new"), self.folder("projects", "kettle")
        self.board.link({"what": "add", "place": given["place"], "folder": given["folder"], "path": linked})

        def trust(*folders):
            file.write_text(json.dumps({**json.loads(file.read_text()), "projects": {f: {"hasTrustDialogAccepted": True} for f in folders}}))
        names = lambda: [p["folder"] for p in self.board.choices()[0]["projects"]]
        window = types.SimpleNamespace(poll=lambda: None, terminate=lambda: None)
        self.board.popen = lambda args, **o: window
        self.answer = (1, "", "Workspace not trusted. Run `claude` in x once")
        press = {**given, "folder": linked}
        self.assertEqual(self.board.start(press), {"waits": True})
        trust(Path(linked).as_posix())
        self.answer = (0, "backgrounded · 0a1b2c3d · x", "")
        self.assertEqual(self.board.start(press)["job"], "0a1b2c3d")
        self.assertIn(linked, names())              # a linked folder stays as the person has written it

        trust(Path(plain).as_posix())
        self.assertIn(Path(plain).as_posix(), names())
        self.board.shape({"what": "use", "place": given["place"], "folder": plain})
        self.planned(given, folder=plain)
        self.again()
        self.assertEqual(self.board.run_planned({"id": "plan-0001"})["job"], "0a1b2c3d")
        self.board.link({"what": "add", "place": given["place"], "folder": plain, "path": self.folder("projects", "kettle-two")})

    def test_start_in_linux(self):
        home, full = self.home / "home" / "a", "0a1b2c3d-0000-4000-8000-000000000002"
        (home / ".claude" / "sessions").mkdir(parents=True)
        (home / "projects" / "Tea" / ".git").mkdir(parents=True)
        (home / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "u2", "emailAddress": "bob@example.com"},
                                                       "projects": {f"/home/a/projects/{n}": {"hasTrustDialogAccepted": True} for n in ("Tea", "gone")}}))
        linux = board.Place("Ubuntu", home, str(self.home / "proc"))
        (self.home / "proc" / "77").mkdir(parents=True)
        self.board.fixed.append(linux)
        self.board.refresh()
        here = self.board.choices()[1]
        self.assertEqual((here["place"], here["projects"], list(here["accounts"])),
                         ("Ubuntu", [{"folder": "/home/a/projects/Tea", "project": "Tea", "key": "Tea", "git": True}], ["bob@example.com"]))
        calls, noise = [], "bash: cannot set terminal process group (1): Inappropriate ioctl for device\nbash: no job control in this shell\n"
        given = {"key": "press-0001", "place": "Ubuntu", "folder": "/home/a/projects/Tea", "agent": "claude", "account": "bob@example.com", "text": "$(rm -rf ~) \"чай\""}
        for code, err, key in ((127, "claude: not found", "no_claude"), (1, noise + "Workspace not trusted.", "not_trusted")):
            self.board.run = lambda args, **o: subprocess.CompletedProcess(args, code, b"", err.encode())
            with self.assertRaises(texts.Refusal) as said, unittest.mock.patch.object(board, "WIN", False):
                self.board.start(given)
            self.assertEqual(said.exception.key, "board." + key)

        def run(args, **o):
            calls.append((args, o["input"].decode()))
            (home / ".claude" / "sessions" / "77.json").write_text(json.dumps({"pid": 77, "sessionId": full, "kind": "bg", "jobId": "0a1b2c3d", "status": "busy", "cwd": given["folder"]}))
            return subprocess.CompletedProcess(args, 0, "backgrounded · 0a1b2c3d".encode(), noise.encode())
        self.board.run = run
        self.assertEqual(self.board.start(given)["session"], full)
        self.assertEqual((len(calls), calls[0][1]), (1, given["text"]))
        self.assertEqual(calls[0][0][:7], ["wsl.exe", "-d", "Ubuntu", "-u", "a", "--cd", given["folder"]])
        self.assertNotIn("rm -rf", " ".join(calls[0][0]))
        self.assertIn("-lic", calls[0][0])      # the chat finds what the settings of the person add to PATH
        self.assertIn("-lc", linux.claude(["stop", "0a1b2c3d"], None, None, False)[0])
        card = next(c for c in self.board.data["cards"] if c.get("session") == full)
        self.assertEqual((card["place"], card["project"], card["account"], card["col"]), ("Ubuntu", "Tea", "bob", "now"))

    def sleeping_linux(self):
        """A Linux with a project that runs only after it was started: (its place, what was run)."""
        home, runs, calls = self.home / "home" / "a", [], []
        (home / ".claude").mkdir(parents=True)
        (home / "projects" / "Tea" / ".git").mkdir(parents=True)
        (home / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "u2", "emailAddress": "bob@example.com"}, "projects": {"/home/a/projects/Tea": {"hasTrustDialogAccepted": True}}}))
        linux = board.Place("Ubuntu", home, str(self.home / "proc"))
        self.board.installed_linux = lambda: ["Ubuntu"]
        self.board.look_around = lambda: self.board.places.update({"Ubuntu": linux} if runs else {})

        def run(args, **o):
            calls.append(args)
            if args[-1] == "true":
                runs.append(1)
            return subprocess.CompletedProcess(args, 0, b"", b"")
        self.board.run = run
        self.board.popen = lambda args, **o: calls.append(args) or unittest.mock.Mock(poll=lambda: None)
        return linux, calls

    def test_a_linux_that_sleeps_is_offered_and_started_only_when_chosen(self):
        self.project()
        _, calls = self.sleeping_linux()
        here, there = self.board.offered()
        self.assertEqual((here["linux"], there), (False, {"place": "Ubuntu", "linux": True, "asleep": True, "projects": [], "accounts": {}, "agents": [], "models": {}}))
        self.assertTrue(self.board.projects()["places"][1]["asleep"])
        self.assertEqual(calls, [])
        self.assertEqual(self.refusal(self.board.wake, "Debian"), "board.unknown_folder")
        self.assertEqual(self.refusal(self.board.wake, self.places()), "board.unknown_folder")      # Windows is no Linux
        self.assertEqual(calls, [])
        self.board.wake("Ubuntu")
        there = self.board.offered()[1]
        self.assertEqual(([p["folder"] for p in there["projects"]], "asleep" in there), (["/home/a/projects/Tea"], False))
        self.assertEqual([c[:4] for c in calls], [["wsl.exe", "-d", "Ubuntu", "-e"]] * 2)
        self.assertEqual(calls[1][4], "sleep")      # or it would stop before the task is written
        held = self.board.kept_awake["Ubuntu"]
        self.board.wake("Ubuntu")
        held.terminate.assert_called_once()

    def test_a_linux_that_does_not_start_tells_why(self):
        _, calls = self.sleeping_linux()
        self.board.run = lambda args, **o: subprocess.CompletedProcess(args, 1, "Нет диска".encode("utf-8"), b"")
        self.assertEqual(self.refusal(self.board.wake, "Ubuntu"), "board.linux_not_started")
        self.board.run = unittest.mock.Mock(side_effect=subprocess.TimeoutExpired("wsl.exe", 90))
        self.assertEqual(self.refusal(self.board.wake, "Ubuntu"), "board.linux_not_started")
        self.assertEqual(calls, [])
        self.board.run = lambda args, **o: subprocess.CompletedProcess(args, 0, b"", b"")
        with unittest.mock.patch.object(board.time, "time", unittest.mock.Mock(side_effect=range(0, 10000, 10))):
            self.assertEqual(self.refusal(self.board.wake, "Ubuntu"), "board.linux_empty")

    def test_a_task_and_a_new_project_wake_their_linux(self):
        linux, calls = self.sleeping_linux()
        self.assertRaises(texts.Refusal, self.board.start, {"key": "press-0001", "place": "Ubuntu", "folder": "/home/a/projects/none", "agent": "claude", "account": "bob@example.com", "text": "чай"})
        self.assertEqual(calls[0][-1], "true")
        self.assertIn("Ubuntu", self.board.places)
        self.assertEqual(next(p for p in self.board.projects()["places"] if p["place"] == "Ubuntu")["base"], "/home/a/projects/")
        told = self.board.shape({"what": "new", "place": "Ubuntu", "path": "/home/a/projects/coffee", "name": "Кофе"})
        self.assertEqual(told, {"place": "Ubuntu", "folder": "/home/a/projects/coffee"})
        self.assertTrue((linux.home / "projects" / "coffee").is_dir())

    def test_computer_stays_awake_only_while_a_chat_works(self):
        asked = []
        self.board.awake = lambda: asked.append(1)
        self.chat("a", (2, "user", "делай"), (1, "agent", "Готово. Сливать?"))
        self.board.refresh()
        self.assertEqual(asked, [])
        self.project()
        self.board.start({"key": "press-0001", "place": next(iter(self.board.places)), "folder": self.board.choices()[0]["projects"][0]["folder"], "agent": "claude",
                          "account": "anna@example.com", "text": "Полей помидоры"})
        self.board.refresh()
        self.assertEqual(asked, [1])

    def test_trusted_folders_may_be_chosen(self):
        for name in ("fresh", "other", "gone"):
            (self.home / "projects" / name).mkdir(parents=True)
        shutil.rmtree(self.home / "projects" / "gone")
        path = lambda name: (self.home / "projects" / name).as_posix()
        account = json.loads((self.home / ".claude.json").read_text())
        account["projects"] = {path("fresh"): {"hasTrustDialogAccepted": True}, path("gone"): {"hasTrustDialogAccepted": True}, path("other"): {}}
        (self.home / ".claude.json").write_text(json.dumps(account))
        self.board.refresh()
        here = self.board.choices()[0]
        self.assertEqual(([p["project"] for p in here["projects"]], list(here["accounts"])), (["fresh"], ["anna@example.com"]))

    # Folders of projects.

    def places(self):
        return next(iter(self.board.places))

    def folder(self, *parts):
        made = self.home.joinpath(*parts)
        made.mkdir(parents=True, exist_ok=True)
        return str(made)

    def refusal(self, call, *given):
        with self.assertRaises(texts.Refusal) as said:
            call(*given)
        self.assertNotIn("{", said.exception.say("en"))
        return said.exception.key

    def projects(self):
        return {Path(p["folder"]).name: (p["key"], bool(p.get("gone")), bool(p.get("linked"))) for p in self.board.choices()[0]["projects"]}

    def test_a_project_has_several_folders(self):
        _, given = self.project()
        place, site = self.places(), self.folder("work", "site")
        told = self.board.link({"what": "add", "place": place, "folder": given["folder"], "path": f' "{site}" '})
        self.assertEqual(Path(told["folder"]), Path(site))
        self.assertEqual(self.projects(), {"garden": ("garden", False, False), "site": ("garden", False, True)})
        self.board.start({**given, "folder": told["folder"]})
        self.assertEqual(Path(self.calls[0][1]["cwd"]), Path(site))
        self.assertEqual({c["project"] for c in self.board.data["cards"]}, {"garden"})
        self.chat("inside", (3, "user", "делай"), (2, "agent", "Готово."), cwd=str(Path(site) / "src"))
        self.assertEqual(self.cards()["inside"]["project"], "garden")
        self.again()
        self.assertEqual(self.projects(), {"garden": ("garden", False, False), "site": ("garden", False, True)})
        self.board.link({"what": "drop", "place": place, "folder": told["folder"]})
        self.assertEqual(self.projects(), {"garden": ("garden", False, False)})
        self.assertTrue(Path(site).is_dir())
        self.assertRaises(ValueError, self.board.link, {"what": "drop", "place": place, "folder": given["folder"]})     # the only one

    def test_a_project_moves_with_its_chats_and_spending(self):
        _, given = self.project()
        self.spend("seen-garden.jsonl", (9, "r1", "claude-opus-5-6", 1_000_000, 0, 0, 0))
        fresh = self.folder("projects", "orchard")
        self.chat("later", (5, "user", "делай"), (4, "agent", "Готово."), cwd=fresh)
        self.spend("later.jsonl", (4, "r2", "claude-opus-5-6", 1_000_000, 0, 0, 0))
        self.board.refresh()
        self.assertEqual({p[0] for p in self.board.report({"days": "7"})["projects"]}, {"garden", "orchard"})
        rows = lambda: self.board.ledger.db.execute("SELECT * FROM spent ORDER BY key").fetchall() + self.board.ledger.db.execute("SELECT session,project FROM chat ORDER BY 1").fetchall()
        before = rows()
        os.rename(given["folder"], self.home / "moved")         # the person moves it, the board never does
        self.assertEqual(self.projects()["garden"], ("garden", True, False))
        self.assertEqual(self.refusal(self.board.start, given), "board.folder_gone")
        self.board.link({"what": "move", "place": self.places(), "folder": given["folder"], "path": fresh})
        self.board.refresh()
        self.assertEqual(rows(), before)
        self.assertEqual(self.projects(), {"orchard": ("garden", False, True)})
        self.assertEqual({c["project"] for c in self.board.data["cards"]}, {"garden"})
        for by in ("project", "model"):
            told = self.board.report({"days": "7", "by": by, "project": "garden"})
            self.assertEqual((told["projects"], [x[:3] for x in told["project"]], {c[4] for c in told["chat"]}), ([["garden", "garden"]], [["garden", "garden", 8.0]], {"garden"}))
        self.assertEqual(self.calls, [])
        # Again, and outside of `projects`: the chats of both old folders stay.
        self.board.links.at(self.places(), fresh)[1]["at"] -= 2 * board.linking.MISTAKE
        self.board.link({"what": "move", "place": self.places(), "folder": fresh, "path": str(self.home / "moved")})
        self.assertEqual(self.projects(), {"moved": ("garden", False, True)})
        self.assertEqual({c["project"] for c in self.board.data["cards"]}, {"garden"})
        shutil.rmtree(self.home / "moved")
        self.assertEqual(self.projects(), {"moved": ("garden", True, True)})

    def test_a_wrong_folder_is_taken_back(self):
        _, given = self.project()
        tea = self.folder("projects", "tea")
        self.chat("t", (5, "user", "делай"), (4, "agent", "Готово."), cwd=tea)
        self.board.refresh()
        place = self.places()
        told = self.board.link({"what": "move", "place": place, "folder": given["folder"], "path": tea})
        self.assertEqual(self.projects(), {"tea": ("garden", False, True)})
        self.board.link({"what": "move", "place": place, "folder": told["folder"], "path": given["folder"]})
        self.assertEqual(self.projects(), {"garden": ("garden", False, True), "tea": ("tea", False, False)})
        self.assertEqual(self.cards()["t"]["project"], "tea")

    # The tab "Projects".

    def shown(self):
        return {p["name"]: p for p in self.board.projects()["projects"]}

    def test_the_tab_knows_who_has_worked_where(self):
        _, given = self.project()
        self.spend("seen-garden.jsonl", (9, "r1", "claude-opus-5-6", 1_000_000, 0, 0, 0))
        self.board.refresh()
        told = self.board.projects()
        self.assertEqual([(p["place"], p["accounts"]) for p in told["places"]], [(self.places(), ["anna@example.com"])])
        one = told["projects"][0]
        self.assertEqual((one["key"], one["name"], one["been"], [c["session"] for c in one["chats"]]), ("garden", "garden", [["claude", "anna@example.com", 1]], ["seen-garden"]))
        self.assertEqual([(f["folder"], f["drop"], f["asks"]) for f in one["folders"]], [(given["folder"], False, ["anna@example.com"])])
        account = json.loads((self.home / ".claude.json").read_text())
        account["projects"] = {Path(given["folder"]).as_posix(): {"hasTrustDialogAccepted": True}}
        (self.home / ".claude.json").write_text(json.dumps(account))
        self.assertEqual(self.shown()["garden"]["folders"][0]["asks"], [])

    def test_a_project_is_named_on_the_tab(self):
        self.project()
        tea = self.folder("projects", "tea")
        self.chat("t", (5, "user", "делай"), (4, "agent", "Готово."), cwd=tea)
        self.board.refresh()
        name = lambda key, name: self.board.shape({"what": "name", "key": key, "name": name})
        name("garden", "  Мой   сад ")
        self.assertEqual({c["project"] for c in self.board.data["cards"]}, {"Мой сад", "tea"})
        self.assertEqual(self.refusal(name, "tea", "мой сад"), "board.name_taken")
        self.assertEqual(self.refusal(name, "nothing", "Чай"), "board.unknown_folder")
        name("garden", "")
        self.assertEqual((json.loads(self.board.titles.read_text(encoding="utf-8")), sorted(self.shown())), ({}, ["garden", "tea"]))
        self.board.titles.write_text('{"garden": "Сад",', encoding="utf-8")
        self.assertEqual(self.refusal(name, "garden", "Огород"), "board.names_damaged")
        self.assertEqual(self.board.titles.read_text(encoding="utf-8"), '{"garden": "Сад",')       # what the person has written is not lost

    def test_a_new_project(self):
        _, given = self.project()
        new = lambda path, name: self.board.shape({"what": "new", "path": str(path), "name": name})
        inside, outside = self.home / "projects" / "tea", self.home / "work" / "tea"
        self.assertEqual(self.refusal(new, outside, "Чай"), "board.folder_no_parent")
        self.assertEqual(self.refusal(new, inside, " "), "board.no_name")
        self.assertEqual(self.refusal(new, inside, "Garden"), "board.name_taken")
        self.assertEqual(self.refusal(new, given["folder"], "Чай"), "board.folder_taken")
        self.assertEqual(self.refusal(new, self.home, "Чай"), "board.folder_wide")
        self.assertFalse(inside.exists())
        told = new(inside, "Чай")
        self.assertTrue(inside.is_dir())
        self.assertEqual((self.shown()["Чай"]["key"], self.shown()["Чай"]["folders"][0]["folder"]), ("tea", told["folder"]))
        self.board.start({**given, "folder": told["folder"]})
        self.assertEqual(Path(self.calls[0][1]["cwd"]), inside)
        outside.mkdir(parents=True)
        (outside / "a.txt").write_text("a")
        new(outside, "Чайник")
        self.assertEqual((self.shown()["Чайник"]["key"], (outside / "a.txt").read_text()), ("tea 2", "a"))
        self.chat("far", (5, "user", "делай"), (4, "agent", "Готово."), cwd=str(outside))
        self.assertEqual(self.cards()["far"]["project"], "Чайник")
        self.again()
        self.assertEqual(sorted(self.shown()), ["garden", "Чай", "Чайник"])
        if board.WIN:
            for wrong in ("a:b", "a?b"):
                self.assertIn(self.refusal(new, str(inside) + "\\" + wrong, "Файл"), ("board.folder_wrong", "board.folder_not_made"))
            self.assertEqual(list(inside.iterdir()), [])
        # A mistake is taken back, and the folder stays.
        self.assertTrue(self.shown()["Чайник"]["folders"][0]["drop"])
        self.board.link({"what": "drop", "place": self.places(), "folder": str(outside)})
        self.assertNotIn("Чайник", self.shown())
        self.assertTrue(outside.is_dir())

    def test_the_chosen_folder_is_remembered(self):
        _, given = self.project()
        new = self.home / "projects" / "garden-new"
        new.mkdir()
        latest = lambda: max(self.shown()["garden"]["folders"], key=lambda f: f["used"])["folder"]
        self.assertEqual([f["used"] for f in self.shown()["garden"]["folders"]], [0])
        at = self.board.link({"what": "add", "place": given["place"], "folder": given["folder"], "path": str(new)})
        self.assertEqual(latest(), at["folder"])            # the one just linked
        use = lambda folder: self.board.shape({"what": "use", "place": given["place"], "folder": folder})
        self.assertEqual(self.refusal(use, str(self.home)), "board.unknown_folder")
        use(given["folder"])
        self.again()
        self.assertEqual(latest(), given["folder"])         # also when the program starts anew
        stamp = self.board.used.read_bytes()
        use(given["folder"])
        self.assertEqual(self.board.used.read_bytes(), stamp)
        # A chat begun in a folder makes it the first one; a planned task was chosen long ago and does not.
        self.board.start({**given, "folder": at["folder"], "key": "start-0001"})
        self.assertEqual(latest(), at["folder"])
        self.board.plan({**given, "id": "plan-0001", "new": True})
        self.board.run_planned({"id": "plan-0001"})
        self.assertEqual(latest(), at["folder"])
        # What is choosing a folder does not bring a project back from the archive; a damaged memory stops nothing.
        self.board.shape({"what": "hide", "key": "garden"})
        use(given["folder"])
        self.assertTrue(self.shown()["garden"]["hidden"])
        self.board.used.write_text('{"garden": {"%s": 5}}' % given["place"], encoding="utf-8")
        self.assertEqual(latest(), at["folder"])

    def test_a_project_is_taken_off_the_list(self):
        _, given = self.project()
        shape = lambda what, **more: self.board.shape({"what": what, **more})
        offered = lambda: [p["key"] for p in self.board.offered()[0]["projects"]]
        self.assertEqual(self.refusal(lambda: shape("hide", key="nothing")), "board.unknown_folder")
        shape("hide", key="garden")
        self.again()
        self.board.refresh()
        self.assertEqual((offered(), self.shown()["garden"]["hidden"], len(self.board.data["cards"])), ([], True, 1))
        self.assertTrue(Path(given["folder"]).is_dir())
        self.board.plan({**given, "id": "plan-0001", "new": True})
        self.assertEqual(offered(), ["garden"])         # or the planned task could not be changed
        self.board.unplan({"id": "plan-0001"})
        shape("show", key="garden")
        self.assertEqual((offered(), self.shown()["garden"]["hidden"]), (["garden"], False))
        # The same folder as a new project: it was only hidden.
        shape("hide", key="garden")
        shape("new", path=given["folder"], name="Сад")
        self.assertEqual((offered(), self.shown()["Сад"]["hidden"]), (["garden"], False))
        # The person writes there again.
        shape("hide", key="garden")
        self.assertEqual(offered(), [])
        self.chat("next", (-1, "user", "ещё"), cwd=given["folder"])
        self.board.refresh()
        self.assertEqual(offered(), ["garden"])

    def test_a_chat_in_a_folder_without_a_project(self):
        _, given = self.project()
        site = self.folder("work", "site")
        free = lambda path: self.board.shape({"what": "free", "path": str(path)})
        self.assertEqual(self.refusal(free, self.home / "work" / "none"), "board.folder_wrong")
        self.assertEqual(free(given["folder"])["folder"], given["folder"])        # it is a project already
        told = free(site)
        self.assertEqual(free(site), told)
        self.board.start({**given, "folder": told["folder"]})
        self.assertEqual(Path(self.calls[0][1]["cwd"]), Path(site))
        shared = texts.say("board.shared")
        self.assertEqual((self.shown()[shared]["key"], len(self.shown()[shared]["folders"])), ("", 1))
        self.chat("far", (5, "user", "делай"), (4, "agent", "Готово."), cwd=site)
        self.assertEqual(self.cards()["far"]["project"], shared)
        # Later a project takes it.
        self.board.link({"what": "add", "place": self.places(), "folder": given["folder"], "path": site})
        self.assertEqual((self.cards()["far"]["project"], shared in self.shown()), ("garden", False))
        # A folder inside a project belongs to it all the same.
        free(self.folder("projects", "garden", "docs"))
        self.assertEqual(len(self.shown()["garden"]["folders"]), 3)

    def test_another_account_goes_on(self):
        _, given = self.project()
        cwd = given["folder"]
        self.chat("old", (90, "user", "Сделай грядку\nв тени"), *((80 - n, "agent" if n % 2 else "user", f"слово {n} " + "я" * 900) for n in range(12)),
                  (9, "tool", {"name": "Edit", "input": {"file_path": cwd + "/bed.txt"}}), (8, "agent", "Посадил укроп. Дальше петрушка."), cwd=cwd)
        self.board.refresh()
        before = (self.home / ".claude" / "projects" / "p" / "old.jsonl").read_bytes()
        text = self.board.hand_over("old", "ru")["text"]
        for part in ("«Чат old»", "Claude (anna)", cwd, "С чего начали:\nСделай грядку\nв тени", "Агент: Посадил укроп. Дальше петрушка.", "- bed.txt", "old.jsonl"):
            self.assertIn(part, text)
        self.assertNotIn("слово 1 ", text)
        self.assertLess(len(text), 12_000)
        self.assertIn("The last messages:", self.board.hand_over("old", "en")["text"])
        self.assertEqual((self.home / ".claude" / "projects" / "p" / "old.jsonl").read_bytes(), before)
        self.assertEqual(self.refusal(self.board.hand_over, "nobody", "ru"), "board.no_chat")

    def test_only_a_folder_that_is_here_is_linked(self):
        _, given = self.project()
        place, tea, site = self.places(), self.folder("projects", "tea"), self.folder("work", "site")
        self.chat("t", (5, "user", "делай"), (4, "agent", "Готово."), cwd=tea)
        self.board.refresh()
        link = lambda path, **more: self.board.link({"what": "add", "place": place, "folder": given["folder"], "path": path, **more})
        (self.home / "file.txt").touch()
        for path in ("", "work/site", str(self.home / "none"), str(self.home / "file.txt"), "\\\\server\\share", "//server/share", "\\\\?\\C:\\Windows", site + "\n& calc", site + "\0"):
            self.assertEqual(self.refusal(link, path), "board.folder_wrong", path)
        for path in (str(self.home), Path(self.home).anchor):
            self.assertEqual(self.refusal(link, path), "board.folder_wide", path)
        self.assertEqual(self.refusal(lambda: link(site, folder=str(self.home))), "board.unknown_folder")
        self.assertEqual(self.refusal(lambda: link(site, place="Moon")), "board.unknown_folder")
        self.assertRaises(ValueError, link, 5)
        self.assertRaises(ValueError, link, site, what="erase")
        self.assertFalse((self.home / "board-folders.json").exists())
        link(site, folder=next(p["folder"] for p in self.board.choices()[0]["projects"] if p["key"] == "tea"))
        self.assertEqual(self.refusal(link, site), "board.folder_taken")
        self.assertEqual(self.refusal(link, tea), "board.folder_taken")         # it has folders of its own

    def test_links_of_a_linux_and_a_damaged_file(self):
        home = self.home / "home" / "a"
        (home / "projects" / "Tea").mkdir(parents=True)
        (home / "work" / "tea").mkdir(parents=True)
        linux = board.Place("Ubuntu", home, "/proc")
        settle = lambda path: board.linking.settle(path, [linux])[1]
        self.assertEqual([settle(p) for p in ("/home/a/work/tea/", "\\\\wsl.localhost\\Ubuntu\\home\\a\\work\\tea", "//wsl$/ubuntu/home/a/work/tea")], ["/home/a/work/tea"] * 3)
        self.assertEqual([self.refusal(settle, p) for p in ("/home/a", "/", "\\\\wsl$\\Debian\\home\\a\\work\\tea", "/home/a/work\\tea", "C:\\Windows")],
                         ["board.folder_wide"] * 2 + ["board.folder_wrong"] * 3)
        for text in ("{broken", "[]"):
            (self.home / "links.json").write_text(text)
            self.assertEqual(board.linking.Links(self.home / "links.json").all, {})
            self.assertEqual((self.home / "links.damaged").read_text(), text)
        links = board.linking.Links(self.home / "links.json")
        links.add("Tea", "Ubuntu", "/home/a/work/tea")
        links.add("garden", "Windows", "D:\\")
        self.assertEqual(links.whose("Ubuntu", "/home/a/work/tea/src", ""), "Tea")
        self.assertEqual(links.whose("Windows", "/home/a/work/tea/src", "x"), "x")
        self.assertEqual([links.whose("Windows", p, n) for p, n in (("d:/Projects/other/src", "other"), ("D:\\Downloads", ""))], ["other", "garden"])

    # Tasks that wait for their start.

    def planned(self, given, **more):
        self.board.plan({**{k: v for k, v in given.items() if k != "key"}, "id": "plan-0001", "new": True, "copy": False, **more})
        return self.board.data["planned"]

    def again(self):
        """The program starts anew."""
        run, popen = self.board.run, self.board.popen
        self.board.ledger.close()
        self.board = board.Board(self.board.fixed, self.home / "cache.json", self.home)
        self.board.program, self.board.run, self.board.popen = lambda name: None, run, popen
        self.board.refresh()

    def test_a_planned_task_waits_and_starts_once(self):
        full, given = self.project()
        text = '--всё "сразу" & del\nвторая строка'
        task, = self.planned(given, text=text, copy=True)
        self.assertEqual((task["project"], task["account"], task["email"], task["text"], task["copy"], self.calls), ("garden", "anna", "anna@example.com", text, True, []))
        self.assertEqual(len(self.planned(given, text=text, copy=True)), 1)         # pressed twice
        self.again()
        self.assertEqual(self.board.data["planned"], [task])
        quick, told = self.board.run, []
        self.board.run = lambda *a, **o: (time.sleep(0.05), quick(*a, **o))[1]
        threads = [threading.Thread(target=lambda: told.append(self.board.run_planned({"id": "plan-0001"}))) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual((told, len(self.calls)), ([{"job": "0a1b2c3d", "session": full}] * 4, 2))
        self.assertEqual((self.calls[0][1]["input"].decode(), Path(self.calls[0][1]["cwd"])), (text, Path(given["folder"])))
        self.assertEqual(json.loads(self.calls[0][0][-1])["worktree"], {"bgIsolation": "worktree"})
        self.assertEqual(self.board.data["planned"], [])
        self.assertEqual([c.get("session") for c in self.board.data["cards"]].count(full), 1)
        self.assertEqual(self.refusal(lambda: self.planned(given)), "board.no_card")       # it has begun already
        self.again()
        self.assertEqual(self.board.data["planned"], [])
        self.assertEqual(self.refusal(self.board.run_planned, {"id": "plan-0001"}), "board.no_card")

    def test_a_release_is_held_in_the_words_of_the_task(self):
        _, given = self.project()
        said = lambda: self.calls[0][1]["input"].decode()
        self.board.start({**given, "text": "  ", "hold": True})      # nothing to hold without a task
        self.assertEqual(said(), "")
        self.calls.clear()
        self.board.start({**given, "key": "press-0003", "release": True})       # without the tick there are no words: a version comes out by the rules of the person
        self.assertEqual(said(), given["text"])
        self.calls.clear()
        self.board.start({**given, "key": "press-0002", "hold": True, "lang": "en"})
        self.assertEqual(said(), given["text"] + "\n\n" + texts.say("board.hold", "en"))
        self.calls.clear()
        task, = self.planned(given, hold=True)
        self.assertEqual((task["text"], task["hold"]), (given["text"], True))        # kept apart: it can still be taken back
        self.again()
        self.board.run_planned({"id": "plan-0001"})
        self.assertEqual(said(), given["text"] + "\n\n" + texts.say("board.hold"))

    def test_what_was_chosen_goes_to_the_chat_only_when_it_has_begun(self):
        full, given = self.project()
        for key in ("l1", "l2"):
            self.mark(key, "later", session=None, planned=self.now)
        self.assertEqual(self.refusal(self.board.start, {**given, "folder": "nowhere", "marks": ["l1"]}), "board.unknown_folder")
        self.assertEqual(set(self.left()), {"l1", "l2"})
        self.board.start({**given, "marks": ["l1"]})
        self.assertEqual({x["id"] for x in self.board.data["left"]}, {"l2"})
        self.assertEqual(mark.read(self.board.marks)["l1"]["given"]["session"], full)
        self.assertRaises(ValueError, self.board.start, {**given, "key": "press-0003", "marks": "l2"})

    def test_a_planned_task_is_changed_and_deleted(self):
        _, given = self.project()
        self.planned(given)
        self.planned(given, id="plan-0002", text="Второе")
        self.board.plan({**given, "id": "plan-0001", "text": "Полей огурцы", "copy": False})
        self.assertEqual([t["text"] for t in self.board.data["planned"]], ["Полей огурцы", "Второе"])
        self.board.unplan({"id": "plan-0001"})
        self.assertEqual([t["id"] for t in self.board.data["planned"]], ["plan-0002"])
        for call in (lambda: self.board.unplan({"id": "plan-0001"}), lambda: self.planned(given, new=False), lambda: self.board.run_planned({"id": "plan-0001"})):
            self.assertEqual(self.refusal(call), "board.no_card")
        for change, key in (({"text": " \n"}, "plan_empty"), ({"text": "я" * (starting.LONGEST + 1)}, "too_long"), ({"agent": "codex", "text": "я" * (starting.LINE + 1)}, "too_long"),
                            ({"folder": str(self.home)}, "unknown_folder"), ({"place": "Moon"}, "unknown_folder"), ({"account": "eve@example.com"}, "unknown_account")):
            self.assertEqual(self.refusal(lambda: self.planned(given, id="plan-0003", **change)), "board." + key)
        for change in ({"agent": "calc"}, {"id": "x"}, {"id": 5}, {"text": None}, {"account": None}):
            self.assertRaises(ValueError, self.planned, given, **{"id": "plan-0003", **change})
        self.assertEqual((len(self.board.data["planned"]), self.calls), (1, []))

    @unittest.mock.patch.object(board, "WIN", False)
    def test_a_planned_task_that_fails_stays_with_the_reason(self):
        _, given = self.project()
        self.planned(given)
        self.answer = (1, "", "boom")
        self.assertEqual(self.refusal(self.board.run_planned, {"id": "plan-0001"}), "board.not_started")
        self.again()
        task, = self.board.data["planned"]
        self.assertEqual((task["text"], task["error"]), (given["text"], {"code": "board.not_started", "given": {"error": "boom"}}))

        def slow(*_, **__):
            raise subprocess.TimeoutExpired("claude", 120)
        quick, self.board.run = self.board.run, slow
        self.assertRaises(subprocess.TimeoutExpired, self.board.run_planned, {"id": "plan-0001"})
        self.assertIn("120", self.board.data["planned"][0]["error"]["given"]["error"])
        self.board.run = quick
        os.rename(given["folder"], self.home / "moved")
        self.assertEqual(self.refusal(self.board.run_planned, {"id": "plan-0001"}), "board.folder_gone")
        self.board.link({"what": "move", "place": given["place"], "folder": given["folder"], "path": str(self.home / "moved")})      # the task goes with its project
        self.assertEqual((Path(self.board.data["planned"][0]["folder"]), self.board.data["planned"][0]["project"]), (self.home / "moved", "garden"))
        self.answer = (0, "backgrounded · 0a1b2c3d · x", "")
        self.assertEqual(self.board.run_planned({"id": "plan-0001"})["job"], "0a1b2c3d")
        self.assertEqual(self.board.data["planned"], [])

    @unittest.mock.patch.object(board, "WIN", True)
    def test_a_planned_task_waits_for_the_trust(self):
        _, given = self.project()
        window = types.SimpleNamespace(code=None, poll=lambda: window.code, terminate=lambda: setattr(window, "code", 0))
        self.board.popen = lambda args, **o: window
        self.planned(given)
        self.answer = (1, "", "Workspace not trusted. Run `claude` in x once")
        press = lambda: self.board.run_planned({"id": "plan-0001"})
        self.assertEqual([press(), press()], [{"waits": True}] * 2)
        self.assertEqual([self.refusal(call) for call in (lambda: self.planned(given), lambda: self.board.unplan({"id": "plan-0001"}))], ["board.is_starting"] * 2)
        window.code = 1
        self.assertEqual(self.refusal(press), "board.not_agreed")
        self.assertEqual(self.board.data["planned"][0]["error"]["code"], "board.not_agreed")
        window.code = None
        self.assertEqual(press(), {"waits": True})
        self.assertNotIn("error", self.board.data["planned"][0])
        os.utime(next(iter(self.board.places.values())).settings()[0][0], (2, 2))
        self.answer = (0, "backgrounded · 0a1b2c3d · x", "")
        self.assertEqual((press()["job"], self.board.data["planned"]), ("0a1b2c3d", []))

    @unittest.mock.patch.object(board, "WIN", True)
    def test_claude_asks_about_a_new_folder_inside_the_program(self):
        """No window comes. The task waits on the disk and begins by itself after a yes, also when the program has started anew meanwhile."""
        _, given = self.project()
        file, no = self.home / ".claude.json", (1, "", "Workspace not trusted. Run `claude` in x once")
        ready = (0, "backgrounded · 0a1b2c3d · x", "")

        def trust(folder):
            file.write_text(json.dumps({**json.loads(file.read_text()), "projects": {folder: {"hasTrustDialogAccepted": True}}}))
        key, self.answer = given["key"], no
        press, run = {**given, "here": True}, lambda: self.board.run_planned({"id": key, "here": True})
        asks = {"waits": True, "asks": key}
        self.assertEqual([self.board.start(press), run(), run()], [asks] * 3)
        self.assertEqual((len(self.calls), self.windows), (1, []))
        task, = self.board.data["planned"]
        self.assertTrue(task["trust"])
        self.assertEqual((task["text"], "error" in task), (given["text"], False))
        self.assertIn("trust-" + key, [w["id"] for w in self.board.state()["waits"]])
        way = self.board.terminal({"session": key, "look": True})
        self.assertEqual((way["start"][1:], Path(way["folder"]), way["attach"]), ([], Path(given["folder"]), True))

        trust((self.home / "projects" / "garden-other").as_posix())      # not this one
        self.assertEqual((run(), len(self.calls)), (asks, 2))
        self.again()
        self.assertEqual(run(), asks)
        trust(Path(given["folder"]).as_posix())
        self.assertEqual((run(), len(self.calls)), ({**asks, "agreed": True}, 3))
        self.answer = ready
        self.assertEqual((run()["job"], self.board.data["planned"], self.board.agreeing), ("0a1b2c3d", [], {}))
        self.assertEqual(self.calls[3][1]["input"].decode(), given["text"])

    @unittest.mock.patch.object(board, "WIN", True)
    def test_the_question_about_a_folder_has_other_ends(self):
        _, given = self.project()
        file, key, self.answer = self.home / ".claude.json", given["key"], (1, "", "Workspace not trusted")
        run = lambda: self.board.run_planned({"id": key, "here": True})
        self.assertIn("asks", self.board.start({**given, "text": "", "here": True}))        # a chat may begin without words
        self.assertTrue(self.board.data["planned"][0]["title"])
        # Trusted, and still refused: the person is not asked in a circle, and the task becomes an ordinary one with the reason on it.
        file.write_text(json.dumps({**json.loads(file.read_text()), "projects": {Path(given["folder"]).as_posix(): {"hasTrustDialogAccepted": True}}}))
        self.assertTrue(run()["agreed"])
        self.assertEqual(self.refusal(run), "board.still_not_trusted")
        task, = self.board.data["planned"]
        self.assertEqual((task["error"]["code"], "trust" in task), ("board.still_not_trusted", False))
        self.assertIn("asks", run())
        self.board.unplan({"id": key})
        self.assertEqual(self.board.data["planned"], [])
        # A page in a browser has no terminal: the same task asks in a window.
        self.board.start({**given, "key": "press-0002", "here": True})
        window = types.SimpleNamespace(code=None, poll=lambda: window.code, terminate=lambda: setattr(window, "code", 0))
        self.board.popen = lambda args, **o: self.windows.append(args) or window
        self.assertEqual(self.board.run_planned({"id": "press-0002"}), {"waits": True})
        self.assertEqual(len(self.windows), 1)
        self.assertIn("asks", self.board.run_planned({"id": "press-0002", "here": True}))
        self.assertEqual(window.code, 0)

    def test_planned_tasks_are_not_lost_by_the_disk(self):
        _, given = self.project()
        self.planned(given)
        with unittest.mock.patch.object(board.keeping.os, "replace", side_effect=PermissionError(13, "busy")):
            self.assertEqual(self.refusal(lambda: self.planned(given, id="plan-0002")), "board.not_saved")
        self.assertEqual(len(self.board.data["planned"]), 1)
        file = self.home / "board-planned.json"
        file.write_text(file.read_text(encoding="utf-8")[:-5], encoding="utf-8")
        self.again()
        self.assertEqual(self.board.data["planned"], [])
        self.assertIn("Полей помидоры", (self.home / "board-planned.damaged").read_text(encoding="utf-8"))

    # What is inside a chat.

    def test_feed(self):
        key, home = "0a1b2c3d-0000-4000-8000-000000000003", "D:\\projects\\garden"
        tool = lambda name, **given: (5, "tool", {"name": name, "input": given})
        self.chat(key, (9, "user", "Полей <b>помидоры</b>"), (9, "user", "<system-reminder>тайное</system-reminder>"), (8, "agent", "Сначала посмотрю."), tool("Read", file_path=home + "\\beds\\one.md"),
                  tool("Edit", file_path="D:\\projects\\garden-wt\\x.md", new_string="секрет"), tool("Bash", command="ls\n-la", description="Look around"), tool("mcp__hose__open"),
                  tool("AskUserQuestion", questions=[{"question": "Удобрить?", "options": [{"label": "Да"}, {"label": "Нет"}]}]), (4, "user", "[Request interrupted by user]"), (3, "error", "You've hit your limit"))
        self.board.refresh()
        told = self.board.feed(key)
        self.assertEqual([(i["kind"], i["what"]) for i in told["items"]], [
            ("me", "Полей <b>помидоры</b>"), ("say", "Сначала посмотрю."), ("did", ["read", "beds\\one.md"]), ("did", ["edit", "D:\\projects\\garden-wt\\x.md"]), ("did", ["run", "Look around"]),
            ("did", ["other", "hose: open"]), ("ask", "Удобрить?\n– Да\n– Нет"), ("cut", ""), ("stop", "You've hit your limit")])
        self.assertNotIn("секрет", json.dumps(told, ensure_ascii=False))
        self.assertEqual((told["start"], told["older"]), (0, False))
        # Then only what is new, and never half a line.
        self.assertEqual(self.board.feed(key, after=told["end"])["items"], [])
        self.chat(key, (1, "agent", "Полил."))
        log = self.home / ".claude" / "projects" / "p" / f"{key}.jsonl"
        whole = log.stat().st_size
        with open(log, "ab") as out:
            out.write(b'{"type":"assistant","timest')
        new = self.board.feed(key, after=told["end"])
        self.assertEqual(([i["what"] for i in new["items"]], new["end"]), (["Полил."], whole))
        self.assertEqual(self.board.feed(key)["end"], whole)
        # A log written anew is read from its end.
        log.write_text("", encoding="utf-8")
        self.chat(key, (1, "agent", "Заново."))
        self.assertEqual([i["what"] for i in self.board.feed(key, after=whole)["items"]], ["Заново."])
        for wrong in ("../../x", "0a1b2c3d-0000-4000-8000-00000000000f"):
            self.assertRaises(texts.Refusal, self.board.feed, wrong)

    def test_a_question_put_on_the_board_is_a_question_in_the_feed(self):
        ran = board.feed.ran
        self.assertEqual(ran('sh ~/.claude/skills/board/mark.sh ask --title "Макет" --q "Вариант \\"1\\" или 2?" --link docs/a.html --q \'Имя?\' --why "x"'), 'Вариант "1" или 2?\nИмя?\n`docs/a.html`')
        self.assertEqual(ran('& "$HOME\\.claude\\skills\\board\\mark.cmd" ask --title "М" --q "Так?" --link "D:\\new\\a b.html"'), "Так?\n`D:\\new\\a b.html`")
        self.assertEqual(ran('mark.sh ask --title T --q "Да?" --link https://example.com/a'), "Да?\nhttps://example.com/a")
        for other in ("mark.sh later --title T", "mark.sh list", 'grep -n "mark.sh ask" x', "ask --q x", ""):
            self.assertEqual(ran(other), "")
        key, command = "0a1b2c3d-0000-4000-8000-000000000005", 'sh mark.sh ask --title T --q "Да?"'
        self.chat(key, (9, "user", "делай"), (8, "tool", {"name": "Bash", "input": {"command": command, "description": "Ask"}}))
        self.chat(key, (7, "agent", "Смотрите a/b.html"), cwd="D:\\projects\\garden\\.claude\\worktrees\\beds")
        codex = self.codex(1, (9, "user", "Полей"), (8, "event", {"type": "item_completed", "item": {"type": "CommandExecution", "command": ["bash", "-lc", command]}}))
        self.board.refresh()
        told = self.board.feed(key)["items"]
        self.assertEqual([(i["kind"], i["what"], i.get("cwd")) for i in told[1:]], [("ask", "Да?", None), ("say", "Смотрите a/b.html", "D:\\projects\\garden\\.claude\\worktrees\\beds")])
        self.assertEqual([i["kind"] for i in self.board.feed(codex)["items"]], ["me", "ask"])

    # Files and pages a chat speaks of.

    def test_where_a_file_is(self):
        links = {"D:\\p\\away": "\\\\server\\share", "D:\\p\\far": "\\\\?\\UNC\\server\\share", "D:\\p\\near": "\\\\?\\E:\\q", "D:\\p\\up": "..\\z", "D:\\p\\round": "D:\\p\\round", "D:\\p\\a.html": "D:\\p\\calc.exe",
                 "D:\\p\\net": "N:\\x", "D:\\p\\disk": "\\\\?\\Volume{1}\\"}

        def link(path):
            if path not in links:
                raise OSError
            return links[path]
        home = board.Place("Windows", "C:\\Users\\a")
        linux = board.Place("Ubuntu", "x", "\\\\wsl.localhost\\Ubuntu\\proc")
        linux.real, linux.linux_home = lambda path: "\\\\wsl.localhost\\Ubuntu" + path, lambda: "/home/a"

        def at(path, folder="D:\\p", place=home):
            return showing.where(path, folder, place, near=lambda drive: drive != "N:\\", link=link)
        for path, real in (("m/a.md", "D:\\p\\m\\a.md"), ("..\\b.md", "D:\\b.md"), ("E:\\x y\\b.md", "E:\\x y\\b.md"), ("/e/x/b.md", "E:\\x\\b.md"), ("near/b.md", "E:\\q\\b.md"), ("up/b.md", "D:\\z\\b.md"),
                           ("a.html", "D:\\p\\calc.exe"), ("disk/b.md", "D:\\p\\disk\\b.md")):
            self.assertEqual(at(path), real)
        for path in ("\\\\server\\b.md", "//server/x/b.md", "\\\\?\\UNC\\server\\x\\b.md", "\\\\.\\pipe\\b.md", "away/b.md", "far/b.md", "net/b.md", "round/b.md", "N:\\b.md", "calc.exe:b.md", "a\0.md", "*.md"):
            self.assertIsNone(at(path), path)
        self.assertIsNone(at("b.md", None))
        for path, real in (("m/a.md", "\\\\wsl.localhost\\Ubuntu\\p\\m\\a.md"), ("../../../b.md", "\\\\wsl.localhost\\Ubuntu\\b.md"), ("~/b.md", "\\\\wsl.localhost\\Ubuntu\\home\\a\\b.md"), ("//server/b.md", "\\\\wsl.localhost\\Ubuntu\\server\\b.md"),
                           ("/mnt/e/x/b.md", "E:\\x\\b.md")):
            self.assertEqual(at(path, "/p", linux), real)
        for path in ("..\\..\\..\\server\\b.md", "\\\\server\\x\\b.md", "C:\\b.md", "a:b.md", "/mnt/n/b.md"):
            self.assertIsNone(at(path, "/p", linux), path)
        # A link may be called a page and lead to a program.
        for path, there, key in (("a.html", True, "no_file"), ("calc.exe", True, "not_shown"), ("a.html.lnk", True, "not_shown"), ("b.md", False, "no_file")):
            with self.assertRaises(texts.Refusal) as said:
                showing.find(path, ["D:\\p"], home, there=lambda file: there, near=lambda drive: True, link=link)
            self.assertEqual(said.exception.key, "board." + key)

    @unittest.skipUnless(board.WIN, "opens files of Windows")
    def test_look(self):
        key, garden, copy = "0a1b2c3d-0000-4000-8000-000000000006", self.home / "garden", self.home / "copy"
        for folder in (garden, copy):
            folder.mkdir()
        (garden / "план.html").write_text("x")
        (copy / "new.md").write_text("x")
        (garden / "run.cmd").write_text("x")
        subprocess.run(["cmd.exe", "/c", "mklink", "/J", str(garden / "way"), str(copy)], check=True, capture_output=True)
        self.chat(key, (9, "user", "делай"), (8, "agent", "Готово."), cwd=str(garden))
        mark.write(self.board.marks, {"id": "abcde", "col": "ask", "at": self.now, "title": "Макет", "q": ["Так?"], "cwd": str(garden), "link": str(garden / "план.html")})
        self.board.refresh()
        shown = []
        self.board.reveal = shown.append
        self.assertEqual(next(c for c in self.board.data["cards"] if c["id"] == "abcde")["link"], str(garden / "план.html"))
        for given in ({"id": "abcde"}, {"id": key, "path": "план.html"}, {"id": key, "path": "new.md", "cwd": str(copy)}, {"id": key, "path": "план.html", "cwd": str(copy)}, {"id": key, "path": "way/new.md"}):
            self.board.look(given)
        self.assertEqual([Path(f).name for f in shown], ["план.html", "план.html", "new.md", "план.html", "new.md"])
        self.assertEqual(Path(shown[-1]).parent.name, "copy")
        for given in ({"id": key, "path": "run.cmd"}, {"id": key, "path": "none.md"}, {"id": "nobody", "path": str(garden / "план.html")}, {"id": key}, {"id": key, "path": 5}, {"id": key, "path": "план.html", "cwd": 5}):
            self.assertRaises(ValueError, self.board.look, given)
        self.assertEqual(len(shown), 5)

        def fails(file):
            raise OSError
        self.board.reveal = fails
        with self.assertRaises(texts.Refusal) as said:
            self.board.look({"id": "abcde"})
        self.assertEqual(said.exception.key, "board.no_viewer")

    def test_a_mark_with_a_link(self):
        page = self.home / "a.html"
        page.write_text("x")
        with unittest.mock.patch.object(sys, "stdout"), unittest.mock.patch.object(sys, "stderr"):
            for link in (str(page), "https://example.com/a"):
                mark.main(["ask", "--title", link, "--q", "Так?", "--link", link])
            for wrong in (str(self.home / "none.html"), str(self.home), "javascript:alert(1)", "file:///a.html"):
                self.assertRaises(SystemExit, mark.main, ["ask", "--title", "T", "--q", "Так?", "--link", wrong])
        self.assertEqual([i["link"] for i in mark.read(mark.store()).values()], [str(page), "https://example.com/a"])

    def test_long_feed_in_pieces(self):
        key = "0a1b2c3d-0000-4000-8000-000000000004"
        self.chat(key, *((500 - i, "agent", f"{i} " + "слово " * (400 if i % 50 else 9000)) for i in range(300)))
        self.board.refresh()
        with unittest.mock.patch.object(board.feed, "PIECE", 30_000), unittest.mock.patch.object(board.feed, "MOST", 400_000):
            told = self.board.feed(key)
            seen, steps = told["items"], 0
            self.assertTrue(len(seen) < 300 and told["older"])
            while told["older"]:
                told, steps = self.board.feed(key, before=told["start"]), steps + 1
                seen = told["items"] + seen
                self.assertLess(steps, 100)
        self.assertEqual([int(i["what"].split()[0]) for i in seen], list(range(300)))
        self.assertLessEqual(max(len(i["what"]) for i in seen), board.feed.LONG + 1)

    def test_feed_of_codex(self):
        done = lambda **item: (7, "event", {"type": "item_completed", "item": item})
        key = self.codex(1, (9, "user", "Полей"), done(type="CommandExecution", command=["bash", "-lc", "ls beds"], aggregated_output="тайное"),
                         done(type="FileChange", changes={"D:\\projects\\garden\\a.md": {"type": "add"}, "D:\\projects\\garden\\b.md": {"type": "update"}}), done(type="Reasoning"),
                         (6, "item", {"type": "function_call", "name": "request_user_input", "arguments": json.dumps({"questions": [{"question": "Удобрить?"}]})}),
                         (5, "end", "Полил."), (4, "error", {"message": "Лимит"}))
        self.board.refresh()
        self.assertEqual([(i["kind"], i["what"]) for i in self.board.feed(key)["items"]], [
            ("me", "Полей"), ("did", ["run", "ls beds"]), ("did", ["write", "a.md"]), ("did", ["edit", "b.md"]), ("ask", "Удобрить?"), ("say", "Полил."), ("stop", "Лимит")])

    def test_feed_of_antigravity(self):
        key = self.antigravity("a", (9, "user", "Полей"), (8, "call", "beds/a.md"), (8, "step", "DONE"), (7, "error", "нет доступа"), (6, "system", "тайное"), (5, "say", "Полил."), (4, "step", "CANCELED"))
        self.board.refresh()
        self.assertEqual([(i["kind"], i["what"]) for i in self.board.feed(key)["items"]],
                         [("me", "Полей"), ("did", ["read", "beds/a.md"]), ("say", "Полил."), ("cut", "")])

    def test_account_folder_goes_with_the_chat(self):
        extra = self.home / ".claude-accounts" / "bob@example.com"
        extra.mkdir(parents=True)
        here, linux = board.Place("Windows", self.home), board.Place("Ubuntu", self.home, "/proc")
        self.assertIsNone(here.config(here.folder_of("anna@example.com")))
        args, options = here.claude(["--resume", "x"], "D:\\p", here.config(here.folder_of("bob@example.com")), True)
        self.assertEqual((args, options["cwd"], options["env"]["CLAUDE_CONFIG_DIR"]), (["claude", "--resume", "x"], "D:\\p", str(extra)))
        args, _ = linux.claude(["--resume", "x"], "/p", linux.config(extra), True)
        self.assertIn(f"CLAUDE_CONFIG_DIR=/home/{self.home.name}/.claude-accounts/bob@example.com", args)

    def test_hook_keeps_other_settings(self):
        extra = self.home / ".claude-accounts" / "bob@example.com"
        extra.mkdir(parents=True)
        file = self.home / ".claude" / "settings.json"
        other = {"hooks": [{"type": "command", "command": "echo hi"}]}
        file.write_text(json.dumps({"theme": "тёмная", "hooks": {"SessionStart": [other], "Stop": [other]}}, ensure_ascii=False), encoding="utf-8")
        place = board.Place("", self.home)
        self.assertEqual(len(board.add_hook(place, "claude-board --background")), 2)
        self.assertEqual(board.add_hook(place, "claude-board --background"), [])
        self.assertEqual(len(board.add_hook(place, "/new/claude-board --background")), 2)       # the kit has moved
        data = json.loads(file.read_text(encoding="utf-8"))
        self.assertEqual((data["theme"], data["hooks"]["Stop"], data["hooks"]["SessionStart"][0]), ("тёмная", [other], other))
        self.assertEqual([h["command"] for g in data["hooks"]["SessionStart"] for h in g["hooks"]], ["echo hi", "/new/claude-board --background"])

    def test_dropped_hook_leaves_the_rest(self):
        file, place = self.home / ".claude" / "settings.json", board.Place("", self.home)
        self.assertEqual(board.drop_hook(place), [])
        self.assertFalse(file.exists())
        other = {"matcher": "startup", "hooks": [{"type": "command", "command": "echo hi"}]}
        for before in ({"theme": "тёмная"}, {"hooks": {"SessionStart": [other], "Stop": [other]}}):
            file.write_text(json.dumps(before, ensure_ascii=False), encoding="utf-8")
            board.add_hook(place, "claude-board --background")
            self.assertEqual(len(board.drop_hook(place)), 1)
            self.assertEqual(json.loads(file.read_text(encoding="utf-8")), before)
            self.assertEqual(board.drop_hook(place), [])

    def test_watch_brings_the_board_back(self):
        count, log = self.home / "count", self.home / "logs" / "board.log"
        for codes in ([board.RENEW, 3, 0], [0]):        # a new program, a fall, closed by the person
            count.write_text("")
            code = f"import sys; f = open(sys.argv[1], 'a+'); f.seek(0); n = len(f.read()); f.write('x'); sys.exit({codes}[n])"
            board.watch([sys.executable, "-c", code, str(count)], log, pause=0)
            self.assertEqual(len(count.read_text()), len(codes))
            self.assertEqual(log.read_text(encoding="utf-8").count("упала, код 3"), codes.count(3))

    def test_task_of_windows(self):
        script = board.task_script(8770, "C:\\py\\pythonw.exe", "D:\\it's here\\claude-board")
        self.assertIn("-Argument '\"D:\\it''s here\\claude-board\" --watch --port 8770'", script)
        self.assertIn("-TaskName 'claude-board' ", script)
        self.assertNotIn("Highest", script)
        self.assertEqual(board.task_name(8771), "claude-board-8771")

    def spend(self, file, *rows, side=False):
        """rows: (minutes ago, request, model, input, cache for an hour, cache read, output)."""
        file = self.home / ".claude" / "projects" / "p" / file
        file.parent.mkdir(parents=True, exist_ok=True)
        with open(file, "a", encoding="utf-8") as out:
            for ago, name, model, given, hour, read, output in rows:
                at = datetime.fromtimestamp(self.now - ago * 60, timezone.utc).isoformat().replace("+00:00", "Z")
                out.write(json.dumps({"type": "assistant", "timestamp": at, "uuid": name, "requestId": name, "isSidechain": side, "entrypoint": "cli", "cwd": "D:\\projects\\garden", "message": {
                    "id": name, "model": model, "content": [], "usage": {"input_tokens": given, "cache_read_input_tokens": read, "output_tokens": output,
                    "cache_creation_input_tokens": hour, "cache_creation": {"ephemeral_5m_input_tokens": 0, "ephemeral_1h_input_tokens": hour}}}}) + "\n")

    def test_spending(self):
        million = 1_000_000
        self.chat("a", (3000, "user", "делай"), (8, "agent", "Готово."))
        # The same request twice with a growing answer, a day ago and today, and a helper in its own file.
        self.spend("a.jsonl", (2000, "r1", "claude-opus-5-6", million, 0, 0, 0), (9, "r2", "claude-opus-5-6", 0, million, 0, 5), (9, "r2", "claude-opus-5-6", 0, million, 0, million))
        self.spend("a/subagents/agent-x.jsonl", (8, "r3", "claude-haiku-5-5-20261001", 0, 0, 50_000, 0), (8, "r4", "claude-haiku-5-5", 0, 0, million, 0), (8, "r5", "claude-new", 7, 0, 0, 0), side=True)
        self.chat("b", (5, "user", "делай"), (4, "agent", "Готово."))
        self.spend("b.jsonl", (9, "r2", "claude-opus-5-6", 0, million, 0, million))       # a branch repeats what it began with
        cards = self.cards()
        day, week = self.board.report({"days": "1"}), self.board.report({"days": "7", "by": "model"})
        self.assertAlmostEqual(day["dollars"], 8 + 20 + .0005 + .05)
        self.assertAlmostEqual(week["dollars"], 4 + 8 + 20 + .0005 + .05)
        self.assertAlmostEqual(sum(map(sum, (s["values"] for s in week["series"]))), week["dollars"])
        self.assertAlmostEqual(sum(map(sum, (s["values"] for s in day["series"]))), day["dollars"])
        self.assertEqual((len(week["points"]), day["unpriced"]), (7, ["claude-new"]))
        self.assertAlmostEqual(day["helpers"], .0505)
        self.assertEqual([(x[1], round(x[2], 2)) for x in day["account"] + day["project"]], [("anna", 28.05), ("garden", 28.05)])
        self.assertEqual(self.board.report({"days": "7", "project": "nothing"})["dollars"], 0)
        self.assertAlmostEqual(cards["a"]["spent"][0], 32.0505)
        self.assertIsNone(cards["b"]["spent"])
        self.assertEqual(len(cards), 2)
        self.assertRaises(ValueError, self.board.report, {"by": "key"})
        self.board.refresh()        # nothing is counted twice, also not by the reading of the old logs
        self.spend("old.jsonl", (40 * 1440, "r9", "claude-opus-5-6", 1_000_000, 0, 0, 0))
        os.utime(self.home / ".claude" / "projects" / "p" / "old.jsonl", (self.now - 40 * 86400,) * 2)
        self.board.refresh()
        self.board.fill()
        self.assertAlmostEqual(self.board.report({"days": "0"})["dollars"], 36.0505)
        os.remove(self.home / ".claude" / "projects" / "p" / "old.jsonl")
        self.board.refresh()
        self.assertAlmostEqual(self.board.report({"days": "0"})["dollars"], 36.0505)       # the log is gone, the history stays

    def test_an_old_log_is_read_once(self):
        self.chat("old", (8 * 1440, "user", "делай"), (8 * 1440 - 1, "agent", "Готово."))
        with unittest.mock.patch.object(board.Chat, "line", autospec=True, side_effect=board.Chat.line) as read:
            self.assertNotIn("old", self.cards())
            first = read.call_count
            self.assertGreater(first, 0)
            self.board.refresh()
            self.board.refresh()
            self.assertEqual(read.call_count, first)
            self.board.saved = 0
            self.board.keep()
            again = board.Board([board.Place("Windows" if board.WIN else "Linux", self.home)], self.home / "cache.json", self.home)
            self.addCleanup(lambda: again.ledger.close())
            again.refresh()
            again.refresh()
            self.assertEqual(read.call_count, first)
            self.assertNotIn("Чат old", [c["title"] for c in again.data["cards"]])

    def test_an_old_log_with_new_words_is_shown(self):
        self.chat("old", (8 * 1440, "user", "делай"), (8 * 1440 - 1, "agent", "Готово."))
        with unittest.mock.patch.object(board.Chat, "line", autospec=True, side_effect=board.Chat.line) as read:
            self.assertNotIn("old", self.cards())
            first = read.call_count
            self.chat("old", (1, "user", "ещё"))
            self.assertIn("old", self.cards())
            self.assertEqual(read.call_count, first + 3)

    def test_small_files_are_read_again_only_after_a_change(self):
        settings, real, read = self.home / ".claude.json", Path.read_text, []

        def counted(path, *args, **options):
            read.append(path.name)
            return real(path, *args, **options)

        def sign_in(email):
            settings.write_text(json.dumps({"oauthAccount": {"accountUuid": "u-" + email, "emailAddress": email}, "rest": "x" * 1000}), encoding="utf-8")
        sign_in("anna@example.com")
        mark.write(self.home / "board.jsonl", {"id": "m1", "col": "later", "title": "Полить", "at": self.now, "project": "garden"})
        self.board.refresh()
        with unittest.mock.patch.object(Path, "read_text", counted):
            for _ in range(3):
                self.board.refresh()
            self.assertEqual([n for n in read if n in (".claude.json", "board.jsonl")], [])
            sign_in("another@example.com")
            self.board.refresh()
        self.assertEqual(read.count(".claude.json"), 1)
        self.assertIn("another@example.com", self.board.names.values())
        mark.write(self.home / "board.jsonl", {"id": "m2", "col": "later", "title": "Подвязать", "at": self.now, "project": "garden"})
        self.assertIn("Подвязать", self.cards())
        settings.unlink()
        self.assertIsNone(next(iter(self.board.places.values())).owner(settings))

    def test_an_old_log_is_counted_once(self):
        self.chat("old", (8 * 1440, "user", "делай"))
        self.spend("old.jsonl", (8 * 1440, "r1", "claude-opus-5-6", 1_000_000, 0, 0, 0))
        for _ in range(3):
            self.board.refresh()
        self.assertAlmostEqual(self.board.report({"days": "0"})["dollars"], 4)
        self.spend("old.jsonl", (1, "r2", "claude-opus-5-6", 1_000_000, 0, 0, 0))
        self.board.refresh()
        self.board.refresh()
        self.assertAlmostEqual(self.board.report({"days": "0"})["dollars"], 8)

    def test_prices_are_learned_from_the_page(self):
        spending = board.spending
        head = "text\n| Model | Base input tokens | 5m | 1h | Cache hits | Output tokens |\n| :- | :- | :- | :- | :- | :- |\n"
        row = "| Claude {} | ${} / MTok | $5 / MTok | $8 / MTok | $0.20 / MTok<sup>2</sup> | $20 / MTok |\n"
        page = head + row.format("Opus 5.6", 3) + row.format("Opus 5.5", 4) + row.format("Sonnet 5.6", 900) + row.format("Iris 6 (for prompts up to 100,000 tokens)", 1) \
            + row.format("Iris 6 (for prompts over 100,000 tokens)", 2)
        prices = spending.Prices(self.home / "own.json")
        self.assertIsNone(prices.learn("<html>", "2027-02-01"))
        self.assertEqual([(p["Model"], p["From"], p["Limit"]) for p in prices.learn(page, "2027-02-01")],
                         [("claude-opus-5-6", "2027-02-01", 0), ("claude-iris-6", "0001-01-01", 100000)])      # a wild price of Sonnet is not believed
        self.assertEqual(prices.learn(page, "2027-02-02"), [])
        prices = spending.Prices(self.home / "own.json")                # after a restart
        cost = lambda *day, model="claude-opus-5-6": prices.cost(datetime(*day, 12).timestamp(), model, 1_000_000, 0, 0, 0, 0, False)
        self.assertEqual((cost(2027, 1, 31), cost(2027, 2, 1), cost(2027, 1, 1, model="claude-iris-6"), prices.checked["Claude"]), (4, 3, 2, "2027-02-02"))
        self.assertEqual([(c["model"], c["day"], c["before"]["Input"], c["after"]["Input"]) for c in prices.table(["claude-opus-5-6"])["changes"]],
                         [("claude-opus-5-6", "2027-02-01", 4, 3)])

    def test_new_prices_count_the_history_anew(self):
        self.spend("a.jsonl", (9, "r1", "claude-iris-6", 1_000_000, 0, 0, 0))
        self.board.refresh()
        self.assertEqual(self.board.report({})["unpriced"], ["claude-iris-6"])
        rates = dict.fromkeys(board.spending.RATES, 2)
        self.board.prices.own.append({"Model": "claude-iris-6", "From": "0001-01-01", "Usual": rates, "Limit": 0, "Long": None})
        self.board.prices.index()
        self.board.ledger.reprice()
        self.assertEqual((self.board.report({})["dollars"], self.board.report({})["unpriced"]), (2, []))

    def test_marks(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Как вам?"))
        path = self.board.marks
        mark.write(path, {"id": "m1", "col": "ask", "at": self.now - 400, "project": "garden", "title": "Макет", "q": ["Подходит?"], "session": "a"})
        mark.write(path, {"id": "m2", "col": "later", "at": self.now - 400, "project": "garden", "title": "Потом", "session": "a"})
        card = self.cards()["a"]
        self.assertEqual((len(self.board.data["cards"]), card["col"], card["q"], card["account"]), (1, "ask", ["Подходит?"], "anna"))      # the mark replaces the guess
        self.assertEqual({n["id"]: n["col"] for n in card["notes"]}, {"m1": "ask", "m2": "later"})
        self.assertEqual([w["id"] for w in self.board.state()["waits"]], ["m1"])
        self.chat("a", (2, "user", "да"), (1, "agent", "Понял."))
        card = self.cards()["a"]
        self.assertEqual((card["col"], [n["id"] for n in card["notes"]]), ("later", ["m2"]))
        self.assertTrue(self.board.move("m2", "ok"))
        self.assertEqual((self.cards()["a"]["col"], self.cards()["a"]["notes"][0]["col"]), ("ok", "ok"))

    def mark(self, key, col, ago=1, session="a", **more):
        mark.write(self.board.marks, {"id": key, "col": col, "at": self.now - ago * 60, "project": "garden", "title": "Отметка " + key, "session": session, **more})

    def restarted(self):
        """The board after a new start: only what is on the disk is known."""
        again = board.Board(self.board.fixed, self.home / "cache.json", self.home)
        self.addCleanup(again.ledger.close)
        again.refresh()
        return again

    def test_one_chat_is_one_card(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Проверяю."))
        for key, col in (("h1", "hand"), ("l1", "later"), ("o1", "ok")):
            self.mark(key, col, 5)
        self.live("a", "busy")
        self.assertEqual([(c["title"], c["col"], c["works"], sorted(n["id"] for n in c["notes"])) for c in self.cards().values()], [("Чат a", "now", True, ["h1", "l1", "o1"])])
        self.live("a", "idle")
        self.assertEqual(self.cards()["a"]["col"], "hand")
        self.assertTrue(self.board.move("h1", "ok"))
        self.assertEqual(self.cards()["a"]["col"], "later")
        self.assertTrue(self.board.move("l1", "ok"))
        self.assertEqual(self.cards()["a"]["col"], "ok")

    def test_a_question_of_a_working_or_stuck_chat_is_counted_once(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Проверяю."))
        self.live("a", "busy")
        self.mark("q1", "ask", 5, q=["Первый?"], why="Так", advice="Да", link="https://example.com")
        card = self.cards()["a"]
        self.assertEqual((card["col"], card["works"], card["q"]), ("ask", True, ["Первый?"]))
        self.assertEqual({k: card["notes"][0][k] for k in ("why", "advice", "link")}, {"why": "Так", "advice": "Да", "link": "https://example.com"})
        self.mark("q2", "ask", 4, q=["Второй?"])
        self.assertEqual((self.cards()["a"]["q"], [w["id"] for w in self.board.state()["waits"]]), (["Первый?", "Второй?"], ["q2"]))
        self.chat("a", (3, "error", "You've hit your 5-hour limit"))
        self.live("a", "idle")
        card = self.cards()["a"]
        self.assertEqual((card["col"], card["trouble"], len(self.board.state()["waits"])), ("ask", "You've hit your 5-hour limit", 1))
        self.assertTrue(self.board.move("q2", "ok"))
        self.assertTrue(self.board.move("q1", "ok"))
        self.assertEqual(self.cards()["a"]["col"], "stuck")

    def test_a_chat_that_waits_for_a_choice_is_not_hidden_by_its_marks(self):
        self.chat("a", (9, "user", "делай"), (8, "tool", {"name": "AskUserQuestion", "input": {"questions": [{"question": "Какой цвет?"}]}}))
        self.live("a", "busy")
        self.mark("h1", "hand", 5)
        self.assertEqual((self.cards()["a"]["col"], self.cards()["a"]["q"]), ("ask", ["Какой цвет?"]))

    def test_done_and_postponed_by_the_chat_itself(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Сделал."))
        self.mark("h1", "hand", 5)
        self.mark("l1", "later", 5)
        self.assertTrue(self.board.move(self.cards()["a"]["id"], "ok"))
        self.assertTrue(self.board.move(self.cards()["a"]["id"], "ok"))        # a second press closes nothing either
        card = self.restarted().data["cards"][0]
        self.assertEqual((card["col"], card["ended"]), ("hand", True))         # the chat is done, its tasks are not
        self.assertEqual({k: i["col"] for k, i in mark.read(self.board.marks).items() if not k.startswith("s:")}, {"h1": "hand", "l1": "later"})
        self.assertEqual(sorted(x["id"] for x in self.board.data["left"]), ["h1", "l1"])
        self.assertTrue(self.board.move("h1", "ok"))           # a task is closed by its own button
        self.assertTrue(self.board.move("l1", "ok"))
        self.assertEqual(([c["col"] for c in self.restarted().data["cards"]], self.board.data["left"]), (["ok"], []))
        self.assertTrue(self.board.move(self.cards()["a"]["id"], "later"))
        self.assertEqual([c["col"] for c in self.restarted().data["cards"]], ["later"])
        self.assertTrue(self.board.move(self.cards()["a"]["id"], "ask"))
        self.assertEqual([c["col"] for c in self.restarted().data["cards"]], ["ask"])

    def test_done_on_a_chat_that_is_gone_closes_its_question_and_its_own_mark(self):
        self.mark("s:gone:1", "later", 5, "gone")
        self.mark("l1", "later", 5, "gone")
        self.mark("q1", "ask", 4, "gone", q=["Так?"])
        self.assertTrue(self.board.move(self.cards()["Отметка q1"]["id"], "ok"))
        self.assertEqual({k: i["col"] for k, i in mark.read(self.board.marks).items()}, {"s:gone:1": "ok", "l1": "later", "q1": "ok"})

    def test_a_chat_that_has_said_done_stays_for_a_day(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Выпустил."))
        self.mark("o1", "ok", 5)
        self.assertEqual((self.cards()["a"]["col"], self.cards()["a"]["note"]), ("ok", "Выпустил."))
        self.chat("old", (3 * 1440, "user", "делай"), (3 * 1440 - 1, "agent", "Выпустил."))
        self.assertNotIn("old", self.cards())
        self.mark("h2", "hand", 3 * 1440 - 2, "old")
        self.assertEqual(self.cards()["old"]["col"], "hand")           # there is still something to do
        self.chat("older", (9 * 1440, "user", "делай"), (9 * 1440 - 1, "agent", "Выпустил."))
        os.utime(self.home / ".claude" / "projects" / "p" / "older.jsonl", (self.now - 9 * 86400,) * 2)
        self.assertNotIn("older", self.cards())
        self.mark("h3", "hand", 9 * 1440 - 2, "older")
        self.assertEqual((self.cards()["older"]["col"], self.cards()["older"].get("lost")), ("hand", None))
        self.assertTrue(self.board.move("h3", "ok"))
        self.board.items = {}
        self.mark("h3", "ok", 3000, "older")
        self.assertNotIn("older", self.cards())

    def test_marks_without_a_chat(self):
        self.mark("x1x1x", "later", 5, "gone")
        self.mark("x2x2x", "hand", 4, "gone")
        mark.write(self.board.marks, {"id": "x3x3x", "col": "later", "at": self.now, "title": "Сам"})
        lost, own = sorted(self.cards().values(), key=lambda c: not c.get("lost"))
        self.assertEqual((lost["lost"], lost["col"], len(lost["notes"]), lost["title"]), (True, "hand", 2, "Отметка x2x2x"))
        self.assertEqual((own["id"], own.get("lost"), own["col"]), ("x3x3x", None, "later"))
        self.assertTrue(self.board.move(lost["id"], "ok"))          # a chat that is gone takes none of its tasks with it
        self.assertEqual({k: i["col"] for k, i in mark.read(self.board.marks).items()}, {"x1x1x": "later", "x2x2x": "hand", "x3x3x": "later"})
        self.assertTrue(self.board.move("x2x2x", "ok"))
        self.assertTrue(self.board.move("x3x3x", "ok"))
        self.assertEqual(self.cards()["Сам"]["col"], "ok")

    def test_a_finished_chat_without_a_log(self):
        key, job = "0a1b2c3d-0000-4000-8000-000000000001", self.home / ".claude" / "jobs" / "0a1b2c3d"
        job.mkdir(parents=True)

        def ended(ago):
            at = lambda m: datetime.fromtimestamp(self.now - m * 60, timezone.utc).isoformat().replace("+00:00", "Z")
            (job / "state.json").write_text(json.dumps({"state": "done", "sessionId": key, "name": "Полив", "cwd": "D:\\projects\\garden", "detail": "Полил", "intent": "Полей",
                                                        "createdAt": at(ago + 9), "updatedAt": at(ago)}), encoding="utf-8")
            (job / "timeline.jsonl").write_text(json.dumps({"at": at(ago), "state": "done", "text": "Полил всё."}) + "\n", encoding="utf-8")
            os.utime(job / "state.json", (self.now - ago * 60,) * 2)
        ended(30)
        card = self.cards()["Полив"]
        self.assertEqual((card["col"], card["note"], card["project"], card["account"], card["live"], card["bare"]), ("ok", "Полил", "garden", "anna", False, True))
        self.assertEqual([i["what"] for i in self.board.feed(key)["items"]], ["Полей", "Полил всё."])
        with self.assertRaises(texts.Refusal):
            self.board.open(key)
        ended(3000)
        self.assertEqual(self.cards(), {})
        self.mark("l1", "later", 3000, key)
        self.assertEqual((list(self.cards()), self.cards()["Полив"]["col"], self.cards()["Полив"].get("lost")), (["Полив"], "later", None))
        shutil.rmtree(job)
        self.assertTrue(self.cards()["Отметка l1"]["lost"])

    def test_what_is_new(self):
        self.board.looked["from"] = self.now - 600
        self.chat("old", (30, "user", "делай"), (20, "agent", "Сделал."))
        self.chat("a", (30, "user", "делай"), (5, "agent", "Сделал."))
        self.chat("runs", (30, "user", "делай"), (20, "agent", "Смотрю."), (2, "tool", {"name": "Bash", "input": {}}))      # only a command
        self.chat("told", (4, "user", "делай"))
        self.assertEqual({k: c["fresh"] for k, c in self.cards().items()}, {"old": False, "a": True, "runs": False, "told": False})
        order = list(self.cards())
        self.assertEqual(self.board.data["cards"][order.index("a")]["seen"], self.now - 600)
        self.board.look_at("a")
        self.assertFalse(next(c for c in self.board.data["cards"] if c["session"] == "a")["fresh"])
        self.assertEqual((list(self.cards()), self.cards()["a"]["fresh"]), (order, False))
        again = self.restarted()
        self.assertEqual([c["fresh"] for c in again.data["cards"]], [False] * 4)
        with self.assertRaises(texts.Refusal):
            self.board.look_at("nobody")

    def test_at_the_first_start_nothing_is_new(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Сделал."))
        self.assertFalse(self.cards()["a"]["fresh"])
        self.chat("a", (-1, "agent", "И ещё."))
        self.assertTrue(self.cards()["a"]["fresh"])
        self.board.looks.write_text("[", encoding="utf-8")          # a spoiled file is the first start again
        self.assertEqual(self.restarted().looked["chats"], {})

    def written(self, what, title, project="garden", **more):
        """A mark made by the command. Gives its id."""
        before = set(mark.read(mark.store()))
        with contextlib.redirect_stdout(io.StringIO()):
            mark.main([what, "--title", title, "--project", project, *(x for k, v in more.items() for x in ("--" + k, v))])
        return (set(mark.read(mark.store())) - before).pop()

    def left(self):
        self.board.refresh()
        return {x["id"]: x for x in self.board.data["left"]}

    def test_what_is_left_is_listed_and_decided(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Всё готово."))
        self.mark("h1", "hand", 5)
        self.mark("l1", "later", 4, wait=True)
        self.mark("q1", "ask", 3, "nobody")
        self.mark("l2", "later", 2, session=None, project="iris")
        left = self.left()
        self.assertEqual({k: (x["kind"], x["project"], x["wait"], x["chat"]) for k, x in left.items()}, {"h1": ("h", "garden", False, True), "l1": ("a", "garden", True, True), "l2": ("a", "iris", False, False)})
        self.assertTrue(self.cards()["a"]["ended"])
        self.board.settle({"what": "plan", "ids": ["l1", "l2"]})
        self.assertEqual({k for k, x in self.left().items() if x["planned"]}, {"l1", "l2"})
        self.board.settle({"what": "unplan", "ids": ["l1"]})
        self.assertRaises(texts.Refusal, self.board.settle, {"what": "bug", "ids": ["h1"], "text": " "})
        self.board.settle({"what": "bug", "ids": ["h1"], "text": "Не открывается"})
        self.assertEqual((self.left()["h1"]["kind"], self.left()["h1"]["bug"]), ("a", "Не открывается"))
        self.board.settle({"what": "drop", "ids": ["l2"], "text": "Уже сделали"})
        self.assertNotIn("l2", self.left())
        self.assertEqual(self.board.data["unwanted"], [{"project": "iris", "title": "Отметка l2", "reason": "Уже сделали"}])
        self.board.settle({"what": "back"})
        self.assertTrue(self.left()["l2"]["planned"])
        self.assertEqual(self.board.data["unwanted"], [])
        self.assertRaises(texts.Refusal, self.board.settle, {"what": "back"})
        self.board.settle({"what": "done", "ids": ["l1"]})
        self.assertEqual(mark.read(self.board.marks)["l1"]["col"], "ok")
        for wrong in ({"what": "done", "ids": ["l1"]}, {"what": "plan", "ids": ["none"]}):
            self.assertRaises(texts.Refusal, self.board.settle, wrong)
        self.assertRaises(ValueError, self.board.settle, {"what": "plan", "ids": []})

    def test_what_is_left_tells_whose_chat_wrote_it(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Всё готово."))
        self.board.refresh()
        self.mark("h1", "hand", 5)
        self.mark("l1", "later", 4, "gone")
        self.mark("l2", "later", 3, session=None)
        info = self.board.about["a"]
        self.board.ledger.owner = lambda session: ("codex", None) if session == "gone" else self.fail(session)
        self.assertEqual({k: (x["agent"], x["email"]) for k, x in self.left().items()}, {"h1": ("claude", info["email"]), "l1": ("codex", None), "l2": (None, None)})

    def test_the_ledger_remembers_whose_a_chat_was(self):
        ledger = self.board.ledger
        ledger.db.execute("INSERT INTO account VALUES('u8','old@example.com'),('u9','anna@example.com')")
        ledger.db.execute("INSERT INTO spent(key,at,account,session) VALUES(901,1,'u8','x'),(902,2,'u9','x'),(903,3,NULL,'x'),(904,3,NULL,'y')")
        ledger.db.execute("INSERT INTO source VALUES('y','codex')")
        self.assertEqual([ledger.owner(s) for s in "xyz"], [("claude", "anna@example.com"), ("codex", None), (None, None)])

    def test_what_is_given_to_a_chat_comes_back_when_it_is_left_open(self):
        for key in ("l1", "l2", "l3"):
            self.mark(key, "later", 5, session=None)
        self.board.refresh()
        self.board.give({"marks": ["l1", "l2", "gone"], "agent": "claude"}, "new", "garden")
        self.assertEqual(set(self.left()), {"l3"})            # its card has not come yet
        self.chat("new", (0, "user", "делай"), (0, "agent", "Делаю."))
        self.live("new", "busy")
        self.assertEqual((set(self.left()), self.cards()["new"]["tasks"]), ({"l3"}, [0, 2]))
        mark.write(self.board.marks, {"id": "l1", "col": "ok", "at": self.now})
        self.live("new", "idle")
        left = self.left()
        self.assertEqual((set(left), self.cards()["new"]["tasks"]), ({"l2", "l3"}, [1, 2]))
        self.assertTrue(left["l2"]["again"])
        self.board.give({"marks": ["l3"], "agent": "codex"}, None, "garden")        # Codex does not tell the number of its chat
        self.assertNotIn("l3", self.left())
        self.board.items["l3"]["given"]["at"] -= 3600
        self.assertIn("l3", {x["id"] for x in board.leaving.listed(self.board.items, self.board.data["cards"], self.board.project_of, self.now)})

    def test_a_thing_left_remembers_when_it_has_come(self):
        first = self.now - 3 * 86400
        self.mark("h1", "hand", 3 * 1440, session=None)
        self.mark("q1", "ask", 3 * 1440, session=None)
        self.left()
        self.board.settle({"what": "bug", "ids": ["h1"], "text": "Не открывается"})
        mark.write(self.board.marks, {"id": "q1", "col": "later", "at": self.now})
        self.assertAlmostEqual(self.left()["h1"]["at"], first, delta=5)
        self.assertAlmostEqual(self.left()["q1"]["at"], self.now, delta=5)         # a question before, it has come to the list only now
        self.board.settle({"what": "done", "ids": ["h1"]})
        self.board.settle({"what": "back"})
        self.assertAlmostEqual(self.left()["h1"]["at"], first, delta=5)

    def test_a_chat_put_aside_is_left_to_do(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Выпустить?"))
        self.assertTrue(self.board.move(self.cards()["a"]["id"], "later"))
        (key, x), = self.left().items()
        self.assertEqual((x["title"], x["kind"], x["session"]), ("Чат a", "a", "a"))
        self.board.settle({"what": "done", "ids": [key]})
        self.assertEqual((self.left(), self.cards()["a"]["col"]), ({}, "ok"))

    def test_a_newer_mark_takes_the_place_of_the_old_one(self):
        old = self.written("hand", "Обновить Ирис до 0.8.0", note="ссылка")
        new = self.written("hand", "обновить  Ирис до v0.9.0-build.0012.")
        items = mark.read(mark.store())
        self.assertEqual((items[old]["col"], items[old]["closed"], items[old]["by"], items[old]["note"], items[old]["title"]), ("ok", "replaced", new, "ссылка", "Обновить Ирис до 0.8.0"))
        self.assertEqual(items[new]["col"], "hand")
        self.assertEqual(len([x for x in mark.store().read_text(encoding="utf-8").splitlines() if x]), 3)          # nothing is taken out of the file
        mark.write(mark.store(), {"id": old, "col": "hand", "at": self.now})                      # the person has returned it
        self.assertNotIn("closed", mark.read(mark.store())[old])
        for before, after in (("Проверить сборку 0006", "Проверить сборку 0010"), ("Проверить 1.7.0-build.0014", "Проверить 1.7.0 (build 15)"), ("Update Iris to 1.9.0", "Update Iris to 1.10.0")):
            old, new = self.written("later", before), self.written("later", after)
            self.assertEqual([mark.read(mark.store())[i]["col"] for i in (old, new)], ["ok", "later"], after)
        old, new = self.written("ask", "Выпуск 1.5.0", q="Выпустить 1.5.0?"), self.written("ask", "Выпуск 1.6.0", q="Выпустить 1.6.0?")
        self.assertEqual([mark.read(mark.store())[i]["col"] for i in (old, new)], ["ok", "ask"])

    def test_a_mark_that_only_looks_alike_stays(self):
        for before, after in (
                ("Обновить Ирис до 0.8.0", "Обновить Физалис до 0.9.0"), ("Проверить печать в 1.5.0", "Проверить меню в 1.6.0"), ("Проверить 1.5.0", "Проверить 1.6.0 на ноутбуке"),
                ("Обновить до 1.6.0", "Обновить до 1.5.0"), ("Обновить до 1.6.0", "Обновить до 1.6.0"), ("Обновить до сборки 0006", "Обновить до 1.5.0"), ("Обновить до 1.6.0-build.0014", "Обновить до 1.6.0"),
                ("Обновить с 1.4.0 до 1.5.0", "Обновить с 1.5.0 до 1.6.0"), ("Проверить на Python 3.11.2", "Проверить на Python 3.12.1"), ("Проверить на Python версии 3.11.2", "Проверить на Python версии 3.12.1"),
                ("Макет 1.2", "Макет 1.3"), ("Вопрос 1", "Вопрос 2"), ("Отчёт 26.12.2026", "Отчёт 27.12.2026"), ("Отчёт 26.12.26", "Отчёт 27.12.26"), ("Обновить до 1.6.0-rc1", "Обновить до 1.7.0"),
                ("Адрес 10.0.0.1", "Адрес 10.0.0.2"), ("1.5.0", "1.6.0"), ("Посмотреть печать", "Посмотреть печать")):
            mark.store().unlink(missing_ok=True)
            old = self.written("hand", before)
            self.written("hand", after)
            self.assertEqual(mark.read(mark.store())[old]["col"], "hand", (before, after))
        mark.store().unlink()
        kept = [self.written("hand", "Обновить до 1.5.0", "iris"), self.written("later", "Обновить до 1.5.0"), self.written("hand", "Обновить до 1.5.0", ""), self.written("ask", "Обновить до 1.5.0", q="Сейчас?")]
        mark.write(mark.store(), {"id": "s:a:1", "col": "hand", "at": self.now, "project": "garden", "title": "Обновить до 1.5.0"})
        self.written("hand", "Обновить до 1.6.0")
        self.written("hand", "Обновить до 1.6.0", "")
        self.written("ask", "Обновить до 1.6.0", q="Кнопкой?")
        self.written("done", "Обновить до 1.7.0")
        self.assertEqual({mark.read(mark.store())[i]["col"] for i in kept}, {"hand", "later", "ask"})
        self.assertEqual(mark.read(mark.store())["s:a:1"]["col"], "hand")

    def test_a_request_to_update_this_program_closes_itself(self):
        done = {"u1": "Обновить Очанку до 1.7.0", "u2": "обновить «Очанку» до сборки 0006 кнопкой", "u3": "Update Busy Eyebright to v1.7.0-build.0015.", "u4": "Обновить программу Очанка до версии 1.6.0"}
        stay = {"n1": "Обновить Очанку до 1.7.1", "n2": "Обновить Очанку до 1.7.0-build.0016", "n3": "Обновить Ирис до 1.6.0", "n4": "Обновить до 1.6.0", "n5": "Обновить Очанку до 1.6.0 и проверить отзыв",
                "n6": "Обновить Очанку до 1.6.0 на ноутбуке", "n7": "Проверить Очанку 1.6.0", "n8": "Обновить Очанку", "n9": "Обновить Очанку до 1.6"}
        for key, title in {**done, **stay}.items():
            self.mark(key, "hand", session=None, title=title)
        self.mark("u5", "later", session=None, title="Обновить до 1.5.0", project="busy-eyebright", note="Выпуск уже на GitHub")
        self.mark("n10", "hand", session=None, title="Обновить Очанку до 1.6.0", note="Видно ли старой версии новую")
        self.mark("n11", "ask", session=None, title="Обновить Очанку до 1.6.0", q=["Сейчас?"])
        self.board.refresh()                        # the version is not known: nothing is judged
        self.assertEqual([i for i in mark.read(self.board.marks).values() if i["col"] == "ok"], [])
        self.board.installed = mark.subject("program v1.7.0-build.0015")[1]
        self.assertEqual(self.board.installed, ((1, 7, 0), 15))
        self.board.refresh()
        self.assertEqual({k for k, i in mark.read(self.board.marks).items() if i["col"] == "ok" and i["closed"] == "updated"}, {*done, "u5"})
        self.assertEqual({k for k, i in mark.read(self.board.marks).items() if i["col"] != "ok"}, {*stay, "n10", "n11"})
        self.assertEqual({c["id"]: c.get("closed") for c in self.board.data["cards"] if c["col"] == "ok"}, dict.fromkeys([*done, "u5"], "updated"))
        size = self.board.marks.stat().st_size
        self.board.refresh()
        self.assertEqual(self.board.marks.stat().st_size, size)

    def test_strange_marks_do_not_stop_the_board(self):
        with open(self.board.marks, "a", encoding="utf-8") as out:
            out.write('{"id":"x1","at":1,"title":"No column"}\n{"id":"x2","col":"later","at":1}\n{"id":"x3","col":"later","at":"soon","title":"T"}\n[1]\nnot json\n')
        mark.write(self.board.marks, {"id": "m1", "col": "ask", "at": self.now - 400, "project": "garden", "title": "Макет", "q": ["Да?"]})
        self.assertEqual(list(self.cards()), ["Макет"])
        self.assertEqual([w["id"] for w in self.board.state()["waits"]], ["m1"])

    def test_a_torn_letter_does_not_take_the_cards_away(self):
        mark.write(self.board.marks, {"id": "m1", "col": "ask", "at": self.now - 400, "project": "garden", "title": "Макет", "q": ["Да?"]})
        with open(self.board.marks, "ab") as out:
            out.write(b'{"id": "half", "col": "ask", "title": "\xd0')
        mark.write(self.board.marks, {"id": "m2", "col": "ask", "at": self.now - 300, "project": "garden", "title": "Имя", "q": ["Да?"]})
        self.assertEqual(set(self.cards()), {"Макет", "Имя"})

    def test_data_folder(self):
        folder = self.home / "other board"
        remote = self.home / "remote"
        remote.mkdir()
        other = board.Board([self.board.fixed[0], board.Place("Ubuntu", remote)], folder=folder)
        self.addCleanup(other.ledger.close)
        mark.write(mark.store(self.home), {"id": "default", "col": "ask", "title": "Elsewhere", "at": self.now})
        (folder / "board-projects.json").write_text('{"garden":"Garden"}')
        mark.write(folder / "board.jsonl", {"id": "here", "col": "ask", "title": "Test", "project": "garden", "at": self.now})
        remote_file = mark.store(remote)
        mark.write(remote_file, {"id": "away", "col": "ask", "title": "Remote", "at": self.now})
        default = mark.store(self.home)
        original = default.read_bytes()
        remote_before = remote_file.read_bytes()
        other.refresh()
        waits = {card["id"]: card for card in other.state()["waits"]}
        self.assertEqual(set(waits), {"here", "away"})
        self.assertEqual(waits["here"]["project"], "Garden")
        self.assertEqual(next(card["place"] for card in other.data["cards"] if card["id"] == "here"), other.fixed[0].name)
        self.assertEqual(other.prices.path, folder / "prices.json")
        self.assertTrue((folder / "board-cache.json").exists())
        self.assertTrue((folder / "spending.db").exists())
        self.assertTrue(other.move("here", "later"))
        self.assertEqual(mark.read(folder / "board.jsonl")["here"]["col"], "later")
        self.assertEqual(remote_file.read_bytes(), remote_before)
        self.assertEqual(default.read_bytes(), original)
        local_before = other.marks.read_bytes()
        self.assertTrue(other.move("away", "later"))
        self.assertEqual(mark.read(remote_file)["away"]["col"], "later")
        self.assertEqual(other.marks.read_bytes(), local_before)
        self.assertEqual(default.read_bytes(), original)

    def test_waits(self):
        self.assertEqual(self.board.state(), {"ready": False, "waits": []})
        self.board.data = {"ready": False, "read": [3, 40]}         # how far the first reading is
        self.assertEqual(self.board.state(), {"ready": False, "waits": [], "read": [3, 40]})
        self.chat("old", (1501, "user", "ok"), (1500, "agent", "Continue?"))
        self.chat("broken", (21, "user", "ok"), (20, "error", "You've hit your 5-hour limit"))
        self.chat("new", (9, "user", "ok"), (8, "agent", "Continue?"))
        cards = self.cards()
        self.assertTrue(cards["old"]["old"])
        self.assertEqual(self.board.state(), {"ready": True, "waits": [
            {"id": cards[key]["id"], "at": cards[key]["at"], "why": why, "project": "garden", "title": cards[key]["title"]}
            for key, why in [("broken", "stuck"), ("new", "ask")]]})
        self.assertTrue(self.board.move(cards["new"]["id"], "later"))
        self.assertTrue(self.board.move(cards["broken"]["id"], "ok"))
        self.assertEqual(self.board.state()["waits"], [])

    def test_child(self):
        folder = self.home / "child data"
        env = dict(os.environ, HOME=str(self.home), USERPROFILE=str(self.home))
        script = "import runpy, sys; d = runpy.run_path(sys.argv.pop(1)); d['main'].__globals__['linux_places'] = lambda: []; d['main']()"
        args = [sys.executable, "-c", script, str(ROOT / "bin" / "claude-board"), "--child", "--port", "0", "--data", str(folder)]
        with subprocess.Popen(args, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            try:
                line = []
                reader = threading.Thread(target=lambda: line.append(child.stdout.readline()), daemon=True)
                reader.start()
                reader.join(3)
                self.assertTrue(line)
                port = json.loads(line[0])["port"]
                self.assertGreater(port, 0)
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=2) as response:
                    self.assertEqual(json.load(response)["waits"], [])
                child.stdin.close()
                self.assertEqual(child.wait(timeout=2), 0)
                said = [json.loads(line) for line in child.stdout.read().splitlines()]
                self.assertLessEqual({row["did"] for row in said}, {"read", "program", "limits", "prices", "place"})        # for the journal of the program
                self.assertNotIn(str(self.home), json.dumps(said))
                self.assertTrue((folder / "spending.db").exists())
                self.assertFalse(mark.store(self.home).parent.exists())
            finally:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=2)

    @unittest.skipUnless(board.WIN, "a wrapper is a thing of Windows")
    def test_silent_program_inside_a_wrapper(self):
        asking = board.asking
        inner = "import time; time.sleep(60)"
        wrapper = [sys.executable, "-c", f"import subprocess, sys; subprocess.run([sys.executable, '-c', {inner!r}])"]
        began = time.monotonic()
        with unittest.mock.patch.object(asking, "WAIT", 2):
            session = asking.Session(wrapper[0], wrapper[1:], {})
            with self.assertRaises(asking.NoAnswer):
                session.ask({"id": 1}, lambda reply: reply)
            session.close()
            asker = asking.Asker(self.home, lambda name: sys.executable)
            with unittest.mock.patch.object(asker, "start", lambda *a: (sys.executable, {})), self.assertRaises(subprocess.TimeoutExpired):
                asker.run(None, "agy", wrapper[1:])
        self.assertLess(time.monotonic() - began, 30)

    def test_journal(self):
        journal, said = board.journal, []
        with unittest.mock.patch.object(journal, "hear", lambda line: said.append(json.loads(line))):
            with journal.asked("limits", often=True, service="codex") as fact:
                fact["more"] = 1
            with self.assertRaises(texts.Refusal), journal.asked("chat_open"):
                raise texts.Refusal("board.no_folder", folder="D:\\papers\\secret")
            with unittest.mock.patch.object(journal, "LONG", 0.05), journal.asked("chat_start"):
                time.sleep(0.3)
        self.assertEqual([(s["did"], s["problem"]) for s in said], [("limits", None), ("chat_open", "board.no_folder"), ("chat_start", None), ("chat_start", None)])
        self.assertEqual((said[0]["service"], said[0]["more"], said[2]["goes_on"], "goes_on" in said[3]), ("codex", 1, True, False))
        self.assertGreaterEqual(said[3]["ms"], 250)
        self.assertNotIn("secret", json.dumps(said))
        with unittest.mock.patch.object(journal, "hear", unittest.mock.Mock(side_effect=OSError)):
            journal.tell("read")        # the program is gone: the board must not fall because of it

    def test_an_ordinary_refusal_is_not_a_failure_in_the_journal(self):
        """A chat open in a terminal and a folder nobody agreed to trust came to the reports as errors (#114, #115)."""
        journal, said = board.journal, []
        self.assertLessEqual(journal.ORDINARY, set(texts.WORDS["ru"]))
        late = texts.Refusal("board.not_agreed")
        late.facts["why"] = "late"
        with unittest.mock.patch.object(journal, "hear", lambda line: said.append(json.loads(line))):
            for error in (texts.Refusal("board.has_window"), late, texts.Refusal("board.not_sent", error="secret")):
                with self.assertRaises(texts.Refusal), journal.asked("chat_reply", agent="claude"):
                    raise error
        self.assertEqual([(s["problem"], s.get("refused"), s.get("why")) for s in said], [(None, "board.has_window", None), (None, "board.not_agreed", "late"), ("board.not_sent", None, None)])
        self.assertNotIn("secret", json.dumps(said))

    def test_the_journal_tells_which_way_a_chat_was_missed_and_where_time_ran_out(self):
        """A report said only board.no_chat and TimeoutExpired, and nobody could tell where they came from (#124, #125)."""
        journal, said, key = board.journal, [], "0a1b2c3d-0000-4000-8000-000000000001"
        self.chat("no-number", (9, "user", "делай"), (8, "agent", "Готово."))
        self.chat(key, (9, "user", "делай"), (8, "agent", "Готово."))
        self.board.refresh()
        self.board.begun[key[:-1] + "3"] = {}
        with unittest.mock.patch.object(journal, "hear", lambda line: said.append(json.loads(line))):
            for wrong in ("no-number", key[:-1] + "2", key[:-1] + "3"):
                with self.assertRaises(texts.Refusal), journal.asked("chat_terminal"):
                    self.board.find(wrong)
            self.board.places = {}
            with self.assertRaises(texts.Refusal), journal.asked("chat_terminal"):
                self.board.find(key)
            with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board.subprocess, "run", side_effect=OSError):
                board.linux_places()
            with self.assertRaises(subprocess.TimeoutExpired), journal.asked("chat_reply"):
                raise subprocess.TimeoutExpired(["claude", "secret"], 7)
        self.assertEqual([(s["problem"], s.get("why")) for s in said[:4]], [("board.no_chat", why) for why in ("number", "log", "begun", "place")])
        self.assertEqual((said[4]["problem"], said[4]["at"].split(":")[0]), ("OSError", "claude-board"))
        self.assertEqual((said[5]["problem"], said[5]["limit"]), ("TimeoutExpired", 7))
        self.assertNotIn("secret", json.dumps(said))

    def test_a_slow_windows_does_not_take_the_chats_of_linux_away(self):
        """WSL did not answer in ten seconds: its chats left the board till the next reading, and the journal had an error (#125)."""
        journal, said, linux = board.journal, [], board.Place("Ubuntu", self.home, str(self.home / "proc"))
        self.board.fixed = None
        names = lambda: [p.name for p in self.board.look_around()][1:]
        with unittest.mock.patch.object(board, "linux_places", lambda: [linux]):
            self.assertEqual(names(), ["Ubuntu"])
        with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board.subprocess, "run", side_effect=subprocess.TimeoutExpired("wsl.exe", 10)), \
                unittest.mock.patch.object(journal, "hear", lambda line: said.append(json.loads(line))):
            self.assertEqual(names(), ["Ubuntu"])
            self.board.linux_at -= board.TRUSTED + 1        # it may have stopped long ago, and a look would start it
            self.assertEqual(names(), [])
        self.assertEqual([(s["did"], s["problem"], s["late"]) for s in said], [("wsl", None, True)] * 2)
        with unittest.mock.patch.object(board, "linux_places", lambda: [linux]):
            names()
        with unittest.mock.patch.object(board, "linux_places", lambda: []):
            self.assertEqual(names(), [])        # an answer that nothing runs is believed at once

    def test_the_columns_tell_what_the_filter_hides(self):
        """The counter said two chats work and two wait, the columns under a chosen project were empty (#126)."""
        source = (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        rule = next(x for x in source.splitlines() if x.startswith("const veiled="))
        cards = [{"p": "a", "col": "now", "works": True}, {"p": "b", "col": "now", "works": True}, {"p": "b", "col": "ask", "works": True}, {"p": "b", "col": "ask"},
                 {"p": "b", "col": "ask", "old": True}, {"p": "b", "col": "stuck"}, {"p": "a", "col": "ask"}]
        script = f"{rule}const C={json.dumps(cards)},a=c=>c.p=='a',all=()=>true;console.log(JSON.stringify([a,all].map(f=>['now','ask','stuck'].map(k=>veiled(C,k,f)))))"
        done = subprocess.run([shutil.which("node"), "-"], input=script.encode(), capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        self.assertEqual(json.loads(done.stdout), [[2, 2, 1], [0, 0, 0]])

    def test_the_planned_column_tells_what_the_filter_hides(self):
        """Written tasks and things moved from the list are both counted, what is not planned is not (#142)."""
        source = (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        rule = next(x for x in source.splitlines() if x.startswith("const unplanned="))
        tasks = [{"project": "a"}, {"project": "b"}]
        left = [{"project": "a", "planned": 1}, {"project": "b", "planned": 1}, {"project": "b", "planned": 1}, {"project": "b"}]
        script = f"{rule}const T={json.dumps(tasks)},X={json.dumps(left)};console.log(JSON.stringify([unplanned(T,X,x=>x.project=='a','a'),unplanned(T,X,()=>true,''),unplanned(T,X,()=>false,'')]))"
        done = subprocess.run([shutil.which("node"), "-"], input=script.encode(), capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        self.assertEqual(json.loads(done.stdout), [3, 0, 2])

    def test_a_working_chat_with_an_open_question_works_and_waits(self):
        """It stands with the questions, and the computer still must not fall asleep (#126)."""
        self.chat("busy", (9, "user", "делай"), (1, "agent", "Собираю."))
        self.live("busy", "busy")
        self.mark("m1", "ask", session="busy")
        card = self.cards()["busy"]
        self.assertEqual((card["col"], card["works"]), ("ask", True))

    def test_the_journal_knows_the_agent_and_not_the_chat(self):
        self.chat("secret-name", (9, "user", "делай"), (8, "agent", "Готово."))
        self.board.refresh()
        self.assertEqual(self.board.facts({"session": "secret-name", "text": "secret words", "files": ["a"]}), {"agent": "claude", "linux": not board.WIN, "files": 1})
        self.assertEqual(self.board.facts({"agent": "secret", "place": "Windows"}), {"agent": None, "linux": False, "files": 0})
        self.assertEqual(self.board.facts([])["agent"], None)
        self.assertEqual({k: v for k, v in self.board.size().items() if k != "linux"}, {"logs": 1, "cards": 1, "accounts": 1})

    def test_a_chat_without_a_log_tells_by_its_own_state(self):
        key, job = "0a1b2c3d-0000-4000-8000-000000000001", self.home / ".claude" / "jobs" / "0a1b2c3d"
        job.mkdir(parents=True)

        def told(status, state, detail, *said, ago=0):
            at = datetime.fromtimestamp(self.now - ago, timezone.utc).isoformat().replace("+00:00", "Z")
            (self.home / ".claude" / "sessions" / "a.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": key, "status": status, "kind": "bg", "jobId": "0a1b2c3d",
                "cwd": "D:\\projects\\garden", "startedAt": (self.now - 900) * 1000, "promptedAt": (self.now - 800) * 1000}))
            (job / "state.json").write_text(json.dumps({"state": state, "detail": detail, "updatedAt": at, "intent": "Полей"}), encoding="utf-8")
            (job / "timeline.jsonl").write_text("".join(json.dumps({"at": at, "state": state, "text": t}) + "\n" for t in said), encoding="utf-8")
            self.board.refresh()
            return self.board.data["cards"][0]
        self.board.begun[key] = {"job": "0a1b2c3d", "at": self.now - 900, "text": "Полей", "cwd": "D:\\projects\\garden", "place": self.board.fixed[0].name,
                                 "account": self.home / ".claude", "email": None}
        card = told("busy", "working", "Иду к грядкам", "", ago=60)
        self.assertEqual((card["col"], card["note"]), ("now", "Иду к грядкам"))
        card = told("idle", "done", "Полил", "Иду.", "Полил.\n\nУдобрить?", "", ago=30)
        self.assertEqual((card["col"], card["q"]), ("ask", ["Удобрить?"]))
        feed = self.board.feed(key)
        self.assertEqual([(i["kind"], i["what"]) for i in feed["items"]], [("me", "Полей"), ("say", "Полил.\n\nУдобрить?")])
        self.assertEqual(self.board.feed(key, after=feed["end"])["items"], [])
        self.assertTrue(self.board.move(card["id"], "ok"))
        self.assertEqual([c["col"] for c in self.board.data["cards"]], ["ok"])
        told("idle", "done", "Удобрил", "Удобрил всё.", ago=10)
        card = next(c for c in self.board.data["cards"] if c["id"] != card["id"])
        self.assertEqual((card["col"], card["note"]), ("ok", "Удобрил"))
        told("waiting", "working", "x", ago=5)
        self.assertIn([texts.say("board.permission")], [c.get("q") for c in self.board.data["cards"]])

    def test_a_working_chat_keeps_its_place(self):
        self.chat("first", (20, "user", "делай"), (9, "agent", "Собираю."))
        self.chat("second", (10, "user", "делай"), (8, "agent", "Собираю."))
        self.live("first", "busy")
        self.live("second", "busy")
        self.assertEqual(list(self.cards()), ["second", "first"])
        self.chat("first", (1, "agent", "Проверяю."))
        self.assertEqual((list(self.cards()), self.cards()["first"]["note"]), (["second", "first"], "Проверяю."))
        self.chat("first", (0.5, "user", "и ещё"))
        self.assertEqual(list(self.cards()), ["second", "first"])
        self.chat("third", (0.2, "user", "делай"))
        self.live("third", "busy")
        self.assertEqual(list(self.cards()), ["second", "first", "third"])     # a new one comes to the bottom
        self.board.place_at("third", "second")
        self.assertEqual([c["title"] for c in self.board.data["cards"]], ["Чат third", "Чат second", "Чат first"])
        self.board.place_at("second", None)
        self.assertEqual((list(self.cards()), [c["title"] for c in self.restarted().data["cards"]]), (["third", "first", "second"], ["Чат third", "Чат first", "Чат second"]))
        for wrong in (("nobody", None), ("first", "nobody")):
            self.assertRaises(texts.Refusal, self.board.place_at, *wrong)
        self.chat("first", (0.1, "agent", "Выпустить?"))        # out of the column and back: at the bottom again
        self.live("first", "idle")
        self.assertEqual([k for k, c in self.cards().items() if c["col"] == "now"], ["third", "second"])
        self.live("first", "busy")
        self.assertEqual([k for k, c in self.cards().items() if c["col"] == "now"][:2], ["third", "second"])

    def test_a_deleted_chat_leaves_the_board(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Выпустить?"))
        self.chat("b", (9, "user", "делай"), (8, "agent", "Выпустить?"))
        self.assertEqual(set(self.cards()), {"a", "b"})
        os.remove(self.home / ".claude" / "projects" / "p" / "a.jsonl")
        self.assertEqual(set(self.cards()), {"b"})
        # A Linux that has stopped shows no files at all, but its chats are not deleted.
        with unittest.mock.patch.object(board.Place, "transcripts", lambda *_: []), unittest.mock.patch.object(board.Place, "missing", lambda *_: []):
            self.assertEqual(set(self.cards()), {"b"})

    def test_cache_and_folders(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Выпустить?"))
        self.board.refresh()
        again = board.Board(self.board.fixed, self.board.cache, self.home)
        self.addCleanup(again.ledger.close)
        self.assertEqual([c.save() for c in again.chats.values()], [c.save() for c in self.board.chats.values()])
        self.assertEqual([mark.folder(p) for p in ("D:\\projects\\live-call-wt\\daisy", "/home/a/projects/x/y", "C:\\Users\\a", "C:\\Users\\a\\.claude\\projects\\p",
                                                   "D:\\projects\\garden\\.claude\\worktrees\\beds")],
                         ["live-call", "x", "", "", "garden"])

    def test_only_this_computer_may_read_and_press(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Выпустить?"))
        self.board.refresh()
        server = ThreadingHTTPServer(("127.0.0.1", 0), None)
        port = server.server_address[1]
        server.RequestHandlerClass = board.handler(self.board, port)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def ask(path, body=None, **headers):
            request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", body and json.dumps(body).encode(), {k.replace("_", "-"): v for k, v in headers.items()})
            try:
                with urllib.request.urlopen(request, timeout=5) as answer:
                    return answer.status, answer.read()
            except urllib.error.HTTPError as error:
                with error:
                    return error.code, b""
        body = {"id": self.board.data["cards"][0]["id"], "col": "ok"}
        self.assertEqual(ask("/")[0], 200)
        self.assertEqual(ask("/?app=1&lang=en&theme=dark")[0], 200)
        self.assertNotIn("%TEXTS%", ask("/")[1].decode())
        self.assertIn(b"function words(", ask("/markdown.js")[1])
        self.assertIn(b"const BIRTH=", ask("/birth.js")[1])
        self.assertIn(b"const TERMINALS=", ask("/terminal.js")[1])
        self.assertIn(b"const ARCHITECTS=", ask("/architects.js")[1])
        self.assertIn(b"The xterm.js authors", ask("/xterm.js")[1])
        self.assertIn(b".xterm", ask("/xterm.css")[1])
        self.assertEqual(ask("/api/terminal", {"session": "a"}, Origin="https://evil.example", Content_Type="application/json")[0], 403)
        self.assertEqual(ask("/api/terminal", {"session": "nobody"}, Content_Type="application/json")[0], 400)
        self.assertEqual(ask("/page.html")[0], 404)
        self.assertEqual(json.loads(ask("/api/board")[1])["cards"][0]["col"], "ask")
        self.assertEqual(ask("/api/state", Origin="https://evil.example")[0], 403)
        self.assertEqual(json.loads(ask("/api/state")[1]), self.board.state())
        self.assertEqual(ask("/api/board", Host="evil.example")[0], 403)
        self.assertEqual(ask("/api/move", body, Origin="https://evil.example", Content_Type="application/json")[0], 403)
        self.assertEqual([ask("/api/" + k, {"id": "plan-0001"}, Origin="https://evil.example", Content_Type="application/json")[0] for k in ("plan", "unplan", "run", "folders")], [403] * 4)
        self.assertEqual([ask("/api/" + k, {"id": "plan-0001"}, Content_Type="application/json")[0] for k in ("plan", "unplan", "run", "folders")], [400] * 4)
        self.assertEqual(ask("/api/move", body, Content_Type="text/plain")[0], 400)
        self.assertEqual(ask("/api/seen", {"session": "a"}, Origin="https://evil.example", Content_Type="application/json")[0], 403)
        self.assertEqual([ask("/api/seen", {"session": k}, Content_Type="application/json")[0] for k in ("a", "nobody")], [200, 400])
        self.assertEqual(ask("/api/move", body, Content_Type="application/json")[0], 200)
        self.assertEqual(self.board.data["cards"][0]["col"], "ok")
        # What starts programs is behind the same door, and a long task is refused, not cut.
        started = []
        self.board.start = lambda given: started.append(given["text"]) or {"job": "0a1b2c3d"}
        self.assertEqual(ask("/api/start", {"text": "x"}, Origin="https://evil.example", Content_Type="application/json")[0], 403)
        self.assertEqual(ask("/api/look", {"id": "a", "path": "a.html"}, Origin="https://evil.example", Content_Type="application/json")[0], 403)
        self.assertEqual(ask("/api/look", {"id": "nobody", "path": "a.html"}, Content_Type="application/json")[0], 400)
        self.assertEqual(ask("/api/start", {"text": "x"}, Content_Type="text/plain")[0], 400)
        self.assertEqual(ask("/api/start", {"text": "x" * board.LONGEST}, Content_Type="application/json")[0], 400)
        self.assertEqual(started, [])
        self.assertEqual(json.loads(ask("/api/start", {"text": "я" * 90000}, Content_Type="application/json")[1]), {"ok": True, "job": "0a1b2c3d"})
        self.assertEqual([len(t) for t in started], [90000])
        self.assertEqual(json.loads(ask("/api/choices")[1])[0]["accounts"], ["anna@example.com"])
        self.assertEqual(ask("/api/choices", Origin="https://evil.example")[0], 403)
        self.assertEqual(ask("/api/feed?session=x", Origin="https://evil.example")[0], 403)
        self.assertEqual([ask("/api/feed?" + q)[0] for q in ("session=x", "", "session=x&after=y")], [400] * 3)

    @staticmethod
    def codex_id(n):
        return f"0a1b2c3d-0000-7000-8000-{n:012d}"

    def codex(self, n, *lines, entry="codex-tui", source="cli", cwd="D:\\projects\\garden", day="2026/12/24", home=None, **meta):
        """A made-up log of Codex. lines: (minutes ago, kind, what). Returns the session."""
        key = self.codex_id(n)
        file = (home or self.home) / ".codex" / "sessions" / day / f"rollout-2026-12-24T10-00-00-{key}.jsonl"
        file.parent.mkdir(parents=True, exist_ok=True)
        rows = [] if file.exists() else [(lines[0][0], "session_meta", {"id": key, "originator": entry, "source": source, "cwd": cwd, "git": {"branch": "main"}, **meta})]
        for ago, kind, what in lines:
            say = lambda who: {"type": "item_completed", "thread_id": key, "turn_id": f"t{ago}", "item": {"type": who, "id": "i", "content": [{"type": "text", "text": what}]}}
            rows += {
                "user": lambda: [(ago, "event_msg", {"type": "task_started", "turn_id": f"t{ago}"}), (ago, "turn_context", {"cwd": cwd, "model": "gpt-6.2-sol"}), (ago, "event_msg", say("UserMessage"))],
                "agent": lambda: [(ago, "event_msg", say("AgentMessage"))],
                "end": lambda: [(ago, "event_msg", say("AgentMessage")), (ago, "event_msg", {"type": "task_complete", "turn_id": f"t{ago}", "last_agent_message": what})],
                "error": lambda: [(ago, "event_msg", {"type": "task_complete", "turn_id": f"t{ago}", "last_agent_message": None, "error": what})],
                "event": lambda: [(ago, "event_msg", what)],
                "item": lambda: [(ago, "response_item", what)],
                "record": lambda: [(ago, "token_usage_record", what)],
            }[kind]()
        with open(file, "a", encoding="utf-8") as out:
            for i, (ago, kind, payload) in enumerate(rows):
                at = datetime.fromtimestamp(self.now - ago * 60, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
                out.write(json.dumps({"timestamp": at, "ordinal": i, "type": kind, "payload": payload}, ensure_ascii=False, separators=(",", ":")) + "\n")
        self.board.walked.clear()
        return key

    def antigravity(self, name, *lines, home=None, **about):
        """A made-up chat of Antigravity: lines of the log (minutes ago, kind, what) and what the database says."""
        key, root = f"0a1b2c3d-0000-4000-8000-{int.from_bytes(name.encode()[:5], 'big'):012x}", (home or self.home) / ".gemini" / "antigravity-cli"
        file = root / "brain" / key / ".system_generated" / "logs" / "transcript.jsonl"
        file.parent.mkdir(parents=True, exist_ok=True)
        step = len(file.read_text(encoding="utf-8").splitlines()) if file.exists() else 0
        with open(file, "a", encoding="utf-8") as out:
            for step, (ago, kind, what) in enumerate(lines, step):
                model = {"model": "gemini-4-carbon-high", "input_tokens": 100, "cache_read_tokens": 1000, "output_tokens": 10}
                row = {"user": {"type": "USER_INPUT", "source": "USER_EXPLICIT", "content": f"<USER_REQUEST>\n{what}\n</USER_REQUEST>\n<ADDITIONAL_METADATA>\nThe current local time is: x"},
                       "say": {"type": "PLANNER_RESPONSE", "content": what, **model}, "call": {"type": "PLANNER_RESPONSE", "tool_calls": [{"name": "read_file", "args": {"Path": what}}], **model},
                       "step": {"type": "GENERIC", "content": "Created At: x", "status": what}, "error": {"type": "GENERIC", "status": "ERROR", "error": what},
                       "system": {"type": "SYSTEM_MESSAGE", "content": what}}[kind]
                at = datetime.fromtimestamp(self.now - ago * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                out.write(json.dumps({"step_index": step, "source": "MODEL", "status": "DONE", "created_at": at, **row}, ensure_ascii=False) + "\n")
        os.utime(file, (self.now - lines[-1][0] * 60,) * 2)
        db = sqlite3.connect(root / "conversation_summaries.db")
        db.execute("CREATE TABLE IF NOT EXISTS conversation_summaries(conversation_id PRIMARY KEY, title, preview, workspace_uris, status, parent_conversation_id, nesting_depth, non_top_level, has_waiting_steps)")
        row = {"conversation_id": key, "title": name, "preview": "", "workspace_uris": '["file:///D:/projects/my%20garden"]', "status": "CASCADE_RUN_STATUS_IDLE", "parent_conversation_id": "",
               "nesting_depth": 0, "non_top_level": 0, "has_waiting_steps": 0, **about}
        db.execute(f"INSERT OR REPLACE INTO conversation_summaries({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))
        db.commit()
        db.close()
        return key

    def test_antigravity_columns(self):
        busy = {"status": "CASCADE_RUN_STATUS_RUNNING"}
        works = self.antigravity("works", (9, "user", "делай"), (9, "say", "Собираю."), (1, "call", "a.py"), **busy)
        held = {works,
                self.antigravity("asks", (9, "user", "делай"), (8, "call", "a.py"), has_waiting_steps=1, **busy),
                self.antigravity("silent", (90, "user", "делай"), (50, "call", "a.py"), **busy),
                self.antigravity("open", (9, "user", "делай"), (9, "say", "Готово."))}
        self.antigravity("killed", (9, "user", "делай"), (8, "call", "a.py"), (8, "step", "DONE"), **busy)              # the database still says it runs
        self.antigravity("denied", (9, "user", "делай"), (8, "call", "a.py"), (8, "error", "user denied permission"))
        self.antigravity("question", (9, "user", "делай"), (9, "say", "Готово.\n\nВыпустить?"), (8, "system", "A task has finished?"))
        self.antigravity("stopped", (9, "user", "делай"), (8, "step", "CANCELED"))
        self.antigravity("", (9, "user", "первые слова"), (8, "say", "Готово."), preview="первые слова")
        self.antigravity("program", (9, "user", "делай"), (8, "say", "Продолжать?"), non_top_level=1)
        self.antigravity("helper", (9, "user", "делай"), (8, "say", "Продолжать?"), parent_conversation_id=works, nesting_depth=1)
        with unittest.mock.patch.object(board.Place, "antigravity_open", lambda _, key: key in held):
            cards = self.cards()
        self.assertEqual({k: c["col"] for k, c in cards.items()}, {"works": "now", "asks": "ask", "silent": "stuck", "open": "ok", "killed": "stuck", "denied": "stuck",
                                                                  "question": "ask", "первые слова": "ok"})
        self.assertEqual((cards["works"]["note"], cards["killed"]["note"], cards["denied"]["note"], cards["question"]["q"]),
                         ("Собираю.", "Чат закрыт посреди работы", "user denied permission", ["Выпустить?"]))
        card = cards["works"]
        self.assertEqual((card["agent"], card["project"], card["cwd"], card["model"], card["live"], card["account"]),
                         ("antigravity", "my garden", "D:\\projects\\my garden", "gemini-4-carbon-high", True, None))
        self.assertEqual(card["spent"][1], 3 * 1110)            # with its helper
        again = board.Board(self.board.fixed, self.board.cache, self.home)
        self.addCleanup(again.ledger.close)
        self.assertEqual([c.save() for c in again.chats.values()], [c.save() for c in self.board.chats.values()])
        self.antigravity("question", (5, "user", "да"), (4, "say", "Выпустил."))
        self.assertEqual(self.cards()["question"]["col"], "ok")

    def test_antigravity_in_a_linux(self):
        """Its locks are not seen: a chat that wrote lately is believed, an old one is not."""
        home = self.home / "linux"
        self.board.fixed = [board.Place("Ubuntu", home, "/proc")]
        self.antigravity("fresh", (9, "user", "делай"), (2, "call", "a.py"), home=home, status="CASCADE_RUN_STATUS_RUNNING", workspace_uris='["file:///home/a/projects/garden"]')
        self.antigravity("old", (90, "user", "делай"), (50, "call", "a.py"), home=home, status="CASCADE_RUN_STATUS_RUNNING")
        cards = self.cards()
        self.assertEqual({k: (c["col"], c["unseen"]) for k, c in cards.items()}, {"fresh": ("now", True), "old": ("stuck", True)})
        self.assertEqual(cards["fresh"]["cwd"], "/home/a/projects/garden")

    def test_antigravity_of_another_version(self):
        self.chat("c", (9, "user", "делай"), (8, "agent", "Готово."))
        self.antigravity("a", (9, "user", "делай"), (8, "say", "Готово."))
        root = self.home / ".gemini" / "antigravity-cli"
        log = next(root.rglob("transcript.jsonl"))
        log.write_text("[1]\n{broken\n" + '{"type":"NEW"}\n' + log.read_text(encoding="utf-8"), encoding="utf-8")
        self.assertEqual(sorted(self.cards()), ["a", "c"])
        db = root / "conversation_summaries.db"
        db.write_bytes(b"not a database, something else entirely" * 9)
        self.assertEqual(sorted(self.cards()), ["a", "c"])          # the chat stays as it was
        db.unlink()
        other = sqlite3.connect(db)
        other.execute("CREATE TABLE conversation_summaries(conversation_id, heading)")
        other.execute("INSERT INTO conversation_summaries VALUES(?,?)", (log.parts[-4], "x"))
        other.commit()
        other.close()
        self.assertEqual(sorted(self.cards()), ["a", "c"])
        shutil.rmtree(log.parents[2])
        self.assertEqual(sorted(self.cards()), ["c"])               # deleted

    def test_antigravity_opens_in_a_terminal(self):
        closed, held = self.antigravity("a", (9, "user", "делай"), (8, "say", "Выпустить?")), self.antigravity("b", (9, "user", "делай"), (8, "say", "Выпустить?"))
        started = []
        self.board.popen = lambda args, **o: started.append((args, o))
        with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board.Place, "antigravity_open", lambda _, key: key == held), \
                unittest.mock.patch.object(board.os.path, "isdir", lambda _: True):
            self.board.refresh()
            self.board.open(closed)
            for key in (closed, held):
                self.assertRaises(ValueError, self.board.open, key)
            self.assertRaises(ValueError, self.board.stop, closed)
        (args, options), = started
        self.assertEqual((self.ran(args, options), options["cwd"]), (f"agy --conversation {closed}", "D:\\projects\\my garden"))

    def test_antigravity_spending_of_old_chats(self):
        main = self.antigravity("main", (60 * 24 * 30, "user", "делай"), (60 * 24 * 30, "say", "Готово."))
        self.antigravity("helper", (60 * 24 * 30, "user", "делай"), (60 * 24 * 30, "say", "Готово."), parent_conversation_id=main, nesting_depth=1)
        self.board.refresh()
        self.assertEqual(self.board.data["cards"], [])
        self.board.fill()
        report = self.board.report({"days": "0", "by": "agent"})
        self.assertEqual((report["agent"][0][:2], report["tokens"], len(report["chat"]), report["chat"][0][1]), (["antigravity", "Antigravity"], 2 * 1110, 1, "main"))

    @staticmethod
    def tokens(given, read, output, total=None, limits=None):
        use = lambda g, r, o: {"input_tokens": g, "cached_input_tokens": r, "cache_write_input_tokens": 0, "output_tokens": o, "reasoning_output_tokens": 0, "total_tokens": g + o}
        return {"type": "token_count", "info": {"last_token_usage": use(given, read, output), "total_token_usage": use(*(total or (given, read, output)))}, "rate_limits": limits}

    def test_codex_columns(self):
        ask = lambda name, q: {"type": "function_call", "name": name, "call_id": "c1", "arguments": json.dumps({"questions": [q]})}
        answered = {"type": "function_call_output", "call_id": "c1", "output": "ok"}
        self.codex(1, (9, "user", "works"), (1, "agent", "Собираю."))
        self.codex(2, (90, "user", "silent"), (50, "agent", "Собираю."))
        self.codex(3, (9, "user", "asks"), (8, "end", "Готово.\n\nВыпустить 0.6.0?"))
        self.codex(4, (9, "user", "done"), (8, "end", "Готово."))
        self.codex(5, (9, "user", "limit"), (8, "error", {"message": "You've hit your usage limit", "codex_error_info": "usage_limit_exceeded"}))
        self.codex(6, (9, "user", "stopped"), (8, "event", {"type": "turn_aborted", "reason": "interrupted"}))
        self.codex(7, (9, "user", "waits"), (8, "item", ask("request_user_input", {"question": "Какой цвет?"})))
        self.codex(8, (9, "user", "later"), (8, "item", ask("request_user_input_async", {"title": "Какой шрифт?"})), (8, "item", answered), (7, "end", "Сделал остальное."))
        self.codex(9, (9, "user", "nowhere"), (8, "end", "Готово."), cwd="C:\\work\\Codex\\new-chat", entry="Codex Desktop", source="vscode")
        self.codex(10, (9, "user", "program"), (8, "end", "Продолжать?"), entry="codex_exec", source="exec")
        self.codex(11, (9, "user", "helper"), (8, "end", "Продолжать?"), source={"subagent": {"thread_spawn": {"parent_thread_id": "x", "depth": 1}}})
        self.chat("c", (9, "user", "делай"), (8, "agent", "Готово."))
        cards = self.cards()
        self.assertEqual({k: c["col"] for k, c in cards.items()},
                         {"works": "now", "silent": "stuck", "asks": "ask", "done": "ok", "limit": "stuck", "waits": "ask", "later": "ask", "nowhere": "ok", "c": "ok"})
        self.assertEqual([cards[k]["q"] for k in ("asks", "waits", "later")], [["Выпустить 0.6.0?"], ["Какой цвет?"], ["Какой шрифт?"]])
        self.assertEqual({k: (c["agent"], c["project"]) for k, c in cards.items() if k in "nowhere asks c"},
                         {"nowhere": ("codex", "Без проекта"), "asks": ("codex", "garden"), "c": ("claude", "garden")})
        self.assertEqual((cards["limit"]["note"], cards["asks"]["model"], cards["asks"]["branch"]), ("Кончился лимит Codex", "gpt-6.2-sol", "main"))
        again = board.Board(self.board.fixed, self.board.cache, self.home)
        self.addCleanup(again.ledger.close)
        self.assertEqual([c.save() for c in again.chats.values()], [c.save() for c in self.board.chats.values()])
        self.codex(8, (5, "user", "Onest"), (4, "end", "Готово."))              # the answer takes the question away
        self.codex(7, (5, "item", answered))
        cards = self.cards()
        self.assertEqual((cards["later"]["col"], cards["waits"]["col"]), ("ok", "now"))

    def test_codex_names_and_archive(self):
        key = self.codex(1, (9, "user", "первое слово"), (8, "end", "Готово."), day="2026/01/02")
        (self.home / ".codex" / "session_index.jsonl").write_text("".join(json.dumps({"id": key, "thread_name": n}) + "\n" for n in ("Старое", "Новое")) + "{broken", encoding="utf-8")
        self.codex(2, (9, "user", "второй"), (8, "end", "Готово."))
        self.assertEqual(sorted(self.cards()), ["Новое", "второй"])
        (self.home / ".codex" / "archived_sessions").mkdir()
        old = next((self.home / ".codex" / "sessions" / "2026" / "01").rglob("*.jsonl"))
        old.rename(self.home / ".codex" / "archived_sessions" / old.name)
        self.assertEqual(sorted(self.cards()), ["второй"])

    def test_codex_limit(self):
        limits = lambda used, name="codex": {"limit_id": name, "primary": {"used_percent": used, "window_minutes": 300, "resets_at": int(self.now) + 900},
                                             "secondary": {"used_percent": 40.0, "window_minutes": 10080, "resets_at": int(self.now) + 90000}}
        self.codex(1, (9, "user", "a"), (3, "event", self.tokens(5, 0, 5, limits=limits(37.0))), (2, "event", {"type": "token_count", "info": None, "rate_limits": {"limit_id": "premium", "primary": None}}))
        self.codex(2, (9, "user", "b"), (6, "event", self.tokens(5, 0, 5, limits=limits(20.0))), entry="codex_exec", source="exec")
        self.board.refresh()
        limit, = self.board.data["limits"]
        self.assertEqual((limit["service"], limit["account"], limit["place"]), ("codex", None, "Windows" if board.WIN else "Linux"))
        self.assertEqual([w[:2] for w in limit["windows"]], [[300, 37.0], [10080, 40.0]])
        self.assertAlmostEqual(limit["at"], self.now - 180, delta=1)

    # What the programs answer about the limits.

    def programs(self, **answers):
        """Stand in for claude, codex and agy. Claude answers by the folder it was started with, like the real one."""
        (self.home / "fake.json").write_text(json.dumps(answers), encoding="utf-8")
        (self.home / "fake.py").write_text("""import json, os, sys
from pathlib import Path
home, name, args = Path(sys.argv[1]), sys.argv[2], sys.argv[3:]
quiet = all(os.environ.get(name) == "1" for name in ("DISABLE_TELEMETRY", "DISABLE_ERROR_REPORTING"))
told, folder = json.loads((home / "fake.json").read_text(encoding="utf-8")), os.environ.get("CLAUDE_CONFIG_DIR")
with open(home / "calls.txt", "a") as calls:
    calls.write(" ".join([name, *args]) + "\\n")
if name == "codex":
    for line in sys.stdin:
        ask = json.loads(line)
        if ask.get("id") == 1:
            print(json.dumps({"method": "note"}), json.dumps({"id": 1, "result": {}}), sep="\\n", flush=True)
        elif ask.get("id"):
            print(json.dumps({"id": ask["id"], **told["codex"]}), flush=True)
elif name == "agy":
    print(json.dumps(told["agy"]))
else:
    mine = told["claude"][Path(folder).name if folder else "main"]
    foreign = "ANTHROPIC_API_KEY" in os.environ or not quiet
    for line in sys.stdin if "--input-format" in args else ():
        ask = json.loads(line)
        kind = ask["request"]["subtype"]
        answer = {"account": {"email": mine["status"].get("email")}} if kind == "initialize" else {"rate_limits": None if foreign else mine.get("limits")}
        known = kind == "initialize" or not mine.get("old") and ask["request"]["skip_behaviors"]
        print(json.dumps({"type": "system"}), json.dumps({"type": "control_response", "response": {"request_id": ask["request_id"], **({"subtype": "success", "response": answer} if known else {"subtype": "error"})}}), sep="\\n", flush=True)
    if "--input-format" in args:
        sys.exit()
    print(json.dumps(mine["status"] if args[0] == "auth" else {"num_turns": 0, "total_cost_usd": 0, **mine["usage"], **({"result": "of the key"} if foreign else {})}))
""", encoding="utf-8")

        def find(name):
            if name not in answers:
                return None
            file = self.home / (name + (".cmd" if board.WIN else ""))
            file.write_text(f'@"{sys.executable}" "{self.home / "fake.py"}" "{self.home}" {name} %*\n' if board.WIN
                            else f'#!/bin/sh\nexec "{sys.executable}" "{self.home / "fake.py"}" "{self.home}" {name} "$@"\n')
            os.utime(file, (1, 1))
            file.chmod(0o755)
            return str(file)
        self.board.asker.find = find
        return self.ask()

    def ask(self):
        self.board.asker.refresh(self.board.fixed[0])
        return self.told()

    def told(self):
        self.board.refresh()
        return [(r["service"], r["account"], r["group"], *(round(100 - w[1]) for w in r["windows"])) for r in self.board.data["limits"]]

    def account(self, email, folder=None):
        folder = self.home / ".claude-accounts" / folder if folder else self.home / ".claude"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / ".credentials.json").write_text("{}")
        (folder / ".claude.json" if folder.name != ".claude" else self.home / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": email, "emailAddress": email}}))

    @staticmethod
    def claude(email, hours, week, old=False, **more):
        return {"old": old, "limits": {"five_hour": {"utilization": hours, "resets_at": "2026-12-27T03:00:00+00:00"}, "seven_day": {"utilization": week, "resets_at": None}, "seven_day_opus": {"utilization": 99}}, "status": {"loggedIn": True, "email": email}, "usage": {"result": f"Plan\n\nCurrent session: {hours}% used · 4m of 5h · resets 5:40pm (Europe/Kyiv)\nCurrent week (all models): {week}% used\nCurrent week (Opus): 99% used", **more}}

    def codex_log(self, ago, used):
        self.codex(1, (ago + 1, "user", "a"), (ago, "event", self.tokens(5, 0, 5, limits={"limit_id": "codex", "primary": {"used_percent": used, "window_minutes": 300, "resets_at": int(self.now) + 900}})))

    CODEX = {"result": {"rateLimits": {"primary": {"usedPercent": 6, "windowDurationMins": 10080, "resetsAt": 1798846914}, "secondary": {"usedPercent": 31, "windowDurationMins": 300}}}}
    AGY = {"num_turns": 0, "command": {"data": {"groups": [{"buckets": [{"id": "gemini-weekly", "window": "weekly", "remaining_fraction": 0.158, "reset_time": "2027-01-02T12:40:51Z"}, {"id": "gemini-5h", "window": "5h", "remaining_fraction": 1}]},
                                                           {"buckets": [{"id": "3p-weekly", "window": "weekly", "remaining_fraction": 0.5}, {"id": "3p-5h", "window": "5h", "remaining_fraction": "x"}]}]}}}

    def test_every_account_is_asked_in_its_own_folder(self):
        """A launcher had chosen another account, and its limits were shown under the name of the main one."""
        self.account("anna@example.com")
        self.account("ivan@example.com", "ivan")
        self.account("anna@example.com", "twin")
        answers = {"main": self.claude("Anna@example.com", 0, 0), "ivan": self.claude("ivan@example.com", 83, 13)}
        with unittest.mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.home / ".claude-accounts" / "ivan"), "ANTHROPIC_API_KEY": "x"}):
            self.assertEqual(self.programs(claude=answers, codex=self.CODEX, agy=self.AGY),
                             [("codex", None, None, 69, 94), ("claude", "anna", None, 100, 100), ("claude", "ivan", None, 17, 87), ("antigravity", None, "Gemini", 100, 16), ("antigravity", None, "Claude + GPT", 50)])
        first = (self.home / "calls.txt").read_text().splitlines()
        self.assertEqual(sum(line.startswith("claude") for line in first), 2)        # the same account in two folders is asked once, with one start
        self.assertFalse(any("/usage" in line for line in first))                    # it would read all chats of the week
        self.assertEqual(self.board.data["limits"][1]["windows"], [[300, 0, 1798340400], [10080, 0, None]])
        self.assertTrue(all(x in next(line for line in first if "stream-json" in line) for x in ("--safe-mode", "--no-session-persistence", "--max-budget-usd 0.0001")))
        self.assertEqual(self.board.data["limits"][0]["windows"][1], [10080, 6, 1798846914])

        answers["main"]["status"]["email"] = "ivan@example.com"                       # somebody else answers from this folder
        self.assertEqual([r[1] for r in self.programs(claude=answers)], ["ivan"])
        answers["main"] = {"status": {"loggedIn": True}, "usage": {"result": "no numbers"}}
        self.assertEqual([r[1] for r in self.programs(claude=answers)], ["ivan"])
        self.account("ivan@other.example.com")
        answers["main"] = self.claude("ivan@other.example.com", 5, 5)
        self.assertEqual({r[1] for r in self.programs(claude=answers)}, {"ivan@example.com", "ivan@other.example.com"})
        shutil.rmtree(self.home / ".claude-accounts" / "ivan")
        self.assertEqual([r[1] for r in self.ask()], ["ivan"])

    def test_no_answer_keeps_the_last_numbers_with_their_time(self):
        self.account("anna@example.com")
        self.programs(claude={"main": self.claude("anna@example.com", 20, 30)})
        at = self.board.data["limits"][0]["at"]
        self.assertEqual(self.programs(claude={"main": {"status": {"loggedIn": True, "email": "anna@example.com"}, "usage": {"result": "try later"}}}), [("claude", "anna", None, 80, 70)])
        self.assertEqual(self.board.data["limits"][0]["at"], at)
        self.board.asker.known[(1, "anna@example.com")][0]["at"] -= 90000
        self.assertEqual(self.told(), [])                                             # older than a day
        self.assertEqual(self.programs(claude={"main": {"status": {"loggedIn": False}, "usage": {"result": "Not logged in"}}}), [])

    def test_a_program_that_spends_is_not_asked_again(self):
        self.account("anna@example.com")
        self.assertEqual(self.programs(claude={"main": self.claude("anna@example.com", 20, 30, old=True, num_turns=1, total_cost_usd=.02)}, agy={**self.AGY, "num_turns": 1}), [])
        spent = lambda: [line for line in (self.home / "calls.txt").read_text().splitlines() if "stream-json" not in line]
        self.assertEqual(len(spent()), 2)
        self.board.asker.slowly.clear()
        self.ask()
        self.assertEqual(len(spent()), 2)

    def test_nothing_stays_open_after_a_question(self):
        """An open claude loads megabytes from the network by itself."""
        self.account("anna@example.com")
        asker, place, talks = self.board.asker, self.board.fixed[0], []
        session = board.asking.Session
        with unittest.mock.patch.object(board.asking, "Session", lambda *a: talks.append(session(*a)) or talks[-1]):
            numbers = self.programs(claude={"main": self.claude("anna@example.com", 20, 30)}, codex=self.CODEX)
            asker.refresh(place)
            self.assertEqual((self.told(), len(talks), asker.session), (numbers, 4, None))
            self.assertTrue(all(s.talk.poll() is not None for s in talks))
            asker.close()
            asker.refresh(place)                        # the board is leaving: nothing is started any more
            self.assertEqual(len(talks), 4)

    def test_the_program_that_is_being_asked_goes_with_the_board(self):
        asker = self.board.asker
        with unittest.mock.patch.object(asker, "start", lambda *a: (sys.executable, {})), self.assertRaises(board.asking.NoAnswer):
            with asker.talk(None, "claude", ["-c", "import sys; sys.stdin.read()"]) as session:
                threading.Timer(.5, asker.close).start()
                session.ask({"id": 1}, lambda reply: reply)
        self.assertIsNotNone(session.talk.poll())

    def test_watch_limits(self):
        asker = self.board.asker
        asker.folder.mkdir(parents=True, exist_ok=True)
        settings = asker.folder / "settings.json"
        settings.write_text('{"WatchLimits":false}', encoding="utf-8")
        self.assertFalse(asker.due(self.now))
        asker.tell()
        def status():
            data = json.loads(asker.file.read_text(encoding="utf-8"))
            return data["watching"], data["why"]
        self.assertEqual(status(), (False, "off"))
        self.programs(codex=self.CODEX, agy=self.AGY)
        self.assertEqual(asker.details()["cost"]["codex"]["kb"], 276)
        self.assertEqual(status(), (False, "off"))
        settings.write_text('{}', encoding="utf-8")
        asker.looked = 0
        with unittest.mock.patch.object(board.asking, "metered", return_value=True) as check:
            self.assertFalse(asker.due(self.now))
            self.assertFalse(asker.due(self.now + 59))
            check.assert_called_once_with()
        asker.tell()
        self.assertEqual(status(), (False, "metered"))
        asker.cost["codex"]["kb"] = 10241
        asker.known.clear()          # the made-up limits end on a fixed day, and an end that is near is asked for earlier
        self.assertEqual(asker.when((0, ""), asker.asked[(0, "")]), asker.asked[(0, "")] + board.asking.REST * 4)

    def test_the_numbers_are_told_to_other_programs(self):
        self.account("anna@example.com")
        self.programs(claude={"main": self.claude("anna@example.com", 20, 30)}, codex={"result": {"rateLimits": {**self.CODEX["result"]["rateLimits"], "credits": {"balance": "134.1147520000"}}}}, agy=self.AGY)
        told = json.loads((self.home / "limits.json").read_text(encoding="utf-8"))
        self.assertEqual((told["format"], [(r["service"], r["account"], r["group"]) for r in told["services"]]),
                         (1, [("codex", None, None), ("claude", "anna@example.com", None), ("antigravity", None, "Gemini"), ("antigravity", None, "Claude + GPT")]))
        self.assertEqual((told["services"][0]["credits"], told["services"][1]["windows"]),
                         (134.114752, [{"name": "5h", "left_percent": 80, "resets_utc": "2026-12-27T03:00:00Z"}, {"name": "week", "left_percent": 70, "resets_utc": None}]))
        self.board.asker.tell(self.now + 60)
        self.assertGreater(json.loads((self.home / "limits.json").read_text(encoding="utf-8"))["written_utc"], told["written_utc"])

    def test_an_older_claude_is_asked_in_the_slow_way_and_seldom(self):
        self.account("anna@example.com")
        slow = lambda: (self.home / "calls.txt").read_text().count("/usage")
        numbers = [("claude", "anna", None, 80, 70)]
        self.assertEqual(self.programs(claude={"main": self.claude("anna@example.com", 20, 30, old=True)}), numbers)
        self.assertEqual((self.ask(), slow()), (numbers, 1))
        self.board.asker.slowly["anna@example.com"] -= 1801
        self.assertEqual((self.ask(), slow()), (numbers, 2))

    def test_codex_is_told_once_by_the_newer_word(self):
        self.codex_log(5, 37.0)
        self.assertEqual(self.told(), [("codex", None, None, 63)])
        self.assertEqual(self.programs(codex=self.CODEX), [("codex", None, None, 69, 94)])
        self.board.asker.known[(0, "")][0]["at"] -= 600
        self.assertEqual(self.told(), [("codex", None, None, 63)])
        self.assertEqual(self.programs(codex={"error": {"message": "codex account authentication required"}}), [("codex", None, None, 63)])

    def asking(self, *emails):
        """The clock of the test and the programs that only count. Returns how to live some minutes: what works, and what was asked."""
        for n, email in enumerate(emails):
            self.account(email, n and f"a{n}")
        asker, place, asked, clock = self.board.asker, self.board.fixed[0], [], [1_800_000_000]
        self.left = {"used": 20, "renews": None}

        def row(service, email=None, group=None):
            asked.append(email or service)
            if self.left["used"] is None:
                raise board.asking.NoAnswer(service)
            return [{"service": service, "account": email, "email": email, "group": group, "at": clock[0], "windows": [[300, self.left["used"], self.left["renews"]]]}]
        for name, stand in (("codex", lambda p: row("codex")), ("agy", lambda p: row("antigravity", group="Gemini")), ("claude", lambda p, folder, email: row("claude", email))):
            patch = unittest.mock.patch.object(asker, name, stand)
            patch.start()
            self.addCleanup(patch.stop)

        def live(seconds, *works, log=False):
            asked.clear()
            for _ in range(seconds // 5):
                if log:
                    asker.heard(clock[0], [[300, 7, None]])
                if asker.due(clock[0], works):
                    asker.refresh(place, clock[0], due=True)
                clock[0] += 5
            return {who: asked.count(who) for who in sorted(asked)}
        live.clock = clock
        return live

    def test_a_day_of_work_costs_few_questions_and_a_night_almost_none(self):
        live = self.asking("anna@example.com", "ivan@example.com", "olga@example.com")
        everybody = {"anna@example.com": 1, "antigravity": 1, "codex": 1, "ivan@example.com": 1, "olga@example.com": 1}
        self.assertEqual(live(600), everybody)                      # nothing is known at the start
        day = live(8 * 3600, ("claude", "Ivan@example.com"), ("codex", None), log=True)
        self.assertEqual(set(day), {"ivan@example.com", "codex"})   # the other accounts are left in peace
        self.assertTrue(94 <= day["ivan@example.com"] <= 97 and day["codex"] <= 3, day)
        self.left["renews"] = live.clock[0] + 5 * 3600
        self.assertEqual(live(1800), {"ivan@example.com": 1})       # once more after the work
        self.assertEqual(live(1800, ("claude", None)), {"anna@example.com": 6, "codex": 1})     # Codex once after its work; a chat that does not name its account belongs to the main one
        self.assertEqual(live(1800, ("antigravity", None)), {"anna@example.com": 1, "antigravity": 2})
        self.left["renews"] = None
        night = live(5 * 3600)
        self.assertEqual({who: night[who] for who in ("anna@example.com", "ivan@example.com")}, {"anna@example.com": 1, "ivan@example.com": 1})     # the limit has renewed
        self.assertTrue(all(count <= 2 for count in night.values()), night)
        self.assertTrue(all(count <= 2 for count in live(24 * 3600).values()))      # so that nobody leaves the board

    def test_limits_that_are_full_give_nothing_back(self):
        live = self.asking("anna@example.com")
        self.left.update(used=0, renews=live.clock[0] + 3600)
        self.assertEqual(live(2 * 3600), {"anna@example.com": 1, "antigravity": 1, "codex": 1})
        self.left["used"] = 5
        self.board.asker.refresh(self.board.fixed[0], live.clock[0])
        self.assertEqual(live(3600), {})

    def test_no_answer_is_tried_again_a_few_times(self):
        live = self.asking("anna@example.com")
        self.left["used"] = None
        self.assertEqual(live(3 * 3600), {"anna@example.com": 4, "antigravity": 4, "codex": 4})
        self.left["used"] = 5
        self.assertEqual(live(60, ("claude", "anna@example.com")), {"anna@example.com": 1})

    def test_who_has_signed_in_is_asked_at_once(self):
        live = self.asking("anna@example.com")
        asker, file = self.board.asker, self.home / ".claude" / ".credentials.json"
        live(60)
        os.utime(file, (5, 5))                          # claude renews it by itself
        self.assertEqual(live(60), {})
        asker.known[1, "anna@example.com"] = []         # it was signed out
        os.utime(file, (9, 9))
        self.assertEqual(live(60), {"anna@example.com": 1})
        with unittest.mock.patch.object(asker, "codex_file", lambda: file):
            asker.refresh(self.board.fixed[0], live.clock[0])
            os.utime(file, (live.clock[0] + 5, live.clock[0] + 5))
            asker.heard(live.clock[0], [[300, 8, None]])            # the log may be of another account
            self.assertEqual((asker.rows()[0]["windows"][0][1], live(60)), (20, {"codex": 1}))
        self.account("ivan@example.com", "ivan")        # a new account is noticed within ten minutes
        self.assertEqual(live(600), {"ivan@example.com": 1})

    def test_a_number_gets_old_only_when_somebody_works(self):
        live, row = self.asking("anna@example.com"), {"service": "claude", "email": "anna@example.com"}
        live(60)
        row["at"] = live.clock[0] - 60
        live(3 * 3600)
        self.assertFalse(self.board.asker.stale(row, live.clock[0]))
        live(5, ("claude", "anna@example.com"))
        self.assertTrue(self.board.asker.stale(row, live.clock[0]))

    def test_a_program_that_is_not_here_is_only_looked_for(self):
        asker, looks = self.board.asker, []
        asker.find = lambda name: looks.append(name)
        for now in range(1000, 1000 + 3 * 600, 5):
            if asker.due(now):
                asker.refresh(self.board.fixed[0], now, due=True)
        self.assertEqual((looks.count("codex"), looks.count("agy")), (3, 3))

    def test_times_of_claude(self):
        now = datetime(2026, 12, 17, 19, 0).timestamp()
        for text, at in (("Dec 17, 9:50pm", (2026, 12, 17, 21, 50)), ("Dec 22, 9pm", (2026, 12, 22, 21)), ("Jan 2 at 9am", (2027, 1, 2, 9)), ("1:30am ", (2026, 12, 18, 1, 30)), ("12am", (2026, 12, 18, 0))):
            self.assertEqual(board.asking.renewal(text, now), datetime(*at).timestamp(), text)
        for text in ("soon", "Foo 2, 9am", "Feb 31, 9am", ""):
            self.assertIsNone(board.asking.renewal(text, now), text)

    @unittest.skipUnless(shutil.which("node"), "node runs the script of the page")
    def test_an_account_gets_a_short_name(self):
        self.account("anna@example.com")
        self.programs(claude={"main": self.claude("anna@example.com", 20, 30)})
        name = lambda: [(r["account"], r["email"], r["name"]) for r in self.board.data["limits"]]
        self.assertEqual(name(), [("anna", "anna@example.com", None)])
        self.board.call("anna@example.com", "  Моя   студия " + "я" * 40)
        self.assertEqual(name(), [("anna", "anna@example.com", "Моя студия " + "я" * 13)])          # at once, without a new question
        again = board.Board(self.board.fixed, self.home / "cache.json", self.home)
        self.addCleanup(again.ledger.close)
        self.assertEqual(again.own_names(), {"anna@example.com": "Моя студия " + "я" * 13})
        for email, wrong in (("other@example.com", "x"), (None, "x"), ("anna@example.com", 5)):
            self.assertRaises(ValueError, self.board.call, email, wrong)
        self.board.call("anna@example.com", " ")
        self.assertEqual((name(), again.own_names()), ([("anna", "anna@example.com", None)], {}))
        (self.home / "board-accounts.json").write_text("[]", encoding="utf-8")
        self.assertEqual(self.told(), [("claude", "anna", None, 80, 70)])

    def test_signs_of_accounts(self):
        """Names that look alike still differ, and a single account needs no sign."""
        source = (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        part = source[source.index("function badge(l)"):source.index("// A long name is cut")]
        script = """const el=(t,c,x)=>({x,style:{setProperty(_,v){this.v=v}}});let D;
""" + part + """
const signs=(...names)=>{D={limits:names.map(([account,name])=>({service:'claude',account,name}))};return D.limits.map(l=>{const b=badge(l);return b&&[b.x,b.style.v]})};
console.log(JSON.stringify([signs(['anna.sokolova.studio'],['anna.sokolova.school'],['garden']),signs(['anna']),signs(['a','Сад'],['b','Садик'],['c','С']),signs(['anna'],['...'])]))"""
        done = subprocess.run([shutil.which("node"), "-"], input=script.encode(), capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        self.assertEqual(json.loads(done.stdout.decode()), [[["St", "var(--a2)"], ["Sc", "var(--a1)"], ["Ga", "var(--a3)"]], [None],
                                                           [["Са", "var(--a1)"], ["Сд", "var(--a2)"], ["С", "var(--a3)"]], [["An", "var(--a2)"], ["?", "var(--a1)"]]])

    def test_the_letter_leaves_when_the_conversation_shows_it(self):
        """The bubble of the person goes away only for the same words, written after it was sent."""
        source = (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        part = next(x for x in source.splitlines() if x.startswith("const plain="))
        rule = source[source.index("m.state!='refused'"):source.index(");if(n>=0)letters().splice")]
        script = "const tr=0,LOC='en',KEPT=['waits','goes','rests','read'];" + part + "const seen=(m,i)=>" + rule + """;
const m={state:'came',from:1000,files:[],text:'one\\n two'};console.log(JSON.stringify([seen(m,{at:1001,what:' one two '}),seen(m,{at:5,what:'one two'}),seen(m,{at:1001,what:'three'}),seen({...m,state:'refused'},{at:1001,what:'one two'}),seen({...m,state:'waits'},{at:1001,what:'one two'}),seen({...m,text:'x'.repeat(9000)},{at:1001,what:'x'.repeat(4000)+'…'}),seen({...m,text:'',files:[1]},{at:1001,what:'other'}),seen({...m,text:'',files:[1]},{at:1001,what:'',files:['a.png']})]))"""
        done = subprocess.run([shutil.which("node"), "-"], input=script.encode(), capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        self.assertEqual(json.loads(done.stdout), [True, False, False, False, False, True, False, True])

    def test_limits_on_the_page_are_only_text(self):
        source = (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"innerHTML|outerHTML|insertAdjacentHTML|document\.write")
        line = lambda start: next(x for x in source.splitlines() if x.startswith(start))
        now, evil = self.now, "<img src=x onerror=alert(1)>"
        limits = [{"service": "claude", "account": evil, "group": None, "at": now - 60, "windows": [[300, 95, now + 900], [10080, 10, now - 5]]},
                  {"service": "codex", "account": None, "group": None, "at": now - 1200, "windows": [[300, 20, None]]},
                  {"service": "codex", "account": None, "group": None, "at": now - 60, "place": "Ubuntu", "windows": [[300, 20, None]]},
                  {"service": "antigravity", "account": None, "group": "Gemini", "at": now - 60, "windows": [[300, 40, now + 13500]]}]
        script = """const node=(t,x)=>({t,c:'',said:{},get className(){return this.c},set className(x){this.c=x},kids:x==null?[]:[x],append(...a){this.kids.push(...a)},replaceChildren(...a){this.kids=a},querySelectorAll(){return[]},setAttribute(k,v){this.said[k]=v},style:{setProperty(){}}});
const el=(t,c,x)=>Object.assign(node(t,x),{className:c||''}),found={},document={createElementNS:(_,t)=>Object.assign(el(t),{setAttribute(){}})},$=s=>found[s]??=Object.assign(el('div'),{setAttribute(){}}),box=$('#lnow'),HOST=1,LANG='en',LOC='en-GB';
const flat=n=>typeof n=='string'?n:n.kids.map(flat).join('|'),all=n=>typeof n=='string'?[]:[n,...n.kids.flatMap(all)];
""" + f"const TEXTS={json.dumps(texts.WORDS)},D={json.dumps({'now': now, 'limits': limits})};\n" + "\n".join(map(line, ("const tr=", "const AGENT=", "const clock=", "const mk="))) \
            + "\n" + source[source.index("const LOGO="):source.index("// A limit over the board opens its card")] \
            + "\nconst peek={again(){}};limit();const seen=all(box),marks=n=>all(n).filter(k=>'ius'.includes(k.t)).map(k=>k.style.width||k.style.left),cards=$('#leach').kids;" \
            + "const full=[box.hidden,box.kids.map(flat),[...new Set([...seen,...all($('#leach'))].map(n=>n.t))],seen.filter(n=>/^ind/.test(n.c)).map(n=>[n.c,marks(n)]),cards.map(flat),box.kids.map(n=>n.said['aria-label']),cards.map(c=>all(c).find(n=>n.t=='input').checked)];" \
            + "D.limits[0].shown=false;limit();full.push([box.kids.length,cards.length]);D.limits.forEach(l=>l.shown=false);limit();full.push(box.hidden);D.limits=[];limit();console.log(JSON.stringify([...full,box.hidden]))"
        done = subprocess.run([shutil.which("node"), "-"], input=script.encode(), capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        hidden, rows, tags, bars, cards, spoken, ticks, fewer, away, empty = json.loads(done.stdout)
        self.assertEqual((hidden, fewer, away, empty, ticks), (False, [3, 4], True, True, [True] * 4))     # a hidden one stays on the tab
        self.assertRegex(rows[0], r"^\|<img src=x onerror=alert\(1\)>\|Claude\|+15\|m\|5\|%\|(\w+ )?\d\d:\d\d\|5 h\|renewed\|\|wk$")   # a fresh time is not told
        self.assertRegex(rows[1], r"^\|Codex\|as of [^|]*\d\d:\d\d\|+80\|%\|\|5 h\|$")
        self.assertRegex(rows[2], r"^\|Codex\|as of [^|]*Ubuntu\|")
        self.assertRegex(rows[3], r"^\|Gemini\|+Antigravity\|+3\|h\|45\|m\|60\|%\|(\w+ )?\d\d:\d\d\|5 h")
        self.assertEqual(set(tags), {"div", "p", "span", "b", "small", "i", "u", "s", "svg", "path", "label", "input"})
        # The coloured part is what is left, the pointer is what an even spending would leave, the stripes are between them. No pointer without the end of the period, nothing coloured after it.
        mark = "clamp(4px,%d%%,100%% - 4px)"     # at the very edge it stays in its own cell
        self.assertEqual(bars, [["ind bad", ["5%", mark % 5]], ["ind", []], ["ind", ["80%"]], ["ind", ["80%"]], ["ind fast", ["60%", "15%", mark % 75]]])
        self.assertRegex(cards[0], r"5 hours\|5 %\|+evenly: 5%\|Renews in 15\u00a0m, [^|]+\|Week\|renewed\|+Show on the board$")
        self.assertRegex(cards[3], r"evenly: 75%\|Runs out in 1\u00a0h 53\u00a0m\|Renews in 3\u00a0h 45\u00a0m, ")     # 40% went in 75 minutes
        self.assertRegex(spoken[3], r"^Antigravity · Gemini\. 5 hours: 60% left\. Runs out in 1\u00a0h 53\u00a0m Renews in ")

    def test_a_name_over_the_board_is_read_from_its_beginning(self):
        """The middle of a name was lost and only the end of a mail was left (#145)."""
        source = (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        parts = source[source.index("const titled="):source.index("// Whose a chat is")]
        script = """const node=t=>({t,kids:[],style:{setProperty(){}},append(...a){this.kids.push(...a)},setAttribute(){}}),el=(t,c,x)=>{const n=node(t);if(x!=null)n.kids.push(x);return n},mk=node,flat=n=>typeof n=='string'?n:n.kids.map(flat).join('|');
const AGENT={claude:'Claude'},LOGO={},clock=()=>'',D={now:0,limits:[]};""" + parts + """
const l={service:'claude',account:'anna.petrova1990',email:'anna.petrova1990@example.com',name:'Рабочий проект',at:0};console.log(JSON.stringify([who(l),who(l,true),who({...l,name:null})].map(flat)))"""
        done = subprocess.run([shutil.which("node"), "-"], input=script.encode(), capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        board_, card, unnamed = json.loads(done.stdout)
        self.assertEqual((board_, unnamed), ("|Рабочий проект|Claude", "|anna.petrova1990|Claude"))
        self.assertTrue(card.endswith("|anna.petrova1990@example.com"), card)

    def test_a_long_account_does_not_widen_its_card(self):
        source = (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        self.assertRegex(source, r"\.each>div\{display:grid;grid-template-columns:minmax\(0,1fr\)")

    def test_a_limit_leaves_the_board(self):
        """A tick on the tab hides a limit, and the choice stays. It is asked about as before."""
        self.account("anna@example.com")
        self.programs(claude={"main": self.claude("anna@example.com", 20, 30)})
        shown = lambda: [(r["key"], r["shown"]) for r in self.board.data["limits"]]
        self.assertEqual(shown(), [("claude|anna@example.com|", True)])
        self.board.show_limit("claude|anna@example.com|", False)
        self.assertEqual(shown(), [("claude|anna@example.com|", False)])
        again = board.Board(self.board.fixed, self.home / "cache.json", self.home)
        self.addCleanup(again.ledger.close)
        self.assertEqual(again.unshown(), ["claude|anna@example.com|"])
        for key, on in (("claude|other@example.com|", False), (None, False), ("claude|anna@example.com|", "no")):
            self.assertRaises(ValueError, self.board.show_limit, key, on)
        self.board.show_limit("claude|anna@example.com|", True)
        self.assertEqual((shown(), again.unshown()), ([("claude|anna@example.com|", True)], []))
        (self.home / "board-limits.json").write_text("{}", encoding="utf-8")
        self.assertEqual(self.told(), [("claude", "anna", None, 80, 70)])

    def markdown(self, *said, then="shown"):
        """What the page makes of these words: its own functions with elements that only remember. Code between tags, and letters as they are."""
        page = (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        script = """const el=(t,c,x)=>({t,className:c||'',style:{},kids:x==null?[]:[x],append(...a){this.kids.push(...a)},setAttribute(){}}),LANG='en',tr=0,toast=0;
const flat=n=>typeof n=='string'?n:`{${n.t}${n.style.textAlign?' '+n.style.textAlign:''}${n.value!=null?' '+n.value:''}${n.t=='input'?n.checked?' x':' -':''}${n.href?' '+n.href:''}|${n.kids.map(flat).join('')}}`;
""" + (ROOT / "board" / "markdown.js").read_text(encoding="utf-8") + page[page.index("const SHOWN="):page.index("const from=c=>")] + page[page.index("function linked("):page.index("function count(")] \
            + "\nconst shown=t=>words(el('div'),t,{}).kids.map(flat).join('');" + f"console.log(JSON.stringify({json.dumps(said)}.map({then})))"
        done = subprocess.run([shutil.which("node"), "-"], input=script.encode(), capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        return json.loads(done.stdout.decode())

    def shows(self, said):
        for (words, right), shown in zip(said.items(), self.markdown(*said)):
            with self.subTest(words):
                self.assertEqual(shown, right)

    @unittest.skipUnless(shutil.which("node"), "node runs the script of the page")
    def test_tables_in_answers(self):
        table = lambda head, *rows: "{div|{table|{thead|{tr|" + head + "}}{tbody|" + "".join("{tr|" + r + "}" for r in rows) + "}}}"
        self.shows({
            "Итог:\n| Имя | Цена |  |\n|:---|---:|:-:|\n| **a** `b` | 5 | [x](https://example.com/) |\nВсё.":
                "{p|Итог:}" + table("{th|Имя}{th right|Цена}{th center|}", "{td|{b|a} {code|b}}{td right|5}{td center|{a https://example.com/|x}}") + "{p|Всё.}",
            "a | b\n--- | ---\n1 | 2": table("{th|a}{th|b}", "{td|1}{td|2}"),
            "|a|b|\n|-|-|\n|x \\| y|`p | q`|\n|`p \\| q`||\n|1|\n|1|2|3|": table("{th|a}{th|b}", "{td|x | y}{td|{code|p | q}}", "{td|{code|p | q}}{td|}", "{td|1}{td|}", "{td|1}{td|2 | 3}"),
            "|a|b|\n|-|-|\n|`|`|": table("{th|a}{th|b}", "{td|`}{td|`}"),
            "- пункт\n\n  |a|\n  |-|\n  |1|": "{ul|{li|{p|пункт}" + table("{th|a}", "{td|1}") + "}}",
            # Cut in the middle, or not a table at all.
            "|a|b|\n|-|-|\n|1|**2…": table("{th|a}{th|b}", "{td|1}{td|**2…}"),
            "|a|b|\n|-|-…": "{p||a|b|\n|-|-…}",
            "|a|b|": "{p||a|b|}",
            "cat a | sort | uniq\n---": "{p|cat a | sort | uniq}{hr|}",
        })

    @unittest.skipUnless(shutil.which("node"), "node runs the script of the page")
    def test_the_rest_of_markdown_in_answers(self):
        self.shows({
            "- a\n  - b\n    1. c\n- d": "{ul|{li|{p|a}{ul|{li|{p|b}{ol|{li 1|{p|c}}}}}}{li|{p|d}}}",
            "1. a\n   ```\n   x\n     y\n   ```\n\n2. b\n5. c": "{ol|{li 1|{p|a}{pre|x\n  y}}{li 2|{p|b}}{li 5|{p|c}}}",
            "3. a\n3. b\n3. c": "{ol|{li 3|{p|a}}{li 4|{p|b}}{li 5|{p|c}}}",
            "10. a\n  - b\n    - c": "{ol|{li 10|{p|a}{ul|{li|{p|b}{ul|{li|{p|c}}}}}}}",
            "- [ ] a\n- [x] b": "{ul|{li|{input -|}{p|a}}{li|{input x|}{p|b}}}",
            "# A\n## B ##\n#### C\n#no": "{h3|A}{h4|B}{h5|C}{p|#no}",
            "> a\n> - b\n\n---\nc": "{blockquote|{p|a}{ul|{li|{p|b}}}}{hr|}{p|c}",
            "*a* _b_ ~~c~~ ***d*** **e `**` *f* g**": "{p|{em|a} {em|b} {s|c} {b|{em|d}} {b|e {code|**} {em|f} g}}",
            "**a\nb**, **слово**м": "{p|{b|a\nb}, {b|слово}м}",
            "```py\na | b\n# c\n": "{pre|a | b\n# c\n}",                                   # without its end
            "````\n```\n````\nx": "{pre|```}{p|x}",
            "2026. Год\nстрока": "{p|2026. Год\nстрока}",
            "![кот](https://example.com/cat.png)": "{p|{a https://example.com/cat.png|кот}}",       # nothing is loaded by itself
            "[a](javascript:alert(1)) <img src=x onerror=alert(1)>": "{p|[a](javascript:alert(1)) <img src=x onerror=alert(1)>}",
            "| <b>x</b> |\n|-|": "{div|{table|{thead|{tr|{th|<b>x</b>}}}{tbody|}}}",
        })
        source = (ROOT / "board" / "markdown.js").read_text(encoding="utf-8")
        self.assertNotRegex(source, r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|[А-Яа-яЁё]|el\('(img|iframe|script)")

    @unittest.skipUnless(shutil.which("node"), "node runs the script of the page")
    def test_ordinary_text_is_not_markdown(self):
        plain = ["*.py и *.js", "*.py,*.js", "*.py и src/*", "src/** и lib/**", "**/*.js, **/*.ts", "**/a и b/**", "5 * 3 * 2, 2**3**4, a*b*c", "* * * * *", "*/5 * * * * run", "SELECT *, count(*) from (*)", "char *p, *q; int *a,*b",
                 "__init__ и __main__", "_private_name, a_b_c, _x", "dir/_a_/b", r"D:\_x_ и C:\a\*", "ls | grep a | wc", "~/a и ~/b", "a ~ b ~~ c", "*args, **kwargs", "** a **", "1.5 и 2) нет", "+ добавлено", "f(**a, **b)"]
        self.assertEqual(self.markdown(*plain), ["{p|" + t + "}" for t in plain])
        self.assertEqual([board.plain(t) for t in plain if not t.startswith(("* ", "~/"))], [t for t in plain if not t.startswith(("* ", "~/"))])

    @unittest.skipUnless(shutil.which("node"), "node runs the script of the page")
    def test_a_line_of_a_card_has_no_marks(self):
        self.assertEqual(self.markdown("**Взять** `a_b`, *это* или [то](https://example.com/)?", "- [ ] ~~a~~ **b `*.py`**", "*.py | src/**", then="t=>bare(t)"),
                         ["Взять a_b, это или то?", "a b *.py", "*.py | src/**"])
        self.assertEqual(board.short("**Готово.** *Да*, `*.py` и ~~нет~~ ***всё***\n\n| a | b |\n|---|---|\n| 1 | 2 |\n* пункт"), "Готово. Да, *.py и нет всё пункт")
        self.assertEqual(board.short("| a |"), "| a |")

    @unittest.skipUnless(shutil.which("node"), "node runs the script of the page")
    def test_long_and_broken_answers_are_shown_quickly(self):
        """A message has at most 20 000 letters; none of them may hang the page."""
        bits = ["*", "**a ", "*a ", "_a ", "~~a", "`", "`a", "``a ", "[", "[a](", "![", "|", "|a", "- ", "> ", "1. ", "#", "# ", "-", "\t", " ", "a|b\n-|-\n", "|a|`\n", "- a\n\n", "```\n", "**`a", "*`a` ", "\\", "https://a.b/", "- a\n" + " " * 60, "# a" + " " * 200]
        some = [(b * 20_000)[:20_000] for b in bits] + ["\n".join(" " * n + "- a" for n in range(190)), "|a|b|\n|-|-|\n" + "|**1**|`2`|\n" * 1500]
        shown = self.markdown(*some, then="t=>{const b=performance.now();shown(t);bare(t);return performance.now()-b}")
        self.assertLess(max(shown), 5000, dict(zip(bits, shown)))
        for t in some:
            began = time.time()
            board.short(t)
            self.assertLess(time.time() - began, 5, t[:9])

    def test_a_limit_has_the_colour_of_the_pair_and_trouble_is_seen(self):
        """The usual bar follows the chosen colours and is never like the amber and the red ones (#113)."""
        css = (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        rules = [(selector, dict(re.findall(r"--([\w-]+):([^;}]+)", body))) for selector, body in re.findall(r"((?::root|\[data-theme=dark\])[^{}]*)\{(--[^}]*|color-scheme[^}]*)\}", css)]

        def value(name, pair, dark):
            found = None
            for weight in (1, 2, 3):        # the more exact rule wins, of equals the last one
                for selector, given in rules:
                    pairs = re.findall(r"data-pair=(\w+)", selector)
                    if name in given and (not pairs or pair in pairs) and (dark or "dark" not in selector) and weight == selector.startswith(":root") + bool(pairs) + ("dark" in selector):
                        found = given[name]
            return value(found[6:-1], pair, dark) if found.startswith("var(") else found

        def linear(color):
            return [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))]

        def seen(color):        # OKLab: equal distances look equally far
            r, g, b = linear(color)
            a, m, s = (.41222 * r + .53633 * g + .05145 * b) ** (1 / 3), (.2119 * r + .6807 * g + .1074 * b) ** (1 / 3), (.0883 * r + .28172 * g + .62998 * b) ** (1 / 3)
            return .21045 * a + .79362 * m - .00407 * s, 1.978 * a - 2.42859 * m + .45059 * s, .0259 * a + .78277 * m - .80868 * s
        usual = set()
        for pair in ("berry", "ink", "sea", "old", "iris"):
            for dark in (False, True):
                own, paper = value("full", pair, dark), value("raised", pair, dark)
                usual.add(own)
                shine = sorted(sum(k * c for k, c in zip((.2126, .7152, .0722), linear(x if len(x) == 7 else "#FFFFFF"))) for x in (own, paper))
                self.assertGreater((shine[1] + .05) / (shine[0] + .05), 4.5, (pair, dark))
                for trouble in ("fast", "low"):
                    self.assertGreater(sum((a - b) ** 2 for a, b in zip(seen(own), seen(value(trouble, pair, dark)))) ** .5, .1, (pair, dark, trouble))
        self.assertEqual(len(usual), 10)

    def test_the_flower_of_a_new_chat_knows_the_garden(self):
        """The page cannot read the data of the garden: the times and the drawing are compared here."""
        source, garden = (ROOT / "board" / "birth.js").read_text(encoding="utf-8"), ROOT / "busy-garden" / "data"
        times = json.loads((garden / "timings.json").read_text(encoding="utf-8"))
        times = times.get("timings", times)
        own = {name: float(value) for name, value in re.findall(r"'([a-z-]+)':([\d.]+)", re.search(r"const T=\{(.*?)\}", source)[1])}
        self.assertEqual(own, {name: times[name]["seconds"] for name in own})
        self.assertEqual(set(re.findall(r"T\['([a-z-]+)'\]", source)), set(own))
        self.assertNotRegex(source, "[А-Яа-яЁё]")
        colors, css = {p["id"]: p for p in json.loads((garden / "colors.json").read_text(encoding="utf-8"))["pairs"]}, (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        for name in set(re.findall(r"data-pair=(\w+)\]", css)):
            self.assertIn(f":root[data-pair={name}]{{--other:{colors[name]['light']['others']}}}:root[data-pair={name}][data-theme=dark]{{--other:{colors[name]['dark']['others']}}}", css)
            self.assertIn(f":root[data-pair={name}]{{--lit:{colors[name]['icon']['first']}}}", css)
        self.assertIn(f":root{{--lit:{colors['berry']['icon']['first']}}}", css)

    @unittest.skipUnless(shutil.which("node"), "node runs the script of the page")
    def test_the_flower_of_a_new_chat(self):
        script = (ROOT / "board" / "birth.js").read_text(encoding="utf-8") + """
        const {look,draw,LAND,WAYS,NAMES,next}=BIRTH,r=[],near=(a,b)=>Math.abs(a-b)<1e-6,say=(n,x)=>x||r.push(n);
        say('asleep before the flame',look(1,null).pose.charge==0&&look(1,null).grey==1);
        say('shut while it charges',look(LAND+30,null).pose.open==0);
        say('charges',look(LAND+4,null).pose.charge>look(LAND+1,null).pose.charge);say('never full',look(1e6,null).pose.charge<=.9);
        say('a quick answer does not make it flash',look(LAND+1,.1,'opens').pose.open==0);
        say('opens',near(look(60.6,60,'opens').pose.open,1)&&look(60.6,60,'opens').pose.charge==1);
        say('withers',look(62,60,'withers').pose.dry==1&&look(62,60,'withers').pose.open==0);say('ash',look(61.5,60,'ash').ash>0);
        for(const ends of ['opens','withers','ash']){say(ends+' goes away',look(70,60,ends).there==0);for(let t=0;t<70;t+=.05){const s=draw(look(t,60,ends));if(/NaN|undefined|Infinity/.test(s)||!s.startsWith('<svg'))say(ends+' at '+t,false)}}
        say('without motion',look(5,null,null,true).pose.open==0&&look(5,5,'ash',true).there==0);
        const lines=[{x:12,y:40,w:200,h:18},{x:12,y:58,w:90,h:18}],p={w:240,h:110,x:120,y:170,plate:{x:150,y:10,w:80,h:24},lines,wide:200};
        for(const n of NAMES){const w=WAYS[n];say(n+' stays while it flies',look(60+1+w.end-.2,60,'opens',false,n).there==1&&look(60+1+w.end+.1,60,'opens',false,n).there==0);say(n+' flashes before its end',w.flash<w.end-.8);
         for(let q=0;q<1;q+=.09)for(let e=0;e<=w.end;e+=.05){const [x,y,o,size]=w.move(e,{x:120+60*q,y:170,a:q*6,r:50,q,z:1-q-.01},p);if(![x,y,o,size].every(Number.isFinite)||x<-60||x>300||y<-60||y>310)say(n+' loses a grain at '+e,false)}
         const last=w.move(w.end,{x:150,y:170,a:1,r:50,q:.9,z:.5},p);say(n+' leaves no dust',last[2]<.01)}
        let was='';const met=new Set();for(let i=0;i<10;i++){const n=next();say('the same way twice',n!=was);was=n;met.add(n)}say('all ways come',met.size==5);
        console.log(JSON.stringify(r))"""
        done = subprocess.run([shutil.which("node"), "-e", script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual((done.stdout.strip(), done.stderr), ("[]", ""))

    @unittest.skipUnless(shutil.which("node"), "node runs the script of the page")
    def test_a_terminal_stays_with_its_chat(self):
        """An arrow to the left on the empty line would open the list of all chats, and until the first word of a slow program the page says that it opens. What a chat said before is drawn out of sight."""
        script = """
        const node=()=>({hidden:false,append(...x){(this.kids??=[]).push(...x)},replaceChildren(...x){this.kids=x},setAttribute(){},on:{},addEventListener(what,f){this.on[what]=f},contains:()=>false,classList:{has:{},toggle(c,on){this.has[c]=on}},clientWidth:900,clientHeight:500});
        let hears=null,lines=[],keys=null,asks={},chosen=false,freed=null,written=[];const said=[],HOST={postMessage:m=>said.push(m),addEventListener:(_,f)=>hears=d=>f({data:d})};
        globalThis.document={createElement:node,addEventListener(){},hidden:false,head:{append(l,s){s.onload()}}};globalThis.ResizeObserver=class{observe(){}disconnect(){}};globalThis.matchMedia=()=>({matches:false});
        const active={cursorX:2,cursorY:1,baseY:0,get length(){return lines.length},getLine:n=>lines[n]==null?undefined:{translateToString:()=>lines[n]}};
        globalThis.Terminal=class{options={};unicode={};textarea=node();buffer={active};loadAddon(){}open(){}onData(){}attachCustomKeyEventHandler(f){keys=f}resize(){}focus(){}reset(){}dispose(){}scrollToBottom(){}write(data,then){if(typeof data=='string'&&data)written.push(data);then?.()}parser={registerCsiHandler(id,f){asks[id.final]=f}};modes={mouseTrackingMode:'any'};hasSelection(){return chosen}onSelectionChange(f){freed=f}};
        globalThis.FitAddon={FitAddon:class{proposeDimensions(){return {cols:80,rows:24}}}};globalThis.Unicode11Addon={Unicode11Addon:class{}};
        const quiet=()=>new Promise(r=>setTimeout(r,700)),T=TERMINALS(HOST,x=>x),r=[],say=(n,x)=>x||r.push(n),left=()=>keys({key:'ArrowLeft',type:'keydown',preventDefault(){}});
        const opens=async agent=>{lines=[];const box=node();T.view(box,'chat-'+agent,agent,'open',()=>{});await new Promise(r=>setTimeout(r));return box.kids[1]};
        (async()=>{
        for(const [agent,sign] of [['claude','❯'],['codex','›']]){await opens(agent);lines=['────────',sign+' '];say(agent+' leaves its chat',!left());lines=['────────',sign+' words'];active.cursorX=5;say(agent+' does not move in words',left());active.cursorX=2;lines=['1. one',sign+' 2. two'];say(agent+' does not hear a menu',left())}
        await opens('antigravity');lines=['────────','> '];say('others are not touched',left());
        const wait=await opens('codex'),key='chat-codex',word=()=>hears({term:'said',key,data:btoa('x')});hears({term:'live',key});hears({term:'state',key,state:'works'});say('an empty screen says nothing',!wait.hidden);word();say('gone before the first word',!wait.hidden);lines=['','words'];word();await quiet();say('stays over the words',wait.hidden);
        lines=[];const box=node();T.view(box,key,'codex','join',()=>{});await new Promise(r=>setTimeout(r));const [,over,screen]=box.kids;hears({term:'state',key,state:'works'});lines=['the past'];word();say('the past is played before the eyes',screen.classList.has.past&&!over.hidden);hears({term:'live',key});
        const much=()=>hears({term:'said',key,data:btoa('x'.repeat(5000))}),talk=async ms=>{for(const end=Date.now()+ms;Date.now()<end;){much();await new Promise(r=>setTimeout(r,20))}};
        await talk(700);say('what the program prints again is played before the eyes',screen.classList.has.past&&!over.hidden);await quiet();say('the last page is not shown',!screen.classList.has.past&&over.hidden);
        await talk(400);say('a page that is shown hides again',!screen.classList.has.past);
        const again=node();T.view(again,key,'codex','join',()=>{});await new Promise(r=>setTimeout(r));hears({term:'state',key,state:'works'});hears({term:'live',key});await talk(3800);say('one that never stops is never shown',!again.kids[2].classList.has.past);
        // Codex says that it reads its log and falls silent; the conversation comes a moment after that line is gone.
        const slow=async agent=>{const box=node();lines=['Resuming session…'];T.view(box,key,agent,'open',()=>{});await new Promise(r=>setTimeout(r));hears({term:'state',key,state:'works'});hears({term:'live',key});word();await quiet();return box.kids[2].classList.has},loads=await slow('codex');
        say('the silence of loading is taken for the end',loads.past);lines=['› '];word();await quiet();say('shown before the conversation',loads.past);much();await quiet();say('not shown after it',!loads.past);
        const brief=await slow('codex');lines=['a question'];word();await new Promise(r=>setTimeout(r,2100));say('a question is never shown',!brief.past);say('words of Codex stop others',!(await slow('claude')).past);
        // An agent asks for the mouse again and again: what the person has chosen must not be lost, and the last word of the agent is kept.
        say('the mouse is not given',!asks.h([1003]));chosen=true;say('a choice is lost',asks.h([1003])&&asks.h([1003,1006])&&asks.l([1003])&&asks.h([1003]));say('other modes wait too',!asks.h([25])&&!asks.h([1003,2004]));
        written=[];freed();say('the mouse came back too early',!written.length);chosen=false;freed();say('the mouse is lost: '+JSON.stringify(written),written.join()=='\x1b[?1003;1006h\x1b[?1003l\x1b[?1003h');
        const file=(name,type='')=>({name,type}),pastes=async(agent,linux,...files)=>{const box=node();T.view(box,key,agent,'join',()=>{},null,linux);await new Promise(r=>setTimeout(r));hears({term:'state',key,state:'works'});hears({term:'live',key});said.length=0;HOST.postMessageWithAdditionalObjects=(m,f)=>said.push({...m,files:f.length});
         box.kids[2].on.paste({clipboardData:{files,getData:()=>''},preventDefault(){},stopPropagation(){}});return said.find(m=>m.term=='type'||m.term=='files')},shot=file('image.png','image/png');
        for(const [agent,linux,byte] of [['claude',false,'\x1bv'],['claude',true,'\x16'],['codex',false,'\x16'],['antigravity',false,'\x16']])say('a picture for '+agent+linux,(await pastes(agent,linux,shot))?.text==byte);
        const two=await pastes('codex',true,file('a.txt'),shot);say('copied files',two?.term=='files'&&two.files==2&&two.linux);
        console.log(JSON.stringify(r))})()"""
        source = (ROOT / "board" / "terminal.js").read_text(encoding="utf-8")
        done = subprocess.run([shutil.which("node"), "-e", source + script], capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertEqual((done.stdout.strip(), done.stderr), ("[]", ""))

    def test_the_words_of_the_question_about_a_folder(self):
        """As the real programs say it on 1 January 2027."""
        source = (ROOT / "board" / "terminal.js").read_text(encoding="utf-8")
        asks, refused = (re.compile(re.search(rf"\b{name}=/(.+?)/i[,;]", source)[1], re.I) for name in ("TRUSTS", "ELSEWHERE"))
        codex = "Folder access D:\\projects\\new Trust this folder? Codex can read, edit, and run files here. › 1. Trust and continue 2. Back to Agent Command Center"
        for screen in (codex, "Do you trust the contents of this project? Antigravity CLI requires permission", "Trust this folder? ❯ No, exit Yes, I trust this folder"):
            self.assertTrue(asks.search(screen), screen)
            self.assertIsNone(refused.search(screen), screen)
        # An old frame may stand in the middle of the list, and its heading may be lost.
        for screen in ("Agent command center Group: Project All 11   Needs you 0   Working 0   Ready 0", "Group: Project ctrl+g │ All 11 Needs you 0 › │ │ Update available!"):
            self.assertTrue(refused.search(screen), screen)
            self.assertIsNone(asks.search(screen), screen)

    def test_codex_spending(self):
        million = 1_000_000
        one, both = (200_000, 100_000, 0), (200_000, 100_000, 100_000)
        # The new log names every request and repeats its numbers in a sum; the old one has only sums, some of them twice.
        record = {"response_id": "r1", "usage": self.tokens(*one)["info"]["last_token_usage"], "thread_token_usage": self.tokens(*one)["info"]["total_token_usage"]}
        new = self.codex(1, (9, "user", "новый"), (8, "record", record), (8, "event", self.tokens(*one)), (7, "end", "Готово."))
        old = [(8, "event", self.tokens(*one)), (8, "event", self.tokens(*one)), (7, "event", self.tokens(0, 0, 100_000, total=both)), (6, "event", self.tokens(0, 0, 100_000, total=both))]
        self.codex(2, (9, "user", "старый"), *old, (5, "end", "Готово."))
        # A helper repeats the history of its chat in the first moment, then goes on with the same sum.
        self.codex(3, (4, "user", "помощник"), *[(4, k, w) for _, k, w in old], (3, "user", "сделай"), (3, "event", self.tokens(million, million, 0, total=(1_200_000, 1_100_000, 100_000))),
                   source={"subagent": {"thread_spawn": {"parent_thread_id": f"0a1b2c3d-0000-7000-8000-{2:012d}"}}}, forked_from_id="x")
        self.codex(4, (4, "user", "долгий"), (3, "event", self.tokens(million, 0, 0)), entry="codex_exec", source="exec")
        self.spend("a.jsonl", (9, "r1", "claude-opus-5-6", million, 0, 0, 0))
        self.board.refresh()
        short, answer, helper, long = .2 + .01, 1, .2, 4        # above 272 000 tokens the price is another
        report = self.board.report({"days": "7", "by": "agent"})
        self.assertEqual([(x[0], round(x[2], 4)) for x in report["agent"]], [("codex", round(2 * short + answer + helper + long, 4)), ("claude", 4)])
        self.assertAlmostEqual(report["helpers"], helper + long)
        self.assertEqual((report["agents"], sorted(s["name"] for s in report["series"])), ([["claude", "Claude"], ["codex", "Codex"]], ["Claude", "Codex"]))
        self.assertAlmostEqual(self.board.report({"agent": "claude"})["dollars"], 4)
        cards = {c["title"]: c for c in self.board.data["cards"]}
        self.assertAlmostEqual(cards["старый"]["spent"][0], short + answer + helper)
        self.assertEqual(cards["новый"]["session"], new)
        before = self.board.report({"days": "0"})["dollars"]
        self.board.refresh()
        self.board.fill()
        self.assertAlmostEqual(self.board.report({"days": "0"})["dollars"], before)

    def test_a_database_of_an_older_board(self):
        spending, path = board.spending, self.home / "old.db"
        db = sqlite3.connect(path)
        db.executescript("""
            CREATE TABLE spent(key INTEGER PRIMARY KEY, at REAL, model TEXT, input INTEGER, write INTEGER, hour INTEGER, read INTEGER,
                output INTEGER, fast INTEGER, account TEXT, session TEXT, helper INTEGER, dollars REAL);
            CREATE INDEX spent_at ON spent(at);
            CREATE INDEX spent_session ON spent(session);
            CREATE TABLE chat(session TEXT PRIMARY KEY, project TEXT, title TEXT);
            CREATE TABLE account(id TEXT PRIMARY KEY, email TEXT);
            CREATE TABLE meta(name TEXT PRIMARY KEY, value TEXT);""")
        rows = [(n, self.now - n * 86400, "claude-opus-5-6", 1_000_000, 0, 0, 0, 0, 0, "u1", "a", 0, 4.0) for n in range(1, 4)]
        write = "INSERT INTO spent VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)"
        db.executemany(write, rows)
        db.execute("INSERT INTO chat VALUES('a','garden','Чат')")
        db.executemany("INSERT INTO meta VALUES(?,?)", [("made", "2026-12-01"), ("prices", "old"), ("filled Windows", "2026-12-01")])
        db.commit()
        db.close()
        prices = spending.Prices(self.home / "own.json")
        for _ in range(2):
            ledger = spending.Ledger(path, prices)
            self.assertFalse(ledger.new)
            self.assertEqual(ledger.db.execute("SELECT * FROM spent ORDER BY key").fetchall(), rows)
            report = ledger.report(0)
            self.assertEqual((report["dollars"], report["agent"], report["chat"][0][1]), (12, [["claude", "Claude", 12, 3_000_000]], "Чат"))
            ledger.add([("codex|r", "b", False, [self.now, "gpt-6.2-sol", 100_000, 0, 0, 0, 0, False, "codex"])])
            ledger.know([("b", "garden", "Другой", "codex")], {"codex": "Codex"})
            self.assertAlmostEqual(ledger.report(0, agent="codex")["dollars"], .2)
            ledger.db.execute(write, (9, *rows[0][1:]))         # and the older board can still write into it
            ledger.db.rollback()
            ledger.db.execute("DELETE FROM spent WHERE session='b'")
            ledger.db.commit()
            ledger.close()

    def test_sums_of_the_chats_leave_the_requests_alone(self):
        """The board asks for them every few seconds: reading every request for it was gigabytes an hour."""
        path = self.home / "sums.db"
        prices = board.spending.Prices(self.home / "own.json")
        board.spending.Ledger(path, prices).close()
        db = sqlite3.connect(path)          # as the board before left it
        db.executescript("DROP INDEX IF EXISTS spent_chat; CREATE INDEX IF NOT EXISTS spent_session ON spent(session);")
        db.close()
        ledger = board.spending.Ledger(path, prices)
        self.addCleanup(ledger.close)
        ledger.add([("r", "a", False, [self.now, "claude-opus-5-6", 1_000_000, 0, 0, 0, 0, False, "u1"])])
        asked = []
        ledger.db.set_trace_callback(asked.append)
        self.assertEqual(ledger.of_chats(["a", "b"])["a"][1], 1_000_000)
        ledger.db.set_trace_callback(None)
        plan = " ".join(row[3] for row in ledger.db.execute("EXPLAIN QUERY PLAN " + asked[0]))
        self.assertIn("COVERING INDEX", plan)
        self.assertEqual(ledger.db.execute("SELECT name FROM sqlite_master WHERE name='spent_session'").fetchall(), [])

        # The second time the base is not touched, and a new request is seen at once: also when a branch repeats it with more words.
        def sums():
            asked.clear()
            ledger.db.set_trace_callback(asked.append)
            found = ledger.of_chats(["a", "b"])
            ledger.db.set_trace_callback(None)
            return {k: v[1] for k, v in found.items()}, len(asked)
        self.assertEqual(sums(), ({"a": 1_000_000}, 0))
        ledger.add([("s", "b", False, [self.now, "claude-opus-5-6", 5, 0, 0, 0, 1, False, "u1"])])
        self.assertEqual(sums(), ({"a": 1_000_000, "b": 6}, 1))
        ledger.add([("s", "a", False, [self.now, "claude-opus-5-6", 5, 0, 0, 0, 3, False, "u1"])])
        self.assertEqual(sums(), ({"a": 1_000_000, "b": 8}, 1))
        ledger.db.execute("DELETE FROM meta WHERE name='prices'")
        ledger.reprice()
        self.assertEqual(sums()[1], 1)
        ledger.add([(f"many{i}", "a", False, [self.now, "claude-opus-5-6", 1, 0, 0, 0, 0, False, "u1"]) for i in range(501)])
        self.assertEqual(sums()[0]["a"], 1_000_501)

    def test_board_at_rest_writes_nothing(self):
        self.chat("one", (30, "user", "делай"), (20, "agent", "Готово."))
        self.cards()
        self.cards()
        db = self.board.ledger.db
        before = db.total_changes
        self.cards()
        self.assertEqual(db.total_changes, before)
        self.board.ledger.know([("one", "garden", "Другое имя", "claude")], {})
        self.assertGreater(db.total_changes, before)

    def test_codex_opens_in_a_terminal(self):
        here = str(self.home)
        closed = self.codex(1, (9, "user", "a"), (8, "end", "Выпустить?"), cwd=here)
        works = self.codex(2, (9, "user", "b"), (1, "agent", "Собираю."), cwd=here)
        app = self.codex(3, (9, "user", "c"), (8, "end", "Выпустить?"), cwd=here, entry="Codex Desktop", source="vscode")
        held = self.codex(4, (9, "user", "d"), (8, "end", "Выпустить?"), cwd=here)
        self.board.refresh()
        self.assertEqual({c["title"]: c["app"] for c in self.board.data["cards"]}, {"a": None, "b": None, "c": "codex-desktop", "d": None})
        started = []
        self.board.popen = lambda args, **o: started.append((args, o))
        with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board.Place, "codex_open", lambda _, session: session == held), \
                unittest.mock.patch.dict(os.environ, {"CLAUDECODE": "1", "CODEX_THREAD_ID": "x"}):
            self.board.open(closed)
            for key in (closed, works, app, held):
                self.assertRaises(ValueError, self.board.open, key)
            self.assertRaises(ValueError, self.board.stop, closed)
        (args, options), = started
        self.assertEqual((self.ran(args, options), options["cwd"]), (f"codex resume {closed}", here))
        self.assertFalse([k for k in options["env"] if k.startswith("CLAUDE") or k == "CODEX_THREAD_ID"])
        args, _ = board.Place("Ubuntu", self.home, "/proc").claude(["resume", closed], "/p", None, True, "codex")
        self.assertEqual((args[args.index("--cd") + 1], args[-4:]), ("/p", ['command codex "$@" || { bash; exit 0; }', "codex", "resume", closed]))

    @unittest.skipUnless(shutil.which("node"), "node runs the script of the page")
    def test_copied_command_is_only_text_for_the_shell(self):
        page = (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        script = page[page.index("const command="):page.index("async function ask(")]
        folders = ["D:\\$(calc)\\it's", "D:\\\u2019;calc;\u2019 [1]", "/p/it's $(calc) `calc`"]
        cards = [{"place": "Windows", "cwd": folders[0], "config": folders[0], "session": "s"}, {"place": "Windows", "cwd": folders[1], "agent": "codex", "session": "s"},
                 {"place": "Ubuntu", "cwd": folders[2], "config": folders[2], "session": "s"}, {"place": "Ubuntu", "cwd": folders[2], "agent": "codex", "session": "s"},
                 {"place": "Windows", "cwd": folders[0], "agent": "antigravity", "session": "s"}]
        done = subprocess.run([shutil.which("node"), "-"], input=(script + f"console.log(JSON.stringify({json.dumps(cards)}.map(command)))").encode(), capture_output=True, timeout=60)
        shell = "'/p/it'\\''s $(calc) `calc`'"
        self.assertEqual(json.loads(done.stdout or b"0"), [
            "cd -LiteralPath 'D:\\$(calc)\\it''s'; $env:CLAUDE_CONFIG_DIR='D:\\$(calc)\\it''s'; claude --resume s",
            "cd -LiteralPath 'D:\\\u2019\u2019;calc;\u2019\u2019 [1]'; codex resume s",
            f"cd {shell} && CLAUDE_CONFIG_DIR={shell} command claude --resume s",
            f"cd {shell} && command codex resume s",
            "cd -LiteralPath 'D:\\$(calc)\\it''s'; agy --conversation s"], done.stderr)

    def test_a_quick_answer_in_a_branched_codex_chat(self):
        """The history of the first chat and the first own request, all in one second. The ids carry the time, as in the logs of Codex."""
        born = int((self.now - 540) * 1000)
        turn = lambda ms: f"{(born + ms) >> 16:08x}-{(born + ms) & 0xffff:04x}-7000-8000-000000000001"
        begin = lambda ms: ("event", {"type": "task_started", "turn_id": turn(ms), "started_at": (born + ms) // 1000})
        end = lambda ms, text: ("event", {"type": "task_complete", "turn_id": turn(ms), "last_agent_message": text})
        file_id = turn(0)
        lines = [begin(-90000), ("event", self.tokens(500_000, 500_000, 0)), end(-90000, "Старое?"),
                 begin(100), ("event", self.tokens(100_000, 0, 0, total=(600_000, 500_000, 0))), end(100, "Новое?")]
        with unittest.mock.patch.object(Case, "codex_id", staticmethod(lambda n: file_id)):
            self.codex(1, (9, "event", {"type": "thread_settings_applied", "thread_settings": {}}), *[(9 - i / 600, k, w) for i, (k, w) in enumerate(lines)], forked_from_id="x")
        self.board.refresh()
        card, = self.board.data["cards"]
        self.assertEqual((card["col"], card["q"], card["spent"][1]), ("ask", ["Новое?"], 100_000))

    def test_codex_question_nobody_sees_the_window_of(self):
        ask = {"type": "function_call", "name": "request_user_input", "call_id": "c1", "arguments": json.dumps({"questions": [{"question": "Какой цвет?"}]})}
        self.codex(1, (90, "user", "waits"), (80, "item", ask))
        self.board.fixed = [board.Place("Ubuntu", self.home, "/proc")]
        self.assertEqual(self.cards()["waits"]["col"], "ask")

    def test_the_last_codex_chat_leaves_but_a_silent_linux_keeps_its_own(self):
        home, stopped = self.home / "linux", self.home / "stopped"
        self.board.fixed = [board.Place("Ubuntu", home, "/proc")]
        self.codex(1, (9, "user", "a"), (8, "end", "Выпустить?"), home=home)
        self.assertEqual(sorted(self.cards()), ["a"])
        home.rename(stopped)                                    # the system does not answer
        self.assertEqual(sorted(self.cards()), ["a"])
        stopped.rename(home)
        self.assertEqual(sorted(self.cards()), ["a"])
        next((home / ".codex").rglob("rollout-*.jsonl")).unlink()
        self.assertEqual(sorted(self.cards()), [])              # the folder is read and empty

    def test_antigravity_lock(self):
        file, place = self.home / ".gemini" / "antigravity-cli" / "presence" / "k.lock", board.Place("", self.home)
        self.assertFalse(place.antigravity_open("k"))
        file.parent.mkdir(parents=True)
        file.write_text("{}")
        self.assertFalse(place.antigravity_open("k"))
        self.assertIsNone(board.Place("Ubuntu", self.home, "/proc").antigravity_open("k"))
        if board.WIN:
            import msvcrt
            with open(file, "r+b") as held:
                msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
                self.assertTrue(place.antigravity_open("k"))
                msvcrt.locking(held.fileno(), msvcrt.LK_UNLCK, 1)

    def test_codex_lock(self):
        file, place = self.home / ".codex" / "thread-writer-locks" / "k.lock", board.Place("", self.home)
        self.assertFalse(place.codex_open("k"))
        file.parent.mkdir(parents=True)
        file.touch()
        self.assertFalse(place.codex_open("k"))
        with open(file, "r+b") as held:
            if board.WIN:
                import msvcrt
                msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
            elif Path("/proc/locks").exists():
                import fcntl
                fcntl.flock(held, fcntl.LOCK_EX)
            else:
                return
            self.assertTrue(place.codex_open("k"))
            if board.WIN:
                msvcrt.locking(held.fileno(), msvcrt.LK_UNLCK, 1)

    def test_prices_of_openai(self):
        page = """### Standard pricing data
| Model | Short context input | Short context output | Short context cached input | Short context 30m write | Short context 12h write | Long context input | Long context output | Long context cached input | Long context 30m write | Long context 12h write |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| gpt-6.2-sol | $3.00 | $10.00 | $0.10 | $2.50 | $5.00 | $4.00 | $15.00 | $0.20 | $5.00 | $10.00 |
| iris-1 (<272K context length) | $4.00 | $8.00 | $1.00 | - | - | $8.00 | $16.00 | $2.00 | - | - |

| Model | Input | Output | Cached input |
| --- | --- | --- | --- |
| iris-mini | $1.00 | $2.00 | $0.50 |
| iris-pro | $30.00 | $180.00 | - |
### Fast pricing data
| Model | Input | Output | Cached input |
| --- | --- | --- | --- |
| iris-1 | $10.00 | $20.00 | $2.50 |
| iris-mini | $2.00 | $4.00 | $1.00 |
### Batch pricing data
| Model | Input | Output | Cached input |
| --- | --- | --- | --- |
| iris-batch | $0.10 | $0.20 | $0.05 |
### Grouped Pricing Table data
| Category | Model | Input | Output | Cached input | 30m write | 12h write |
| --- | --- | --- | --- | --- | --- | --- |
| Codex | iris-codex | $1.75 | $14.00 | $0.175 | - | - |
| Search | iris-search | $1.25 | $10.00 | $0.125 | - | - |
"""
        prices = board.spending.Prices(self.home / "own.json")
        self.assertIsNone(prices.learn("<html>", "2027-02-01", "OpenAI"))
        self.assertEqual([(p["Model"], p["From"], p["Limit"], p.get("Fast")) for p in prices.learn(page, "2027-02-01", "OpenAI")],
                         [("gpt-6.2-sol", "2027-02-01", 272000, None), ("iris-1", "0001-01-01", 272000, 2.5), ("iris-mini", "0001-01-01", 0, None), ("iris-codex", "0001-01-01", 0, None)])
        self.assertEqual(prices.learn(page, "2027-02-01", "OpenAI"), [])
        self.assertEqual(prices.checked, {"Claude": "2026-12-24", "OpenAI": "2027-02-01", "Google": "2026-12-26"})
        cost = lambda model, *n, fast=False, day=(2027, 2, 2): prices.cost(datetime(*day).timestamp(), model, *n, fast)
        self.assertEqual((cost("gpt-6.2-sol", 100_000, 0, 0, 0, 0), cost("gpt-6.2-sol", 100_000, 0, 0, 0, 0, day=(2027, 1, 1))), (.3, .2))
        self.assertEqual((cost("iris-1", 100_000, 0, 0, 0, 0, fast=True), cost("iris-1", 300_000, 0, 0, 0, 0)), (1, 2.4))
        self.assertIsNone(cost("iris-1", 5, 5, 0, 0, 0))        # the page has no price for writing the cache
        self.assertIsNone(cost("iris-pro", 5, 0, 0, 0, 0))

    # Two languages.

    def test_prices_of_google(self):
        def chapter(names, *rows):
            links = " and ".join(f"[`{n}`](/docs/models/{n})" for n in names)
            cells = "".join(f"<tr>\n<td>\n\n{a}\n\n</td>\n<td>\n\nFree of charge\n\n</td>\n<td>\n\n{b}\n\n</td>\n</tr>\n" for a, b in rows)
            return f"## Iris {{#iris}}\n\n*{links}*\n\nStandard\n\n<table>\n<tbody>\n{cells}</tbody>\n</table>\n\nBatch\n\n<table>\n<tr><td>Input price</td><td>$0.01</td></tr>\n</table>\n\n"
        names = ("Input price", "Output price (including thinking tokens)", "Context caching price")
        until = lambda a, b: f"${a} through December 31, 2026. ${b} starting January 1, 2027."
        page = "# Prices\n\n" + "".join((
            chapter(["iris-4"], *zip(names, ("$4.00", "$20.00", "$0.20 Implicit caching only."))),
            chapter(["iris-3-pro", "iris-3-pro-tools"], *zip(names, ("$2.00, prompts <= 200k tokens<br>$4.00, prompts > 200k tokens", "$12.00, prompts <= 200k tokens<br>$18.00, prompts > 200k",
                                                                    "$0.20, prompts <= 200k tokens<br>$0.40, prompts > 200k<br>$4.50 / 1,000,000 tokens per hour (storage price)"))),
            chapter(["iris-3-flash"], *zip(names, (until("0.75", "1.50"), until("3.75", "7.50"), until("0.075", "0.15") + " $0.50 / 1,000,000 tokens per hour (storage price)"))),
            chapter(["iris-voice"], (names[0], "$0.50 (text)"), ("Output price", "$9.00 (audio)"))))
        prices = board.spending.Prices(self.home / "own.json")
        self.assertIsNone(prices.learn("<html>", "2026-12-27", "Google"))
        self.assertEqual([(p["Model"], p["Limit"]) for p in prices.learn(page, "2026-12-27", "Google")], [("iris-4", 0), ("iris-3-pro", 200000), ("iris-3-pro-tools", 200000), ("iris-3-flash", 0)])
        self.assertEqual(prices.learn(page, "2026-12-31", "Google"), [])
        self.assertEqual([(p["Model"], p["From"]) for p in prices.learn(page, "2027-01-01", "Google")], [("iris-3-flash", "2027-01-01")])       # the day was named before
        cost = lambda model, *n, day=(2026, 12, 30): round(prices.cost(datetime(*day).timestamp(), model, *n, False), 6)
        self.assertEqual(cost("iris-4-high", 1_000_000, 0, 0, 1_000_000, 1_000_000), 24.2)
        self.assertEqual((cost("iris-3-pro", 200_000, 0, 0, 0, 0), cost("iris-3-pro", 100_000, 0, 0, 200_000, 0)), (.4, .48))
        self.assertEqual((cost("iris-3-flash", 1_000_000, 0, 0, 0, 0), cost("iris-3-flash", 1_000_000, 0, 0, 0, 0, day=(2027, 1, 2))), (.75, 1.5))
        shipped = board.spending.Prices(self.home / "none.json")
        self.assertEqual([shipped.of(m)["0001-01-01"]["Usual"]["Input"] for m in ("gemini-4-carbon-high", "gemini-helium-low")], [4, 1.5])

    def test_both_languages_say_the_same(self):
        ru, en = texts.WORDS["ru"], texts.WORDS["en"]
        self.assertEqual(list(ru), list(en))
        holes = lambda text: sorted(re.findall(r"\{(\w*)\}", text))
        for key in ru:
            self.assertEqual(holes(ru[key]), holes(en[key]), key)
            self.assertTrue(ru[key].strip() and en[key].strip(), key)
            self.assertNotRegex(en[key], "[А-Яа-яЁё]", key)
        self.assertEqual(len(texts.OWN), len([k for k in ru if k.startswith("board.") and "{" not in ru[k]]))      # no two alike

    def test_the_script_of_the_page_can_be_read(self):
        """One name declared twice leaves the whole window empty."""
        page = (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        script = page[page.index("<script>\n") + 9:page.rindex("</script>")]
        done = subprocess.run([shutil.which("node"), "--check", "-"], input=script.encode(), capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode())

    def test_every_text_is_in_the_dictionary_and_used(self):
        page = (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        self.assertNotRegex(page, "[А-Яа-яЁё]")
        self.assertEqual(page.count('"%TEXTS%"'), 1)
        named = re.findall(r"^(?:async )?(?:function |const |let )(\w+)", page, re.M)
        self.assertEqual([n for n in set(named) if named.count(n) > 1], [])      # a second function of the same name would silently take the place of the first
        plans = (ROOT / "board" / "architects.js").read_text(encoding="utf-8")
        self.assertNotRegex(plans, r"[А-Яа-яЁё]|innerHTML|outerHTML|insertAdjacentHTML|document\.write|transition:|animation:|behavior:")
        called = set(re.findall(r"""data-[ta]="([\w.]+)\"""", page))
        for inside in re.findall(r"""(?:\btr|clock|note)\((?=([^()]*))""", page + plans + (ROOT / "board" / "terminal.js").read_text(encoding="utf-8")):
            called |= set(re.findall(r"""'([a-z]\w*)'""", inside))
        called |= {"lost", "lost_app", "project", "model", "input", "cache_write", "cache_read", "output"}                  # named beside the call
        for start, ends in (("reply_", "busy wait closed limit later"), ("sent_", "sending came queued unknown waits goes rests read"), ("top_", "hour day month"), ("chart_", "hour day month"), ("", "hour day month"), ("col_", "ask stuck now hand later ok"),
                            ("do_", "read edit write delete run find web helper skill other"), ("did_", "read edit write delete run find web helper skill other"),
                            ("now_", "read edit write delete run find web helper skill other"), ("helper_", "works done cut"),
                            ("build_", "goes blind green out fix call off twice limit stopped lost refused no_gh login net replaced cancelled closed none gone long merge queue together hold waits"), ("watch_", "command request helper silent unseen no_log begins waits git"), ("part_", "marks costs leads builds night awake"), ("todo_", "command request helper silent no_log begins waits git")):
            called |= {start + end for end in ends.split()}
        called |= {f"col_{k}_note" for k in "ask stuck now hand later ok".split()}
        code = "".join((ROOT / f).read_text(encoding="utf-8") for f in ("bin/claude-board", "board/spending.py", "board/moving.py", "board/sending.py", "board/showing.py", "board/starting.py", "board/linking.py", "board/keeping.py", "board/building.py", "board/leading.py", "board/leaving.py", "board/planning.py", "board/projects.py") if (ROOT / f).is_file())
        server = set(re.findall(r"""(?:say|Refusal|attempt|no)\(["'](\w+\.\w+)["']""", code))
        self.assertEqual({k for k in called if k not in texts.WORDS["ru"]} - {"ask", "open", "stuck", "now", "top_", "chart_", "col_", "do_", "did_", "reply_", "sent_", "now_", "helper_", "watch_", "todo_", "part_", "build_"}, set())
        self.assertEqual(server - set(texts.WORDS["ru"]), set())
        self.assertEqual(set(texts.WORDS["ru"]) - called - server, set())

    def test_the_board_answers_in_english(self):
        self.chat("a", (9, "user", "делай"), (8, "tool", {"name": "Bash", "input": {}}), cwd="C:\\elsewhere")
        self.codex(1, (9, "user", "b"), (8, "event", self.tokens(1000, 0, 0)), (8, "error", {"message": "x", "codex_error_info": "usage_limit_exceeded"}), cwd="C:\\new-chat")
        self.board.refresh()
        server = board.Server(("127.0.0.1", 0), None)
        port = server.server_address[1]
        server.RequestHandlerClass = board.handler(self.board, port)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def ask(path, body=None):
            request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", body and json.dumps(body).encode(), {"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(request, timeout=5) as answer:
                    return json.load(answer)
            except urllib.error.HTTPError as error:
                with error:
                    return json.load(error)
        en, ru = ask("/api/board?lang=en"), ask("/api/board")
        self.assertEqual({c["note"]: c["project"] for c in en["cards"]},
                         {"The chat was closed in the middle of the work": "General chats", "The Codex limit has run out": "No project"})
        self.assertEqual({c["note"]: c["project"] for c in ru["cards"]}, {"Чат закрыт посреди работы": "Общие чаты", "Кончился лимит Codex": "Без проекта"})
        self.assertEqual(sorted(en["days"]), ["General chats", "No project"])
        self.assertIn("Чат a", [c["title"] for c in en["cards"]])           # the words of the chat stay
        self.assertEqual({w["project"] for w in ask("/api/state?lang=en")["waits"]}, {"General chats", "No project"})
        self.assertEqual(ask("/api/spending?lang=en&days=7")["projects"], [["new-chat", "No project"]])
        self.assertEqual((ask("/api/move?lang=en", {"id": "x", "col": "ok"})["error"], ask("/api/move", {"id": "x", "col": "ok"})["error"]),
                         ("This card is gone.", "Такой карточки уже нет."))
        self.assertTrue(ask("/api/move?lang=en", {"id": en["cards"][0]["id"], "col": "later"})["ok"])       # a moved card is not tied to a language
        self.assertEqual({len(texts.translate(self.board.data, x)["cards"]) for x in ("ru", "en")}, {2})
        self.assertNotIn("The c", self.board.marks.read_text(encoding="utf-8"))

    # Marks and the move to the app.

    def test_marks_are_where_the_board_looks(self):
        old, new = self.home / ".claude" / "support-kit", self.local / "busy-eyebright"
        self.assertEqual(mark.data(), old)
        new.mkdir(parents=True)
        (new / "settings.json").write_text("{}")
        self.assertEqual(mark.data(), old)              # the app is there, the marks have not moved
        (new / "board.jsonl").write_text("")
        self.assertEqual(mark.data(), new if board.WIN else old)
        self.assertEqual(mark.store(), mark.data() / "board.jsonl")
        self.assertEqual(mark.store(self.home), old / "board.jsonl")        # another home, a Linux inside Windows
        other = board.Board([])
        self.addCleanup(other.ledger.close)
        self.assertEqual(other.marks, mark.store())

    class Outside:
        """In place of the real board, Task Scheduler and hooks."""
        def __init__(self, stops=True, task=None):
            self.did, self.stops, self.task = [], stops, task

        def stop_board(self):
            self.did.append("stop")
            if isinstance(self.stops, Exception):
                raise self.stops
            return self.stops

        def start_again(self):
            self.did.append("again")

        def drop_task(self):
            self.did.append("task")
            if self.task:
                raise self.task

        def drop_hooks(self):
            self.did.append("hooks")

    def ledger(self, folder, *names):
        """A database with a request of four dollars for every name."""
        folder.mkdir(parents=True, exist_ok=True)
        ledger = board.spending.Ledger(folder / "spending.db", board.spending.Prices(folder / "none.json"))
        ledger.add([(name, "s" + name, False, [self.now, "claude-opus-5-6", 1_000_000, 0, 0, 0, 0, False, "u1"]) for name in names])
        ledger.know([("s" + name, "garden", name, "claude") for name in names], {"u1": "anna@example.com"})
        ledger.close()

    def dollars(self, folder):
        ledger = board.spending.Ledger(folder / "spending.db", board.spending.Prices(folder / "none.json"))
        try:
            return ledger.report(0)["dollars"], sorted(x[1] for x in ledger.report(0)["chat"])
        finally:
            ledger.close()

    def old_install(self):
        old = self.home / ".claude" / "support-kit"
        self.ledger(old, "a", "b")
        for n in (1, 2):
            mark.write(old / "board.jsonl", {"id": f"m{n}", "col": "later", "at": n, "title": f"Дело {n}"})
        (old / "board-projects.json").write_text('{"garden": "Сад"}', encoding="utf-8")
        (old / "board-cache.json").write_text("{}")
        (old / "something else.txt").write_text("not ours")
        return old, self.local / "busy-eyebright"

    def adopt(self, outside, new, skill=ROOT / "skills" / "board", **given):
        done = moving.adopt(new, self.home, skill, None, outside, **given)
        for agent in moving.AGENTS:
            link = self.home / agent / "skills" / "board"
            if moving.is_link(link):
                self.addCleanup(lambda link=link: moving.is_link(link) and moving.drop_link(link))
        return done

    @staticmethod
    def tree(folder):
        return {str(f.relative_to(folder)): (f.stat().st_mtime_ns, f.read_bytes()) for f in folder.rglob("*") if f.is_file() and "skills" not in f.parts}

    def test_adopt_moves_everything_once(self):
        old, new = self.old_install()
        busy = sqlite3.connect(old / "spending.db")             # a part of the data lies in the log of the database
        self.addCleanup(busy.close)
        busy.execute("PRAGMA journal_mode=WAL")
        busy.execute("UPDATE chat SET title='свежий' WHERE session='sb'")
        busy.commit()
        self.assertGreater((old / "spending.db-wal").stat().st_size, 0)
        before = {f.name: f.read_bytes() for f in old.iterdir() if not f.name.startswith("spending")}
        outside = self.Outside()
        done = self.adopt(outside, new)
        self.assertEqual((done["ok"], done["problem"], sorted(done["moved"])), (True, None, ["board-cache.json", "board-projects.json", "board.jsonl", "spending.db"]))
        self.assertEqual((outside.did[0], sorted(outside.did)), ("stop", ["hooks", "stop", "task"]))
        self.assertEqual(self.dollars(new), (8, ["a", "свежий"]))
        self.assertEqual({f.name: f.read_bytes() for f in old.iterdir() if not f.name.startswith("spending")}, before)
        self.assertFalse((new / "something else.txt").exists())
        backup = Path(done["backup"])
        self.assertEqual((backup.parent, mark.read(backup / "board.jsonl")), (old.parent, mark.read(old / "board.jsonl")))
        self.assertEqual(self.dollars(backup)[0], 8)
        for agent in moving.AGENTS:
            self.assertTrue(moving.same(moving.target_of(self.home / agent / "skills" / "board"), ROOT / "skills" / "board"))
        all_files = self.tree(self.home)
        self.assertEqual(self.adopt(self.Outside(stops=False), new), {"ok": True, "moved": [], "backup": None, "problem": None})
        self.assertEqual({k: v for k, v in self.tree(self.home).items() if "support-kit" + os.sep + "spending" not in k}, {k: v for k, v in all_files.items() if "support-kit" + os.sep + "spending" not in k})

    def test_adopt_without_an_old_install(self):
        new = self.local / "busy-eyebright"
        self.assertEqual(self.adopt(self.Outside(stops=False), new), {"ok": True, "moved": [], "backup": None, "problem": None})
        self.assertEqual((new / "board.jsonl").read_bytes(), b"")           # from now on the marks go here
        self.assertFalse((self.home / ".claude" / "support-kit").exists())

    def test_adopt_adds_to_what_the_app_already_has(self):
        old, new = self.old_install()
        self.ledger(new, "b", "c")
        price = lambda day, x: {"Model": "claude-iris-6", "From": day, "Usual": dict.fromkeys(board.spending.RATES, x), "Limit": 0, "Long": None}
        (old / "prices.json").write_text(json.dumps({"Checked": {"Claude": "2027-01-05"}, "Prices": [price("2027-01-01", 1), price("2027-01-05", 2)]}))
        (new / "prices.json").write_text(json.dumps({"Checked": {"Claude": "2027-01-07", "OpenAI": "2027-01-07"}, "Prices": [price("2027-01-07", 2)]}))
        (new / "board-projects.json").write_text('{"garden": "Новый сад", "iris": "Ирис"}', encoding="utf-8")
        mark.write(new / "board.jsonl", {"id": "m1", "col": "ok", "at": 9, "title": "Дело 1"})
        self.assertEqual(sorted(self.adopt(self.Outside(), new)["moved"]), ["board-cache.json", "board.jsonl", "prices.json", "spending.db"])
        self.assertEqual(self.dollars(new), (12, ["a", "b", "c"]))
        self.assertEqual({k: x["col"] for k, x in mark.read(new / "board.jsonl").items()}, {"m1": "ok", "m2": "later"})     # closed stays closed
        self.assertEqual(json.loads((new / "board-projects.json").read_text(encoding="utf-8"))["garden"], "Новый сад")
        prices = json.loads((new / "prices.json").read_text())
        self.assertEqual(([p["From"] for p in prices["Prices"]], prices["Checked"]), (["2027-01-01", "2027-01-05"], {"Claude": "2027-01-07", "OpenAI": "2027-01-07"}))
        mark.write(old / "board.jsonl", {"id": "m2", "col": "ok", "at": time.time()})        # by a chat that still had the old skill
        self.assertEqual(self.adopt(self.Outside(), new)["moved"], ["board.jsonl"])
        self.assertEqual(mark.read(new / "board.jsonl")["m2"]["col"], "ok")
        self.assertEqual(self.adopt(self.Outside(), new)["moved"], [])

    def test_adopt_of_damaged_marks(self):
        old, new = self.old_install()
        source, target, append = old / "board.jsonl", new / "board.jsonl", mark.append
        title = "Дело\u2028с\u0085концами"
        mark.write(source, {"id": "m3", "col": "later", "at": 3, "title": title})
        torn = '{"id": "m4", "col": "later", "at": 4, "title": "Дело"}'.encode().replace("Д".encode(), b"\xd0")
        with open(source, "ab") as out:
            out.write(b'{"id": "half", "title": "\xd0\n\n' + torn + b'\r\n{"id": "m5", "col": "later", "at": 5, "title": "last"}')
        new.mkdir(parents=True)
        # What the new file knows about m2 and m3 is spoilt or not to be read: it must not keep the old lines away.
        target.write_bytes(b'{"id": "m1", "col": "ok", "at": 9, "title": "One"}\n{"id": "m2", "col": "o\xd0", "at": 9}\n{"id": "m3", "col": "ok", "at": 9, "no\xd0')

        def late(path, body):
            with open(path, "ab") as out:
                out.write(b'{"id":"interrupted')
            return append(path, body)
        with unittest.mock.patch.object(mark, "append", late):
            self.assertIn("board.jsonl", self.adopt(self.Outside(), new)["moved"])
        items = mark.read(target)
        self.assertEqual({k: (x["col"], x["title"]) for k, x in items.items()},
                         {"m1": ("ok", "One"), "m2": ("later", "Дело 2"), "m3": ("later", title), "m4": ("later", "\ufffdело"), "m5": ("later", "last")})
        self.assertIn(torn, target.read_bytes().split(b"\n"))          # the line is moved as it was
        self.assertEqual(self.adopt(self.Outside(), new)["moved"], [])
        mark.write(source, {"id": "m5", "col": "ok", "at": 6})
        with unittest.mock.patch.object(mark, "append", lambda path, body: append(path, body[:len(body) // 2])):
            self.assertFalse(self.adopt(self.Outside(), new)["ok"])         # the disk is full in the middle
        self.assertEqual((self.adopt(self.Outside(), new)["moved"], mark.read(target)["m5"]["col"]), (["board.jsonl"], "ok"))

    def test_adopt_fails_and_the_old_board_goes_on(self):
        old, new = self.old_install()
        before = self.tree(old)
        outside = self.Outside(stops=texts.Refusal("move.still_runs"))
        done = self.adopt(outside, new, lang="en")
        self.assertEqual((done["ok"], done["problem"], outside.did), (False, texts.say("move.still_runs", "en"), ["stop"]))
        self.assertFalse(new.exists())
        put = moving.put

        def full(path, body):
            if path.name == "board.jsonl":
                raise OSError("disk is full")
            put(path, body)
        outside = self.Outside()
        with unittest.mock.patch.object(moving, "put", full):
            done = self.adopt(outside, new)
        self.assertEqual((done["ok"], outside.did, mark.data()), (False, ["stop", "again"], old))
        self.assertIn("disk is full", done["problem"])
        self.assertFalse((self.home / ".claude" / "skills").exists())
        self.assertEqual(self.tree(old), before)
        self.assertEqual((self.adopt(self.Outside(), new)["ok"], self.dollars(new)[0]), (True, 8))          # the next time it goes on

    def test_adopt_tells_about_a_damaged_database(self):
        old, new = self.old_install()
        (old / "spending.db").write_bytes(b"not a database at all" * 100)
        done = self.adopt(self.Outside(), new)
        self.assertEqual((done["ok"], done["problem"]), (False, texts.say("move.damaged", path=old / "spending.db")))
        self.assertEqual([f.name for f in new.iterdir()], [])

    def test_adopt_when_the_task_stays(self):
        old, new = self.old_install()
        done = self.adopt(self.Outside(task=OSError("denied")), new)
        self.assertFalse(done["ok"])
        self.assertIn("denied", done["problem"])
        self.assertEqual((len(done["moved"]), self.dollars(new)[0]), (4, 8))

    def test_links_of_the_skill(self):
        new, link, codex = self.local / "busy-eyebright", self.home / ".claude" / "skills" / "board", self.home / ".codex" / "skills" / "board"
        other = self.home / "other" / "skills" / "board"
        shutil.copytree(ROOT / "skills" / "board", other)
        (other / "deep").mkdir()
        (other / "deep" / "file").write_text("stays")
        link.parent.mkdir(parents=True)
        moving.make_link(link, other)
        codex.mkdir(parents=True)
        (codex / "SKILL.md").write_text("---\nname: another\n---")
        done = self.adopt(self.Outside(), new)
        self.assertEqual((done["ok"], done["problem"]), (True, texts.say("move.occupied", path=codex)))
        self.assertTrue(moving.same(moving.target_of(link), ROOT / "skills" / "board"))
        self.assertEqual(((other / "deep" / "file").read_text(), (other / "mark.py").is_file(), (codex / "SKILL.md").is_file()), ("stays", True, True))
        self.assertRaises(OSError, moving.drop_link, codex)

        moving.drop_link(link)                          # a copy of the program that is gone
        gone = self.home / "gone" / "skills" / "board"
        gone.mkdir(parents=True)
        moving.make_link(link, gone)
        shutil.rmtree(gone.parent)
        self.adopt(self.Outside(), new)
        self.assertTrue(moving.same(moving.target_of(link), ROOT / "skills" / "board"))

        moving.release(new, self.home, other, None)     # another copy of the program is removed
        self.assertTrue(moving.is_link(link))
        self.assertEqual(moving.release(new, self.home, ROOT / "skills" / "board", None)["ok"], True)
        self.assertFalse(os.path.lexists(link))
        self.assertTrue((ROOT / "skills" / "board" / "mark.py").is_file() and codex.is_dir() and (new / "board.jsonl").is_file())

        foreign = self.home / "foreign"
        foreign.mkdir()
        moving.make_link(link, foreign)
        self.addCleanup(lambda: moving.is_link(link) and moving.drop_link(link))
        self.assertIn(str(link), self.adopt(self.Outside(), new)["problem"])
        self.assertTrue(moving.same(moving.target_of(link), foreign))

    def test_adopt_as_the_app_calls_it(self):
        old, new = self.old_install()
        script = ("import runpy, sys; d = runpy.run_path(sys.argv.pop(1)); g = d['main'].__globals__\n"
                  "class Outside:\n    def __init__(self, port): pass\n    def __getattr__(self, name): return lambda: False\n"
                  "g['Outside'] = Outside; g['own_python'] = lambda: None; d['main']()")
        run = lambda *args: subprocess.run([sys.executable, "-B", "-c", script, str(ROOT / "bin" / "claude-board"), *args, "--data", str(new)], stdout=subprocess.PIPE, timeout=60)
        done = run("--adopt", "--lang", "en")
        line = json.loads(done.stdout)
        self.addCleanup(lambda: run("--release"))
        if not board.WIN:
            self.assertEqual((done.returncode, line["ok"], line["problem"]), (1, False, texts.say("move.windows_only", "en")))
            return
        self.assertEqual((done.returncode, line["ok"], len(line["moved"]), done.stdout.count(b"\n")), (0, True, 4, 1))
        self.assertTrue(moving.is_link(self.home / ".codex" / "skills" / "board"))
        self.assertEqual((run("--release").returncode, moving.is_link(self.home / ".codex" / "skills" / "board")), (0, False))

    def test_the_old_board_is_stopped(self):
        server = board.Server(("127.0.0.1", 0), None)
        port = server.server_address[1]
        server.RequestHandlerClass = board.handler(self.board, port)
        threading.Thread(target=lambda: (server.serve_forever(0.05), server.server_close()), daemon=True).start()
        outside = board.Outside(port)
        self.assertTrue(outside.stop_board())
        self.assertFalse(board.running(port))
        self.assertFalse(outside.stop_board())
        left = [True, True]
        with unittest.mock.patch.object(outside, "has_task", lambda: left.pop()), unittest.mock.patch.object(board, "powershell", lambda script: True):
            self.assertRaises(OSError, outside.drop_task)

    @unittest.skipUnless(board.WIN, "the installed program is for Windows")
    def test_commands_find_the_python_of_the_program(self):
        program = self.home / "Мои программы (x)" / "App"
        for name in ("bin", "board", "skills"):
            shutil.copytree(ROOT / name, program / "service" / name, ignore=shutil.ignore_patterns("__pycache__"))
        new, link = self.local / "busy-eyebright", self.home / ".claude" / "skills" / "board"
        new.mkdir(parents=True)
        (new / "board.jsonl").write_text("")
        link.parent.mkdir(parents=True)
        venv.create(self.home / "venv")
        (program / "python").mkdir()
        for file in ("Scripts/python.exe", "pyvenv.cfg"):
            shutil.copy(self.home / "venv" / file, program / "python")
        for a, b in ((new / "python", program / "python"), (link, program / "service" / "skills" / "board")):
            moving.make_link(a, b)
            self.addCleanup(moving.drop_link, a)
        env = {**os.environ, "PATH": os.path.join(os.environ["SystemRoot"], "System32"), "PYTHONDONTWRITEBYTECODE": "1"}
        run = lambda *args: subprocess.run(args, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
        for name in ("busy-eyebright.cmd", "claude-board.cmd"):
            self.assertIn("--autostart", run(str(program / "service" / "bin" / name), "--help").stdout.decode("utf-8", "replace"))
        done = run(str(link / "mark.cmd"), "later", "--title", "Дело «раз»")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual([x["title"] for x in mark.read(new / "board.jsonl").values()], ["Дело «раз»"])
        self.assertEqual(run(str(link / "mark.cmd"), "close", "nothing").returncode, 2)

    @unittest.skipUnless(os.name == "posix", "the wrapper of Linux")
    def test_mark_of_linux(self):
        done = subprocess.run(["sh", str(ROOT / "skills" / "board" / "mark.sh"), "later", "--title", "Дело «раз»"], stdout=subprocess.PIPE, timeout=60)
        self.assertEqual((done.returncode, [x["title"] for x in mark.read(mark.store(self.home)).values()]), (0, ["Дело «раз»"]))

    # Answers from the board

    KEY = "0a1b2c3d-0000-4000-8000-000000000001"

    def said(self, key, text):
        """The chat has got the words of the person."""
        self.chat(key, (0, "user", text))

    def running(self, key, status="idle", **more):
        (self.home / ".claude" / "sessions" / f"{key}.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": key, "status": status, "kind": "bg", "jobId": key[:8], **more}))

    def quick(self):
        """Waiting costs nothing."""
        clock = [time.time()]
        fake = types.SimpleNamespace(time=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + max(s, 0.01)))
        for what in (unittest.mock.patch.object(sending, "time", fake), unittest.mock.patch.object(sending, "WIN", True), unittest.mock.patch.object(board, "alive_windows", lambda pid: True)):
            what.start()
            self.addCleanup(what.stop)

    def reply(self, session, text="да", files=(), key=None):
        return self.board.sender.reply({"session": session, "text": text, "files": list(files), "key": key or os.urandom(8).hex()})["state"]

    def refused(self, *given, **more):
        with self.assertRaises(texts.Refusal) as told:
            self.reply(*given, **more)
        return told.exception.key.replace("board.", "")

    def file(self, name, body):
        left = [body]

        def read(n):
            piece, left[0] = left[0][:n], left[0][n:]
            return piece
        return self.board.sender.files.put(name, read, len(body))

    def console(self, screens, typed, key=None, deaf=0):
        """A made-up window of Claude Code: screens(text) gives what is shown when the text stands in its line."""
        case = self

        class Console:
            def __init__(self, args, env, cwd=None):
                self.text, self.deaf = "", deaf
                typed.append(args)

            def type(self, keys):
                if keys != "\r":
                    self.text += keys.replace(sending.BEGIN, "").replace(sending.END, "")
                elif self.deaf:
                    self.deaf -= 1
                else:
                    typed.append(self.text)
                    if key:
                        case.said(key, self.text)
                    self.text = ""

            def screen(self):
                return sending.picture(screens(self.text))

            def close(self):
                typed.append("closed")
        self.board.sender.console, self.board.sender.programs = Console, lambda: "claude attach 99999999"

    @staticmethod
    def line_of(text, hint=""):
        return "\x1b[2J\x1b[H● готово\r\n" + "─" * 30 + " чат ─\r\n❯\xa0" + text.replace("\n", "\r\n  ") + hint + "\x1b[K\r\n" + "─" * 40 + "\r\n  auto mode on"

    def test_reply_to_a_closed_chat(self):
        self.quick()
        self.chat(self.KEY, (9, "user", "делай"), (8, "agent", "Выпустить?"), cwd=str(self.home))
        ran, answer = [], [f"backgrounded · {self.KEY[:8]} · чат", "note: woke session"]

        def run(args, input=b"", **options):
            ran.append(args)
            if "--resume" in args:
                self.said(args[-1], input.decode())
            return subprocess.CompletedProcess(args, 0, answer[0].encode(), answer[1].encode())
        self.board.run = run
        self.assertEqual(self.cards()[self.KEY]["reply"], {"how": "closed"})
        nasty = 'да & "%PATH%" `x` $HOME\r\nвторая \x1b[201~\x07строка'
        self.assertEqual(self.reply(self.KEY, nasty), "came")
        self.assertEqual(ran, [["claude", "--bg", "--resume", self.KEY]])           # not a word of the person, and no other flag: it would make a copy
        for text in ("/cost", "!dir", "\u2060 /cost", "  !dir"):
            self.assertEqual(self.reply(self.KEY, text), "came")
        self.assertEqual([i["what"] for i in self.board.feed(self.KEY)["items"] if i["kind"] == "me"][1:],
                         ['да & "%PATH%" `x` $HOME\nвторая [201~строка', "/cost", "!dir", "/cost", "!dir"])
        log = (self.home / ".claude" / "projects" / "p" / f"{self.KEY}.jsonl").read_text(encoding="utf-8")
        self.assertEqual((log.count('". /cost"'), log.count('" !dir"')), (2, 2))
        # Nothing in the log: nobody knows, and nothing is sent again.
        said, self.said, ran[:] = self.said, lambda *_: None, []
        key = "a" * 16
        self.assertEqual([self.reply(self.KEY, "ещё", key=key), self.reply(self.KEY, "ещё", key=key), len(ran)], ["unknown", "unknown", 1])
        # A copy of the chat is taken away, and only it.
        answer[:], ran[:] = ["backgrounded · 99999999 · чат", "note: started a copy"], []
        self.board.wait = lambda place, job: "99999999-0000-4000-8000-000000000001"
        self.assertEqual(self.refused(self.KEY), "copied")
        self.assertEqual([a[1:] for a in ran[1:]], [["stop", "99999999"], ["rm", "99999999"]])
        self.board.run = lambda args, **o: subprocess.CompletedProcess(args, 1, b"", b"no such session")
        self.assertEqual(self.refused(self.KEY), "not_sent")
        self.assertEqual(self.refused(self.KEY, "я" * (sending.LONGEST + 1)), "long_reply")
        self.assertRaises(ValueError, self.reply, self.KEY, " \n")
        self.assertEqual(self.refused("0a1b2c3d-0000-4000-8000-000000000999"), "no_chat")
        self.said = said

    def test_reply_to_a_chat_in_the_background(self):
        self.quick()
        self.chat(self.KEY, (9, "user", "делай"), (8, "agent", "Выпустить?"))
        self.running(self.KEY)
        self.assertEqual(self.cards()[self.KEY]["reply"], {"how": "wait"})
        typed = []
        self.console(self.line_of, typed, self.KEY)
        self.assertEqual(self.reply(self.KEY, "да\n\tи нет \\"), "came")
        self.assertEqual(typed, [["claude", "attach", self.KEY[:8]], "да\n\tи нет \\ ", "closed"])
        self.console(self.line_of, typed, self.KEY, deaf=1)         # the first Enter went to a hint
        typed.clear()
        self.assertEqual((self.reply(self.KEY, "@файл"), typed[1:]), ("came", ["@файл", "closed"]))
        self.console(self.line_of, typed)
        self.assertEqual(self.reply(self.KEY, "без следа"), "unknown")
        # Of a long text only the end is seen, and the sign of the line is gone. One left there the last time is only sent on.
        def tall(text):
            rows = text.split("\n")
            return self.line_of(text) if len(rows) < 6 else "\x1b[2J\x1b[H● готово\r\n─── ↑ 7 more ───── чат ─\r\n" + "\r\n".join("  " + r for r in rows[-5:]) + "\r\n" + "─" * 40 + "\r\n  auto mode on"
        long = "\n".join(f"строка номер {n}" for n in range(12))
        self.console(tall, typed, self.KEY)
        typed.clear()
        self.assertEqual((self.reply(self.KEY, long), typed[1:]), ("came", [long, "closed"]))
        self.console(lambda text: tall(long + text), typed)
        typed.clear()
        self.assertEqual((self.reply(self.KEY, long), set(typed[1:])), ("unknown", {"", "closed"}))       # nothing is typed over it
        self.assertEqual(self.refused(self.KEY, "другое"), "has_draft")
        # A pale hint is not a draft, a draft of the person is not touched.
        self.console(lambda text: self.line_of(text, "" if text else "\x1b[2mпопробуйте это\x1b[22m"), typed, self.KEY)
        self.assertEqual(self.reply(self.KEY, "да"), "came")
        for screens, why in ((lambda text: self.line_of("черновик" + text), "has_draft"), (lambda text: "Do you want to proceed?\r\n❯ 1. Yes", "not_ready"),
                             (lambda text: self.line_of("") if not text else "❯ 1. Yes", "left_typed")):
            typed.clear()
            self.console(screens, typed, self.KEY)
            self.assertEqual((self.refused(self.KEY, "ответ"), typed[1:]), (why, ["closed"]))
        # The chat asks for a permission while the board is typing: Enter would mean yes.
        self.console(lambda text: (text and self.running(self.KEY, "waiting", waitingFor="permission prompt"), self.line_of(text))[1], typed, self.KEY)
        typed.clear()
        self.assertEqual((self.refused(self.KEY, "ответ"), typed[1:]), ("left_typed", ["closed"]))
        self.assertEqual(self.refused(self.KEY), "permission")
        self.running(self.KEY)
        self.board.sender.programs = lambda: f'"C:\\claude.exe" "attach" "{self.KEY[:8]}"'
        self.assertEqual(self.refused(self.KEY), "has_window")
        self.assertEqual(self.refused(self.KEY, "я" * (sending.TYPED + 1)), "long_reply")
        self.live(self.KEY, "idle")
        self.assertEqual(self.refused(self.KEY), "already_open")

    def test_reply_to_a_question(self):
        self.quick()
        ask = {"name": "AskUserQuestion", "input": {"questions": [{"question": "Какой цвет?"}]}}
        self.chat(self.KEY, (9, "user", "делай"), (8, "tool", ask))
        self.running(self.KEY, "waiting", waitingFor="input needed")
        self.assertEqual(self.cards()[self.KEY]["reply"], {"how": "wait"})

        def screens(text, keys="", row="Type something else"):
            return f"  Какой цвет?\r\n    1. Красный\r\n  ❯ 2. {text or row}\r\n  ↑/↓ to navigate · {keys}enter to {'submit' if text else 'select'} · esc to cancel"
        typed = []
        self.console(screens, typed, self.KEY)
        self.assertEqual((self.reply(self.KEY, "зелёный"), typed[1:]), ("came", ["зелёный", "closed"]))
        self.running(self.KEY, "waiting", waitingFor="input needed")
        self.console(lambda text: screens(text, "←/→ to switch · "), typed)
        self.assertEqual(self.refused(self.KEY), "many_questions")
        ask["input"]["questions"][0]["multiSelect"] = True
        self.chat(self.KEY, (7, "tool", ask))
        self.assertEqual(self.cards()[self.KEY]["reply"]["how"], "no")

    def test_one_answer_at_a_time(self):
        self.chat(self.KEY, (9, "user", "делай"), (8, "agent", "Выпустить?"))
        self.board.refresh()
        go, sent = threading.Event(), []
        self.board.sender.send = lambda letter, session, text, files: (sent.append(text), go.wait(5), "came")[2]
        states = []
        presses = [threading.Thread(target=lambda: states.append(self.reply(self.KEY, "раз", key="k" * 16))) for _ in range(2)]
        for press in presses:
            press.start()
        while not sent:
            time.sleep(0.01)
        self.assertEqual(self.refused(self.KEY, "два"), "is_sending")
        go.set()
        for press in presses:
            press.join()
        self.assertEqual((sent, states), (["раз"], ["came", "came"]))
        self.board.sender.send = lambda *_: (_ for _ in ()).throw(OSError("нет"))
        self.assertEqual([self.refused(self.KEY, key="m" * 16) for _ in range(2)], ["not_sent"] * 2)
        for wrong in ({"key": "x"}, {"files": ["../../a"], "key": "x" * 8}, {"text": 5, "key": "x" * 8}):
            self.assertRaises(ValueError, self.board.sender.reply, {"session": self.KEY, "text": "а", **wrong})

    def test_files_of_an_answer(self):
        files = self.board.sender.files
        self.assertEqual([sending.tidy(n) for n in ("..\\..\\a b.txt", 'x"\n`$%.png', "con.txt", "...", "я" * 200 + ".pdf", "a\u202egnp.exe")],
                         ["a b.txt", "x_____.png", "_con.txt", "file", "я" * 80 + ".pdf", "a_gnp.exe"])
        kinds = {"a.png": b"\x89PNG\r\n\x1a\n\0", "a.pdf": b"%PDF-1.4 \0", "a.txt": "да\n".encode(), "a.docx": b"PK\3\4\0", "a.zip": b"PK\3\4\0", "a.exe": b"MZ\0\1"}
        keys = {name: self.file(name, body) for name, body in kinds.items()}
        self.assertEqual({n: sending.kind(files.get(k)) for n, k in keys.items()}, {"a.png": "picture", "a.pdf": "pdf", "a.txt": "text", "a.docx": "office", "a.zip": None, "a.exe": None})
        for wrong in ("../x", "", None, "A" * 32):
            self.assertRaises(ValueError, files.get, wrong)
        self.assertRaises(texts.Refusal, files.get, "0" * 32)
        self.assertRaises(texts.Refusal, files.put, "a", None, sending.FILE + 1)
        self.assertRaises(ValueError, files.put, "a", lambda n: b"", 5)
        self.quick()
        self.chat(self.KEY, (9, "user", "делай"), (8, "agent", "Выпустить?"), cwd=str(self.home))
        self.board.refresh()
        self.board.run = lambda args, input=b"", **o: (self.said(self.KEY, input.decode()), subprocess.CompletedProcess(args, 0, f"backgrounded · {self.KEY[:8]}".encode(), b""))[1]
        self.assertEqual(self.reply(self.KEY, "вот", [keys["a.png"], keys["a.txt"]]), "came")
        self.assertEqual(self.reply(self.KEY, "", [keys["a.pdf"]]), "came")
        self.assertEqual([(i["what"], i.get("files")) for i in self.board.feed(self.KEY)["items"] if i["kind"] == "me"][1:], [("вот", ["a.png", "a.txt"]), ("", ["a.pdf"])])
        self.assertIn(f'@\\"{files.get(keys["a.pdf"]).as_posix()}\\"', (self.home / ".claude" / "projects" / "p" / f"{self.KEY}.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(self.refused(self.KEY, "вот", [keys["a.exe"]]), "file_kind")
        files.sweep(time.time() + 2 * sending.UNSENT)
        self.assertEqual({n for n, k in keys.items() if (files.folder / k).exists()}, {"a.png", "a.txt", "a.pdf"})
        files.sweep(time.time() + 2 * sending.SENT)
        self.assertEqual(list(files.folder.iterdir()), [])

    def test_files_of_a_new_chat(self):
        full, given = self.project()
        files = self.board.sender.files
        picture, words, program = self.file("снимок.png", b"\x89PNG\r\n\x1a\n\0"), self.file("a.txt", b"x"), self.file("a.exe", b"MZ\0\1")
        where = lambda key: files.get(key).as_posix()
        listed = lambda *keys: [{"id": k, "name": files.get(k).name, "type": "", "size": 1} for k in keys]
        self.assertEqual(self.refusal(self.board.start, {**given, "files": listed(program)}), "board.file_kind")
        self.assertEqual(self.refusal(self.board.start, {**given, "files": [{"id": "0" * 32}]}), "board.file_gone")
        for wrong in ("x", ["x"], [{"id": 5}], [{"id": "../x"}], listed(words) * (sending.FILES + 1)):
            self.assertRaises(ValueError, self.board.start, {**given, "files": wrong})
        self.assertEqual(self.calls, [])
        self.board.start({**given, "files": listed(picture, words), "hold": True})
        self.assertEqual(self.calls[0][1]["input"].decode(), f'{given["text"]}\n@"{where(picture)}"\n@"{where(words)}"\n\n' + texts.say("board.hold"))
        self.assertEqual(next(c["title"] for c in self.board.data["cards"] if c.get("session") == full).split("\n")[0][:len(given["text"])], given["text"])
        self.assertNotIn("attached", next(c["title"] for c in self.board.data["cards"] if c.get("session") == full))
        self.calls.clear()
        self.board.start({**given, "key": "press-0002", "text": "", "files": listed(picture)})      # a picture alone is a task too
        self.assertEqual(self.calls[0][1]["input"].decode(), f'@"{where(picture)}"')
        self.assertEqual(next(c["title"] for c in self.board.data["cards"] if c.get("session") == full), "снимок.png")
        files.sweep(time.time() + 2 * sending.UNSENT)
        self.assertEqual({p.name for p in files.folder.iterdir() if p.is_dir()}, {picture, words})

    def test_files_wait_with_a_planned_task(self):
        _, given = self.project()
        picture, other = self.file("a.png", b"\x89PNG\r\n\x1a\n\0"), self.file("b.exe", b"MZ\0\1")
        about = [{"id": picture, "name": "a.png", "type": "image/png", "size": 9}]
        self.assertEqual(self.refusal(lambda: self.planned(given, files=[{"id": other}])), "board.file_kind")
        task, = self.planned(given, text="", files=about)
        self.assertEqual((task["title"], task["files"]), ("a.png", about))
        self.again()
        self.board.sender.files.sweep(time.time() + 2 * sending.UNSENT)
        self.assertEqual([p.name for p in self.board.sender.files.folder.iterdir()], [picture])       # the other one nobody needs
        self.board.run_planned({"id": "plan-0001"})
        self.assertEqual(self.calls[0][1]["input"].decode(), f'@"{self.board.sender.files.get(picture).as_posix()}"')

    def test_others_get_files_too(self):
        _, given = self.project()
        node, script, agy = self.installed()
        self.board.run = lambda args, **o: subprocess.CompletedProcess(args, 0, b"", b"")
        picture, words = self.file("a.png", b"\x89PNG\r\n\x1a\n\0"), self.file("a.txt", b"x")
        paths = [str(self.board.sender.files.get(k)) for k in (picture, words)]
        task = given["text"] + "".join(f'\n"{p}"' for p in paths)
        with unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board, "alive_windows", lambda pid: True):
            for agent in ("codex", "antigravity"):
                self.board.start({**given, "key": "press-" + agent, "agent": agent, "files": [{"id": picture}, {"id": words}]})
        self.assertEqual([self.ran(*w) for w in self.windows], [subprocess.list2cmdline(line) for line in ([node, script, "--image=" + paths[0], "--", task], [agy, "--prompt-interactive", task])])

    @unittest.skipIf(board.WIN, "a shell of Linux")
    def test_pictures_for_codex_in_a_linux(self):
        program = self.home / "codex"
        program.write_text('#!/bin/bash\n[ "$1" = --help ] && exit\nprintf "%s|" "$@"\n')
        program.chmod(0o755)
        for pictures, said in (("/a b.png\n/c.png", "--image=/a b.png|--image=/c.png|--|two\nlines|"), (None, "--|two\nlines|")):
            env = {**os.environ, "PATH": f"{self.home}:{os.environ['PATH']}", starting.TASK: "two\nlines", **({starting.PICTURES: pictures} if pictures else {})}
            self.assertEqual(subprocess.run(["bash", "-c", starting.linux_script("codex")], env=env, capture_output=True, timeout=20).stdout.decode(), said)

    def test_files_come_through_the_same_door(self):
        self.board.refresh()
        server = board.Server(("127.0.0.1", 0), None)
        port = server.server_address[1]
        server.RequestHandlerClass = board.handler(self.board, port)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        def ask(body, kind="application/octet-stream", path="/api/attach?name=%D1%8F.txt", **headers):
            try:
                with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}", body, {"Content-Type": kind, **headers}), timeout=20) as answer:
                    return answer.status, json.load(answer)
            except urllib.error.HTTPError as error:
                with error:
                    return error.code, json.load(error)
        big = os.urandom(3 * board.LONGEST)         # more than any other request may bring
        code, told = ask(big)
        self.assertEqual((code, sorted(told), self.board.sender.files.get(told["file"]).name), (200, ["file", "ok"], "я.txt"))
        self.assertEqual(self.board.sender.files.get(told["file"]).read_bytes(), big)
        shown = f"http://127.0.0.1:{port}/api/attached?file="
        with urllib.request.urlopen(shown + told["file"], timeout=20) as answer:
            self.assertEqual((answer.headers["Content-Type"], answer.read()), ("application/octet-stream", big))
        for wrong in ("0" * 32, "../board.jsonl"):
            with self.assertRaises(urllib.error.HTTPError) as said:
                urllib.request.urlopen(shown + wrong, timeout=20)
            said.exception.close()
            self.assertEqual(said.exception.code, 404)
        self.assertEqual(ask(b"x", Origin="https://evil.example")[0], 403)
        self.assertEqual(ask(b"x", Host="evil.example")[0], 403)
        self.assertEqual(ask(b"x", "text/plain")[0], 400)
        self.assertEqual(ask(b"")[1]["code"], "board.file_empty")
        self.assertEqual(ask(b"x" * (sending.FILE + 1))[1]["code"], "board.file_big")
        self.assertEqual(len(list(self.board.sender.files.folder.iterdir())), 1)
        given = json.dumps({"session": self.KEY, "text": "да", "key": "k" * 16}).encode()
        self.assertEqual(ask(given, "application/json", "/api/reply?lang=en")[1]["error"], texts.say("board.no_chat", "en"))
        self.assertEqual(ask(given, "application/json", "/api/reply", Origin="https://evil.example")[0], 403)
        self.board.sender.reply = lambda given: {"state": "queued"}
        self.assertEqual(ask(given, "application/json", "/api/reply"), (200, {"ok": True, "state": "queued"}))

    def programs_of_others(self, exits=None, says=b""):
        """Codex and Antigravity are here; what they are started with is kept."""
        folder, started = self.home / "npm", []
        (folder / "node_modules" / "@openai" / "codex" / "bin").mkdir(parents=True)
        for name in ("codex.cmd", "node.exe", "node_modules/@openai/codex/bin/codex.js"):
            (folder / name).write_text("")
        self.board.program = lambda name: str(folder / {"codex": "codex.cmd", "agy": "agy.exe"}.get(name, name))
        self.board.run = lambda args, **o: subprocess.CompletedProcess(args, 0, b"", b"")

        def popen(args, stdin=None, stdout=None, **options):
            given = stdin.read()
            started.append((args[1:], given.decode()))
            stdout.write(says)
            self.taken(given.decode())
            return types.SimpleNamespace(pid=os.getpid(), poll=lambda: exits)
        self.board.popen = popen
        return started

    def test_reply_to_codex(self):
        self.quick()
        key = self.codex(1, (9, "user", "делай"), (8, "end", "Выпустить?"), cwd=str(self.home))
        started, asked, waiting = self.programs_of_others(), [], []
        self.taken = lambda text: self.codex(1, (0, "user", text), cwd=str(self.home))

        class Server:
            def __init__(self, *_):
                pass

            def ask(self, method, **given):
                asked.append((method, given))
                if method == "thread/queue/add" and self.keeps:
                    waiting.append({"clientUserMessageId": given["clientUserMessageId"]})
                return {"data": waiting}

            def close(self):
                asked.append("closed")
        Server.keeps = True
        with unittest.mock.patch.object(sending, "Server", Server):
            self.board.refresh()
            self.assertEqual(self.board.data["cards"][0]["reply"], {"how": "closed"})
            picture = self.file("a.png", b"\x89PNG\r\n\x1a\n\0")
            path = str(self.board.sender.files.get(picture))
            self.assertEqual(self.reply(key, "-да", [picture]), "came")
            self.assertEqual(started, [([str(self.home / "npm" / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"), "exec", "resume", "--skip-git-repo-check",
                                         f"--image={path}", key, "-"], f'-да\n"{path}"')])
            self.board.refresh()
            self.assertEqual(self.board.data["cards"][0]["reply"]["why"], texts.say("board.still_answers"))         # the program is still there
            self.assertTrue(self.board.data["cards"][0]["windowless"])
            self.assertEqual(self.refused(key), "still_answers")
            self.board.sender.running.clear()
            # The program finds that somebody has the chat open: the message goes to the queue.
            self.board.sender.follow = lambda *a: (None, "thread already has an active writer")
            asked.clear()
            self.assertEqual(self.reply(key, "да"), "queued")
            self.assertEqual([a if isinstance(a, str) else a[0] for a in asked], ["thread/queue/list", "thread/queue/add", "thread/queue/list", "closed"])
            self.assertEqual(self.refused(key), "has_queue")
            waiting.clear()
            self.board.sender.follow = lambda *a: (None, "limit")
            self.assertEqual(self.refused(key), "not_sent")
            with unittest.mock.patch.object(board.Place, "codex_open", lambda self, session: True):
                self.board.refresh()
                self.assertEqual(self.board.data["cards"][0]["reply"]["how"], "busy")       # the words that came above have no answer yet
                asked.clear()
                self.assertEqual(self.reply(key, "да", [picture]), "queued")
                self.assertEqual(asked[0][1]["input"][1], {"type": "localImage", "path": path})
                waiting.clear()
                Server.keeps = False
                self.assertEqual(self.reply(key, "да"), "unknown")
        app = self.codex(2, (9, "user", "делай"), (8, "end", "Выпустить?"), entry="codex_vscode")
        self.board.refresh()
        self.assertEqual(self.refused(app), "elsewhere")

    def test_reply_to_antigravity(self):
        self.quick()
        key = self.antigravity("one", (9, "user", "делай"), (8, "say", "Выпустить?"))
        started = self.programs_of_others(exits=0)
        self.taken = lambda text: self.antigravity("one", (0, "user", json.loads(text)["message"]["content"]))
        home = unittest.mock.patch.object(os.path, "isdir", lambda path: True)
        with home:
            self.board.refresh()
            self.assertEqual(self.board.data["cards"][0]["reply"], {"how": "closed"})
            self.assertEqual(self.reply(key, "да\nи нет"), "came")
            args, given = started[0]
            self.assertEqual(args[:4], ["--conversation", key, "--model", "gemini-4-carbon-high"])
            self.assertEqual(json.loads(given), {"event": "user", "message": {"role": "user", "content": "да\nи нет"}})
            with unittest.mock.patch.object(board.Place, "antigravity_open", lambda self, session: True):
                self.assertEqual(self.refused(key), "already_open")
                self.board.refresh()
                self.assertFalse(self.board.data["cards"][0]["windowless"])         # in a terminal of somebody
                self.board.sender.running[key] = types.SimpleNamespace(poll=lambda: None)
                self.board.refresh()
                self.assertTrue(self.board.data["cards"][0]["windowless"])
                self.board.sender.running.clear()
            self.taken = lambda text: None
            self.assertEqual(self.reply(key), "unknown")
            self.board.popen = lambda args, stdin=None, stdout=None, **o: (stdout.write(b"\x1b[31mno model"), types.SimpleNamespace(poll=lambda: 1))[1]
            self.assertEqual(self.refused(key), "not_sent")

    def test_words_said_while_the_chat_worked(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Выпустить?"))
        at = datetime.fromtimestamp(self.now - 60, timezone.utc).isoformat()
        rows = [{"type": "attachment", "timestamp": at, "attachment": {"type": "queued_command", "prompt": who, "origin": {"kind": who}}} for who in ("human", "peer")]
        rows.append({"type": "user", "timestamp": at, "message": {"content": [{"type": "tool_result", "content": "x"}]}, "toolUseResult": {"answers": {"Цвет?": "зелёный"}}})
        with open(self.home / ".claude" / "projects" / "p" / "a.jsonl", "a", encoding="utf-8") as out:
            out.write("".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n" for r in rows))
        self.board.refresh()
        self.assertEqual([i["what"] for i in self.board.feed("a")["items"] if i["kind"] == "me"], ["делай", "human", "зелёный"])
        self.assertAlmostEqual(next(iter(self.board.chats.values())).user, self.now - 60, delta=1)

    @unittest.skipUnless(board.WIN, "only Windows has such consoles")
    def test_console(self):
        code = "import sys; print('привет', flush=True); print('got', repr(sys.stdin.readline()), flush=True); sys.stdin.readline()"
        console = sending.Console([sys.executable, "-X", "utf8", "-c", code], dict(os.environ), str(self.home))
        self.addCleanup(console.close)

        def shown(what):
            end = time.time() + 20
            while time.time() < end and what not in "\n".join(map(sending.words, console.screen())):
                time.sleep(0.05)
            return "\n".join(map(sending.words, console.screen()))
        self.assertIn("привет", shown("привет"))
        console.type("abc\r")
        self.assertIn("got 'abc", shown("got"))
        self.assertIn(str(sys.executable).split("\\")[-1].lower(), sending.programs().lower())


if __name__ == "__main__":
    unittest.main()
