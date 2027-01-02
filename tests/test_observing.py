"""Every source is read by itself: a Linux that is slow, silent or gone holds neither Windows nor the page, and never looks like the end of work. docs/observing.md"""
import contextlib
import json
import os
import shutil
import subprocess
import threading
import time
import traceback
import unittest
import unittest.mock
from datetime import datetime, timezone
from pathlib import Path

import test_board
from test_board import ROOT, board, mark, texts

observing = board.observing
WORKS, DONE = "0a1b2c3d-0000-4000-8000-000000000001", "0a1b2c3d-0000-4000-8000-000000000002"
HERE = "0a1b2c3d-0000-4000-8000-000000000003"


class Hold:
    """The disk of one folder: shut – it does not answer till it is opened, gone – nothing is found there, calls – how often it was asked."""

    def __init__(self, under):
        self.under, self.gate, self.reached, self.gone, self.calls, self.wrong = str(under), threading.Event(), threading.Event(), False, 0, []
        self.gate.set()

    def ask(self, path):
        if isinstance(path, (str, os.PathLike)) and os.fspath(path).startswith(self.under):
            self.calls += 1
            if self.gone:
                raise FileNotFoundError(2, "out of sight", str(path))
            if not self.gate.is_set() and threading.current_thread() is threading.main_thread():
                self.wrong.append("".join(traceback.format_stack(limit=8)))       # the board itself would wait here
            elif not self.gate.is_set():
                self.reached.set()
                self.gate.wait(30)

    @contextlib.contextmanager
    def on(self):
        def held(real):
            def does(path=".", *a, **k):
                self.ask(path)
                return real(path, *a, **k)
            return does
        with contextlib.ExitStack() as all:
            for where, name in ((os, "stat"), (os, "scandir"), (os, "listdir"), (test_board.io, "open"), (__import__("builtins"), "open")):
                all.enter_context(unittest.mock.patch.object(where, name, held(getattr(where, name))))
            all.callback(self.gate.set)
            yield self


class Sources(unittest.TestCase):
    setUp_, chat, live = test_board.Case.setUp, test_board.Case.chat, test_board.Case.live

    def setUp(self):
        self.setUp_()
        self.linux_root = self.home / "linux"
        self.there = self.linux_root / "home" / "a"
        for folder in (self.there / ".claude" / "projects" / "p", self.there / ".claude" / "sessions", self.linux_root / "proc" / str(os.getpid())):
            folder.mkdir(parents=True)
        self.linux = board.Place("Ubuntu", self.there, str(self.linux_root / "proc"))
        self.windows = self.board.fixed[0]
        self.board.fixed = [self.windows, self.linux]
        self.board.patience = 30            # a slow computer of the checks is no slow Linux
        self.board.awake = lambda: None
        self.offs, self.shift = [], 0.0
        self.board.night.power = self.offs.append       # never the real one
        real = time.time
        clock = unittest.mock.patch("time.time", lambda: real() + self.shift)
        clock.start()
        self.addCleanup(clock.stop)
        self.hold = Hold(self.linux_root)
        self.addCleanup(self.rest)

    def rest(self):
        self.hold.gate.set()
        for reader in self.board.readers.values():
            reader.over.wait(30)
        self.assertEqual(self.hold.wrong, [])

    def inside(self, key, *lines, status=None):
        """A chat in the Linux."""
        home, self.home = self.home, self.there
        try:
            self.chat(key, *lines, cwd="/home/a/projects/tea")
            if status:
                self.live(key, status)
        finally:
            self.home = home

    def one_works_there(self):
        self.inside(WORKS, (9, "user", "делай"), (1, "agent", "Собираю."), status="busy")
        self.inside(DONE, (9, "user", "делай"), (8, "agent", "Готово."))
        self.chat(HERE, (9, "user", "делай"), (8, "agent", "Готово."))

    def card(self, key):
        return next((c for c in self.board.data["cards"] if c.get("session") == key), None)

    def column(self, key):
        return (self.card(key) or {}).get("col")

    def quality(self, key):
        return self.board.fact(key)["quality"]

    def later(self, seconds):
        """The clock goes on, with a reading every half a minute, as on a computer that does not sleep."""
        while seconds > 0:
            self.shift += min(30, seconds)
            seconds -= 30
            self.board.refresh()

    def test_both_ways_of_reading_give_the_same_cards(self):
        """The way back must be a way back: #208 keeps the former reading for one release."""
        self.one_works_there()
        mark.write(self.home / "board.jsonl", {"id": "m1", "col": "later", "title": "Полить", "at": self.now, "project": "garden", "session": HERE})
        mark.write(mark.store(self.there), {"id": "m2", "col": "hand", "title": "Посмотреть", "at": self.now, "project": "tea", "session": DONE})
        shown = []
        for before in (False, True):
            folder = self.home / f"data-{before}"
            folder.mkdir()
            shutil.copy(self.home / "board.jsonl", folder / "board.jsonl")
            (folder / "board-seen.json").write_text(json.dumps({"from": self.now, "chats": {}}))
            if before:
                (folder / "reading-before").touch()
            made = board.Board(self.board.fixed, folder / "cache.json", folder)
            self.addCleanup(made.ledger.close)
            made.program, made.patience, made.awake = (lambda name: None), 30, (lambda: None)
            self.assertEqual(made.as_before, before)
            for _ in range(2):
                made.refresh()
            data = json.loads(json.dumps(made.data, default=str))
            data.pop("now")
            shown.append((data, {k: v for k, v in made.state().items()}))
        self.assertEqual(shown[0], shown[1])
        self.assertEqual({c["session"]: c["col"] for c in shown[0][0]["cards"]}, {WORKS: "now", DONE: "hand", HERE: "later"})
        self.assertTrue({"unseen", "failed"}.isdisjoint(shown[0][0]))

    def test_windows_goes_on_while_a_linux_is_silent(self):
        self.one_works_there()
        self.board.refresh()
        self.board.patience = .3
        with self.hold.on():
            self.hold.gate.clear()
            self.board.refresh()                    # the first one waits for a moment
            self.assertTrue(self.hold.reached.is_set())
            readers = threading.active_count()
            for n in range(5):
                self.chat(HERE, (.5 - n / 100, "user", f"ещё {n}"), (.4 - n / 100, "agent", f"Сделал {n}."))
                began = time.monotonic()
                self.board.refresh()
                self.assertLess(time.monotonic() - began, 5)
                self.assertLess(self.board.waited, .1)       # who is known to be silent is not waited for
                self.assertEqual(self.card(HERE)["note"], f"Сделал {n}.")
            self.assertEqual(threading.active_count(), readers)         # one reader, however often it is asked
            self.assertEqual((self.column(WORKS), self.quality(HERE)), ("now", "fresh"))

    def test_a_press_does_not_ask_the_disk_of_a_linux(self):
        self.one_works_there()
        self.board.refresh()
        with self.hold.on():
            self.hold.calls = 0
            self.board.show_leads()
            self.board.state()
            self.assertEqual(self.hold.calls, 0)
            self.hold.gate.clear()
            self.board.patience = 0
            self.board.refresh()
            self.assertTrue(self.hold.reached.wait(10))
            self.board.show_leads()         # in the middle of a reading
            self.assertEqual(self.column(WORKS), "now")

    def test_a_linux_out_of_the_list_has_not_finished(self):
        """It was written down as done, and the computer was turned off after 11 minutes."""
        self.gone("not in the list")

    def test_a_linux_without_folders_has_not_finished(self):
        self.gone("no folders")

    def gone(self, how):
        with self.hold.on():
            self.one_works_there()
            self.board.refresh()
            self.assertEqual((self.column(WORKS), self.quality(WORKS), self.board.fact(WORKS)["seen"]), ("now", "fresh", "works"))
            self.assertTrue(self.board.night.start(self.board.data["cards"], False, True))
            if how == "no folders":
                self.hold.gone = True
            else:
                self.board.fixed = [self.windows]
            self.later(30)
            self.assertEqual((self.quality(WORKS), self.card(WORKS)["watch"]), ("late", None))
            self.later(30 * 60)
            self.assertEqual((self.quality(WORKS), self.board.fact(WORKS)["seen"], self.quality(HERE)), ("unknown", "works", "fresh"))
            self.assertEqual((self.column(WORKS), self.card(WORKS)["watch"]["why"], self.card(WORKS)["watch"]["level"]), ("now", "unseen", "doubt"))
            self.assertEqual([x["place"] for x in self.board.data["unseen"]], ["Ubuntu"])
            self.assertEqual((self.offs, self.board.night.now["chats"][WORKS]["stage"]), ([], "doubt"))
            self.hold.gone, self.board.fixed = False, [self.windows, self.linux]
            os.remove(self.there / ".claude" / "sessions" / f"{WORKS}.json")         # now it is seen that the program has ended
            self.board.refresh()
            self.assertEqual((self.column(WORKS), self.quality(WORKS), self.board.fact(WORKS)["seen"]), ("ok", "fresh", "ended"))
            self.assertNotIn("unseen", self.board.data)

    def test_a_linux_out_of_sight_is_given_up_after_a_day(self):
        self.inside(WORKS, (9, "user", "делай"), status="busy")
        self.board.refresh()
        self.board.fixed = [self.windows]
        self.shift += observing.FORGET - 60
        self.board.refresh()
        self.assertEqual(self.column(WORKS), "now")
        self.shift += 120
        self.board.refresh()
        self.assertEqual(self.column(WORKS), "stuck")           # not done: nobody has said so

    def known(self, *keys):
        return [tuple(self.board.fact(k)[x] for x in ("seen", "quality", "at")) for k in keys]

    def test_a_sleep_makes_no_fact_newer(self):
        """A Linux was silent for a minute and a half, the computer slept for an hour, and the old words looked fresh."""
        self.one_works_there()
        self.board.refresh()
        at = self.board.fact(WORKS)["at"]
        self.board.patience = .1
        with self.hold.on():
            self.hold.gate.clear()
            self.board.refresh()
            self.later(90)
            old = [("works", "unknown", at), ("ended", "unknown", at)]
            self.assertEqual(self.known(WORKS, DONE), old)
            for _ in range(2):          # it sleeps, wakes up, and sleeps again
                self.shift += 3600
                self.assertEqual(self.known(WORKS, DONE), old)          # before the board has looked, too
                self.board.refresh()
                self.assertEqual(self.known(WORKS, DONE), old)
                self.assertEqual((self.board.data["unseen"], self.card(WORKS)["watch"]["why"], self.column(WORKS)), ([{"place": "Ubuntu", "at": at}], "unseen", "now"))
                self.assertEqual(self.quality(HERE), "fresh")
            self.hold.gate.set()
            self.board.readers["Ubuntu", str(self.there)].over.wait(30)
            self.board.take()                       # the answer to what was asked before the sleep
            self.board.join(time.time())
            self.board.show_leads()
            self.assertEqual([x[:2] for x in self.known(WORKS, DONE)], [("works", "unknown"), ("ended", "unknown")])
            self.assertGreater(self.board.fact(WORKS)["at"], at)
            self.assertLess(self.board.fact(WORKS)["at"], time.time() - 7200)
            self.assertIn("unseen", self.board.data)
            self.board.patience = 30
            self.board.refresh()                    # and the one asked after it
            self.assertEqual([x[:2] for x in self.known(WORKS, DONE)], [("works", "fresh"), ("ended", "fresh")])
            self.assertNotIn("unseen", self.board.data)
            self.assertIsNone(self.card(WORKS)["watch"])

    def test_after_a_sleep_only_the_telling_waits(self):
        """A Linux that was heard till the sleep needs a while to wake up: the person is not told of it at once, but its facts are unknown."""
        self.one_works_there()
        self.board.started -= 3600
        self.board.refresh()
        at, self.board.patience = self.board.fact(WORKS)["at"], .1
        with self.hold.on():
            self.hold.gate.clear()
            self.shift += 3600
            self.board.refresh()
            self.assertEqual(self.known(WORKS, DONE), [("works", "unknown", at), ("ended", "unknown", at)])
            self.assertEqual((self.column(WORKS), self.card(WORKS)["watch"]), ("now", None))
            self.assertNotIn("unseen", self.board.data)
            self.later(61)
            self.assertEqual(self.known(WORKS, DONE), [("works", "unknown", at), ("ended", "unknown", at)])
            self.assertEqual((self.board.data["unseen"], self.card(WORKS)["watch"]["why"]), ([{"place": "Ubuntu", "at": at}], "unseen"))

    def test_an_answer_begun_before_a_sleep_is_old(self):
        """The reading of a source that was heard till the sleep comes back after it."""
        self.one_works_there()
        self.board.refresh()
        reading = self.board.observe(self.linux, set(), self.board.turn(), False)
        self.shift += 3600
        self.assertTrue(self.board.adopt(reading))
        self.board.join(time.time())
        self.board.show_leads()
        self.assertEqual(self.known(WORKS, DONE), [("works", "unknown", reading.at), ("ended", "unknown", reading.at)])

    def test_a_sleep_does_not_shorten_the_hour_of_the_night(self):
        """By force a chat out of sight is waited for an hour, and the sleep is not that hour."""
        self.inside(WORKS, (9, "user", "делай"), (1, "agent", "Собираю."), status="busy")
        self.board.refresh()
        self.assertTrue(self.board.night.start(self.board.data["cards"], False, True, force=True))
        self.board.fixed = [self.windows]
        self.later(5 * 60)
        self.assertEqual(self.board.night.now["chats"][WORKS]["stage"], "doubt")
        self.shift += 2 * 3600
        self.later(59 * 60)
        self.assertEqual((self.offs, "calm" in self.board.night.now), ([], False))
        self.later(13 * 60)
        self.assertEqual(self.offs, [True])

    def test_an_answer_that_is_late_changes_nothing_newer(self):
        self.one_works_there()
        self.board.refresh()
        old = self.board.observe(self.linux, set(), self.board.turn(), False)
        os.remove(self.there / ".claude" / "sessions" / f"{WORKS}.json")
        self.inside(WORKS, (.5, "agent", "Всё собрал."))
        self.board.refresh()
        self.assertEqual(self.column(WORKS), "ok")
        self.assertFalse(self.board.adopt(old))
        self.board.join(time.time())
        self.board.show_leads()
        self.assertEqual((self.column(WORKS), self.card(WORKS)["note"]), ("ok", "Всё собрал."))

    def test_what_is_pressed_during_a_slow_reading_stays(self):
        """The filter of what to read has changed meanwhile: a mark was closed and another one opened, and the answer still knows the old ones."""
        store = mark.store(self.there)
        mark.write(store, {"id": "m1", "col": "later", "title": "Полить", "at": self.now, "project": "tea"})
        old = "0a1b2c3d-0000-4000-8000-000000000009"
        self.inside(old, (20 * 1440, "user", "давно"), (20 * 1440 - 1, "agent", "Готово."))
        path = self.there / ".claude" / "projects" / "p" / f"{old}.jsonl"
        os.utime(path, (self.now - 20 * 86400,) * 2)
        self.one_works_there()
        self.board.refresh()
        self.assertIsNone(self.card(old))
        reading = self.board.observe(self.linux, self.board.held(), self.board.turn(), False)
        time.sleep(.02)
        self.board.record([{"id": "m1", "col": "ok", "at": time.time()}])
        mark.write(store, {"id": "m3", "col": "ask", "title": "Старое", "at": time.time(), "project": "tea", "session": old})
        self.assertTrue(self.board.adopt(reading))
        self.board.join(time.time())
        self.assertEqual(self.board.items["m1"]["col"], "ok")
        self.board.refresh()
        self.assertEqual((self.column(old), self.board.items["m1"]["col"]), ("ask", "ok"))
        reading = self.board.observe(self.linux, set(), self.board.turn(), False)       # asked without that mark
        reading.items = {k: i for k, i in reading.items.items() if k != "m3"}
        self.assertTrue(self.board.adopt(reading))
        self.assertIn(str(path), self.board.chats)          # only a file that is surely gone takes a chat away
        self.board.refresh()
        self.assertEqual(self.column(old), "ask")

    def test_moving_a_card_stops_nothing_and_proves_nothing(self):
        self.inside(WORKS, (9, "user", "делай"), (8, "tool", {"name": "Bash", "input": {}}))         # cut off
        self.chat(HERE, (9, "user", "делай"), (1, "agent", "Собираю."))
        self.live(HERE, "busy")
        self.board.refresh()
        self.board.run = self.board.popen = unittest.mock.Mock(side_effect=AssertionError("a program was started"))
        for column in ("later", "hand", "ok"):
            self.assertTrue(self.board.move(self.card(WORKS)["id"], column))
            self.assertEqual((self.column(WORKS), self.board.fact(WORKS)["seen"]), (column, "stuck"))
            self.board.move(self.card(HERE)["id"], column)
            self.assertEqual((self.column(HERE), self.board.fact(HERE)["seen"]), ("now", "works"))
        self.board.refresh()
        self.assertEqual((self.column(HERE), self.board.fact(WORKS)["seen"]), ("now", "stuck"))
        self.assertIsNone(self.board.fact("nobody"))

    def test_a_half_written_file_is_not_an_end(self):
        self.one_works_there()
        self.board.refresh()
        file = self.there / ".claude" / "sessions" / f"{WORKS}.json"
        whole = file.read_text()
        file.write_text(whole[:20])
        self.board.refresh()
        self.assertEqual((self.column(WORKS), self.quality(WORKS)), ("now", "fresh"))
        file.write_text(whole.replace(WORKS, DONE))         # the same program went over to another chat
        self.board.refresh()
        self.assertEqual((self.column(WORKS), self.column(DONE)), ("ok", "now"))
        shutil.rmtree(self.linux_root / "proc")             # no program is seen at all: that is not the word of the Linux
        self.board.refresh()
        self.assertEqual(self.column(DONE), "now")

    def test_after_a_start_anew_a_slow_linux_has_not_finished(self):
        self.one_works_there()
        self.board.refresh()
        again = board.Board(self.board.fixed, self.board.cache, self.home)
        self.addCleanup(again.ledger.close)
        again.patience, again.awake, again.program = 0, (lambda: None), (lambda name: None)
        self.board, was = again, self.board
        self.addCleanup(was.ledger.close)
        with self.hold.on():
            self.hold.gate.clear()
            again.refresh()
            self.assertEqual((self.column(WORKS), self.column(HERE)), ("now", "ok"))
            self.assertNotIn("unseen", again.data)          # it has a while to answer
            self.shift += 61
            again.refresh()
            self.assertEqual((self.card(WORKS)["watch"]["why"], [x["place"] for x in again.data["unseen"]]), ("unseen", ["Ubuntu"]))
        again.readers["Ubuntu", str(self.there)].over.wait(30)
        again.patience = 30
        again.refresh()
        self.assertIsNone(self.card(WORKS)["watch"])

    def test_a_list_of_linux_that_does_not_come_holds_nothing(self):
        """wsl.exe itself may be the one that is silent."""
        self.one_works_there()
        gate, asked = threading.Event(), []
        self.addCleanup(gate.set)
        self.board.fixed, self.board.patience = None, 30

        def places():
            asked.append(1)
            if len(asked) > 1:
                gate.wait(30)
            return [self.linux]
        with unittest.mock.patch.object(board, "linux_places", places), unittest.mock.patch.object(board.Board, "here", lambda *_: self.windows):
            self.board.refresh()
            self.assertEqual((self.column(WORKS), self.column(HERE)), ("now", "ok"))
            self.board.patience = .1
            began = time.monotonic()
            for _ in range(4):
                self.board.refresh()
            self.assertLess(time.monotonic() - began, 10)
            self.assertEqual((len(asked), self.column(WORKS), self.quality(HERE)), (2, "now", "fresh"))
            gate.set()
            self.board.finder.over.wait(30)

    def test_a_part_that_fails_does_not_stop_the_others(self):
        self.one_works_there()
        said, steps = [], []
        self.board.night.step = lambda *a: steps.append(1)
        self.board.builds.step = unittest.mock.Mock(side_effect=texts.Refusal("board.not_saved", error="secret"))
        self.board.leads.step = unittest.mock.Mock(side_effect=KeyError("secret"))
        with unittest.mock.patch.object(board.journal, "hear", lambda line: said.append(json.loads(line))), contextlib.redirect_stderr(test_board.io.StringIO()) as printed:
            self.board.refresh()
        self.assertEqual((steps, self.column(WORKS)), ([1], "now"))
        self.assertEqual([x["part"] for x in self.board.data["failed"]], ["builds", "leads"])
        self.assertEqual([(s["service"], s["problem"]) for s in said if s["did"] == "part"], [("leads", "KeyError"), ("builds", "board.not_saved")])
        self.assertNotIn("secret", json.dumps(said) + printed.getvalue())
        self.assertNotIn("troubles", self.board.state())
        self.shift += 61
        with contextlib.redirect_stderr(test_board.io.StringIO()):
            self.board.refresh()
        self.board.told_of.ids = {}
        self.assertEqual({t["why"] for t in self.board.state()["troubles"]} & {"part"}, {"part"})
        self.assertTrue(self.board.night.builds(time.time()))           # a build that could not be looked at may still wake a chat: the computer stays on
        self.board.builds.step = self.board.leads.step = lambda *_: None
        self.board.refresh()
        self.assertNotIn("failed", self.board.data)
        self.assertFalse(self.board.night.builds(time.time()))

    def test_the_night_does_not_end_over_a_part_that_has_failed(self):
        self.chat(HERE, (9, "user", "делай"), (1, "agent", "Собираю."))
        self.live(HERE, "busy")
        self.board.refresh()
        self.board.night.start(self.board.data["cards"], False, True)
        os.remove(self.home / ".claude" / "sessions" / f"{HERE}.json")
        step, self.board.builds.step = self.board.builds.step, unittest.mock.Mock(side_effect=OSError("full"))
        with contextlib.redirect_stderr(test_board.io.StringIO()):
            self.later(20 * 60)
        self.assertEqual(self.offs, [])
        self.board.builds.step = step
        self.later(12 * 60)
        self.assertEqual(self.offs, [False])

    def test_damaged_marks_do_not_take_the_cards_away(self):
        self.one_works_there()
        mark.write(self.home / "board.jsonl", {"id": "m1", "col": "later", "title": "Полить", "at": self.now, "project": "garden"})
        self.board.refresh()
        mark.write(self.home / "board.jsonl", {"id": "m2", "col": "later", "title": "Подвязать", "at": self.now, "project": "garden"})

        def read(path):
            raise UnicodeDecodeError("utf-8", b"", 0, 1, "torn")
        with contextlib.redirect_stderr(test_board.io.StringIO()), unittest.mock.patch.object(mark, "read", read):
            self.board.refresh()
        self.assertEqual((self.column(WORKS), self.board.items["m1"]["title"], [x["part"] for x in self.board.data["failed"]]), ("now", "Полить", ["marks"]))

    def test_a_mark_in_a_linux_out_of_sight_is_not_written(self):
        mark.write(mark.store(self.there), {"id": "m1", "col": "later", "title": "Полить", "at": self.now, "project": "tea"})
        self.board.refresh()
        self.board.fixed = [self.windows]
        self.board.refresh()
        with self.assertRaises(texts.Refusal) as said:          # its folder would start it
            self.board.move("m1", "ok")
        self.assertEqual((said.exception.key, self.board.items["m1"]["col"]), ("board.linux_unseen", "later"))

    def test_a_question_about_a_chat_does_not_move_its_reading(self):
        """Two threads read one log of Codex, and the place of reading was lost."""
        key = "0198a000-0000-7000-8000-000000000001"
        log = self.home / ".codex" / "sessions" / time.strftime("%Y/%m/%d") / f"rollout-{key}.jsonl"
        log.parent.mkdir(parents=True)
        stamp = datetime.fromtimestamp(self.now, timezone.utc).isoformat().replace("+00:00", "Z")
        row = lambda kind, payload: json.dumps({"timestamp": stamp, "type": kind, "payload": payload}) + "\n"
        log.write_text(row("session_meta", {"id": key, "cwd": "D:\\projects\\garden", "originator": "codex-tui"}) + row("event_msg", {"type": "task_started", "turn_id": "1"}))
        self.board.refresh()
        known = self.board.chats[str(log)]
        at = known.offset
        with open(log, "a") as out:
            out.write(row("event_msg", {"type": "task_complete", "turn_id": "1", "last_agent_message": "Готово."}))
        found = self.board.find(key)[1]
        self.assertEqual((known.offset, known.turn, found.turn, found.offset), (at, True, False, log.stat().st_size))
        self.board.refresh()
        self.assertEqual((self.board.chats[str(log)].turn, self.board.fact(key)["seen"]), (False, "ended"))

    def test_quality(self):
        at = 1000
        self.assertEqual([observing.quality(at, at + age) for age in (0, 10, 11, 60, 61)], ["fresh", "fresh", "late", "late", "unknown"])
        self.assertEqual((observing.quality(0, at), observing.quality(at, at - 60), observing.quality(at, at + 9000)), ("unknown", "unknown", "unknown"))      # a sleep of the computer is no answer

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_the_page_keeps_the_newest_answer(self):
        """Two questions at once: the slower answer is the older one."""
        source = (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        line = next(x for x in source.splitlines() if x.startswith("async function load("))
        line = line[:line.index("if(!d.ready)")] + "D=d}finally{}}"
        rest = "\n".join(next(x for x in source.splitlines() if x.startswith(s)) for s in ("const ails=", "let asks="))
        script = """const said={},$=k=>said[k]??={},LOST='lost',LANG='ru',long=(a,b)=>b-a,tr=(k,v)=>v?k+JSON.stringify(v):k;let D;const wait=[],fetch=()=>new Promise(r=>wait.push(d=>r({json:async()=>d})));
""" + rest + "\n" + line + """
(async()=>{const a=load(),b=load();wait[1]({n:2,now:90,unseen:[{place:'Ubuntu',at:10}],failed:[{part:'night',at:1}]});await b;wait[0]({n:1});await a;const c=load();console.log(JSON.stringify([D.n,said['#lost']]));wait[2]({n:3});await c;console.log(JSON.stringify([D.n,said['#lost'].hidden]))})()"""
        done = subprocess.run([shutil.which("node"), "-"], input=script.encode(), capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        first, second = map(json.loads, done.stdout.decode().splitlines())
        self.assertEqual(first, [2, {"textContent": 'place_unseen{"name":"Ubuntu","time":80} part_failed{"what":"part_night"}', "hidden": False}])
        self.assertEqual(second, [3, True])


if __name__ == "__main__":
    unittest.main()
