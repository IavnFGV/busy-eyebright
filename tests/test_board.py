import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
loader = importlib.machinery.SourceFileLoader("board", str(ROOT / "bin" / "claude-board"))
board = importlib.util.module_from_spec(importlib.util.spec_from_loader("board", loader))
loader.exec_module(board)
mark = board.mark


class Case(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        (self.home / ".claude" / "projects" / "p").mkdir(parents=True)
        (self.home / ".claude" / "sessions").mkdir()
        (self.home / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "u1", "emailAddress": "anna@example.com"}}))
        self.now = time.time()
        self.board = board.Board([board.Place("Windows" if board.WIN else "Linux", self.home)], self.home / "cache.json", self.home)
        self.addCleanup(lambda: self.board.ledger.close())
        self.board.marks = mark.store(self.home)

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
        self.assertEqual(sorted(c["col"] for c in self.board.data["cards"]), ["ask", "later"])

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
        self.assertEqual([a[-2:] for a, _ in started], [["--resume", closed], ["attach", "0a1b2c3d"], ["stop", "0a1b2c3d"]])
        self.assertFalse([k for _, o in started for k in o["env"] if k.startswith("CLAUDE")])

    def test_account_folder_goes_with_the_chat(self):
        extra = self.home / ".claude-accounts" / "bob@example.com"
        extra.mkdir(parents=True)
        here, linux = board.Place("Windows", self.home), board.Place("Ubuntu", self.home, "/proc")
        self.assertIsNone(here.config(here.folder_of("anna@example.com")))
        args, options = here.claude(["--resume", "x"], "D:\\p", here.config(here.folder_of("bob@example.com")), True)
        self.assertEqual((args[:2], options["cwd"], options["env"]["CLAUDE_CONFIG_DIR"]), (["cmd.exe", "/k"], "D:\\p", str(extra)))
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
        self.assertEqual((cost(2027, 1, 31), cost(2027, 2, 1), cost(2027, 1, 1, model="claude-iris-6"), prices.checked), (4, 3, 2, "2027-02-02"))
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
        path = mark.store(self.home)
        mark.write(path, {"id": "m1", "col": "ask", "at": self.now - 400, "project": "garden", "title": "Макет", "q": ["Подходит?"], "session": "a"})
        mark.write(path, {"id": "m2", "col": "later", "at": self.now - 400, "project": "garden", "title": "Потом", "session": "a"})
        cards = self.cards()
        self.assertEqual(sorted(cards), ["Макет", "Потом"])               # the mark replaces the guess
        self.assertEqual(cards["Макет"]["account"], "anna")
        self.chat("a", (2, "user", "да"), (1, "agent", "Понял."))
        self.assertEqual({k: c["col"] for k, c in self.cards().items()}, {"Потом": "later", "a": "ok"})
        self.assertTrue(self.board.move("m2", "ok"))
        self.assertEqual(self.cards()["Потом"]["col"], "ok")

    def test_cache_and_folders(self):
        self.chat("a", (9, "user", "делай"), (8, "agent", "Выпустить?"))
        self.board.refresh()
        again = board.Board(self.board.fixed, self.board.cache, self.home)
        self.addCleanup(again.ledger.close)
        self.assertEqual([c.save() for c in again.chats.values()], [c.save() for c in self.board.chats.values()])
        self.assertEqual([mark.folder(p) for p in ("D:\\projects\\live-call-wt\\daisy", "/home/a/projects/x/y", "C:\\Users\\a", "C:\\Users\\a\\.claude\\projects\\p")],
                         ["live-call", "x", "", ""])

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
        self.assertEqual(json.loads(ask("/api/board")[1])["cards"][0]["col"], "ask")
        self.assertEqual(ask("/api/board", Host="evil.example")[0], 403)
        self.assertEqual(ask("/api/move", body, Origin="https://evil.example", Content_Type="application/json")[0], 403)
        self.assertEqual(ask("/api/move", body, Content_Type="text/plain")[0], 400)
        self.assertEqual(ask("/api/move", body, Content_Type="application/json")[0], 200)
        self.assertEqual(self.board.data["cards"][0]["col"], "ok")


if __name__ == "__main__":
    unittest.main()
