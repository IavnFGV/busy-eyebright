"""Failures of the core, repeated by its real code: what it says while a source is silent, when the disk takes nothing, when two do the same at once. docs/architecture.md

Every answer tells what was seen. `broken` is True when the fault is there in this version.
"""
import contextlib
import errno
import io
import json
import os
import random
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import threading
import time
import unittest.mock
from pathlib import Path

import world
from world import middle, spread, took

WIN_HOME, LINUX_HOME = "windows", "linux"


def pair(board, folder):
    """One chat works in Windows, one in a Linux."""
    world.home(folder / WIN_HOME, 3, 2, 1)
    linux = board.Place("Ubuntu", world.home(folder / LINUX_HOME, 3, 2, 1, linux=True, first=5000), str(folder / LINUX_HOME / "proc"))
    (folder / "data").mkdir()
    windows = board.Place("Windows", folder / WIN_HOME)
    return world.quiet(board, folder / "data", [windows, linux]), windows, linux


def column(made, n):
    return next((c["col"] for c in made.data["cards"] if c.get("session") == world.key(n)), None)


def silence(board, folder):
    """The logs of a Linux come slowly, and the person presses something meanwhile: what the board says of the chat that works there."""
    made, _, linux = pair(board, folder)
    made.refresh()
    slow, seen = world.Slow(linux.home.parent.parent, only=os.path.join(".claude", "projects")), {"before": column(made, 0)}
    helper = {"agent": "claude", "session": world.key(5000), "asked": time.time() - 60}
    with slow.on():
        slow.gate.clear()
        # The table of who works is made empty first and filled place by place. Here the Linux stands before Windows, so that both are seen.
        made.fixed.reverse()
        reading = threading.Thread(target=made.refresh)
        reading.start()
        slow.stalled.wait(10)
        made.show_leads()               # what every press, letter and answer of an architect does
        seen.update({"meanwhile": column(made, 0), "the eye calls the person": len(made.state()["waits"]) > 0})
        helper["session"] = world.key(0)
        seen["the architect is told"] = made.leads.look(helper, made.data["cards"])[0]
        slow.gate.set()
        reading.join()
    seen["after"] = column(made, 0)
    return {"broken": seen["meanwhile"] != "now", "seen": seen}


def press(board, folder):
    """The Linux does not answer for two seconds at the moment of a press, nothing is being read: how long the page waits for the cards it has already."""
    made, _, linux = pair(board, folder)
    made.refresh()
    slow = world.Slow(linux.home.parent.parent)
    with slow.on():
        slow.gate.clear()
        presses = threading.Thread(target=made.show_leads)
        presses.start()
        if not slow.stalled.wait(3):
            slow.gate.set()
            presses.join()
            return {"broken": False, "seen": "a press does not ask the Linux"}
        threading.Timer(2, slow.gate.set).start()
        waited, = took(made.state)
        presses.join()
    return {"broken": waited > 1000, "seen": {"the answer from the memory waited, ms": round(waited)}}


def lost(board, folder, how):
    """A chat works in a Linux, the night waits for all to be over. The Linux is not seen any more; the chat itself goes on."""
    made, windows, linux = pair(board, folder)
    offs, clock, slow = [], world.Time(), world.Slow(linux.home.parent.parent)
    made.night.power = offs.append
    with clock.on(), slow.on():
        made.refresh()
        # The chat of Windows is over at once, so only the one in the Linux holds the computer.
        next((folder / WIN_HOME / ".claude" / "sessions").iterdir()).unlink()
        log = folder / WIN_HOME / ".claude" / "projects" / "garden-0" / f"{world.key(0)}.jsonl"
        with open(log, "a", encoding="utf-8", newline="\n") as out:
            out.write(world.row(world.key(0), "end", time.time(), "assistant", "Готово.", "D:\\projects\\garden-0"))
        if not made.night.start(made.data["cards"], False, True, False):
            raise AssertionError(f"nobody works: {[(c['session'][-4:], c['col']) for c in made.data['cards']]}")
        if how == "not in the list":
            made.fixed = [windows]
        else:
            slow.gone = True
        for minute in range(30):
            clock.shift += 60
            made.refresh()
            if offs:
                break
        return {"broken": bool(offs), "seen": {"turned off after, minutes": minute + 1 if offs else None, "stage of the chat": made.night.now["chats"][world.key(5000)]["stage"], "the chat is alive": linux.alive(os.getpid()) if how == "not in the list" else True}}


def forced(board, folder):
    """#206: a chat works all the night, and "turn off in any case" is chosen."""
    made, _, _ = pair(board, folder)
    offs, clock = [], world.Time()
    made.night.power = offs.append
    cards = [{"id": "c", "session": "s", "col": "now", "works": True, "title": "Сад", "project": "garden"}]
    with clock.on():
        made.night.start(cards, False, True, True)
        for minute in range(17 * 60):
            clock.shift += 60
            made.night.step(cards, time.time())
            if offs:
                break
    return {"broken": bool(offs), "seen": {"turned off after, hours": round(minute / 60, 1) if offs else None, "closes programs by force": offs == [True], "the chat": "works"}}


@contextlib.contextmanager
def full(name):
    """The disk takes nothing into files with this beginning."""
    real = Path.write_text

    def write(self, *a, **k):
        if self.name.startswith(name):
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(self, *a, **k)
    import storing          # plans and the night are in a database since #209, and the files beside it are written in bytes
    commit, bytes_ = storing.Store.commit, Path.write_bytes

    def change(self, changed, *a):
        if any(x.startswith(name) for x in changed):
            raise OSError(errno.ENOSPC, "No space left on device")
        return commit(self, changed, *a)

    def write_bytes(self, *a):
        if self.name.startswith(name):
            raise OSError(errno.ENOSPC, "No space left on device")
        return bytes_(self, *a)
    with unittest.mock.patch.object(Path, "write_text", write), unittest.mock.patch.object(Path, "write_bytes", write_bytes), unittest.mock.patch.object(storing.Store, "commit", change):
        yield


def full_disk_at_night(board, folder):
    """Night.keep waited for OSError, and keeping.write gave texts.Refusal."""
    made, _, _ = pair(board, folder)
    made.night.power = lambda force: None
    made.refresh()
    made.night.start(made.data["cards"], False, True, False)
    seen = {}
    with full("board-night"):
        made.night.now["seen"] = 0          # time to write
        try:
            made.refresh()
            seen["a reading ends with"] = "ok"
        except Exception as error:
            seen["a reading ends with"] = type(error).__name__
        try:
            world.quiet(board, folder / "data", made.fixed).ledger.close()
            seen["a start anew ends with"] = "ok"
        except Exception as error:
            seen["a start anew ends with"] = type(error).__name__
    return {"broken": set(seen.values()) != {"ok"}, "seen": seen}


def full_disk_of_builds(board, folder):
    """A file of builds cannot be written: whether the night is still looked after."""
    made, _, _ = pair(board, folder)
    made.builds.step = type(made.builds).step.__get__(made.builds)
    steps, real = [], made.night.step
    made.night.step = lambda *a: steps.append(1) or real(*a)
    made.refresh()
    before = len(steps)
    (folder / WIN_HOME / ".claude" / "support-kit").mkdir(parents=True, exist_ok=True)
    made.said = {}
    (made.marks.with_name("builds.jsonl")).write_text(json.dumps({"id": "b1", "at": time.time(), "repo": "anna/garden", "pr": 1, "title": "Грядка"}) + "\n", encoding="utf-8")
    failed = None
    with full("board-builds"):
        made.builds.github = None
        made.builds.begin = lambda job: None
        try:
            made.refresh()
        except Exception as error:
            failed = type(error).__name__
    return {"broken": len(steps) == before, "seen": {"the reading ends with": failed or "ok", "the night was looked after": len(steps) > before}}


@contextlib.contextmanager
def architect():
    """An architect of Codex with one job, as the tests of the project make it: the chats are made up, a letter goes to `write`."""
    sys.path.insert(0, str(world.ROOT / "tests"))
    import test_leads
    case = test_leads.LeadCase("test_models")
    case.setUp()
    try:
        case.lead()
        case.ask("plan", jobs=["Полить"], goal="Сад")
        yield test_leads, case
    finally:
        case.doCleanups()


def begun_twice(board, folder):
    """An architect begins a helper, the disk takes nothing after the chat has begun, and the board is started anew."""
    with architect() as (tests, case):
        before, refused = len(case.begun), None
        real = tests.leading.storing.Store.commit

        def commit(store, *a):
            if len(case.begun) > before:
                raise OSError(errno.ENOSPC, "No space left on device")
            return real(store, *a)
        with unittest.mock.patch.object(tests.leading.storing.Store, "commit", commit):
            try:
                case.ask("start_chat", job="1", helper="1", task="Полей")
            except tests.texts.Refusal as error:
                refused = error.key
        first, leads = len(case.begun) - before, tests.leading.Leads(case.board, case.home)       # what a new start reads
        kept = leads.all[-1]["jobs"][0]["state"]
        leads.port, case.board.leads = 8770, leads
        again = None
        try:
            case.ask("start_chat", job="1", helper="1", task="Полей")
        except tests.texts.Refusal as error:
            again = error.key
        return {"broken": len(case.begun) - before == 2, "seen": {"the architect is told": refused, "chats begun by then": first, "the job after a new start": kept, "the second time": again, "chats of one job in the end": len(case.begun) - before}}


def letters(hours, answer):
    """A helper is done, and every letter to its architect ends so: what is sent in these hours."""
    with architect() as (tests, case):
        case.ask("start_chat", job="1", helper="1", task="Полей")
        case.answered(0, "Раздал.")
        sent, clock = [], world.Time()

        def write(given):
            sent.append(given["text"])
            return answer(tests)
        case.board.sender.write = write
        case.answered(1, "Полил.")
        cards = case.board.data["cards"]
        with clock.on(), unittest.mock.patch.object(case.board, "show_leads", lambda: None):
            while clock.shift < hours * 3600:
                clock.shift += 5
                case.board.leads.step(cards, time.time())
        return sent, case.board.leads.shown(cards)[0]


def refused_all_night(board, folder):
    """#197 from the side of the board: a way to the architect is shut for five and a half hours."""
    def no(tests):
        raise tests.texts.Refusal("board.has_window")
    sent, shown = letters(5.5, no)
    return {"broken": len(sent) > 20 and shown["stage"] == "waits", "seen": {"tries": len(sent), "the work is shown as": shown["stage"], "why is shown": bool(shown["asleep"])}}


def unknown_end(board, folder):
    """It is not seen whether a letter has come, as when the log of a chat is written late."""
    sent, _ = letters(.1, lambda tests: {"state": "unknown"})
    return {"broken": len(sent) > 1, "seen": {"letters about one event in six minutes": len(sent), "different words": len(set(sent))}}


def found_while_read(board, folder):
    """A question about one chat comes while the logs are read: Board.find goes through a table that grows."""
    place = board.Place("Windows", world.home(folder / "home", 400, 1))
    (folder / "data").mkdir()
    made, errors, asked, over = world.quiet(board, folder / "data", [place]), {}, 0, threading.Event()

    def asks():
        nonlocal asked
        while not over.is_set():
            asked += 1
            try:
                made.find(world.key(10 ** 6))
            except board.texts.Refusal:
                pass
            except RuntimeError as error:
                errors[str(error)] = errors.get(str(error), 0) + 1
    asker = threading.Thread(target=asks)
    asker.start()
    made.refresh()
    over.set()
    asker.join()
    made.ledger.close()
    return {"broken": bool(errors), "seen": {"questions": asked, "failed": errors}}


def read_twice(board, folder):
    """Board.find reads a log of Codex in the thread of a question while the reading reads it too. Here both begin at the same moment on purpose."""
    file, wrong, tries = folder / "rollout-2026-12-24T10-00-00-0a1b2c3d-0000-7000-8000-000000000001.jsonl", 0, 40
    line = json.dumps({"timestamp": "2026-12-24T10:00:00Z", "type": "event_msg", "payload": {"type": "note", "text": "грядка " * 20}}) + "\n"
    for _ in range(tries):
        file.write_text(line * 2000, encoding="utf-8", newline="\n")
        chat, together = board.Codex(str(file)), threading.Barrier(2)
        both = [threading.Thread(target=lambda: (together.wait(), chat.update())) for _ in range(2)]
        for t in both:
            t.start()
        for t in both:
            t.join()
        wrong += chat.offset != file.stat().st_size
        chat.update()
    return {"broken": wrong > 0, "seen": {"tries": tries, "the place of reading is wrong": wrong, "right after one more reading": chat.offset == file.stat().st_size}}


def half_a_letter(board, folder):
    """One line of the marks is torn in the middle of a letter, as two programs that write at once leave it. The others are whole."""
    made, _, _ = pair(board, folder)
    good = json.dumps({"id": "a", "col": "later", "at": time.time(), "title": "Полить", "project": "garden-0"}, ensure_ascii=False).encode() + b"\n"
    made.marks.write_bytes(good + good[:60] + b"\xb4\n" + good.replace(b'"a"', b'"b"'))
    try:
        made.refresh()
        return {"broken": False, "seen": {"marks": len([c for c in made.data["left"]])}}
    except Exception as error:
        return {"broken": True, "seen": {"every reading ends with": type(error).__name__, "cards are shown": bool(made.data.get("cards"))}}


def faults(board, work, small=False):
    cases = {"a slow reading looks like the end of work": silence, "a press waits for a Linux and holds the page": press, "a Linux out of the list turns the computer off": lambda b, f: lost(b, f, "not in the list"), "a Linux whose folders are gone turns the computer off": lambda b, f: lost(b, f, "folders"),
             "turned off in the middle of work, #206": forced, "a full disk stops the reading and the start": full_disk_at_night, "a full disk of builds stops the night": full_disk_of_builds,
             "one torn letter in the marks stops the board": half_a_letter, "one job begun twice after a full disk": begun_twice, "a shut way is tried all the night": refused_all_night, "a letter of unknown end is sent again": unknown_end, "a question fails while the logs are read": found_while_read, "one log read by two at once": read_twice}
    found = {}
    for n, (name, does) in enumerate(cases.items()):
        folder = work / str(n)
        folder.mkdir()
        found[name] = does(board, folder)
        world.leave()
        shutil.rmtree(folder, ignore_errors=True)
    return found


# Where the work of architects is kept

WRITER = """import json,sqlite3,sys,time
sys.path.insert(0,sys.argv[1])
from pathlib import Path
import keeping
how,folder=sys.argv[2],Path(sys.argv[3])
body=[{'id':i,'text':'грядка '*200} for i in range(40)]
if how=='json':
    n=0
    print('ready',flush=True)
    while True:
        n+=1
        keeping.write(folder/'plans.json',{'n':n,'plans':body}); keeping.write(folder/'closed.json',{'n':n})
else:
    db=sqlite3.connect(folder/'plans.db',isolation_level=None)
    db.executescript('PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL;CREATE TABLE IF NOT EXISTS kept(name TEXT PRIMARY KEY,body TEXT)')
    n=(db.execute("SELECT body FROM kept WHERE name='closed'").fetchone() or [0])[0]
    print('ready',flush=True)
    while True:
        n=int(n)+1
        db.execute('BEGIN IMMEDIATE'); db.execute("INSERT OR REPLACE INTO kept VALUES('plans',?)",(json.dumps({'n':n,'plans':body}),)); db.execute("INSERT OR REPLACE INTO kept VALUES('closed',?)",(n,)); db.execute('COMMIT')
"""


def killed(board, folder, how, times):
    """A program that writes two things which belong together is killed at any moment."""
    torn = apart = 0
    folder.mkdir()
    for _ in range(times):
        process = subprocess.Popen([sys.executable, "-X", "utf8", "-c", WRITER, str(world.ROOT / "board"), how, str(folder)], stdout=subprocess.PIPE)
        process.stdout.readline()
        time.sleep(random.uniform(.05, .25))
        process.kill()
        process.wait()
        process.stdout.close()
        try:
            if how == "json":
                one, two = (json.loads((folder / f).read_text(encoding="utf-8"))["n"] for f in ("plans.json", "closed.json"))
            else:
                db = sqlite3.connect(folder / "plans.db")
                one = json.loads(db.execute("SELECT body FROM kept WHERE name='plans'").fetchone()[0])["n"]
                two = int(db.execute("SELECT body FROM kept WHERE name='closed'").fetchone()[0])
                db.close()
            apart += one != two
        except (OSError, ValueError, TypeError, sqlite3.Error):
            torn += 1
    return {"killed": times, "cannot be read": torn, "two parts do not agree": apart}


def storage(board, work, small=False):
    """Whole files of JSON, as now, beside a database: time, kills, a full disk, two writers."""
    found, keeping = {"write": []}, board.keeping
    for n in (1, 10) if small else (1, 10, 50):
        every, file = world.plans(n, 20, 200), work / f"{n}.json"

        def synced():
            new = file.with_suffix(".tmp")
            with open(new, "w", encoding="utf-8") as out:
                out.write(json.dumps(every, ensure_ascii=False, indent=1))
                out.flush()
                os.fsync(out.fileno())
            os.replace(new, file)
        db = sqlite3.connect(work / f"{n}.db", isolation_level=None)
        db.executescript("PRAGMA journal_mode=WAL;PRAGMA synchronous=FULL;CREATE TABLE lead(id TEXT PRIMARY KEY,body TEXT)")
        db.executemany("INSERT INTO lead VALUES(?,?)", [(x["id"], json.dumps(x, ensure_ascii=False)) for x in every])
        one, changes = every[0]["id"], iter(range(10 ** 6))         # the same words again would not be written at all
        times = 20 if small else 60
        found["write"].append({"leads": n, "kb": len(json.dumps(every, ensure_ascii=False, indent=1).encode()) // 1024, "json_now_ms": spread(took(lambda: keeping.write(file, every), times)), "json_on_disk_for_sure_ms": spread(took(synced, times)),
                               "database_one_lead_ms": spread(took(lambda: db.execute("UPDATE lead SET body=? WHERE id=?", (json.dumps({**every[0], "at": next(changes)}, ensure_ascii=False), one)), times)), "database_read_all_ms": middle(took(lambda: [json.loads(r[0]) for r in db.execute("SELECT body FROM lead")], 5))})
        db.close()
    times = 5 if small else 40
    found["killed"] = {how: killed(board, work / f"killed-{how}", how, times) for how in ("json", "database")}

    # A database that may not grow is a full disk for it, and its own words tell so.
    db = sqlite3.connect(work / "full.db", isolation_level=None)
    db.execute("CREATE TABLE lead(id INTEGER PRIMARY KEY,body TEXT)")
    db.execute("INSERT INTO lead VALUES(1,'цел')")
    db.execute(f"PRAGMA max_page_count={db.execute('PRAGMA page_count').fetchone()[0]}")
    try:
        db.execute("UPDATE lead SET body=? WHERE id=1", ("грядка " * 10000,))
        said = "ok"
    except sqlite3.Error as error:
        said = str(error)
    kept = db.execute("SELECT body FROM lead").fetchone()[0]
    db.close()
    file = work / "full.json"
    keeping.write(file, ["цел"])
    with full("full"):
        try:
            keeping.write(file, ["новое"])
            told = "ok"
        except ValueError as error:
            told = error.key
    found["full_disk"] = {"json": {"says": told, "the old one is whole": json.loads(file.read_text(encoding="utf-8")) == ["цел"]}, "database": {"says": said, "the old one is whole": kept == "цел"}}

    # The same file written by two threads, and a program that reads it meanwhile.
    def together(readers):
        failed, right, file = {}, [0], work / f"two-{readers}.json"
        keeping.write(file, [0])
        over = time.time() + (1 if small else 3)

        def writes(me):
            while time.time() < over:
                try:
                    keeping.write(file, [me] * 2000)
                    right[0] += 1
                except ValueError as error:
                    name = type(error.given.get("error")).__name__
                    failed[name] = failed.get(name, 0) + 1

        def reads():
            while time.time() < over:
                with contextlib.suppress(OSError):
                    file.read_bytes()
        threads = [threading.Thread(target=writes, args=(i,)) for i in range(1 if readers else 2)] + [threading.Thread(target=reads) for _ in range(readers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return {"written": right[0], "failed": failed}
    found["json_at_once"] = {"two writers": together(0), "a writer and a reader": together(1)}

    found["marks_of_many_programs"] = {"500 each without a pause": marked(work / "fast.jsonl", 8, 50 if small else 500)}
    for writers in (2, 8):
        once = [marked(work / f"once-{writers}-{i}.jsonl", writers, 1) for i in range(3 if small else 20)]
        found["marks_of_many_programs"][f"{writers} at the same moment, one each"] = {"times": len(once), "times something was lost": sum(x["whole"] < x["written"] for x in once), "times the file could not be read": sum(not x["can be read"] for x in once)}
    return found


MARKS = """import sys,time
sys.path.insert(0,sys.argv[1])
import mark
print('ready',flush=True)
sys.stdin.readline()
for i in range(int(sys.argv[4])): mark.write(sys.argv[2],{'id':sys.argv[3]+'-'+str(i),'col':'later','at':1,'title':'Дело','note':'грядка '*150})
"""


def marked(file, writers, each):
    """mark.py is started by every chat for itself, and all add to one file: how many of the lines are whole after that."""
    programs = [subprocess.Popen([sys.executable, "-X", "utf8", "-c", MARKS, str(world.ROOT / "skills" / "board"), str(file), str(w), str(each)], stdin=subprocess.PIPE, stdout=subprocess.PIPE) for w in range(writers)]
    for p in programs:
        p.stdout.readline()
    for p in programs:          # all are ready and begin together
        p.stdin.write(b"go\n")
        p.stdin.flush()
    for p in programs:
        p.communicate()
    whole = set()
    for line in file.read_bytes().split(b"\n"):
        with contextlib.suppress(ValueError, KeyError, TypeError):
            whole.add(json.loads(line)["id"])
    try:
        file.read_text(encoding="utf-8")
        can = True
    except UnicodeDecodeError:
        can = False
    return {"written": writers * each, "whole": len(whole), "can be read": can}


# One version after another over the same data

READS = """import importlib.machinery,importlib.util,json,os,sys
from pathlib import Path
root,folder,home=map(Path,sys.argv[1:4])
loader=importlib.machinery.SourceFileLoader('board',str(root/'bin'/'claude-board'))
board=importlib.util.module_from_spec(importlib.util.spec_from_loader('board',loader)); loader.exec_module(board)
def no(*a,**k): raise OSError('the stand starts nothing')
made=board.Board([board.Place('Windows',home)],folder/'board-cache.json',folder)
made.run=made.popen=no; made.program=lambda name:None; made.awake=lambda:None; made.night.power=None; made.sender.write=lambda given:{'state':'came'}; made.leads.step=lambda*a:None
if hasattr(made,'builds'): made.builds.step=lambda*a:None
made.refresh()
if made.leads.all: made.leads.keep()
made.record([{'id':'later','col':'later','at':1,'title':'Дело','project':'garden-0'}])
L=made.leads.all; chats=lambda x:[x['chat'],*(j['chat'] for j in x['jobs'] if j.get('chat'))]
print(json.dumps({'leads':len(L),'jobs':sum(len(x['jobs']) for x in L),'chats':sum(1 for x in L for c in chats(x) if c.get('session')),'words':sum(len(x.get('words',[])) for x in L),'ears':sum(1 for x in L for c in chats(x) if c.get('ear')),'unknown_kept':all(x.get('from_tomorrow')==1 for x in L),'cards':len(made.data['cards']),'requests':made.ledger.db.execute('SELECT COUNT(*) FROM spent').fetchone()[0]}))
"""


def versions(board, work, small=False):
    """The data of this version are opened by earlier ones and then by this one again."""
    folder, home, found = work / "data", work / "home", []
    world.home(home, 20, 4, 1)
    folder.mkdir()
    every = world.plans(2, 5, 20)
    for i, lead in enumerate(every):
        lead.update(from_tomorrow=1, words=[{"id": f"press-{i:04}", "session": lead["chat"]["session"], "text": "И розы тоже", "files": [], "at": time.time()}])
        lead["chat"]["ear"] = f"ear-{i}"
    (folder / "board-leads.json").write_text(json.dumps(every, ensure_ascii=False), encoding="utf-8")
    tags = [t for t in subprocess.run(["git", "tag", "--sort=-creatordate"], cwd=world.ROOT, capture_output=True, text=True, check=True).stdout.split()]
    earlier = [next((t for t in tags if t.startswith(f"v{v}-")), None) for v in (("1.31.1",) if small else ("1.31.1", "1.30.0", "1.28.0", "1.26.0"))]
    for name in ["this one", *filter(None, earlier), "this one again"]:
        root = world.ROOT
        if name.startswith("v"):
            root = work / name
            root.mkdir()
            packed = subprocess.run(["git", "archive", name, "bin", "board", "skills"], cwd=world.ROOT, capture_output=True, check=True).stdout
            with tarfile.open(fileobj=io.BytesIO(packed)) as files:
                files.extractall(root, filter="data")
        done = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", READS, str(root), str(folder), str(home)], capture_output=True, text=True, encoding="utf-8", timeout=120)
        found.append({"version": name, **(json.loads(done.stdout.splitlines()[-1]) if done.returncode == 0 else {"failed": done.stderr.strip().splitlines()[-1]})})
    return found
