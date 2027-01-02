"""What nobody can make anew – the plans of architects, their jobs and words, the consent to a night – in one database, board-state.db. docs/storing.md

Things that belong together change in one step, and a stop at any moment leaves the earlier state or the later one. After every change the files of 1.31.2 and before
are written too: an earlier version goes on from them, and so do the installer and the window. What an earlier version has changed in them is taken in at the next start.
A caller gives whole rows; this file knows nothing of what is in them. Python 3.8+, no packages.
"""
import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
from contextlib import closing, suppress
from pathlib import Path

import journal
import texts

VERSION = 1             # a database of a later version is never written to: then we work from the files, as an earlier version does
COPIES = 3              # of every file as it was before it was taken in
WAITS = 5               # seconds for another program that writes
ABSENT = ""


def body(what):
    text = json.dumps(what, ensure_ascii=False)
    try:
        text.encode("utf-8")
        return text
    except UnicodeEncodeError:          # half of a letter, as a program may leave it
        return json.dumps(what)


def print_of(data):
    return hashlib.sha256(data).hexdigest()


def told(error):
    return texts.Refusal("board.not_saved", error=error)


class Store:
    """kinds: {name of a file without .json: list or dict}. Rows of a list are known by their `id`, of a dict by their keys.
    trouble: why the last change is not on the disk, or not in the files for an earlier version; None when all is well."""

    def __init__(self, folder, kinds):
        self.folder, self.kinds, self.path = Path(folder), kinds, Path(folder) / "board-state.db"
        self.lock, self.trouble, self.later = threading.RLock(), None, False
        self.rows, self.strange = {}, {}        # {name: {id: body}} as it was read or saved last; rows the caller does not understand: they stay
        self.saved, self.prints = {}, {}        # what the database holds, None: not known or not moved yet; the prints of the files it holds
        self.there, self.old = {}, {}           # the print of the file on the disk; files that are to be copied aside before they are taken in
        found, prints = self.look()
        for name in kinds:
            self.choose(name, found.get(name, {}), prints.get(name))
        if not self.later:
            with suppress(texts.Refusal):           # the board works, and tells it; the next change tries again
                self.write({name: self.rows[name] for name in kinds})

    def file(self, name):
        return self.folder / f"{name}.json"

    def coming(self, name):
        """A whole file that only has to take its place. While it is here, the one in place may be older than the database."""
        return self.folder / f"{name}.json.next"

    # Reading

    def connect(self):
        db = sqlite3.connect(str(self.path), timeout=WAITS, isolation_level=None)
        try:
            db.execute("PRAGMA synchronous=FULL")
        except BaseException:
            db.close()          # Windows does not put aside a file that is open
            raise
        return db

    def look(self):
        """What the database holds: {name: {id: body}} and {name: (the print of the last file, of the one before it, whether the last could not be written)}."""
        if not self.path.is_file():
            return {}, {}
        try:
            with closing(self.connect()) as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version > VERSION:
                    self.later = True
                    return {}, {}
                if not version:
                    return {}, {}
                found = {name: {} for name in self.kinds}
                for name, key, text in db.execute("SELECT name,id,body FROM kept ORDER BY name,n"):
                    if name in found:
                        json.loads(text)
                        found[name][key] = text
                return found, {name: rest for name, *rest in db.execute("SELECT name,now,was,behind FROM files")}
        except sqlite3.OperationalError:
            raise OSError("board-state.db cannot be read") from None        # busy or not ours to read: nothing is written over it
        except (sqlite3.DatabaseError, ValueError) as error:
            journal.tell("store", journal.kind(error), often=True)
            os.replace(self.path, self.path.with_suffix(".damaged"))        # the files have the same
            return {}, {}

    def choose(self, name, rows, prints):
        """Whether the database or the file is right. The file, when somebody else has written it: an earlier version, or nothing was moved yet."""
        self.saved[name] = rows if prints else None
        self.prints[name] = prints and prints[0]
        try:
            data = self.file(name).read_bytes()
        except FileNotFoundError:
            data = None
        self.there[name] = ABSENT if data is None else print_of(data)
        if not prints and data is None:
            self.rows[name] = self.saved[name] = {}
            return
        stale = prints and (data is None or self.there[name] == prints[1] and (prints[2] or self.coming(name).exists()))        # stopped, or no room, after the database and before the file
        if prints and (self.there[name] == prints[0] or stale):
            self.rows[name] = rows
            return
        taken = self.parse(data, self.kinds[name])
        if taken is None:               # neither we nor an earlier version leaves it so
            os.replace(self.file(name), self.file(name).with_suffix(".damaged"))
            self.there[name], taken = ABSENT, rows
        elif taken:
            self.old[name] = data
        self.rows[name] = taken
        if prints and taken is not rows:
            self.saved[name] = None     # all of it is written anew and compared

    @staticmethod
    def parse(data, kind):
        try:
            kept = json.loads(data.decode("utf-8"))
        except ValueError:
            return None
        if not isinstance(kept, kind):
            return None
        if kind is dict:
            return {key: body(x) for key, x in kept.items()}
        return {x["id"] if isinstance(x, dict) and isinstance(x.get("id"), str) and x["id"] else f"?{n}": body(x) for n, x in enumerate(kept)}

    def read(self, name, right=lambda what: True):
        """{id: what}. Rows that are not right for the caller are not given to it, and not lost either."""
        found = {key: json.loads(text) for key, text in self.rows[name].items()}
        self.strange[name] = {key: self.rows[name][key] for key, what in found.items() if not right(what)}
        return {key: what for key, what in found.items() if key not in self.strange[name]}

    # Writing

    def save(self, all):
        """All the rows of these names, in one step: {name: {id: what}}. A refusal: nothing has changed on the disk."""
        with self.lock:
            self.write({name: {**self.strange.get(name, {}), **{key: body(x) for key, x in rows.items()}} for name, rows in all.items()})

    def write(self, all):
        all = {name: rows for name, rows in all.items() if rows or self.prints[name] or self.there[name] != ABSENT}         # nothing is made of nothing
        changed = {name: rows for name, rows in all.items() if self.saved[name] != rows or list(self.saved[name]) != list(rows)}
        try:
            if self.later:
                self.only_files(all)
            else:
                files = {name: self.whole(name, rows) for name, rows in all.items()}
                behind = {name for name, data in files.items() if self.there[name] != print_of(data) and not self.prepare(name, data)}
                if changed:
                    self.commit(changed, {name: (print_of(files[name]), self.there[name], int(name in behind)) for name in changed})
                self.trouble = None
                for name, data in files.items():
                    self.rows[name] = self.saved[name] = all[name]
                    self.deliver(name, data, name in behind)
        except (OSError, sqlite3.Error) as error:
            self.trouble = told(error)
            journal.tell("store", journal.kind(error), often=True)
            raise self.trouble from None

    def whole(self, name, rows):
        """The file as an earlier version reads it. A row a line: nothing is taken apart for it."""
        if self.kinds[name] is list:
            text = "[\n" + ",\n".join(rows.values()) + "\n]"
        else:
            text = "{\n" + ",\n".join(f"{body(key)}: {text}" for key, text in rows.items()) + "\n}"
        return text.encode("utf-8")

    def prepare(self, name, data):
        """The file is ready beside the old one before the database changes: after that it has only to be renamed."""
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            self.coming(name).write_bytes(data)
            return True
        except OSError:
            return False

    def deliver(self, name, data, behind):
        """An earlier version would not see the last change until this is done; the change itself is safe."""
        if self.there[name] == print_of(data):
            self.coming(name).unlink(missing_ok=True)
            return
        try:
            if behind:
                raise OSError(f"{name}.json")
            os.replace(self.coming(name), self.file(name))
            self.there[name] = print_of(data)
        except OSError as error:
            self.trouble = told(error)
            journal.tell("store", journal.kind(error), often=True)

    def commit(self, changed, files):
        for name in changed:
            if name in self.old:
                self.put_aside(name)
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self.upgrade(db)
                known = dict(db.execute("SELECT name,now FROM files"))
                for name, rows in changed.items():
                    had = self.saved[name] if known.get(name) == self.prints[name] else None        # another program has written here meanwhile
                    stay = [key for key in had or () if key in rows]
                    if had is None or stay != list(rows)[:len(stay)]:
                        self.rewrite(db, name, rows)
                    else:
                        self.adjust(db, name, had, rows)
                    db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?)", (name, *files[name]))
                db.execute("COMMIT")
            except BaseException:
                if db.in_transaction:
                    db.execute("ROLLBACK")
                raise
        for name in changed:
            self.prints[name] = files[name][0]
            self.old.pop(name, None)

    @staticmethod
    def upgrade(db):
        """The steps from one format to the next, each in the same transaction as what is written after it."""
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version > VERSION:
            raise sqlite3.DatabaseError("board-state.db was written by a later version")
        if version < 1:
            db.execute("CREATE TABLE kept(name TEXT,id TEXT,n INTEGER,body TEXT,PRIMARY KEY(name,id))")
            db.execute("CREATE TABLE files(name TEXT PRIMARY KEY,now TEXT,was TEXT,behind INTEGER)")
        db.execute(f"PRAGMA user_version={VERSION}")

    @staticmethod
    def rewrite(db, name, rows):
        """All of it, and read again before it counts."""
        db.execute("DELETE FROM kept WHERE name=?", (name,))
        db.executemany("INSERT INTO kept VALUES(?,?,?,?)", [(name, key, n, text) for n, (key, text) in enumerate(rows.items())])
        if db.execute("SELECT id,body FROM kept WHERE name=? ORDER BY n", (name,)).fetchall() != list(rows.items()):
            raise sqlite3.DatabaseError(f"{name}: not the same after it was moved")

    @staticmethod
    def adjust(db, name, had, rows):
        db.executemany("DELETE FROM kept WHERE name=? AND id=?", [(name, key) for key in had if key not in rows])
        db.executemany("UPDATE kept SET body=? WHERE name=? AND id=?", [(text, name, key) for key, text in rows.items() if key in had and had[key] != text])
        top = (db.execute("SELECT MAX(n) FROM kept WHERE name=?", (name,)).fetchone()[0] or 0) + 1
        db.executemany("INSERT INTO kept VALUES(?,?,?,?)", [(name, key, top + n, text) for n, (key, text) in enumerate(x for x in rows.items() if x[0] not in had)])

    def put_aside(self, name):
        """The file as it was before it was taken in. The latest copies stay; a move that is tried again makes no other one."""
        copies, at = sorted(self.folder.glob(f"{name}.before-*.json")), time.time()
        if copies and copies[-1].read_bytes() == self.old[name]:
            return
        while True:
            copy = self.folder / f"{name}.before-{time.strftime('%Y%m%d-%H%M%S', time.gmtime(at))}-{int(at * 1000) % 1000:03}.json"
            if not copies or copy.name > copies[-1].name:
                break
            at += .001
        try:
            copy.write_bytes(self.old[name])
        except OSError:
            with suppress(OSError):
                copy.unlink()
            raise
        for old in copies[:max(0, len(copies) + 1 - COPIES)]:
            with suppress(OSError):
                old.unlink()

    def only_files(self, all):
        """Beside a database of a later version. It takes this in when it is back."""
        for name, rows in all.items():
            data = self.whole(name, rows)
            if self.there[name] != print_of(data):
                new = self.file(name).with_suffix(".tmp")
                new.write_bytes(data)
                os.replace(new, self.file(name))
                self.there[name] = print_of(data)
            self.rows[name] = self.saved[name] = rows
        self.trouble = None
