"""How old Windows gets beside a slow, silent or missing Linux, and what a reading costs. Made-up chats only, about a minute. docs/observing.md

python -X utf8 scripts/sources.py            the reading of now and the one of 1.31 side by side
python -X utf8 scripts/sources.py silent gone   only these of cost, fast, slow, silent, gone
Nothing real is asked: no WSL, no network, no program is started, and there is no way to turn the computer off.
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest.mock
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_observing import Hold, board  # noqa: E402

LOOP = 22       # seconds the loop of the service runs with its own pauses


class Slow(Hold):
    delay = 0

    def ask(self, path):
        if self.delay and isinstance(path, (str, os.PathLike)) and os.fspath(path).startswith(self.under):
            time.sleep(self.delay)
        if threading.current_thread() is threading.main_thread() and not self.gate.is_set() and os.fspath(path).startswith(self.under):
            self.reached.set()
            self.gate.wait(30)          # the former reading stands here
            return
        super().ask(path)


def home(root, chats, first, cwd):
    for name in ("projects/p", "sessions"):
        (root / ".claude" / name).mkdir(parents=True)
    now = time.time()
    for n in range(chats):
        key = str(uuid.UUID(int=first + n))
        at = now - 60 - n * 300
        said = lambda kind, text, when: json.dumps({"type": kind, "timestamp": datetime.fromtimestamp(when, timezone.utc).isoformat().replace("+00:00", "Z"), "uuid": f"{key}{when}", "entrypoint": "cli", "cwd": cwd,
                                                    "message": {"id": key, "model": "claude-x", "content": [{"type": "text", "text": text}], "usage": {"output_tokens": 9}}}) + "\n"
        file = root / ".claude" / "projects" / "p" / f"{key}.jsonl"
        file.write_text(said("user", "Полей сад", at - 60) + said("assistant", "Поливаю. " * 99, at - 30) * 30 + said("assistant", "Готово.", at), encoding="utf-8")
        os.utime(file, (at, at))
        if n < 2:
            (root / ".claude" / "sessions" / f"{key}.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": key, "status": "busy"}))


def part(numbers, share):
    return round(sorted(numbers)[min(len(numbers) - 1, int(len(numbers) * share))], 1)


def one(before, how, chats):
    """One board in a process of its own. how: fast, slow (30 ms for a question), silent, gone, or cost: only what a reading costs."""
    with tempfile.TemporaryDirectory(prefix="eyebright-sources-", ignore_cleanup_errors=True) as temp:
        root = Path(temp)
        os.environ.update({"HOME": temp, "USERPROFILE": temp, "LOCALAPPDATA": str(root / "local")})
        home(root / "windows", chats, 1, "D:\\projects\\garden")
        home(root / "linux" / "home" / "a", chats // 2, 10 ** 6, "/home/a/projects/tea")
        (root / "linux" / "proc" / str(os.getpid())).mkdir(parents=True)
        (root / "data").mkdir()
        if before:
            (root / "data" / "reading-before").touch()
        windows, linux = board.Place("Windows", root / "windows"), board.Place("Ubuntu", root / "linux" / "home" / "a", str(root / "linux" / "proc"))
        made = board.Board([windows, linux], root / "data" / "cache.json", root / "data")
        made.program, made.awake, made.night.power = (lambda name: None), (lambda: None), None
        made.run = made.popen = unittest.mock.Mock(side_effect=OSError("nothing is started"))
        try:
            began = time.perf_counter()
            made.patience = 60
            made.refresh()
            found, made.patience = {"first, ms": round((time.perf_counter() - began) * 1000)}, board.observing.PATIENCE
            if how == "cost":
                took = {"reading": [], "press": []}
                for _ in range(25):
                    for name, does in (("reading", made.refresh), ("press", made.show_leads)):
                        began = time.perf_counter()
                        does()
                        took[name].append((time.perf_counter() - began) * 1000)
                return {**found, **{f"{k}, ms 50/95 %": [part(v, .5), part(v, .95)] for k, v in took.items()}}
            slow = Slow(root / "linux")
            ages, works, over = [], [], threading.Event()

            def watch():
                while not over.wait(.05):
                    data = made.data
                    ages.append(time.time() - data["now"])
                    works.append(sum(c["works"] for c in data["cards"]))
            with slow.on():
                slow.delay = .03 if how == "slow" else 0
                slow.gone = how == "gone"
                if how == "silent":
                    slow.gate.clear()
                    threading.Timer(LOOP - 2, slow.gate.set).start()        # the former reading would stand till then
                watcher, end, reads = threading.Thread(target=watch), time.monotonic() + LOOP, []
                watcher.start()
                while time.monotonic() < end:
                    began = time.time()
                    made.refresh()
                    reads.append(time.time() - began)
                    time.sleep(max(0, min(end - time.monotonic(), 30, max(5, 3 * (time.time() - began - made.waited)))))       # as the service does
                over.set()
                watcher.join()
                slow.gate.set()
            ages.append(time.time() - made.data["now"])
            return {**found, "readings": len(reads), "longest reading, s": round(max(reads), 1), "Windows is never older than, s": round(max(ages), 1), "chats at work, of 4": min(works)}
        finally:
            for reader in made.readers.values():
                reader.over.wait(30)
            made.ledger.close()


def main():
    only = sys.argv[1:]
    if sys.argv[1:2] == ["--one"]:
        return print(json.dumps(one(sys.argv[2] == "before", sys.argv[3], int(sys.argv[4]))))
    for cases in ([("cost", 200)], [("cost", 800)], [(how, 100) for how in ("fast", "slow", "silent", "gone")]):       # what is measured in milliseconds goes alone
        cases = [c for c in cases if not only or c[0] in only or str(c[1]) in only]
        if not cases:
            continue
        for side in (["before"], ["now"]) if cases[0][0] == "cost" else (["before", "now"],):
            runs = [(how, chats, way, subprocess.Popen([sys.executable, "-X", "utf8", __file__, "--one", way, how, str(chats)], stdout=subprocess.PIPE)) for way in side for how, chats in cases]
            for how, chats, way, run in runs:
                print(f"{how:7}{chats:4} + {chats // 2:3} {way:7}", run.communicate()[0].decode().strip() or "failed", flush=True)


if __name__ == "__main__":
    main()
