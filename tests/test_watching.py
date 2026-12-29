"""Whether the board sees that something is wrong with a chat, on made-up logs."""
import json
import os
import shutil
import subprocess
import time
import unittest
import unittest.mock

from test_board import board, texts
from test_helpers import Made

watching = board.watching
MINUTE = 60


class Rules(unittest.TestCase):
    """The arithmetic alone: minutes ago in, the verdict out."""
    now = 1_000_000

    def judge(self, last, asked=0, commands=(), helpers=(), woke=0, printed=None):
        at = lambda ago: self.now - ago * MINUTE if ago else 0
        made = lambda all: [{"what": "make", "at": at(ago), "back": back, "file": "x"} for ago, back in all]
        found = watching.judge({"last": at(last), "asked": at(asked), "commands": made(commands), "helpers": [{"last": at(ago), "commands": made(own)} for ago, own in helpers]},
                               self.now, at(woke), lambda file: at(printed))
        return found and (found["level"], found["why"], round((self.now - found["at"]) / MINUTE))

    def test_a_long_build_is_no_trouble(self):
        self.assertIsNone(self.judge(1, commands=[(300, True)]))                # the chat itself writes
        self.assertIsNone(self.judge(12, commands=[(12, False)]))
        self.assertIsNone(self.judge(50, commands=[(50, True)]))
        self.assertIsNone(self.judge(200, commands=[(200, True)], printed=2))   # it prints
        self.assertEqual(self.judge(70, commands=[(70, True)]), ("doubt", "command", 70))
        self.assertEqual(self.judge(70, commands=[(70, True)], printed=30), ("doubt", "command", 70))
        self.assertEqual(self.judge(20, commands=[(20, False)]), ("doubt", "command", 20))
        self.assertIsNone(self.judge(70, commands=[(70, True), (30, True)]))    # one of them is still in time

    def test_helpers(self):
        self.assertIsNone(self.judge(90, helpers=[(3, [])]))
        self.assertIsNone(self.judge(90, helpers=[(90, []), (12, [])]))
        self.assertEqual(self.judge(90, helpers=[(40, []), (25, [])]), ("doubt", "helper", 25))
        self.assertIsNone(self.judge(90, helpers=[(40, [(40, True)])]))         # its command works
        self.assertEqual(self.judge(90, helpers=[(20, [(20, False)])]), ("doubt", "command", 20))

    def test_a_request_without_an_answer(self):
        self.assertIsNone(self.judge(4, asked=4))
        self.assertEqual(self.judge(7, asked=7), ("doubt", "request", 7))
        self.assertEqual(self.judge(11, asked=11), ("stuck", "request", 11))
        # The night of the task 73: the request, then the last helper, then the last command.
        self.assertIsNone(self.judge(8, asked=8, commands=[(30, True)]))
        self.assertEqual(self.judge(20, asked=20, helpers=[(18, [])]), ("stuck", "request", 20))

    def test_nothing_is_known(self):
        self.assertIsNone(self.judge(15))
        self.assertEqual(self.judge(25), ("stuck", "silent", 25))

    def test_a_sleep_of_the_computer_is_no_silence(self):
        self.assertIsNone(self.judge(500, asked=500, woke=1))
        self.assertEqual(self.judge(500, asked=500, woke=11), ("stuck", "request", 500))
        clock = watching.Clock(90)
        self.assertEqual([clock.tick(t) for t in (1000, 1030, 9000, 9030)], [0, 0, 9000, 9000])

    def test_a_chat_without_a_log(self):
        at = self.now - 90
        self.assertEqual((watching.unborn(True, at, self.now), watching.unborn(False, at, self.now)["why"], watching.unborn(True, at - 60, self.now)["why"]), (None, "no_log", "begins"))

    def test_the_mark_of_a_card(self):
        card = {"id": "s:a:1", "session": "a", "project": "p", "title": "t", "at": self.now - 40 * MINUTE}
        why = lambda left=0, **more: (watching.settled({**card, **more}, self.now, lambda card: left) or {}).get("why")
        self.assertEqual([why(col="ask"), why(col="ask", old=True), why(col="ask", at=self.now - 60), why(col="stuck"), why(col="stuck", watch={"why": "request"}), why(col="now")],
                         ["waits", None, None, "stopped", "request", None])
        self.assertEqual([why(col="ask", works=True), why(col="ask", works=True, watch={"why": "helper"})], ["waits", "helper"])
        self.assertEqual([why(3, col="ok"), why(0, col="ok"), why(None, col="ok"), why(3, col="ok", at=self.now - 30), why(3, col="later")], ["git", None, None, None, None])


class Watching(Made):
    def watch(self, key):
        card = self.card(key)
        return card["col"], (card["watch"] or {}).get("level"), (card["watch"] or {}).get("why")

    def test_a_long_build(self):
        self.log("a", (90, "user", "делай"), (89, "tool", ("t", "Bash", {"command": "make", "description": "Собрать"})), (88, "result", ("t", {"backgroundTaskId": "b", "backgroundOutputPath": str(self.home / "out")})),
                 (87, "agent", "Жду сборку."))
        self.live("a", "busy")
        self.assertEqual(self.watch("a"), ("now", "doubt", "command"))          # it stays in its column
        self.assertEqual(self.card("a")["watch"]["what"], "Собрать")
        (self.home / "out").write_text("ok")
        self.assertEqual(self.watch("a"), ("now", None, None))                  # it prints
        os.utime(self.home / "out", (self.now - 3000,) * 2)
        self.assertEqual(self.watch("a"), ("now", "doubt", "command"))
        self.log("a", (0.1, "told", ("b", "completed")), (0.1, "agent", "Собрано."))
        self.assertEqual(self.watch("a"), ("now", None, None))                  # the chat writes again

    def test_a_silent_helper(self):
        self.log("a", (90, "user", "делай"), (89, "agent", "Жду помощника."))
        self.log("a", (89, "user", "Считай"), (3, "agent", "Считаю."), helper="one")
        self.meta("a", "one")
        self.live("a", "busy")
        self.assertEqual(self.watch("a"), ("now", None, None))          # the chat is silent for an hour and a half, and works
        self.log("b", (90, "user", "делай"), (89, "agent", "Жду помощника."))
        self.log("b", (89, "user", "Считай"), (30, "agent", "Считаю."), helper="one")
        self.meta("b", "one")
        self.live("b", "busy")
        self.assertEqual(self.watch("b"), ("now", "doubt", "helper"))
        self.meta("b", "one", stoppedByUser=True)
        self.assertEqual(self.watch("b"), ("stuck", "stuck", "silent"))         # an interrupted helper is not waited for

    def test_a_request_without_an_answer(self):
        self.log("a", (30, "user", "делай"), (29.9, "request", ""))
        self.live("a", "busy")
        self.assertEqual(self.watch("a"), ("stuck", "stuck", "request"))
        self.assertFalse(self.card("a")["note"])        # one reason and not two
        self.log("a", (0.1, "agent", "Делаю."))
        self.assertEqual(self.watch("a"), ("now", None, None))
        self.live("a", "waiting")
        self.assertEqual(self.watch("a")[0], "ask")

    def test_the_night_of_the_board(self):
        self.board.refresh()
        self.assertIsNone(self.board.night.power)           # only the program itself may turn a computer off
        self.assertRaises(texts.Refusal, self.board.look_after, {"what": "start"})
        self.log("a", (90, "user", "делай"), (2, "tool", ("t", "Bash", {"command": "make", "description": "Собрать"})), (1, "result", ("t", {"backgroundTaskId": "b", "backgroundOutputPath": str(self.home / "out")})), (0.5, "agent", "Жду сборку."))
        self.live("a", "busy")
        self.board.refresh()
        self.assertFalse(self.board.is_idle(self.card("a")["session"]))
        self.board.look_after({"what": "start", "restart": True, "off": True})
        self.assertEqual([(c["stage"], self.board.data["night"]["off"]) for c in self.board.data["night"]["chats"]], [("works", False)])
        self.log("a", (0.1, "told", ("b", "completed")), (0.1, "agent", "Собрано."))
        self.board.refresh()
        self.assertTrue(self.board.is_idle(self.card("a")["session"]))
        self.board.night.now.update(count=time.time(), chats={})
        with unittest.mock.patch.object(self.board.night, "step"):
            self.assertEqual([n["why"] for n in self.board.state()["troubles"]], ["night"])
            self.board.told_of.add([self.board.state()["troubles"][0]["id"]], time.time())
            self.assertNotIn("troubles", self.board.state())
        self.board.look_after({"what": "stop"})
        self.assertEqual((self.board.data["night"]["on"], self.board.data["night"]["why"]), (False, "person"))
        self.assertRaises(ValueError, self.board.look_after, {"what": "sleep"})

    def test_a_question_on_the_board_does_not_hide_the_work(self):
        self.log("a", (90, "user", "делай"), (89, "tool", ("t", "Bash", {"command": "make", "description": "Собрать"})), (88, "result", ("t", {"backgroundTaskId": "b", "backgroundOutputPath": str(self.home / "out")})), (87, "agent", "Жду сборку."))
        self.live("a", "busy")
        session = self.card("a")["session"]
        self.board.record([{"id": "mark1", "col": "ask", "title": "Цвет", "q": ["Какой цвет?"], "session": session, "at": self.now - 80 * MINUTE}])
        self.assertEqual((self.watch("a"), self.card("a")["works"]), (("ask", "doubt", "command"), True))
        self.assertAlmostEqual(self.board.last_sign(session), self.now - 87 * MINUTE, delta=5)
        (self.home / "out").write_text("ok")
        os.utime(self.home / "out", (self.now - 60,) * 2)
        self.assertEqual((self.watch("a"), self.card("a")["works"]), (("ask", "note", "waits"), True))
        self.assertAlmostEqual(self.board.last_sign(session), self.now - 60, delta=5)         # the command prints
        self.log("a", (85, "user", "Считай"), (0.5, "agent", "Считаю."), helper="one")
        self.meta("a", "one")
        self.card("a")
        self.assertAlmostEqual(self.board.last_sign(session), self.now - 30, delta=5)         # its helper writes
        self.assertEqual(self.board.last_sign("nobody"), 0)

    def test_a_hung_chat_is_gone_before_it_goes_on(self):
        order, live = [], [True, True, False]
        with unittest.mock.patch.object(self.board, "stop", lambda session: order.append("stop")), unittest.mock.patch.object(self.board, "find", lambda session: (None, None, order.append("look") or live.pop(0), None)), \
                unittest.mock.patch.object(board.time, "sleep"), unittest.mock.patch.object(self.board.sender, "reply", lambda given: order.append(given["text"]) or {"state": "came"}):
            self.board.carry_on("abcdefgh-1", True)
        self.assertEqual(order, ["stop", "look", "look", "look", texts.say("board.night_go")])
        with unittest.mock.patch.object(self.board.sender, "reply", return_value={"state": "unknown"}):
            self.assertRaises(texts.Refusal, self.board.carry_on, "abcdefgh-1", False)

    def test_codex(self):
        call = (28, "item", {"type": "function_call", "name": "shell", "arguments": '{"command":["bash","-lc","make all"]}', "call_id": "c1"})
        key = self.codex(1, (30, "user", "делай"), call)
        with unittest.mock.patch.object(board.Place, "codex_open", lambda *_: True):
            self.assertEqual(self.watch(key), ("now", "doubt", "command"))
            self.codex(1, (12, "item", {"type": "function_call_output", "call_id": "c1", "output": "x"}))
            self.assertEqual(self.watch(key), ("stuck", "stuck", "request"))

    def test_one_trouble_is_told_once(self):
        self.log("old", (300, "user", "делай"), (200, "agent", "Выпустить?"))
        self.board.refresh()
        self.assertNotIn("troubles", self.board.state())            # what was wrong before the very first start is no news
        self.log("a", (8, "user", "делай"), (7.9, "request", ""))
        self.live("a", "busy")
        self.assertEqual(self.watch("a"), ("now", "doubt", "request"))
        news = self.board.state()["troubles"]
        self.assertEqual([(n["why"], n["project"]) for n in news], [("request", "garden")])
        self.assertEqual(self.board.state()["troubles"], news)      # until it is said that the person has been told
        self.board.told_of.add([n["id"] for n in news], time.time())
        with unittest.mock.patch.object(watching, "ANSWER", 6 * MINUTE):
            self.assertEqual(self.watch("a"), ("stuck", "stuck", "request"))        # the same request: the same trouble
            self.assertNotIn("troubles", self.board.state())
        again = self.restarted()
        again.refresh()
        self.assertNotIn("troubles", again.state())
        self.log("a", (0.2, "agent", "Выпустить?"))
        self.live("a", "idle")
        self.board.refresh()
        self.assertNotIn("troubles", self.board.state())
        with unittest.mock.patch.object(watching, "WAITS", 5):
            self.board.refresh()
            self.assertEqual([n["why"] for n in self.board.state()["troubles"]], ["waits"])     # another trouble of the same chat

    def test_a_chat_begins_until_its_agent_says_a_word(self):
        def begins():
            self.board.refresh()
            return next((c["col"], c["begins"]) for c in self.board.data["cards"] if c.get("session") == "a")
        self.log("a", (0.1, "user", "Полей помидоры"))
        self.live("a", "busy")
        self.assertEqual(begins(), ("now", True))
        self.log("a", (0.1, "user", "Полей помидоры"), (0, "agent", "Иду"))
        self.assertEqual(begins(), ("now", False))

    def test_a_chat_that_never_begins(self):
        def begun(key, ago):
            (self.home / ".claude" / "sessions" / f"{key}.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": key, "status": "busy", "kind": "bg", "jobId": key[:8], "startedAt": (self.now - ago) * 1000}))
        keys = ["0a1b2c3d-0000-4000-8000-00000000000" + n for n in "12"]
        begun(keys[0], 30), begun(keys[1], 1800)
        self.assertEqual([self.watch(k) for k in keys], [("now", None, None), ("now", "doubt", "begins")])
        self.log(keys[1], (0.1, "user", "делай"))
        self.assertEqual(self.watch(keys[1]), ("now", None, None))

    def test_the_board_itself(self):
        self.log("a", (8, "user", "делай"), (7, "agent", "Готово."))
        self.board.refresh()
        self.assertIsNone(self.board.stale(time.time()))
        now = self.board.data["now"]
        for ago in range(0, 240, 30):
            stale = self.board.stale(now + ago)
        self.assertEqual(stale, now)
        self.assertIsNone(self.board.stale(now + 9000))             # the computer slept: it is given time to read
        self.board.data = {**self.board.data, "now": time.time() - 600}
        self.board.asked_at = watching.Clock(60)
        told = self.board.state()["troubles"]
        self.assertEqual([n["why"] for n in told], ["board"])
        self.board.told_of.add([told[0]["id"]], time.time())
        self.assertNotIn("troubles", self.board.state())

    def test_a_doubt_keeps_the_computer_awake_only_for_hours(self):
        self.log("a", (90, "user", "делай"), (89, "tool", ("t", "Bash", {"command": "make"})))
        self.live("a", "busy")
        calls = []
        self.board.awake = lambda: calls.append(1)
        self.board.refresh()
        with unittest.mock.patch.object(watching, "AWAKE", 60):
            self.board.refresh()
        self.assertEqual(calls, [1])

    @unittest.skipUnless(shutil.which("git"), "no git")
    def test_changes_that_are_not_in_git(self):
        folder = self.home / "projects" / "garden"
        (folder / "docs").mkdir(parents=True)

        def git(*args):
            subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@example.com", "-C", str(folder), *args], check=True, capture_output=True)
        git("init")
        (folder / "a.py").write_text("1")
        (folder / "docs" / "b.md").write_text("1")
        (folder / "other.py").write_text("1")               # somebody else's
        edits = [(9, "tool", (f"t{i}", "Edit", {"file_path": str(folder / f)})) for i, f in enumerate(("a.py", "docs/b.md"))]
        self.log("a", (10, "user", "делай"), *edits, (8, "result", ("t0", {})), (8, "result", ("t1", {})), (7, "agent", "Готово."), cwd=str(folder))
        self.log("b", (10, "user", "делай"), (7, "agent", "Готово."), cwd=str(folder))        # has changed nothing
        asked, run = [], self.board.unsaved.run
        self.board.unsaved.run = lambda *a, **k: (asked.append(k["timeout"]), run(*a, **k))[1]
        self.board.unsaved.begin = lambda: None             # beside the board: here by hand
        self.assertEqual(self.watch("a"), ("ok", None, None))
        self.assertEqual(asked, [])                         # the board does not wait for git
        self.board.unsaved.work()
        self.assertEqual((self.card("a")["watch"]["why"], self.card("a")["watch"]["n"], self.card("b")["watch"]), ("git", 2, None))
        self.assertEqual(len(asked), 1)                     # however often the board is read
        self.board.told_of.add(["a|git"], time.time())
        git("add", "a.py", "docs"), git("commit", "-m", "x")
        self.card("a")
        self.board.unsaved.work()
        self.assertIsNone(self.card("a")["watch"])
        self.card("a")
        self.board.unsaved.work()
        self.assertEqual(len(asked), 2)
        self.assertNotIn("a|git", self.board.told_of.ids)   # the next time it is news

    def test_git_that_hangs_or_fails(self):
        files = [str(self.home / "x" / "a.py")]
        (self.home / "x" / ".git").mkdir(parents=True)

        def hangs(*_, **k):
            raise subprocess.TimeoutExpired("git", k["timeout"])
        for run in (hangs, lambda *_, **k: subprocess.CompletedProcess([], 128, b"", b"")):
            unsaved = watching.Unsaved(run)
            unsaved.begin = lambda: None
            self.assertIsNone(unsaved.look("a", 1, files))
            unsaved.work()
            self.assertEqual(unsaved.look("a", 1, files), 0)

    def test_every_trouble_has_words(self):
        for why in "command request helper silent no_log begins waits git".split():
            for lang in ("ru", "en"):
                self.assertTrue(texts.WORDS[lang]["watch_" + why] and texts.WORDS[lang]["todo_" + why])

    def test_at_rest_no_file_and_no_program(self):
        """Finished chats with changes and silent working ones: when nobody writes, the board opens none of their files and starts no git."""
        for n in range(40):
            self.log(f"c{n}", (30, "user", "делай"), (20, "tool", ("t", "Edit", {"file_path": str(self.home / "x" / f"{n}.py")})), (19, "result", ("t", {})), (18, "agent", "Готово."))
        (self.home / "x" / ".git").mkdir(parents=True)
        runs = []
        self.board.unsaved.run = lambda *a, **k: (runs.append(1), subprocess.CompletedProcess([], 0, b" M a\0", b""))[1]
        self.board.unsaved.begin = lambda: None
        self.board.refresh()
        self.board.unsaved.work()
        self.board.refresh()
        self.assertEqual(len(runs), 40)
        opened, real = [], open

        def counted(file, *a, **k):
            opened.append(str(file))
            return real(file, *a, **k)
        with unittest.mock.patch("builtins.open", counted):
            for _ in range(5):
                self.board.refresh()
        self.board.unsaved.work()
        self.assertEqual((len(runs), [f for f in opened if f.endswith(".jsonl") and "projects" in f]), (40, []))


if __name__ == "__main__":
    unittest.main()
