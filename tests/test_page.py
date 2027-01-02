"""The plans of architects on the real page (board/architects.js): a card of another chat touches nothing in them, their own news and the buttons work. docs/page.md"""
import copy
import json
import os
import sys
import tempfile
import time
import unittest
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


@unittest.skipUnless(pages.browser(), "no browser here")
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
        cls.addClassCleanup(window.__exit__)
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
