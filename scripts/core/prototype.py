"""The two borders that docs/architecture.md proposes, small enough to be tried: facts that know their age, and plans in a database that an earlier version can still read.

Nothing of the program uses it. It is here to show that the contracts can be kept and what they cost.
"""
import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time

import faults
import world
from world import middle, spread, took

LATE, UNKNOWN = 10, 60          # seconds: older facts are marked, and then nothing is concluded from them


class Facts:
    """What was seen in every source, and when the look began. A reader that comes late changes nothing."""

    def __init__(self):
        self.lock, self.known = threading.Lock(), {}

    def take(self, source, began, seen):
        with self.lock:
            if began <= self.known.get(source, (0, None))[0]:
                return False
            self.known[source] = began, seen
            return True

    def of(self, source, now):
        began, seen = self.known.get(source, (0, None))
        return {"at": began, "quality": "fresh" if now - began < LATE else "late" if now - began < UNKNOWN else "unknown", "seen": seen}


class Store:
    """Plans in one database. After every change the old files are written too, so that an earlier version goes on from them; `told` are the prints of the files this store has written itself.
    A file with another print was written by an earlier version after this one: it is taken in."""

    def __init__(self, folder, names=("board-leads", "board-led")):
        self.folder, self.names = folder, names
        self.db = sqlite3.connect(folder / "board-state.db", isolation_level=None)
        self.db.executescript("PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL;CREATE TABLE IF NOT EXISTS kept(name TEXT,id TEXT,body TEXT,PRIMARY KEY(name,id));CREATE TABLE IF NOT EXISTS told(name TEXT,print TEXT,n INTEGER)")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if version > 1:
            raise RuntimeError("written by a later version")
        self.took = [name for name in names if self.strange(name)]
        for name in self.took:
            self.take_in(name)
        self.db.execute("PRAGMA user_version=1")
        self.export()

    def file(self, name):
        return self.folder / f"{name}.json"

    @staticmethod
    def print_of(body):
        return hashlib.sha256(body).hexdigest()

    def strange(self, name):
        try:
            own = self.print_of(self.file(name).read_bytes())
        except FileNotFoundError:
            return False
        return not self.db.execute("SELECT 1 FROM told WHERE name=? AND print=?", (name, own)).fetchone()

    def take_in(self, name):
        kept = json.loads(self.file(name).read_text(encoding="utf-8"))
        rows = [(x["id"], x) for x in kept] if isinstance(kept, list) else list(kept.items())
        aside = self.file(name).with_suffix(f".before-{int(time.time())}.json")
        shutil.copyfile(self.file(name), aside)
        self.db.execute("BEGIN IMMEDIATE")
        self.db.execute("DELETE FROM kept WHERE name=?", (name,))
        self.db.executemany("INSERT INTO kept VALUES(?,?,?)", [(name, i, json.dumps(x, ensure_ascii=False)) for i, x in rows])
        self.db.execute("COMMIT")

    def body(self, name):
        rows = self.db.execute("SELECT id,body FROM kept WHERE name=? ORDER BY rowid", (name,)).fetchall()
        return json.dumps([json.loads(b) for _, b in rows] if name == "board-leads" else {i: json.loads(b) for i, b in rows}, ensure_ascii=False, indent=1).encode()

    def change(self, *rows):
        """rows: (name, id, what or None). All of them or none; the prints of the files to come are in the same step."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            for name, i, what in rows:
                if what is None:
                    self.db.execute("DELETE FROM kept WHERE name=? AND id=?", (name, i))
                else:
                    self.db.execute("INSERT INTO kept VALUES(?,?,?) ON CONFLICT DO UPDATE SET body=excluded.body", (name, i, json.dumps(what, ensure_ascii=False)))
            self.db.execute("COMMIT")
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        self.export()

    def export(self):
        """A file that could not be written does not undo the change: the next one writes it."""
        for name in self.names:
            body = self.body(name)
            last = (self.db.execute("SELECT MAX(n) FROM told").fetchone()[0] or 0) + 1
            self.db.execute("INSERT INTO told VALUES(?,?,?)", (name, self.print_of(body), last))         # before the file: a stop in between must not look like another version
            self.db.execute("DELETE FROM told WHERE name=? AND n<?", (name, last - 20))
            try:
                new = self.file(name).with_suffix(".tmp")
                new.write_bytes(body)
                os.replace(new, self.file(name))
            except OSError:
                continue

    def all(self, name):
        return json.loads(self.body(name))


def sources(board, folder):
    """A Linux is silent for three seconds; every source has a reader of its own."""
    made, windows, linux = faults.pair(board, folder)
    readers, facts, slow = {}, Facts(), world.Slow(linux.home.parent.parent)
    for place in (windows, linux):
        (folder / f"data-{place.name}").mkdir()
        readers[place.name] = world.quiet(board, folder / f"data-{place.name}", [place])

    def look(name):
        began = time.time()
        readers[name].refresh()
        return facts.take(name, began, {c["session"]: c["col"] for c in readers[name].data["cards"]})
    with slow.on():
        look("Windows"), look("Ubuntu")
        first = facts.known["Ubuntu"][0]
        slow.gate.clear()
        late = []
        silent = threading.Thread(target=lambda: late.append(look("Ubuntu")))
        silent.start()
        slow.stalled.wait(5)
        ages, end = [], time.time() + 3
        while time.time() < end:
            look("Windows")
            ages.append((time.time() - facts.known["Windows"][0]) * 1000)
            time.sleep(.1)
        now = time.time()
        during = {"chat in the Linux": facts.of("Ubuntu", now)["seen"][world.key(5000)], "quality at once, in 30 s, in 2 min": [facts.of("Ubuntu", now + s)["quality"] for s in (0, 30, 120)], "its time has moved": facts.known["Ubuntu"][0] != first}
        facts.take("Ubuntu", time.time(), {"newer": "now"})         # the silent reader was given up, and another one has been there
        slow.gate.set()
        silent.join()
    return {"age of Windows while the Linux is silent, ms": spread(ages), "meanwhile": during, "a late answer was taken": late[0]}


def moving(board, folder):
    """Old files -> the database -> an earlier version -> the database again, with stops in between."""
    leads, closed = world.plans(3, 5, 20), {world.key(1): [1, "Сад"]}
    for name, what in (("board-leads", leads), ("board-led", closed)):
        (folder / f"{name}.json").write_text(json.dumps(what, ensure_ascii=False), encoding="utf-8")
    found, store = {}, Store(folder)
    found["moved whole"] = store.all("board-leads") == leads and store.all("board-led") == closed
    store.change(("board-leads", leads[0]["id"], None), ("board-led", world.key(2), [2, "Убрано"]))
    read = lambda name: json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))
    found["an earlier version sees the last change"] = len(read("board-leads")) == 2 and world.key(2) in read("board-led")

    store.export = lambda: None         # stopped between the database and the files
    store.change(("board-leads", leads[1]["id"], {**leads[1], "title": "После остановки"}))
    store.db.close()
    store = Store(folder)
    found["a stop before the files loses nothing"] = store.took == [] and store.all("board-leads")[0]["title"] == "После остановки" and read("board-leads")[0]["title"] == "После остановки"
    replace = os.replace
    os.replace = lambda *a: (_ for _ in ()).throw(OSError(28, "No space left on device"))
    try:
        store.change(("board-leads", leads[1]["id"], {**leads[1], "title": "Диск полон"}))
    finally:
        os.replace = replace
    store.db.close()
    store = Store(folder)
    found["a full disk for the files loses nothing"] = store.took == [] and store.all("board-leads")[0]["title"] == "Диск полон"
    store.db.close()
    old = read("board-leads")           # back to an earlier version: it knows only the files and writes them its own way
    old[0]["title"] = "Из прежней версии"
    board.keeping.write(folder / "board-leads.json", old)
    store = Store(folder)
    found["what an earlier version did is taken in"] = store.took == ["board-leads"] and store.all("board-leads")[0]["title"] == "Из прежней версии" and any(folder.glob("board-leads.before-*.json"))
    store.db.execute("PRAGMA user_version=2")
    store.db.close()
    try:
        Store(folder)
        found["data of a later version are refused"] = False
    except RuntimeError:
        found["data of a later version are refused"] = True
    return found


def cost(board, folder):
    """A change with the old files beside it."""
    found = []
    for n in (1, 10, 50):
        here = folder / str(n)
        here.mkdir()
        leads = world.plans(n, 20, 200)
        (here / "board-leads.json").write_text(json.dumps(leads, ensure_ascii=False), encoding="utf-8")
        store, k = Store(here), iter(range(10 ** 6))
        both = took(lambda: store.change(("board-leads", leads[0]["id"], {**leads[0], "at": next(k)})), 20)
        store.export = lambda: None
        alone = took(lambda: store.change(("board-leads", leads[0]["id"], {**leads[0], "at": next(k)})), 20)
        store.db.close()
        found.append({"leads": n, "database_ms": middle(alone), "database_and_files_ms": middle(both)})
    return found


def once(board, folder):
    """A job is written down as being begun before the chat is: a stop at any moment leaves a trace to ask about, not a second chat."""
    store, begun = Store(folder), []
    lead = {**world.plans(1, 1, 5)[0], "jobs": [{"id": "1", "state": "wait"}]}
    store.change(("board-leads", lead["id"], lead))

    def start(stops=None):
        kept = store.all("board-leads")[0]
        if kept["jobs"][0]["state"] != "wait":
            return kept["jobs"][0]["state"]
        kept["jobs"][0].update(state="begins", key="press-1")
        store.change(("board-leads", kept["id"], kept))
        if stops == "before":
            return "stopped"
        begun.append("press-1")
        if stops == "after":
            return "stopped"
        kept["jobs"][0].update(state="given")
        store.change(("board-leads", kept["id"], kept))
        return "given"
    told = [start("after")]
    store.db.close()
    store = Store(folder)
    told.append(start())
    store.db.close()
    return {"chats begun": len(begun), "the second try is told": told[1]}


def prototype(board, work, small=False):
    found = {}
    for name, does in (("sources", sources), ("moving", moving), ("once", once), ("cost", cost)):
        (work / name).mkdir()
        found[name] = does(board, work / name)
    return found
