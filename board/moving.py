"""The move from the old install to the app: the data, the skill, the old ways to start the board. Python 3.8+, no packages.

The old files stay where they are. Every step can be repeated: what is already there is kept, only what is missing is added.
"""
import json
import os
import shutil
import sqlite3
import stat
import time
from contextlib import closing
from pathlib import Path

from texts import Refusal, say

WIN = os.name == "nt"
DB, MARKS = "spending.db", "board.jsonl"
KEYS = {"spent": "key", "chat": "session", "source": "session", "account": "id", "meta": "name"}
AGENTS = (".claude", ".codex")


# Links to folders: junctions in Windows, they need no rights.

def is_link(path):
    try:
        info = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISLNK(info.st_mode) or getattr(info, "st_reparse_tag", 0) == 0xA0000003


def target_of(link):
    target = os.readlink(link)
    for start, real in (("\\\\?\\UNC\\", "\\\\"), ("\\\\?\\", "")):
        if target.startswith(start):
            target = real + target[len(start):]
            break
    return Path(link).parent / target


def make_link(link, target):
    if WIN:
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        os.symlink(target, link, target_is_directory=True)


def drop_link(link):
    """Only the link: rmdir refuses a real folder that is not empty and never looks into a target."""
    if not is_link(link):
        raise OSError(f"not a link: {link}")
    (os.rmdir if WIN else os.unlink)(link)


def same(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def our_skill(folder):
    """A copy of our skill, or the place where one was."""
    if not folder.exists():
        return [p.lower() for p in folder.parts[-2:]] == ["skills", "board"]
    try:
        return (folder / "mark.py").is_file() and "name: board" in (folder / "SKILL.md").read_text(encoding="utf-8").split("---")[1]
    except (OSError, ValueError, IndexError):
        return False


def connect(link, target, ours):
    """Make the link or turn it to the new target. False when something of another owner is in its place."""
    link = Path(link)
    if not os.path.lexists(link):
        link.parent.mkdir(parents=True, exist_ok=True)
        make_link(link, target)
        return True
    if not is_link(link):
        return False
    before = target_of(link)
    if same(before, target):
        return True
    if not ours(before):
        return False
    drop_link(link)
    try:
        make_link(link, target)
    except OSError:
        make_link(link, before)
        raise
    return True


# The data.

def tables(db, name="main"):
    return {row[0] for row in db.execute(f"SELECT name FROM {name}.sqlite_master WHERE type='table'")}


def snapshot(source, target):
    """A whole copy, also of a database that is being written, with what still lies in its log."""
    try:
        with closing(sqlite3.connect(str(source))) as a, closing(sqlite3.connect(str(target))) as b:
            a.backup(b)
            b.execute("PRAGMA journal_mode=DELETE")
            whole = b.execute("PRAGMA quick_check").fetchone()[0] == "ok"
    except sqlite3.OperationalError:
        raise               # busy or not readable now
    except sqlite3.DatabaseError:
        whole = False
    if not whole:
        raise Refusal("move.damaged", path=source)


def has_spending(path):
    if not path.exists():
        return False
    with closing(sqlite3.connect(str(path))) as db:
        return "spent" in tables(db)


def add_rows(source, target, only_look=False):
    """Requests and names that the target does not have. The number of them."""
    with closing(sqlite3.connect(str(target))) as db:
        db.execute("ATTACH ? AS old", (str(source),))
        found = {}
        for table in tables(db) & tables(db, "old") & set(KEYS):
            missing = f"FROM old.{table} WHERE {KEYS[table]} NOT IN (SELECT {KEYS[table]} FROM main.{table})"
            found[table] = missing, db.execute(f"SELECT COUNT(*) {missing}").fetchone()[0]
        if not only_look:
            with db:
                for table, (missing, count) in found.items():
                    if count:
                        db.execute(f"INSERT INTO main.{table} SELECT * {missing}")
                if found.get("spent", (0, 0))[1]:
                    db.execute("DELETE FROM main.meta WHERE name='prices'")     # the next start counts all of it by one price list
        return sum(count for _, count in found.values())


def put(path, body):
    new = path.with_name(path.name + ".move")
    try:
        new.write_bytes(body)
        os.replace(new, path)
    finally:
        if new.exists():
            new.unlink()


def as_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except ValueError:
        return None


def with_projects(old, new):
    return {**old, **new}


def with_prices(old, new):
    """All the changes of prices known to either; a price that repeats the one before it says nothing."""
    try:
        known = {(p["Model"], p["From"]): p for p in [*old["Prices"], *new["Prices"]]}
        prices, last = [], {}
        for (model, _), price in sorted(known.items()):
            if last.get(model) != {**price, "From": ""}:
                prices.append(price)
            last[model] = {**price, "From": ""}
        days = [old["Checked"], new["Checked"]]
        data = {"Checked": {who: max(d.get(who, "") for d in days) for d in days for who in d}, "Prices": prices}
    except (KeyError, TypeError, AttributeError):
        return new
    order = lambda d: (d["Checked"], sorted(json.dumps(p, sort_keys=True) for p in d["Prices"]))
    return new if order(data) == order(new) else data


def new_marks(old, new):
    """Lines of the old file for the end of the new one. What the new one knows later about an item is right."""
    def events(path):
        for line in path.read_text(encoding="utf-8").split("\n"):
            try:
                event = json.loads(line)
                yield line.rstrip("\r"), event["id"], event.get("at") or 0
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
    last = {}
    for _, key, at in events(new):
        last[key] = max(at, last.get(key, at))
    return [line for line, key, at in events(old) if key not in last or at > last[key]]


def add_marks(path, lines):
    with open(path, "a+b") as out:
        size = out.seek(0, 2)
        out.seek(max(0, size - 1))
        whole = out.read(1) in (b"", b"\n")
        out.write((("" if whole else "\n") + "".join(line + "\n" for line in lines)).encode())


def move_data(old, new, done):
    """done gets the names of what was moved and the folder of the copy. The marks come last: with them the new folder is in use."""
    new.mkdir(parents=True, exist_ok=True)
    staged, jobs = new / (DB + ".move"), []
    try:
        if (old / DB).is_file():
            if staged.exists():
                staged.unlink()
            snapshot(old / DB, staged)
            if has_spending(staged):
                if not has_spending(new / DB):
                    jobs.append((DB, lambda: os.replace(staged, new / DB)))
                elif add_rows(staged, new / DB, only_look=True):
                    jobs.append((DB, lambda: add_rows(staged, new / DB)))
        for name, merge in (("prices.json", with_prices), ("board-projects.json", with_projects), ("board-cache.json", None)):
            if not (old / name).is_file():
                continue
            if not (new / name).exists():
                jobs.append((name, lambda name=name: put(new / name, (old / name).read_bytes())))
            elif merge:
                before, here = as_json(old / name), as_json(new / name)
                if before is not None and here is not None and merge(before, here) != here:
                    body = json.dumps(merge(before, here), ensure_ascii=False, indent=1).encode()
                    jobs.append((name, lambda name=name, body=body: put(new / name, body)))
        if (old / MARKS).is_file():
            if not (new / MARKS).exists():
                jobs.append((MARKS, lambda: put(new / MARKS, (old / MARKS).read_bytes())))
            else:
                lines = new_marks(old / MARKS, new / MARKS)
                if lines:
                    jobs.append((MARKS, lambda: add_marks(new / MARKS, lines)))
        if jobs:
            done["backup"] = str(back_up(old, staged))
        for name, job in jobs:
            job()
            done["moved"].append(name)
        if not (new / MARKS).exists():
            put(new / MARKS, b"")
    finally:
        if staged.exists():
            staged.unlink()


def back_up(old, staged):
    name = old.with_name(f"{old.name}-backup-{time.strftime('%Y-%m-%d-%H%M%S')}")
    folder, n = name, 1
    while folder.exists():
        n += 1
        folder = name.with_name(f"{name.name}-{n}")
    folder.mkdir()
    if staged.exists():
        shutil.copyfile(staged, folder / DB)
    for file in ("prices.json", "board-projects.json", "board-cache.json", MARKS):
        if (old / file).is_file():
            shutil.copy2(old / file, folder / file)
    return folder


# The whole move.

def words(error, lang):
    return error.say(lang) if isinstance(error, Refusal) else f"{type(error).__name__}: {error}"


def adopt(folder, home, skill, python, outside, lang="ru"):
    """outside does what is not a file of ours: stop_board() tells whether one was stopped, start_again(), drop_task(), drop_hooks().

    A foreign folder in place of the skill is told in the problem, but the move itself is ok: trying again would not help."""
    old, folder = Path(home) / ".claude" / "support-kit", Path(folder)
    done = {"ok": True, "moved": [], "backup": None, "problem": None}
    stopped = False
    try:
        stopped = outside.stop_board()
        if not same(old, folder):
            move_data(old, folder, done)
    except Refusal as error:
        done.update(ok=False, problem=error.say(lang))
    except (OSError, ValueError, sqlite3.Error) as error:
        done.update(ok=False, problem=say("move.failed", lang, error=words(error, lang)))
    if not done["ok"]:
        if stopped:
            try:
                outside.start_again()
            except Exception:       # the first problem is the one to tell
                pass
        return done
    problems = []

    def attempt(key, action, **given):
        try:
            return action()
        except Exception as error:  # the other steps have nothing to do with it
            done["ok"] = False
            problems.append(say(key, lang, error=words(error, lang), **given))
    links = [(Path(home) / agent / "skills" / "board", skill, our_skill) for agent in AGENTS]
    if python:
        links.append((folder / "python", python, lambda _: True))      # mark.cmd finds Python by it
    for link, target, ours in links:
        if attempt("move.link", lambda: connect(link, target, ours), path=link) is False:
            problems.append(say("move.occupied", lang, path=link))
    attempt("move.hooks", outside.drop_hooks)
    attempt("move.task", outside.drop_task)
    done["problem"] = "\n".join(problems) or None
    return done


def release(folder, home, skill, python, lang="ru"):
    """Take away the links that lead into this copy of the program. The data stays."""
    problems = []
    for link, target in [*((Path(home) / agent / "skills" / "board", skill) for agent in AGENTS), (Path(folder) / "python", python)]:
        try:
            if target and is_link(link) and same(target_of(link), target):
                drop_link(link)
        except OSError as error:
            problems.append(say("move.unlink", lang, path=link, error=error))
    return {"ok": not problems, "moved": [], "backup": None, "problem": "\n".join(problems) or None}
