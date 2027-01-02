import json
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "board"), str(ROOT / "skills" / "board")]
import night
import storing
import texts

storing.SYNC = "OFF"         # nobody pulls the plug here


class NightCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file, self.acts, self.offs, self.forced, self.calm, self.renew, self.sign = Path(temp.name) / "night.json", [], [], [], True, None, 0
        self.at = 1_800_000_000
        clock = unittest.mock.patch("night.time.time", lambda: self.at)
        clock.start()
        self.addCleanup(clock.stop)
        self.night = self.make()

    def make(self, power=True):
        made = night.Night(self.file, lambda key, hung: self.acts.append((key, hung)), lambda key: "Сделано всё, что просили. " * 6 if key != "short" else "Готово.", lambda key: self.calm,
                           lambda card: self.renew, lambda key: self.sign, (lambda force: (self.offs.append(self.at), self.forced.append(force))) if power else None)
        made.begin = lambda job: job()
        return made

    def card(self, key="a", col="now", **more):
        return {"session": key, "col": col, "works": col == "now", "title": "Полив", "project": "garden", "agent": "claude", "job": "12345678", "reply": {"how": "busy" if col == "now" else "closed"}, **more}

    def go(self, *cards, seconds=0, step=30):
        """The board looks every half a minute."""
        for _ in range(max(1, seconds // step)):
            self.at += step
            self.night.step(cards, self.at)

    def stages(self):
        return {c["session"]: c["stage"] for c in self.night.told(self.at)["chats"]}

    def test_everything_is_done_and_the_computer_goes_off_once(self):
        self.assertTrue(self.night.start([self.card(), self.card("b", "ok")], True, True))
        self.assertEqual(self.stages(), {"a": "works"})             # who had finished before is not watched
        self.go(self.card(), seconds=3600)
        self.go(self.card(col="ok"), seconds=night.CALM)
        self.assertIsNone(self.night.told(self.at)["left"])
        self.go(self.card(col="ok"), seconds=90)
        self.assertGreater(self.night.told(self.at)["left"], 0)
        self.go(self.card(col="ok"), seconds=night.COUNT + 60)
        self.assertEqual(len(self.offs), 1)
        self.go(self.card(col="ok"), seconds=3600)
        self.assertEqual(len(self.offs), 1)
        again = self.make()                                         # the summary is there in the morning
        self.assertEqual((again.on, again.now["why"], again.now["chats"]["a"]["stage"]), (False, "off", "done"))
        self.assertIn("Сделано", again.told(self.at)["chats"][0]["report"])

    def test_any_doubt_keeps_the_computer_on(self):
        doubts = {"works": self.card(), "doubt": self.card(watch={"level": "doubt"}), "gone": None, "lost": self.card(col="ok", lost=True), "strange": self.card(col="new")}
        for name, card in doubts.items():
            self.night = self.make()
            self.night.start([self.card()], False, True)
            self.go(*([card] if card else []), seconds=2 * 3600)
            self.assertEqual((self.offs, self.night.on), ([], True), name)
            self.night.close("person")

    def test_what_waits_for_the_person_does_not_keep_the_computer_on(self):
        waits = {"asks": self.card(col="ask", q=["Какой цвет?"]), "failed": self.card(col="stuck", note="Ошибка", reply={"how": "no"}),
                 "limits": self.card(col="stuck", reply={"how": "limit"}), "stuck": self.card(watch={"level": "stuck"}, job=None)}
        for name, card in waits.items():
            self.offs.clear()
            self.night, self.calm = self.make(), False
            self.night.start([self.card(), self.card("b")], False, True)
            self.go(card, self.card("b", "ok"), seconds=3600)
            self.assertEqual(self.offs, [], name)                   # its command, or the one of another chat, still goes on
            self.calm = True
            self.go(card, self.card("b"), seconds=3600)
            self.assertEqual(self.offs, [], name)                   # another one works
            self.go(card, self.card("b", "ok"), seconds=night.CALM + night.COUNT + 90)
            self.assertEqual((len(self.offs), self.night.now["why"]), (1, "off"), name)
        self.night = self.make()
        self.night.start([self.card()], False, False)               # nobody asked to turn it off: a question can still be answered
        self.go(waits["asks"], seconds=2 * 3600)
        self.assertEqual((len(self.offs), self.night.on), (1, True))

    def test_by_force_no_doubt_lasts_longer_than_an_hour(self):
        for name, card, calm in (("doubt", self.card(watch={"level": "doubt"}), True), ("gone", None, True), ("a command after the last word", self.card(col="ok"), False), ("a command after a question", self.card(col="ask"), False)):
            self.offs.clear()
            self.night, self.calm = self.make(), calm
            self.night.start([self.card()], True, True, True)
            self.go(*([card] if card else []), seconds=night.DOUBT - 60)
            self.assertEqual((self.offs, self.night.busy), ([], True), name)
            self.go(*([card] if card else []), seconds=night.CALM + night.COUNT + 180)
            self.assertEqual((len(self.offs), self.forced[-1], self.night.now["why"]), (1, True, "off"), name)

    def test_a_chat_that_works_beside_its_question_is_waited_for(self):
        both = self.card(col="ask", works=True, q=["Какой цвет?"])
        for force in (False, True):
            self.offs.clear()
            self.night = self.make()
            self.night.start([self.card()], True, True, force)
            self.go(both, seconds=5 * 3600)
            self.assertEqual((self.stages(), self.offs, self.night.busy), ({"a": "works"}, [], True), force)
            self.go(self.card(col="ask"), seconds=night.CALM + 60)  # now it has stopped at the question
            self.assertIsNotNone(self.night.told(self.at)["left"], force)
            self.go(both)                                           # and goes on during the countdown
            self.assertIsNone(self.night.told(self.at)["left"], force)
            self.go(both, seconds=3600)
            self.assertEqual(self.offs, [], force)
            self.go(self.card(col="ask"), seconds=night.CALM + night.COUNT + 90)
            self.assertEqual(len(self.offs), 1, force)

    def test_a_silent_or_hung_chat_with_a_question(self):
        self.night.start([self.card()], True, True, True)
        self.go(self.card(col="ask", works=True, watch={"level": "doubt"}), seconds=night.DOUBT + night.CALM + night.COUNT + 180)
        self.assertEqual(len(self.offs), 1)
        self.night = self.make()
        self.night.start([self.card()], True, True)
        self.go(self.card(col="ask", works=True, watch={"level": "stuck"}), seconds=1800)
        self.assertEqual((self.acts, self.stages()), ([], {"a": "asks"}))        # a restart would take the question off the board

    def test_by_force_the_hour_begins_after_the_last_sign_of_life(self):
        for col in ("ask", "ok"):
            self.offs.clear()
            self.night, self.calm = self.make(), False
            self.night.start([self.card()], True, True, True)
            for _ in range(180):                                    # three hours: a helper or a command writes
                self.sign = self.at
                self.go(self.card(col=col), seconds=60)
            self.assertEqual((self.offs, self.night.told(self.at)["left"]), ([], None), col)
            self.go(self.card(col=col), seconds=night.DOUBT + night.CALM + 60)
            self.assertIsNotNone(self.night.told(self.at)["left"], col)
            self.sign = self.at                                     # it writes again during the countdown
            self.go(self.card(col=col))
            self.assertIsNone(self.night.told(self.at)["left"], col)
            self.go(self.card(col=col), seconds=night.DOUBT + night.CALM + night.COUNT + 180)
            self.assertEqual(len(self.offs), 1, col)

    def test_by_force_a_working_chat_is_waited_for_till_the_end_of_the_night(self):
        self.night.start([self.card()], True, True, True)
        self.go(self.card(), seconds=night.LONGEST - 60)
        self.assertEqual((self.offs, self.night.told(self.at)["left"]), ([], None))
        self.go(self.card(), seconds=night.CALM + night.COUNT + 180)
        self.assertEqual((len(self.offs), self.forced), (1, [True]))

    def test_force_belongs_to_turning_off_and_can_be_stopped(self):
        self.night.start([self.card()], True, False, True)
        self.assertFalse(self.night.now["force"])
        self.night.start([self.card()], True, True, True)
        self.go(self.card(col="ok"), seconds=night.CALM + 60)
        self.night.stay()
        self.go(self.card(col="ok"), seconds=3600)
        self.assertEqual(self.offs, [])
        self.night.start([self.card()], True, True)
        self.go(self.card(col="ok"), seconds=night.CALM + night.COUNT + 90)
        self.assertEqual(self.forced, [False])

    def test_what_is_left_comes_first_in_the_morning(self):
        self.night.start([self.card(), self.card("b")], False, True)
        self.go(self.card(col="ok"), self.card("b", "ask", q=["Какой цвет?"]), seconds=night.CALM + night.COUNT + 90)
        self.assertEqual([(c["session"], c["note"]) for c in self.make().told(self.at)["chats"]], [("b", "Какой цвет?"), ("a", None)])

    def test_an_answer_stops_the_countdown(self):
        self.night.start([self.card()], True, True)
        self.go(self.card(col="ask"), seconds=night.CALM + 60)
        self.assertIsNotNone(self.night.told(self.at)["left"])
        self.assertTrue(self.night.busy)                            # the computer must not fall asleep before it is turned off
        self.go(self.card(), seconds=3600)
        self.assertEqual((self.offs, self.night.told(self.at)["left"]), ([], None))

    def test_a_limit_of_days_is_not_waited_for(self):
        self.night.start([self.card()], True, True)
        self.renew = self.at + 3 * 86400
        self.go(self.card(col="stuck", reply={"how": "limit"}), seconds=night.CALM + night.COUNT + 90)
        self.assertEqual((self.acts, len(self.offs)), ([], 1))

    def test_a_new_chat_or_a_word_stops_the_countdown(self):
        self.night.start([self.card()], True, True)
        self.go(self.card(col="ok"), seconds=night.CALM + 60)
        self.assertIsNotNone(self.night.told(self.at)["left"])
        self.go(self.card(col="ok"), self.card("b"))
        self.assertIsNone(self.night.told(self.at)["left"])
        self.go(self.card(col="ok"), self.card("b", "ok"), seconds=night.CALM + 60)
        self.night.stay()
        self.go(self.card(col="ok"), self.card("b", "ok"), seconds=3600)
        self.assertEqual((self.offs, self.night.now["why"]), ([], "done"))

    def test_after_a_sleep_the_countdown_begins_anew(self):
        self.night.start([self.card()], True, True)
        self.go(self.card(col="ok"), seconds=night.CALM + 60)
        self.at += 8 * 3600
        self.go(self.card(col="ok"))
        self.assertEqual((self.offs, self.night.on, self.night.told(self.at)["left"]), ([], True, None))

    def test_a_stuck_chat_is_restarted_twice_and_no_more(self):
        self.night.start([self.card()], True, True)
        stuck = self.card(watch={"level": "stuck", "why": "request"})
        self.go(stuck, seconds=3600)
        self.assertEqual(self.acts, [("a", True)] * 2)
        self.assertEqual((self.stages(), len(self.offs)), ({"a": "stuck"}, 1))        # nothing more can be done tonight
        self.assertEqual(self.night.told(self.at)["chats"][0]["again"], 2)

    def test_a_restart_breaks_nothing_off(self):
        for change, card in (({"calm": False}, {}), ({}, {"job": None})):       # a command goes on; a window of the person
            self.night, self.calm = self.make(), change.get("calm", True)
            self.night.start([self.card()], True, False)
            self.go(self.card(watch={"level": "stuck"}, **card), seconds=1800)
            self.night.close("person")
        self.calm = True
        self.night = self.make()
        self.night.start([self.card()], False, False)               # not asked for
        self.go(self.card(watch={"level": "stuck"}), seconds=1800)
        self.go(self.card(watch={"level": "doubt"}), seconds=1800)
        self.assertEqual(self.acts, [])

    def test_what_a_finished_chat_has_begun_is_waited_for(self):
        self.night.start([self.card()], True, True)
        self.calm = False                                           # a build or a helper still goes on
        self.go(self.card(col="ok"), seconds=3600)
        self.assertEqual((self.stages(), self.offs, self.night.busy), ({"a": "works"}, [], True))
        self.calm = True
        self.go(self.card(col="ok"), seconds=night.CALM + night.COUNT + 90)
        self.assertEqual(len(self.offs), 1)

    def test_an_architect_that_will_be_woken_is_not_done(self):
        """Its turn is over, its helpers too, and the letter cannot be typed: a doubt, that by force lasts an hour."""
        for force in (False, True):
            self.night = self.make()
            self.night.start([self.card()], False, True, force)
            waits = self.card(col="ok", waits=True)
            self.go(waits, seconds=3000)
            self.assertEqual((self.stages(), self.offs), ({"a": "works"}, []))
            self.go(waits, seconds=2000)
            self.assertEqual(len(self.offs), force)
        self.night = self.make()
        self.night.start([self.card()], False, True)
        self.go(self.card(col="ok"), seconds=700)
        self.assertEqual(len(self.offs), 2)

    def test_what_an_architect_decides_about_is_not_restarted(self):
        self.night.start([self.card()], True, True)
        self.go(self.card(col="stuck", kept=True), seconds=60)
        self.assertEqual((self.acts, self.stages()), ([], {"a": "failed"}))

    def test_a_question_is_never_answered(self):
        self.night.start([self.card()], True, True)
        self.go(self.card(col="ask", q=["Удалить старое?"], reply={"how": "wait"}), seconds=7200)
        self.assertEqual((self.acts, self.night.told(self.at)["chats"][0]["note"]), ([], "Удалить старое?"))

    def test_a_limit_is_waited_for(self):
        self.night.start([self.card()], True, True)
        self.renew = self.at + 7200
        limit = self.card(col="stuck", note="Кончился лимит", reply={"how": "limit"})
        self.go(limit, seconds=7000)
        self.assertEqual((self.acts, self.night.busy), ([], True))  # the computer must not fall asleep meanwhile
        self.go(limit, seconds=400)
        self.assertEqual(self.acts, [("a", False)])
        self.go(self.card(), seconds=600)
        self.assertEqual(self.stages(), {"a": "works"})

    def test_a_failure_of_a_restart_is_written_down(self):
        self.night.act = lambda *_: (_ for _ in ()).throw(OSError("нет claude"))
        self.night.start([self.card()], True, True)
        self.go(self.card(col="stuck", note="Обрыв"), seconds=1800)
        told = self.night.told(self.at)["chats"][0]
        self.assertEqual((told["stage"], told["error"], told["again"]), ("failed", "нет claude", 2))

    def test_no_report_is_told(self):
        self.night.start([self.card("short")], True, False)
        self.go(self.card("short", "ok"), seconds=900)
        self.assertEqual((self.night.now["why"], self.night.told(self.at)["chats"][0]["report"]), ("done", ""))

    def test_a_night_broken_off_is_over(self):
        self.night.start([self.card()], True, True)
        again = self.make()
        self.assertEqual((again.on, again.now["why"], again.told(self.at)["chats"][0]["broken"]), (False, "closed", True))
        self.file.write_text("{", encoding="utf-8")
        self.assertEqual(self.make().now["why"], "closed")          # a damaged file is made anew
        (self.file.parent / "board-state.db").unlink()
        self.file.write_text("{", encoding="utf-8")
        self.assertEqual(self.make().told(self.at), {"able": True})

    def test_no_room_no_night(self):
        """A consent that is not written down is none, and without a written end the computer stays on."""
        full = unittest.mock.patch.object(storing.Store, "commit", side_effect=OSError(28, "No space left on device"))
        with full, self.assertRaises(texts.Refusal):
            self.night.start([self.card()], True, True)
        self.assertEqual((self.night.on, self.night.trouble.key, self.make().on), (False, "board.not_saved", False))
        self.night.start([self.card()], True, True, True)
        with full:
            self.go(self.card(col="ok"), seconds=3 * 3600)
            self.assertEqual((self.offs, self.night.on, self.night.trouble.key), ([], True, "board.not_saved"))
            again = self.make()         # a start anew with a full disk
            self.assertEqual((again.on, self.offs), (False, []))
        self.go(self.card(col="ok"), seconds=night.CALM + night.COUNT + 90)
        self.assertEqual((len(self.offs), self.night.on, self.night.trouble, self.make().now["why"]), (1, False, None, "off"))
        self.go(self.card(col="ok"), seconds=3600)
        self.assertEqual(len(self.offs), 1)

    def test_an_earlier_version_goes_on_from_a_night_that_was_behind(self):
        """The file still says to turn the computer off, the database does not. Whatever comes back from there, no night goes on and nothing is turned off."""
        behind, name = unittest.mock.patch.object(storing.Store, "prepare", return_value=False), self.file
        for what in ("stayed", "ended", "new night"):
            for closed in (True, False):            # 1.31.2 closes such a night when it begins; it may be killed before that
                with self.subTest((what, closed)):
                    self.night.start([self.card()], True, True, True)
                    with behind:
                        if what == "stayed":
                            self.night.stay()
                        else:
                            self.night.close("person")
                        if what == "new night":
                            self.at += 3600
                            self.night.start([self.card("b")], True, False)
                    since, there = self.night.now["since"], json.loads(name.read_text(encoding="utf-8"))
                    self.assertTrue(there["off"] and not there.get("over"))
                    there.update({"over": self.at, "why": "closed"} if closed else {"seen": self.at + 1})
                    name.write_text(json.dumps(there, indent=1), encoding="utf-8")
                    with unittest.mock.patch.object(night.Night, "close", lambda *_: None):         # not even before the night itself looks at it
                        made = self.make()
                        self.assertEqual((made.on, made.now["since"]), (False, since))
                    made = self.night = self.make()
                    self.assertEqual((made.now["off"], made.now.get("force"), list(made.now["chats"])), (what == "ended", what == "ended", ["b"] if what == "new night" else ["a"]))
                    self.assertEqual(made.now["why"], "person" if what == "ended" else "closed")
                    self.go(self.card(col="ok"), seconds=18 * 3600, step=300)
                    self.assertEqual((self.offs, json.loads(name.read_text(encoding="utf-8"))), ([], made.now))
                    self.at += 60

    def test_a_consent_of_the_earlier_version_is_over(self):
        self.night.start([self.card()], True, False)
        with unittest.mock.patch.object(storing.Store, "prepare", return_value=False):
            self.night.close("person")
        self.at += 100
        self.file.write_text(json.dumps({"since": self.at, "seen": self.at, "restart": True, "off": True, "force": True, "count": self.at, "chats": {"z": {"stage": "works", "at": self.at, "tries": 0, "limits": 0}}}), encoding="utf-8")
        self.night = self.make()
        self.assertEqual((self.night.on, self.night.now["why"], list(self.night.now["chats"])), (False, "closed", ["z"]))
        self.go(self.card("z", col="ok"), seconds=18 * 3600, step=300)
        self.assertEqual(self.offs, [])

    def test_nobody_works_and_no_power(self):
        self.assertFalse(self.night.start([self.card(col="ok")], True, True))
        self.night = self.make(power=False)
        self.night.start([self.card()], True, True)
        self.go(self.card(col="ok"), seconds=3600)
        self.assertEqual((self.night.now["off"], self.night.now["why"]), (False, "done"))

    def test_the_command_does_not_force(self):
        ran = []
        night.power_off(lambda args, **_: ran.append(args))
        night.power_off(lambda args, **_: ran.append(args), True)
        self.assertEqual(ran, [["shutdown.exe", "/s", "/t", "0"], ["shutdown.exe", "/s", "/f", "/t", "0"]])      # any /t above zero means /f too

    def test_when_a_limit_renews(self):
        limits = [{"service": "claude", "email": "anna@example.com", "windows": [[300, 100, 50], [10080, 60, 900]]}, {"service": "codex", "windows": [[300, 99, 70], [10080, 98, 300]]}]
        ask = lambda agent, email=None: night.renewal(limits, {"agent": agent, "email": email}, 10)
        self.assertEqual((ask("claude", "anna@example.com"), ask("claude", "b@example.com"), ask("codex")), (50, None, 300))


if __name__ == "__main__":
    unittest.main()
