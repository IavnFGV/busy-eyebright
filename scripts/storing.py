"""Whole files of JSON, as in 1.31.2, beside the database of board/storing.py: time, kills, a full disk, and real earlier versions over the same data. docs/storing.md

python -X utf8 scripts/storing.py [--out results.json]     about a minute; the earlier versions need the tags of git

Everything is made up and lies in a folder of its own, which is taken away at the end. No agent is started, and there is no way to turn the computer off.
"""
import argparse
import io
import json
import os
import platform
import random
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest.mock
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "board"), str(ROOT / "skills" / "board")]
import joining  # noqa: E402
import keeping  # noqa: E402
import storing  # noqa: E402
import texts  # noqa: E402

KINDS, TIMES, KILLS = {"board-leads": list, "board-led": dict}, 100, 40
VERSIONS = "1.31.2", "1.31.1", "1.30.0", "1.28.0", "1.26.0"


def plans(n, jobs=20):
    chat = lambda i, k: {"agent": "claude", "account": "anna@example.com", "model": "opus", "copy": False, "session": f"{i:08x}-0000-4000-8000-{k:012x}", "asked": time.time() - 7200}
    return [{"id": f"lead-{i:04}", "at": time.time() - i, "token": f"{i:032x}", "place": "Windows" if os.name == "nt" else "Linux", "folder": "D:\\projects\\garden", "project": "garden", "git": False, "lang": "ru", "title": f"Большой сад {i}",
             "text": "Полей весь сад и расскажи, как прошло. " * 50, "chat": chat(i, 0), "may": [{"agent": "claude", "account": "anna@example.com", "model": "opus"}], "marks": [], "split": False, "put": [], "over": None, "wakes": True, "heard": {},
             "jobs": [{"id": str(j + 1), "title": f"Грядка {i}-{j}", "state": "ok", "said": "Проверено на грядке. " * 10, "chat": chat(i, j + 1), "past": []} for j in range(jobs)]} for i in range(n)]


def spread(*ways):
    """All the ways in turn, so that whatever else the computer does falls on each of them."""
    found = [[] for _ in ways]
    for n in range(TIMES):
        for does, times in zip(ways, found):
            began = time.perf_counter()
            does(n)
            times.append((time.perf_counter() - began) * 1000)
    return [{"p50": round(t[TIMES // 2], 1), "p95": round(t[int(TIMES * .95)], 1), "max": round(t[-1], 1)} for t in map(sorted, found)]


def speed(work):
    """One change of one job, and the opening at a start."""
    rows = []
    for n in (1, 10, 50):
        every, old, new = plans(n), work / f"old-{n}", work / f"new-{n}"
        old.mkdir(), new.mkdir()

        def touch(k):
            every[0]["at"] = k

        def files(k):
            touch(k)
            keeping.write(old / "board-leads.json", every)
        store = storing.Store(new, KINDS)

        def database(k):
            touch(k)
            store.save({"board-leads": {x["id"]: x for x in every}, "board-led": {}})
        one, both = spread(files, database)
        opens = [x["p50"] for x in spread(lambda k: keeping.read(old / "board-leads.json", list), lambda k: storing.Store(new, KINDS).read("board-leads"))]
        rows.append({"plans": n, "json_ms": one, "database_and_files_ms": both, "json_open_ms": opens[0], "database_open_ms": opens[1], "json_kb": (old / "board-leads.json").stat().st_size // 1024, "database_kb": (new / "board-state.db").stat().st_size // 1024})
    return rows


WRITER = """import sys
sys.path.insert(0,sys.argv[1])
from pathlib import Path
import keeping
how,folder=sys.argv[2],Path(sys.argv[3])
rows=lambda n:{str(i):{'id':str(i),'n':n,'text':'грядка '*200} for i in range(40)}
if how=='database':
    import storing
    store=storing.Store(folder,{'board-leads':list,'board-led':dict})
n=max([0,*keeping.read(folder/'board-led.json',dict).values()])
print('ready',flush=True)
while True:
    n+=1
    if how=='database': store.save({'board-leads':rows(n),'board-led':{'n':n}})
    else: keeping.write(folder/'board-leads.json',list(rows(n).values())); keeping.write(folder/'board-led.json',{'n':n})
"""


def killed(folder, how):
    """A program that writes two things which belong together is killed at any moment, and the next one goes on from what is left."""
    folder.mkdir()
    apart = damaged = back = last = 0
    for _ in range(KILLS):
        process = subprocess.Popen([sys.executable, "-B", "-X", "utf8", "-c", WRITER, str(ROOT / "board"), how, str(folder)], stdout=subprocess.PIPE)
        process.stdout.readline()
        time.sleep(random.uniform(.03, .2))
        process.kill()
        process.wait()
        process.stdout.close()
        try:
            if how == "database":
                store = storing.Store(folder, KINDS)
                leads, away = list(store.read("board-leads").values()), store.read("board-led")
            else:
                leads, away = (json.loads(file.read_text(encoding="utf-8")) if file.exists() else kind() for file, kind in ((folder / f"{name}.json", kind) for name, kind in KINDS.items()))
            now = away.get("n", 0)          # killed before the very first change: there is nothing yet
            apart += ({x["n"] for x in leads} or {0}) != {now}
            back += now < last
            last = now
        except (OSError, ValueError, KeyError, sqlite3.Error):
            damaged += 1
    return {"killed": KILLS, "changes": last, "cannot_be_read": damaged, "two_parts_do_not_agree": apart, "went_back": back, "taken_for_another_version": len(list(folder.glob("*.before-*")))}


def full(folder):
    """A database that may not grow is a full disk for it, in its own words."""
    folder.mkdir()
    store, every, real = storing.Store(folder, KINDS), plans(1), storing.Store.connect
    store.save({"board-leads": {x["id"]: x for x in every}, "board-led": {"a": [1, "x"]}})
    print_of = lambda: {p.name: p.read_bytes() for p in folder.glob("board-le*.json")}
    before, told = print_of(), None

    def connect(me):
        db = real(me)
        db.execute(f"PRAGMA max_page_count={db.execute('PRAGMA page_count').fetchone()[0]}")
        return db
    with unittest.mock.patch.object(storing.Store, "connect", connect):
        try:
            store.save({"board-leads": {x["id"]: x for x in plans(30)}, "board-led": {}})
        except texts.Refusal as error:
            told = f"{error.key}: {error.given['error']}"
    again = storing.Store(folder, KINDS)
    return {"the_person_is_told": told, "both_parts_are_as_before": list(again.read("board-leads").values()) == every and again.read("board-led") == {"a": [1, "x"]} and print_of() == before}


# What every version does with the same data. It is the real code of that version, on a home where nobody works.
READS = """import importlib.machinery,importlib.util,json,sys,time
from pathlib import Path
root,folder,home,name=*map(Path,sys.argv[1:4]),sys.argv[4]
loader=importlib.machinery.SourceFileLoader('board',str(root/'bin'/'claude-board'))
board=importlib.util.module_from_spec(importlib.util.spec_from_loader('board',loader)); loader.exec_module(board)
begun=[]
def no(*a,**k): begun.append(1); raise OSError('the stand starts nothing')
made=board.Board([board.Place('Windows' if board.WIN else 'Linux',home)],folder/'board-cache.json',folder)
made.run=made.popen=made.sender.begin=made.sender.write=no; made.program=lambda name:None; made.awake=lambda:None; made.night.power=None; made.leads.begin=lambda job:None; made.leads.port=1
if hasattr(made,'builds'): made.builds.step=lambda*a:None
made.refresh()
L=made.leads; chats=lambda x:[x['chat'],*x.get('past',[]),*(c for j in x['jobs'] for c in (*j.get('past',[]),j.get('chat')) if c)]; lead=L.all[0]; job=next(j for j in lead['jobs'] if j['id']=='2')
told={'works':len(L.all),'titles':[x['title'] for x in L.all],'jobs':sum(len(x['jobs']) for x in L.all),'chats':sum(1 for x in L.all for c in chats(x) if c.get('session')),'words':[w['text'] for w in lead['words']],'unknown_fields':lead.get('from_tomorrow')==1,
      'put_away':len(getattr(L,'away',' ')),'begun_before_the_stop':L.job(job,made.data['cards'])[0],'its_key':job['chat'].get('try'),'night':made.night.now.get('why'),'begun_here':len(begun)}
lead['title']='Сад после '+name; L.keep()
made.ledger.db.close()
print(json.dumps(told))
"""


def versions(work):
    """This version, every earlier one after it, and this one again. Each renames the first work, and a helper was being begun when the board was closed."""
    folder, home, found = work / "data", work / "home", []
    folder.mkdir()
    (home / ".claude" / "projects").mkdir(parents=True)
    every = plans(2, 5)
    every[0].update(from_tomorrow=1, words=[{"id": "press-0001", "session": every[0]["chat"]["session"], "text": "И розы тоже", "files": [], "at": time.time()}])
    every[0]["jobs"][1].update(state="given", chat={"agent": "codex", "account": None, "model": "x", "copy": False, "session": None, "asked": time.time(), "begins": time.time(), "try": "call-0001"})
    keeping.write(folder / "board-leads.json", every)
    keeping.write(folder / "board-led.json", {"s": [1, "Сад"]})
    keeping.write(folder / "board-night.json", {"since": 1, "seen": 2, "restart": True, "off": True, "force": False, "chats": {}})       # a night that the end of the program has broken off
    tags = subprocess.run(["git", "tag", "--sort=-creatordate"], cwd=ROOT, capture_output=True, text=True).stdout.split()
    earlier = [next((t for t in tags if t.startswith(f"v{v}-")), None) for v in VERSIONS]
    env = {**os.environ, "HOME": str(home), "USERPROFILE": str(home), "LOCALAPPDATA": str(home / "Local"), "APPDATA": str(home / "Roaming"), "CODEX_HOME": str(home / ".codex")}
    order = ["this one"] + [x for t in filter(None, earlier) for x in (t, "this one")]
    for tag in filter(None, earlier):
        packed = subprocess.run(["git", "archive", tag, "bin", "board", "skills"], cwd=ROOT, capture_output=True, check=True).stdout
        with tarfile.open(fileobj=io.BytesIO(packed)) as files:
            files.extractall(work / tag, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    title = every[0]["title"]
    for n, name in enumerate(order):
        done = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", READS, str(ROOT if name == "this one" else work / name), str(folder), str(home), str(n)], capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
        if done.returncode:
            found.append({"version": name, "failed": done.stderr.strip().splitlines()[-1]})
            continue
        told = json.loads(done.stdout.splitlines()[-1])
        right = told == {"works": 2, "titles": [title, every[1]["title"]], "jobs": 10, "chats": 11, "words": ["И розы тоже"], "unknown_fields": True, "put_away": 1, "begun_before_the_stop": "works", "its_key": "call-0001", "night": "closed", "begun_here": 0}
        found.append({"version": name, "all_is_there": right, **({} if right else {"told": told})})
        title = f"Сад после {n}"
    return {"versions": found, "behind": behind(work, [t for t in earlier if t], env, home)}


def behind(work, tags, env, home):
    """The file is one change behind the database: a helper and a second work were begun here, and the night was ended. Then an earlier version goes on from the file."""
    kinds, settle, found = {**KINDS, "board-night": dict}, {"board-leads": joining.lead, "board-led": joining.put_away}, []
    for tag in tags:
        for how in ("no room", "stopped"):
            folder = work / f"behind-{tag}-{how[:2]}"
            folder.mkdir()
            one, two = plans(2, 5)
            one["jobs"][1].update(state="given")
            one["words"] = []
            on = {"since": 10, "seen": 20, "restart": True, "off": True, "force": True, "chats": {}}
            rows = lambda *leads, night: {"board-leads": {x["id"]: x for x in leads}, "board-led": {"s": [1, "Сад"]}, "board-night": night}
            store = storing.Store(folder, kinds)
            store.save(rows(one, night=on))
            helper = {"agent": "codex", "account": None, "model": "x", "copy": False, "session": None, "asked": time.time(), "begins": time.time(), "try": "call-0001"}
            one = {**one, "jobs": [*one["jobs"], {"id": "6", "title": "Новая грядка", "state": "given", "chat": helper}]}
            with unittest.mock.patch.object(storing.Store, *(("prepare", lambda *_: False) if how == "no room" else ("deliver", lambda *_: None))):
                store.save(rows(one, two, night={**on, "over": 30, "why": "person"}))
            done = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", READS, str(work / tag), str(folder), str(home), tag], capture_output=True, text=True, encoding="utf-8", env=env, timeout=120)
            begun = json.loads(done.stdout.splitlines()[-1])["begun_here"] if not done.returncode else done.stderr.strip().splitlines()[-1]
            leads = storing.Store(folder, KINDS, settle)
            night = storing.Store(folder, {"board-night": dict}, whole=joining.night).read("board-night")
            kept = list(leads.read("board-leads").values())
            right = [x["title"] for x in kept] == ["Сад после " + tag, two["title"]] and kept[0]["jobs"][-1].get("chat", {}).get("try") == "call-0001" and bool(night.get("over")) and begun == 0 and not leads.trouble and not leads.clashes()
            found.append({"version": tag, "how": how, "both_changes_are_there": right, **({} if right else {"begun_here": begun, "titles": [x["title"] for x in kept], "night": night, "clashes": leads.clashes()})})
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", type=Path)
    a, began = parser.parse_args(), time.time()
    with tempfile.TemporaryDirectory(prefix="eyebright-storing-") as folder:
        work = Path(folder)
        for name in ("speed", "versions"):
            (work / name).mkdir()
        found = {"about": {"version": (ROOT / "VERSION").read_text().strip(), "day": time.strftime("%Y-%m-%d"), "python": platform.python_version(), "sqlite": sqlite3.sqlite_version, "system": platform.platform()}, "speed": speed(work / "speed")}       # alone: the rest would disturb it
        with ThreadPoolExecutor() as pool:
            rest = {"killed_json": pool.submit(killed, work / "killed-json", "json"), "killed_database": pool.submit(killed, work / "killed-database", "database"), "full_disk": pool.submit(full, work / "full"), "versions": pool.submit(versions, work / "versions")}
        found.update({name: job.result() for name, job in rest.items()})
        found.update(found.pop("versions"))
    text = json.dumps(found, ensure_ascii=False, indent=1)
    print(text, f"\n{time.time() - began:.0f} s", flush=True)
    if a.out:
        a.out.write_text(text + "\n", encoding="utf-8", newline="\n")
    good = not any(found["killed_database"][k] for k in ("cannot_be_read", "two_parts_do_not_agree", "went_back", "taken_for_another_version")) and found["full_disk"]["the_person_is_told"] and found["full_disk"]["both_parts_are_as_before"]
    return 0 if good and all(v.get("all_is_there") for v in found["versions"]) and all(v["both_changes_are_there"] for v in found["behind"]) else 1


if __name__ == "__main__":
    sys.exit(main())
