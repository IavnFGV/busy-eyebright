"""What nobody can make anew: a stop at any moment, a full disk, an earlier version and back. board/storing.py"""
import errno
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from contextlib import closing, contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "board"), str(ROOT / "skills" / "board")]
import keeping  # noqa: E402
import storing  # noqa: E402
import texts  # noqa: E402

KINDS = {"board-leads": list, "board-led": dict}
FULL = OSError(errno.ENOSPC, "No space left on device")


class Stop(BaseException):
    """The program is gone at this line: nothing after it runs."""


class StoreCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)

    def store(self):
        return storing.Store(self.home, KINDS)

    def lead(self, key, **more):
        return {"id": key, "title": "Сад " + key, "jobs": [{"id": "1", "title": "Полить", "state": "given"}], "from_tomorrow": {"a": 1}, **more}

    def old(self, name, what=None):
        """As an earlier version reads and writes it."""
        file = self.home / f"{name}.json"
        if what is None:
            return json.loads(file.read_text(encoding="utf-8"))
        keeping.write(file, what)

    def both(self, store=None):
        store = store or self.store()
        return list(store.read("board-leads").values()), store.read("board-led")

    def rows(self, *leads, **away):
        return {"board-leads": {x["id"]: x for x in leads}, "board-led": away}

    def test_old_files_are_moved_whole(self):
        leads, away = [self.lead("b"), self.lead("a", words=[{"text": "И розы\n«тоже»"}]), {"no": "id"}, "strange"], {"s1": [1, "Сад"], "odd": 7}
        self.old("board-leads", leads)
        self.old("board-led", away)
        before = (self.home / "board-leads.json").read_bytes()
        store = self.store()
        right = lambda x: isinstance(x, dict) and bool(x.get("id"))
        self.assertEqual(list(store.read("board-leads", right).values()), leads[:2])
        self.assertEqual(store.read("board-led", lambda x: isinstance(x, list)), {"s1": [1, "Сад"]})
        self.assertIsNone(store.trouble)
        self.assertEqual([p.read_bytes() for p in self.home.glob("board-leads.before-*.json")], [before])
        store.save(self.rows(leads[1], leads[0], s1=[1, "Сад"]))
        self.assertEqual(sorted(map(str, self.old("board-leads"))), sorted(map(str, leads)))           # what the caller does not understand is not lost
        self.assertEqual(self.old("board-led"), away)
        self.assertEqual([x["id"] for x in self.store().read("board-leads", right).values()], ["a", "b"])     # the order is kept too
        self.assertEqual(len(list(self.home.glob("board-leads.before-*.json"))), 1)         # our own file is not taken in again

    def test_nothing_is_made_of_nothing(self):
        store = self.store()
        store.save(self.rows())
        self.assertEqual((self.both(store), list(self.home.iterdir())), (([], {}), []))
        store.save(self.rows(self.lead("a")))
        self.assertEqual(sorted(p.name for p in self.home.iterdir()), ["board-leads.json", "board-state.db"])

    def test_a_stop_at_any_line(self):
        """A work is closed: it leaves one file and comes into another. The program ends before and after everything that touches the disk."""
        real = {"write_bytes": Path.write_bytes, "replace": os.replace, "unlink": Path.unlink, "commit": storing.Store.commit}
        seen = set()
        for moved in (False, True):             # the first move of old files as well
            for n in range(40):
                with tempfile.TemporaryDirectory() as folder:
                    self.home, left = Path(folder), [n]
                    first, last = ([self.lead("a"), self.lead("b")], {"s": [1, "x"]}), ([self.lead("b")], {"s": [1, "x"], "a": [2, "Сад a"]})
                    self.old("board-leads", first[0])
                    self.old("board-led", first[1])
                    store = None if moved else self.store()

                    def stops(name):
                        def does(*a, **k):
                            left[0] -= 1
                            if left[0] == -1:
                                raise Stop
                            told = real[name](*a, **k)
                            left[0] -= 1
                            if left[0] == -1:
                                raise Stop
                            return told
                        return does
                    over = False
                    with unittest.mock.patch.object(Path, "write_bytes", stops("write_bytes")), unittest.mock.patch.object(os, "replace", stops("replace")), \
                            unittest.mock.patch.object(Path, "unlink", stops("unlink")), unittest.mock.patch.object(storing.Store, "commit", stops("commit")):
                        try:
                            store = store or self.store()
                            store.save(self.rows(*last[0], **last[1]))
                        except Stop:
                            over = True
                    found = self.both()
                    self.assertIn(found, (first, last), (moved, n))
                    self.assertEqual((self.old("board-leads"), self.old("board-led")), found, (moved, n))     # an earlier version sees the same
                    self.assertFalse(list(self.home.glob("*.next")))
                    seen.add((over, found == last))
                    if not over:
                        break
            self.assertGreater(n, 8)
            self.assertFalse(over)
        self.assertEqual(seen, {(True, False), (True, True), (False, True)})

    def test_killed_while_it_writes(self):
        """Two parts that belong together, and a real end of the process in the middle of it."""
        code = ("import sys;sys.path.insert(0,sys.argv[1])\nfrom pathlib import Path\nimport storing\n"
                "s=storing.Store(Path(sys.argv[2]),{'board-leads':list,'board-led':dict});n=next(iter(s.read('board-led').values()),0)\nprint('ready',flush=True)\n"
                "while True:\n n+=1\n s.save({'board-leads':{str(i):{'id':str(i),'n':n,'t':'грядка '*300} for i in range(10)},'board-led':{'n':n}})\n")
        last = 0
        for n in range(8):
            process = subprocess.Popen([sys.executable, "-B", "-X", "utf8", "-c", code, str(ROOT / "board"), str(self.home)], stdout=subprocess.PIPE)
            process.stdout.readline()
            time.sleep(.05 + n * .03)
            process.kill()
            process.wait()
            process.stdout.close()
            leads, away = self.both()
            self.assertEqual({x["n"] for x in leads} or {0}, {away.get("n", 0)})
            self.assertEqual((self.old("board-leads"), self.old("board-led")) if away else ([], {}), (leads, away))
            self.assertGreaterEqual(away.get("n", 0), last)
            last = away.get("n", 0)
        self.assertGreater(last, 0)
        self.assertFalse(list(self.home.glob("*.before-*")))         # it was never taken for the work of another version

    @contextmanager
    def no_room(self, database=False, files=False):
        """The database may not grow: its own answer to a full disk. Nothing can be written into files."""
        real, write = storing.Store.connect, Path.write_bytes

        def connect(store):
            db = real(store)
            db.execute(f"PRAGMA max_page_count={max(1, db.execute('PRAGMA page_count').fetchone()[0])}")
            return db

        def no(path, data):
            raise FULL
        with unittest.mock.patch.object(storing.Store, "connect", connect if database else real), unittest.mock.patch.object(Path, "write_bytes", no if files else write):
            yield

    def test_a_full_disk(self):
        store, long = self.store(), "грядка " * 5000
        store.save(self.rows(self.lead("a")))
        for files in (False, True):
            with self.no_room(True, files):
                with self.assertRaises(texts.Refusal) as said:
                    store.save(self.rows(self.lead("a"), self.lead("b", text=long)))
                self.assertEqual((said.exception.key, store.trouble.key), ("board.not_saved",) * 2)
                self.assertIn("full", str(said.exception))
                self.assertEqual(self.both()[0], [self.lead("a")])
        store.save(self.rows(self.lead("a"), self.lead("b", text=long)))         # there is room again
        self.assertIsNone(store.trouble)
        self.assertEqual(self.old("board-leads"), [self.lead("a"), self.lead("b", text=long)])

    def test_no_room_for_the_files_of_an_earlier_version(self):
        store = self.store()
        store.save(self.rows(self.lead("a")))
        with self.no_room(files=True):
            for title in ("раз", "два"):            # more than one step behind
                store.save(self.rows(self.lead("a", title=title)))
            self.assertEqual(store.trouble.key, "board.not_saved")          # the change is safe, and the person is told about the way back
            self.assertEqual(self.both()[0][0]["title"], "два")             # a start anew does not take the old file for a newer one
        self.assertEqual(self.old("board-leads"), [self.lead("a")])
        self.assertEqual(self.both()[0][0]["title"], "два")
        self.assertEqual(self.old("board-leads")[0]["title"], "два")
        self.assertFalse(list(self.home.glob("*.before-*")))

    def test_a_full_disk_at_the_first_move(self):
        self.old("board-leads", [self.lead("a")])
        for database, files in ((False, True), (True, False)):          # no copy of the old file, then no place for it in the database
            with self.no_room(database, files):
                store = self.store()
                self.assertEqual((self.both(store), store.trouble.key), (([self.lead("a")], {}), "board.not_saved"))      # the plans are seen all the same
                with self.assertRaises(texts.Refusal):
                    store.save(self.rows(self.lead("b")))
            self.assertEqual(self.old("board-leads"), [self.lead("a")])
        store.save(self.rows(self.lead("b")))
        self.assertEqual((self.both()[0], store.trouble), ([self.lead("b")], None))
        self.assertEqual([json.loads(p.read_text(encoding="utf-8")) for p in self.home.glob("board-leads.before-*.json")], [[self.lead("a")]])

    def test_a_move_that_does_not_agree_is_not_made(self):
        self.old("board-leads", [self.lead("a")])
        with unittest.mock.patch.object(storing.Store, "rewrite", side_effect=sqlite3.DatabaseError("not the same")):
            store = self.store()
        self.assertEqual((self.both(store)[0], store.trouble.key), ([self.lead("a")], "board.not_saved"))
        with closing(sqlite3.connect(self.home / "board-state.db")) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0], 0)          # nor is half of it left
        self.assertEqual(self.both()[0], [self.lead("a")])

    def test_back_to_an_earlier_version_and_again_here(self):
        store = self.store()
        store.save(self.rows(self.lead("a"), s=[1, "x"]))
        store.save(self.rows(self.lead("a"), self.lead("b"), s=[1, "x"]))
        plans = self.old("board-leads")
        plans[0]["title"] = "Из прежней версии"
        self.old("board-leads", plans)
        self.assertEqual([x["title"] for x in self.both()[0]], ["Из прежней версии", "Сад b"])
        self.assertEqual(self.both()[1], {"s": [1, "x"]})
        self.old("board-leads", [])             # the last work is closed there
        self.assertEqual(self.both(), ([], {"s": [1, "x"]}))

    def test_an_earlier_version_undoes_the_last_change(self):
        """Letter for letter the file that was here one change ago is still a word of that version, not a file we had no time to write."""
        store = self.store()
        store.save(self.rows(self.lead("a")))
        before = (self.home / "board-leads.json").read_bytes()
        store.save(self.rows(self.lead("a"), self.lead("b")))
        (self.home / "board-leads.json").write_bytes(before)
        self.assertEqual(self.both()[0], [self.lead("a")])

    def test_only_the_latest_copies_stay(self):
        for n in range(6):
            self.old("board-leads", [self.lead(str(n))])
            self.store()
        copies = [json.loads(p.read_text(encoding="utf-8"))[0]["id"] for p in self.home.glob("board-leads.before-*.json")]
        self.assertEqual(sorted(copies), ["3", "4", "5"])

    def test_a_database_of_a_later_version(self):
        self.store().save(self.rows(self.lead("a")))
        with closing(sqlite3.connect(self.home / "board-state.db")) as db:
            db.execute(f"PRAGMA user_version={storing.VERSION + 1}")
        was = (self.home / "board-state.db").read_bytes()
        store = self.store()
        self.assertEqual(self.both(store)[0], [self.lead("a")])
        store.save(self.rows(self.lead("a"), self.lead("b")))
        self.assertEqual((self.old("board-leads"), store.trouble), ([self.lead("a"), self.lead("b")], None))         # the later one takes it in when it is back
        self.assertEqual((self.home / "board-state.db").read_bytes(), was)
        with closing(sqlite3.connect(self.home / "board-state.db")) as db:
            db.execute(f"PRAGMA user_version={storing.VERSION}")
        self.assertEqual([x["id"] for x in self.both()[0]], ["a", "b"])

    def test_something_is_damaged(self):
        self.store().save(self.rows(self.lead("a"), s=[1, "x"]))
        (self.home / "board-state.db").write_bytes(b"not a database at all" * 400)
        self.assertEqual(self.both(), ([self.lead("a")], {"s": [1, "x"]}))
        self.assertTrue((self.home / "board-state.damaged").exists())
        (self.home / "board-leads.json").write_text("[{", encoding="utf-8")
        self.assertEqual(self.both()[0], [self.lead("a")])
        self.assertEqual((self.home / "board-leads.damaged").read_text(encoding="utf-8"), "[{")
        self.assertEqual(self.old("board-leads"), [self.lead("a")])
        (self.home / "board-leads.json").unlink()
        self.assertEqual((self.both()[0], self.old("board-leads")), ([self.lead("a")],) * 2)

    def test_a_database_that_others_hold(self):
        store = self.store()
        store.save(self.rows(self.lead("a")))
        with closing(sqlite3.connect(self.home / "board-state.db", isolation_level=None)) as db, unittest.mock.patch.object(storing, "WAITS", 0):
            db.execute("BEGIN EXCLUSIVE")
            with self.assertRaises(texts.Refusal):
                store.save(self.rows(self.lead("b")))
            with self.assertRaises(OSError):            # not empty and not anew: who asks tells that it cannot be read
                self.store()
        store.save(self.rows(self.lead("b")))
        self.assertEqual(self.both()[0], [self.lead("b")])

    def test_two_programs_write_here(self):
        one, other = self.store(), self.store()
        one.save(self.rows(self.lead("a")))
        other.save(self.rows(self.lead("b"), self.lead("c")))
        one.save(self.rows(self.lead("a"), self.lead("d")))             # the last one is right, whole, as it was with files
        self.assertEqual(([x["id"] for x in self.both()[0]], [x["id"] for x in self.old("board-leads")]), (["a", "d"],) * 2)

    def test_half_of_a_letter(self):
        self.store().save(self.rows(self.lead("a", title="\ud83c")))
        self.assertEqual((self.both()[0][0]["title"], self.old("board-leads")[0]["title"]), ("\ud83c",) * 2)


if __name__ == "__main__":
    unittest.main()
