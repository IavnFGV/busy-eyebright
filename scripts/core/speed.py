"""How long the core takes: growth of the history, a slow Linux, many questions at once, the server of an architect, a start anew, the page."""
import contextlib
import http.client
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import world
from world import middle, spread, took

HERE = Path(__file__).resolve().parent


def timed(made, board):
    """Where the time of a reading goes: {part: ms}, filled anew by every reading."""
    parts = {}

    def watch(of, name, label):
        real = getattr(of, name)

        def does(*a, **k):
            began = time.perf_counter()
            try:
                return real(*a, **k)
            finally:
                parts[label] = parts.get(label, 0) + (time.perf_counter() - began) * 1000
        setattr(of, name, does)
    for place in made.fixed:
        for name, label in (("accounts", "settings"), ("live", "sessions"), ("transcripts", "list"), ("codex_logs", "list"), ("antigravity", "list"), ("missing", "list")):
            watch(place, name, label)
    watch(made, "count", "count")
    watch(made, "build", "build")
    watch(made, "watch_over", "watch_over")
    return parts


def growth(board, work, small=False):
    """A reading when nothing has changed, and what a press of a button costs: each of them builds the whole board."""
    found = []
    for chats, leads in ((50, 0), (200, 0), (200, 10)) if small else ((50, 0), (200, 0), (200, 10), (800, 0), (800, 10), (2000, 0), (2000, 40)):
        folder = work / f"growth-{chats}-{leads}"
        place = board.Place("Windows", world.home(folder / "home", chats, 12, 4))
        data = folder / "data"
        data.mkdir()
        if leads:
            (data / "board-leads.json").write_text(json.dumps(world.plans(leads, 20, chats), ensure_ascii=False), encoding="utf-8")
        made = world.quiet(board, data, [place])
        cold, = took(made.refresh)
        parts = timed(made, board)
        again, pieces = [], {}
        for _ in range(7):
            parts.clear()
            again += took(made.refresh)
            for k, v in parts.items():
                pieces.setdefault(k, []).append(v)
        press = took(made.show_leads, 7)
        body = json.dumps(made.data, ensure_ascii=False).encode()
        found.append({"chats": chats, "leads": leads, "cards": len(made.data["cards"]), "cold_ms": round(cold), "again_ms": spread(again), "parts_ms": {k: middle(v) for k, v in pieces.items()}, "press_ms": spread(press),
                      "answer_kb": round(len(body) / 1024), "answer_ms": middle(took(lambda: json.dumps(made.data, ensure_ascii=False).encode(), 5)), "cache_kb": round(made.cache.stat().st_size / 1024), "memory_mb": world.weight()[0]})
        made.ledger.close()
        shutil.rmtree(folder, ignore_errors=True)
    return found


def history(board, work, small=False):
    """One long chat, many marks, many plans: what is read and written whole."""
    chats, marks, leads = [], [], []
    for mb in (1, 10) if small else (1, 10, 50, 200):
        folder = work / f"history-{mb}"
        place = board.Place("Windows", world.home(folder / "home", 1, mb * 1024))
        (folder / "data").mkdir()
        made = world.quiet(board, folder / "data", [place])
        cold, = took(made.refresh)
        session, path = world.key(0), next(iter(made.chats))
        with open(path, "a", encoding="utf-8", newline="\n") as out:
            out.write(world.row(session, "new", time.time(), "user", "Ещё грядку", "D:\\projects\\garden-0"))
        chats.append({"mb": mb, "cold_ms": round(cold), "one_line_more_ms": round(took(made.refresh)[0], 1), "again_ms": middle(took(made.refresh, 5)), "last_page_ms": middle(took(lambda: made.feed(session), 5)),
                      "letter_in_whole_log_ms": middle(took(lambda: made.sender.came(session, "такого письма нет"), 3)), "letter_from_its_place_ms": middle(took(lambda: made.sender.came(session, "такого письма нет", since=os.path.getsize(path) - 2000), 3))})
        made.ledger.close()
        shutil.rmtree(folder, ignore_errors=True)
    for events in (1000, 10000) if small else (1000, 10000, 100000):
        folder = work / f"marks-{events}"
        place = board.Place("Windows", world.home(folder / "home", 1, 1))
        (folder / "data").mkdir()
        made = world.quiet(board, folder / "data", [place])
        with open(made.marks, "w", encoding="utf-8", newline="\n") as out:
            for i in range(events):
                out.write(json.dumps({"id": f"m{i // 2}", "col": "ok" if i % 2 else "later", "at": time.time() - 30 * 86400 + i, "project": f"garden-{i % 20}", "title": f"Дело {i // 2}", "note": "Что уже известно. " * 10}, ensure_ascii=False) + "\n")
        made.refresh()
        marks.append({"events": events, "kb": made.marks.stat().st_size // 1024, "read_whole_ms": middle(took(lambda: board.mark.read(made.marks), 3)), "again_ms": middle(took(made.refresh, 3)), "press_ms": middle(took(made.show_leads, 3))})
        made.ledger.close()
        shutil.rmtree(folder, ignore_errors=True)
    for n in (1, 10) if small else (1, 10, 50):
        file = work / f"plans-{n}.json"
        every = world.plans(n, 20, 200)
        leads.append({"leads": n, "jobs": n * 20, "kb": len(json.dumps(every, ensure_ascii=False, indent=1).encode()) // 1024, "write_ms": spread(took(lambda: board.keeping.write(file, every), 30))})
    return {"one_chat": chats, "marks": marks, "plans": leads}


def reach(board, folder, place, delay):
    """(ms of every reading, questions to the disk of the Linux in one, and the same of a press of a button) when each of them takes so long."""
    slow = world.Slow(place.home.parent.parent, delay)
    windows = board.Place("Windows", folder / "windows")
    made = world.quiet(board, folder / f"data-{delay}", [windows, place])
    with slow.on():
        made.refresh()
        slow.calls = 0
        again = took(made.refresh, 2 if delay >= .02 else 5)
        calls, slow.calls = slow.calls // len(again), 0
        press = took(made.show_leads, 3)
        asked = slow.calls // 3
    made.ledger.close()
    return again, calls, press, asked


def linux(board, work, small=False):
    """Windows and a Linux, which answers slowly. apart: the same two places read by two boards at once, as if each had its own reader."""
    found, chats = [], 40 if small else 100
    for delay in (0, .005) if small else (0, .001, .005, .02):
        folder = work / f"linux-{int(delay * 1000)}"
        world.home(folder / "windows", chats, 8, 2)
        place = board.Place("Ubuntu", world.home(folder / "linux", chats, 8, 2, linux=True, first=5000), str(folder / "linux" / "proc"))
        (folder / f"data-{delay}").mkdir()
        again, calls, press, asked = reach(board, folder, place, delay)
        for name in ("one", "two"):
            (folder / name).mkdir()
        one, two = world.quiet(board, folder / "one", [board.Place("Windows", folder / "windows")]), world.quiet(board, folder / "two", [place])
        slow = world.Slow(place.home.parent.parent, delay)
        with slow.on():
            one.refresh()
            two.refresh()
            beside = threading.Thread(target=two.refresh)
            beside.start()
            apart = took(one.refresh, 5)
            beside.join()
            real_one = middle(took(lambda: os.stat(place.home), 20))
        for made in (one, two):
            made.ledger.close()
        pause = min(30, max(5, 3 * middle(again) / 1000))
        found.append({"delay_ms": delay * 1000, "one_question_ms": real_one, "chats_each": chats, "questions": calls, "reading_ms": middle(again), "press_questions": asked, "press_ms": middle(press), "windows_is_old_s": round(middle(again) / 1000 + pause, 1), "apart_windows_ms": spread(apart)})
        shutil.rmtree(folder, ignore_errors=True)
    # Nothing answers at all for three seconds.
    folder = work / "linux-stall"
    world.home(folder / "windows", 20, 4, 1)
    place = board.Place("Ubuntu", world.home(folder / "linux", 20, 4, 1, linux=True, first=5000), str(folder / "linux" / "proc"))
    (folder / "data").mkdir()
    made, slow = world.quiet(board, folder / "data", [board.Place("Windows", folder / "windows"), place]), world.Slow(place.home.parent.parent)
    with slow.on():
        made.refresh()
        slow.gate.clear()
        threading.Timer(3, slow.gate.set).start()
        stall, = took(made.refresh)
    made.ledger.close()
    shutil.rmtree(folder, ignore_errors=True)
    return {"made_up_delay": found, "silent_for_3_s_reading_ms": round(stall)}


def ninep(board, work, small=False, distro=None):
    """The same through the real way into a Linux, on made-up chats in its /tmp."""
    if not distro:
        return "needs --wsl <the name of a Linux that runs>"
    chats = 50 if small else 100
    run = lambda *args: subprocess.run(["wsl.exe", "-d", distro, "-e", *args], capture_output=True, timeout=120, stdin=subprocess.DEVNULL, check=True, creationflags=0x08000000).stdout.decode().strip()
    world.home(work / "ninep", chats, 8, 2, linux=True, first=5000)
    far = run("mktemp", "-d", "/tmp/eyebright-stand-XXXXXXXX")
    try:
        whole = str(work / "ninep").replace("\\", "/")
        run("cp", "-rp", f"/mnt/{whole[0].lower()}{whole[2:]}/home", f"/mnt/{whole[0].lower()}{whole[2:]}/proc", far)
        root = Path(rf"\\wsl.localhost\{distro}" + far.replace("/", "\\"))
        folder = work / "ninep-data"
        folder.mkdir()
        world.home(folder / "windows", chats, 8, 2)
        made, slow = world.quiet(board, folder, [board.Place("Windows", folder / "windows"), board.Place(distro, root / "home" / "a", str(root / "proc"))]), world.Slow(root)
        with slow.on():
            cold, = took(made.refresh)
            slow.calls = 0
            again = took(made.refresh, 10)
            calls = slow.calls // 10
        (folder / "alone").mkdir()
        alone = world.quiet(board, folder / "alone", [board.Place("Windows", folder / "windows")])
        alone.refresh()
        windows = took(alone.refresh, 10)
        # Something else works in the Linux: eight readers of its /usr, they end by themselves.
        load = subprocess.Popen(["wsl.exe", "-d", distro, "-e", "timeout", "20", "sh", "-c", "end=$(($(date +%s)+12)); for i in 1 2 3 4 5 6 7 8; do (while [ $(date +%s) -lt $end ]; do find /usr/share -type f -size -64k 2>/dev/null | head -4000 | xargs cat >/dev/null 2>&1; done) & done; wait"],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000000)
        time.sleep(2)
        busy = took(made.refresh, 10)
        load.wait(60)
        made.ledger.close()
        alone.ledger.close()
        one = (middle(again) - middle(windows)) / max(1, calls)
        return {"chats_each": chats, "cold_ms": round(cold), "windows_alone_ms": spread(windows), "both_ms": spread(again), "both_while_linux_is_busy_ms": spread(busy), "questions": calls, "one_question_ms": round(one, 3)}
    finally:
        run("rm", "-rf", "--", far)
        shutil.rmtree(work / "ninep", ignore_errors=True)
        shutil.rmtree(work / "ninep-data", ignore_errors=True)


def ask(port, path, body=None):
    link = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    try:
        link.request("POST" if body is not None else "GET", path, body, {"Content-Type": "application/json"} if body is not None else {})
        answer = link.getresponse()
        said = answer.read()
        if answer.status != 200:
            raise OSError(f"{answer.status} {said[:200]}")
        return said
    finally:
        link.close()


@contextlib.contextmanager
def served(home, mode, *more):
    """A board in a program of its own, as in life. mode: still, or always reading."""
    process = subprocess.Popen([sys.executable, "-X", "utf8", str(HERE / "run.py"), "--serve", str(home), mode, *more], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={**os.environ, **world.dressed(home)})
    try:
        yield process, json.loads(process.stdout.readline())["port"]
    finally:
        process.stdin.close()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            process.kill()


def crowd(port, clients, seconds, path, press=False):
    """So many ask at once without a pause."""
    answers, pressed, failed, end, lock = [], [], [], time.time() + seconds, threading.Lock()

    def one():
        while time.time() < end:
            began = time.perf_counter()
            try:
                ask(port, path)
                with lock:
                    answers.append((time.perf_counter() - began) * 1000)
            except OSError as error:
                with lock:
                    failed.append(type(error).__name__)

    def presses():
        while time.time() < end:
            pressed.extend(took(lambda: ask(port, "/api/builds", b'{"folded": false}')))
            time.sleep(.1)
    all_ = [threading.Thread(target=one) for _ in range(clients)] + ([threading.Thread(target=presses)] if press else [])
    for t in all_:
        t.start()
    for t in all_:
        t.join()
    return {**spread(answers), "per_second": round(len(answers) / seconds), "failed": len(failed), **({"press_ms": spread(pressed)} if press else {})}


def questions(board, work, small=False):
    """Answers of the board to one, eight and thirty-two who ask at once."""
    found, seconds = [], 1 if small else 2
    for chats in (200,) if small else (200, 800):
        home = work / f"http-{chats}"
        world.home(home, chats, 12, 4)
        for mode in ("still", "reads"):
            with served(home, mode) as (process, port):
                began = world.weight(process.pid)[1], time.time()
                for clients in (1, 8) if small else (1, 8, 32):
                    found.append({"chats": chats, "board": mode, "ask": clients, "what": "/api/board", **crowd(port, clients, seconds, "/api/board")})
                found.append({"chats": chats, "board": mode, "ask": 1, "what": "/api/state", **crowd(port, 1, seconds, "/api/state")})
                found.append({"chats": chats, "board": mode, "ask": 8, "what": "/api/board and presses", **crowd(port, 8, seconds, "/api/board", press=True)})
                memory, spent = world.weight(process.pid)
                found[-1].update(memory_mb=memory, processor_share=round((spent - began[0]) / (time.time() - began[1]), 2))
        with served(home, "queue") as (process, port):
            for clients in (8,) if small else (8, 32):
                found.append({"chats": chats, "board": "still, a line of 128", "ask": clients, "what": "/api/board", **crowd(port, clients, seconds, "/api/board")})
        shutil.rmtree(home, ignore_errors=True)
    return found


def tools(board, work, small=False):
    """The server of an architect as its program starts it, and many ears that wait for a letter."""
    home = work / "mcp"
    world.home(home, 200, 12, 4)
    (home / "stand").mkdir()
    (home / "stand" / "board-leads.json").write_text(json.dumps(world.plans(5, 20, 200), ensure_ascii=False), encoding="utf-8")
    found = {}
    for mode in ("still", "reads"):
        with served(home, mode) as (process, port):
            paper = home / f"paper-{mode}.json"
            paper.write_text(json.dumps({"port": port, "token": f"{0:032x}", "wakes": True}))
            began = time.perf_counter()
            server = subprocess.Popen([sys.executable, "-X", "utf8", str(world.ROOT / "board" / "architect.py"), str(paper)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)

            def call(method, n=iter(range(10**6)), **params):
                server.stdin.write(json.dumps({"jsonrpc": "2.0", "id": next(n), "method": method, "params": params}).encode() + b"\n")
                server.stdin.flush()
                return json.loads(server.stdout.readline())
            call("initialize")
            ready = (time.perf_counter() - began) * 1000
            names = [t["name"] for t in call("tools/list")["result"]["tools"]]
            told = call("tools/call", name="state", arguments={})["result"]
            found[mode] = {"start_ms": round(ready), "tools": len(names), "refused": told["isError"], "state_ms": spread(took(lambda: call("tools/call", name="state", arguments={}), 20 if small else 60)), "memory_mb": world.weight(server.pid)[0]}
            server.stdin.close()
            server.wait(5)
    found["ears"] = []
    for ears in (0, 10) if small else (0, 10, 60):
        with served(home, "still", str(ears)) as (process, port):
            waits = [threading.Thread(target=ask, args=(port, "/api/ear", json.dumps({"token": f"ear-{i}", "ear": f"me-{i}", "began": 1}).encode()), daemon=True) for i in range(ears)]
            for t in waits:
                t.start()
            time.sleep(2)
            before, began = world.weight(process.pid)[1], time.time()
            answers = crowd(port, 1, 2 if small else 5, "/api/state")
            found["ears"].append({"ears": ears, "processor_share": round((world.weight(process.pid)[1] - before) / (time.time() - began), 3), "state_ms": {k: answers[k] for k in ("p50", "p95")}, "memory_mb": world.weight(process.pid)[0]})
            for t in waits:
                t.join(30)
    shutil.rmtree(home, ignore_errors=True)
    return found


def service(board, work, small=False):
    """The real program of the board, as the window starts it: from the start to the first cards, after a kill too."""
    found = []
    for chats in (200,) if small else (200, 800):
        home = work / f"service-{chats}"
        world.home(home, chats, 60)
        data = home / "stand"

        def life(how):
            began = time.perf_counter()
            process = subprocess.Popen([sys.executable, "-X", "utf8", str(world.ROOT / "bin" / "claude-board"), "--child", "--stand", "--port", "0", "--data", str(data)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       env={**os.environ, **world.dressed(home), "PATH": str(home)})
            port = json.loads(process.stdout.readline())["port"]
            hears = time.perf_counter() - began
            threading.Thread(target=process.stdout.read, daemon=True).start()
            while not json.loads(ask(port, "/api/state"))["ready"]:
                time.sleep(.02)
            ready = time.perf_counter() - began
            time.sleep(1)
            memory = world.weight(process.pid)[0]
            left = time.perf_counter()
            process.kill() if how == "killed" else process.stdin.close()
            process.wait(10)
            return {"hears_ms": round(hears * 1000), "cards_ms": round(ready * 1000), "ends_ms": round((time.perf_counter() - left) * 1000), "memory_mb": memory}
        first = life("killed")
        # The cache is written after the first reading, so a killed one begins from it too.
        found.append({"chats": chats, "log_mb": round(chats * 60 / 1024), "first": first, "after_kill": life("closed"), "after_close": life("closed")})
        (data / "board-cache.json").unlink()
        found[-1]["without_cache"] = life("closed")
        shutil.rmtree(home, ignore_errors=True)
    return found


PROBE = """<script>addEventListener('load',async()=>{const wait=ms=>new Promise(r=>setTimeout(r,ms)),mid=a=>a.sort((x,y)=>x-y)[a.length>>1];for(let i=0;i<300&&!D;i++)await wait(50);await wait(500);
const lay=()=>document.body.offsetHeight,time=f=>{const a=performance.now();f();lay();return performance.now()-a},ms=[],nodes=[];
let n=0;const o=new MutationObserver(l=>{for(const m of l)n+=[...m.addedNodes].reduce((s,x)=>s+1+(x.querySelectorAll?.('*').length||0),0)});for(const q of ['#leads','#board'])o.observe($(q),{childList:true,subtree:true});
for(let i=0;i<15;i++){D.cards[D.cards.length-1].title='Чужая карточка '+i;n=0;ms.push(time(draw));await wait(0);nodes.push(n)}
const lead=$('#leads').firstElementChild;D.cards[D.cards.length-1].title='Ещё раз';draw();
const same=lead?lead===$('#leads').firstElementChild:null,only=[];if(lead)for(let i=0;i<15;i++)only.push(time(()=>PLANS.draw({project:fp,account:fa,agent:fg,open:beside.cur?.session})));
const text=JSON.stringify(D),parse=[],compare=[];for(let i=0;i<7;i++){parse.push(time(()=>JSON.parse(text)));compare.push(time(()=>JSON.stringify([D.cards,D.skills,D.limits,D.planned,D.asking,D.left,D.leads,D.builds,D.unwanted,D.night])))}
await fetch('/probe',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cards:D.cards.length,leads:(D.leads||[]).length,nodes:document.querySelectorAll('*').length,draw_ms:mid(ms),draw_max_ms:Math.max(...ms),new_nodes:mid(nodes),plan_is_the_same_node:same,only_plans_ms:only.length?mid(only):null,parse_ms:mid(parse),compare_ms:mid(compare)})})})</script>"""


def page(board, work, small=False):
    """The real page in Edge without a window: one card of another project changes, and what is drawn anew."""
    edge = next((p for p in (Path(os.environ.get(k, "")) / "Microsoft" / "Edge" / "Application" / "msedge.exe" for k in ("ProgramFiles(x86)", "ProgramFiles")) if p.is_file()), None)
    if not edge:
        return "no Edge here"
    found = []
    for chats, leads in ((50, 0), (200, 10)) if small else ((50, 0), (200, 0), (200, 10), (800, 10), (800, 40)):
        home = work / f"page-{chats}-{leads}"
        world.home(home, chats, 4, 4)
        (home / "stand").mkdir()
        if leads:
            (home / "stand" / "board-leads.json").write_text(json.dumps(world.plans(leads, 10, chats), ensure_ascii=False), encoding="utf-8")
        with served(home, "still") as (process, port):
            browser = subprocess.Popen([str(edge), "--headless=new", "--disable-gpu", "--no-first-run", "--disable-extensions", "--disable-sync", f"--user-data-dir={home / 'edge'}", "--window-size=1400,900", f"http://127.0.0.1:{port}/?lang=ru"],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                end, told = time.time() + 60, b"null"
                while told == b"null" and time.time() < end:
                    time.sleep(.3)
                    told = ask(port, "/probe")
                found.append({"chats": chats, **(json.loads(told) or {"failed": "the page has said nothing"})})
            finally:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(browser.pid)], capture_output=True, creationflags=0x08000000)
        time.sleep(1)
        shutil.rmtree(home, ignore_errors=True)
    return found


def language(board, work, small=False):
    """The same logs read by Python and by .NET: what a core in another language could win."""
    folder = work / "language"
    world.home(folder, 100 if small else 400, 200)
    files = [str(f) for f in folder.rglob("*.jsonl")]
    size = sum(os.path.getsize(f) for f in files)

    def plain():
        for f in files:
            with open(f, "rb") as lines:
                for line in lines:
                    json.loads(line)

    def board_reads():
        for f in files:
            board.Chat(f).update()
    found = {"files": len(files), "mb": round(size / 1e6, 1), "python_stat_ms": middle(took(lambda: [os.stat(f) for f in files], 7)), "python_json_ms": middle(took(plain, 3)), "python_board_ms": middle(took(board_reads, 3))}
    done = subprocess.run(["dotnet", "run", str(HERE / "read.cs"), "--", str(folder)], capture_output=True, text=True, encoding="utf-8", timeout=300)
    found["dotnet"] = json.loads(done.stdout.strip().splitlines()[-1]) if done.returncode == 0 else f"failed: {done.stderr[-300:] or done.stdout[-300:]}"
    shutil.rmtree(folder, ignore_errors=True)
    return found


def readers(board, work, small=False):
    """What it costs to give a source a program of its own instead of a thread."""
    folder = work / "readers"
    place = board.Place("Windows", world.home(folder / "home", 200, 12, 4))
    (folder / "data").mkdir()
    made = world.quiet(board, folder / "data", [place])
    made.refresh()
    facts = {p: c.save() for p, c in made.chats.items()}
    begun = took(lambda: subprocess.run([sys.executable, "-X", "utf8", "-c", f"import sys;sys.path.insert(0,{str(HERE)!r});import world;world.load()"], check=True), 5)
    thread = took(lambda: (t := threading.Thread(target=lambda: None), t.start(), t.join()), 50)
    wire = took(lambda: json.loads(json.dumps(facts, ensure_ascii=False).encode()), 7)
    made.ledger.close()
    shutil.rmtree(folder, ignore_errors=True)
    return {"program_start_ms": middle(begun), "thread_start_ms": middle(thread), "facts_of_200_chats_kb": len(json.dumps(facts, ensure_ascii=False).encode()) // 1024, "over_the_wire_ms": middle(wire)}
