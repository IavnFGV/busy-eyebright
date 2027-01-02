"""The plans of architects on the real page (board/architects.js): a card of another chat touches nothing in them, their own news and the buttons work. docs/page.md"""
import copy
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "scripts" / "core")]
import pages  # noqa: E402
import world  # noqa: E402

SCRIPT = Path(__file__).with_suffix(".js")
# What the service of 1.26.0, the first one with architects, did not say about them.
LATER = {"lead": ("again", "before", "marks", "letters", "asleep", "busy"), "job": ("yours", "returns", "checks"), "card": ("kids", "lead", "architect", "aside", "build"), "all": ("builds", "unsaved", "stale", "unseen", "failed")}


def older(answer):
    answer = copy.deepcopy(answer)
    for key in LATER["all"]:
        answer.pop(key, None)
    for card in answer["cards"]:
        for key in LATER["card"]:
            card.pop(key, None)
    for lead in answer["leads"]:
        for key in LATER["lead"]:
            lead.pop(key, None)
        for job in lead["jobs"]:
            for key in LATER["job"]:
                job.pop(key, None)
    return answer


class CleanCase(unittest.TestCase):
    """The browser is not needed here: what happens to its folder when something goes wrong."""

    def setUp(self):
        own = tempfile.TemporaryDirectory()
        self.addCleanup(own.cleanup)
        self.temp = Path(own.name)
        for patch in (unittest.mock.patch.object(tempfile, "tempdir", own.name), unittest.mock.patch("sys.stderr", io.StringIO())):
            patch.start()
            self.addCleanup(patch.stop)
        self.folder = self.temp / (pages.PREFIX + "x")
        self.folder.mkdir()

    def remover(self, folder):
        return subprocess.run([sys.executable, pages.__file__, "--remove", str(folder), "0"], capture_output=True, text=True, timeout=30)

    def test_what_is_left_is_told(self):
        """A file instead of a folder cannot be taken away as a folder, in any system."""
        self.folder.rmdir()
        self.folder.write_text("held")
        self.assertEqual(self.remover(self.folder).returncode, 1)
        note, = pages.left()
        self.assertIn(str(self.folder), note)
        self.assertRegex(note, "Error: ")
        self.folder.unlink()
        self.assertEqual((pages.left(), list(self.temp.iterdir())), ([], []))

    def test_it_is_taken_away_later(self):
        (self.folder / "a").write_text("x")
        self.assertIsNone(pages.hand_over(self.folder, 5))
        for _ in range(100):
            if not self.folder.exists():
                break
            time.sleep(.1)
        self.assertEqual(list(self.temp.iterdir()), [])
        other = self.temp / "mine"
        other.mkdir()
        self.assertNotEqual(self.remover(other).returncode, 0)
        self.assertTrue(other.exists())

    def test_the_small_program_does_not_begin(self):
        with unittest.mock.patch.object(subprocess, "Popen", side_effect=OSError("no memory")):
            self.assertIn("no memory", pages.hand_over(self.folder))
        with unittest.mock.patch.object(pages, "__file__", str(self.temp / "nothing.py")):
            self.assertIn("has not begun", pages.hand_over(self.folder))

    def test_the_browser_does_not_begin(self):
        self.folder.rmdir()
        with unittest.mock.patch.object(pages, "browser", lambda: str(self.temp / "no-such-browser")), self.assertRaises(OSError):
            with pages.Window():
                self.fail("it has begun")
        self.assertEqual(list(self.temp.iterdir()), [])

    def test_a_run_says_what_it_leaves(self):
        import plans
        with unittest.mock.patch.object(pages, "remove", lambda *_: "held"):
            with self.assertRaises(SystemExit) as end, plans.folder():
                pass
            self.assertEqual(end.exception.code, 1)
            with self.assertRaises(ZeroDivisionError), plans.folder():
                1 / 0
        self.assertEqual(sys.stderr.getvalue().count("Not taken away: "), 2)


@unittest.skipUnless(pages.browser() or os.environ.get("CI"), "no browser here")      # on GitHub it has to be there
class PageCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """A real answer of the service about a made-up home: 120 chats, three works of four jobs, two builds."""
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        home, own = Path(folder.name), {k: os.environ.get(k) for k in world.dressed("")}
        os.environ.update(world.dressed(home))
        try:
            cls.answer = world.answer(home, 120, 3, 4)
        finally:            # the browser needs the real ones
            for k, v in own.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        window = pages.Window()
        cls.window = window.__enter__()
        cls.addClassCleanup(window.__exit__, None)
        now, chats = cls.answer["now"], [c for c in cls.answer["cards"] if c["project"] != "garden-0"]
        row = {"why": None, "what": ["Beds"], "failed": [], "fails": 0, "out": False, "follows": None, "url": "https://github.com/a/b/actions/runs/1", "at": now - 300, "ended": None, "project": "garden", "shown": "garden"}
        cls.answer["builds"]["rows"] = [{**row, "id": "b1", "kind": "goes", "title": "Garden 1.4.0", "session": chats[0]["session"]}, {**row, "id": "b2", "kind": "call", "why": "twice", "fails": 2, "title": "Roses", "session": None, "failed": ["tests"]}]

    def page(self, part, answer=None, query="lang=en"):
        said = self.window.run(f"const PART={json.dumps(part)};\n" + SCRIPT.read_text(encoding="utf-8"), {"board": answer or self.answer}, query=query)
        self.assertTrue(said, part)
        self.assertEqual({k: v for k, v in said.items() if v is not True}, {}, part)

    def test_the_plans(self):
        """One test of many parts: a browser takes long to begin and to end."""
        before = older(self.answer)
        for part, answer, query in (("others", None, "lang=en"), ("others", before, "lang=ru"), ("news", None, "lang=en"), ("states", None, "lang=en"), ("states", before, "lang=ru"), ("presses", None, "lang=en"), ("terminal", None, "lang=en&app=1")):
            with self.subTest(part, answer="an older one" if answer else "of today"):
                self.page(part, answer, query)


if __name__ == "__main__":
    unittest.main()
