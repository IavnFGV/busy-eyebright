"""Measures the core of the board and repeats its failures, on made-up chats only. docs/architecture.md

python -X utf8 scripts/core/run.py                         everything, about 15 minutes; a part alone takes 5-150 seconds
python -X utf8 scripts/core/run.py faults storage          only these
python -X utf8 scripts/core/run.py --small                 fewer chats, to see that the stand itself works
python -X utf8 scripts/core/run.py ninep --wsl Ubuntu      through a real Linux that runs: a folder in its /tmp, taken away at the end
    --out results.json     --work <a folder on a disk with 3 GB free>
"""
import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import faults  # noqa: E402
import prototype  # noqa: E402
import speed  # noqa: E402
import world  # noqa: E402

PARTS = {"faults": faults.faults, "storage": faults.storage, "versions": faults.versions, "prototype": prototype.prototype, "growth": speed.growth, "history": speed.history, "linux": speed.linux, "ninep": speed.ninep, "questions": speed.questions, "tools": speed.tools,
         "service": speed.service, "readers": speed.readers, "language": speed.language, "page": speed.page}


def serve(home, mode, ears=0):
    """The board with its real answers, as a program of its own: `reads` reads the logs again and again. Ends when its input is closed."""
    board = world.load()
    folder = Path(home) / "stand"
    made = world.quiet(board, folder, [board.Place("Windows", Path(home))])
    for i, chat in enumerate({c["session"]: c for x in made.leads.all for c in made.leads.chats(x)}.values()):
        if i < ears:
            chat["ear"] = f"ear-{i}"
    made.refresh()
    probe, real = [], board.handler

    def handler(*given):
        class Handler(real(*given)):
            def do_GET(self):
                if self.path.startswith("/probe"):
                    return self.send(200, probe[-1] if probe else b"null")
                if self.path.startswith("/?"):
                    return self.send(200, board.page().replace(b"</body>", speed.PROBE.encode() + b"</body>"), "text/html; charset=utf-8")
                return super().do_GET()

            def do_POST(self):
                if self.path != "/probe":
                    return super().do_POST()
                probe.append(self.rfile.read(int(self.headers["Content-Length"])))
                self.send(200, b"{}")
        return Handler
    if mode == "queue":             # a longer line of those who wait to be heard; the usual one is five
        board.Server.request_queue_size = 128
    server = board.Server(("127.0.0.1", 0), None)
    server.RequestHandlerClass = handler(made, server.server_address[1])

    def reads():
        while True:
            made.refresh()
            time.sleep(.01)
    if mode == "reads":
        threading.Thread(target=reads, daemon=True).start()
    threading.Thread(target=lambda: (sys.stdin.buffer.read(), os._exit(0)), daemon=True).start()
    print(json.dumps({"port": server.server_address[1]}), flush=True)
    server.serve_forever()


def about():
    git = lambda *a: subprocess.run(["git", *a], cwd=world.ROOT, capture_output=True, text=True).stdout.strip()
    return {"version": (world.ROOT / "VERSION").read_text().strip(), "core": git("log", "-1", "--format=%H", "--", "bin", "board", "skills"), "core_changed_here": bool(git("status", "--porcelain", "--", "bin", "board", "skills")),
            "day": time.strftime("%Y-%m-%d"), "python": platform.python_version(), "system": platform.platform(), "processors": os.cpu_count()}


def main():
    if sys.argv[1:2] == ["--serve"]:
        return serve(sys.argv[2], sys.argv[3], *map(int, sys.argv[4:]))
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("parts", nargs="*", metavar="part", help=", ".join(PARTS))
    parser.add_argument("--small", action="store_true")
    parser.add_argument("--wsl", help="the name of a Linux that already runs")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--work", type=Path)
    a = parser.parse_args()
    if set(a.parts) - set(PARTS):
        parser.error(f"there are only: {', '.join(PARTS)}")
    if a.work:
        a.work.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="eyebright-core-", dir=a.work))
    mine = {k: os.environ.get(k) for k in world.dressed(work)}
    found = {"about": about()}
    try:
        os.environ.update(world.dressed(work / "nobody"))
        board = world.load()
        for name in a.parts or PARTS:
            (work / name).mkdir()
            began = time.time()
            # dotnet keeps its packages in the real home.
            if name == "language":
                os.environ.update({k: v for k, v in mine.items() if v is not None})
            try:
                found[name] = PARTS[name](board, work / name, a.small, **({"distro": a.wsl} if name == "ninep" else {}))
            finally:
                world.leave()
                os.environ.update(world.dressed(work / "nobody"))
            print(f"== {name}, {time.time() - began:.0f} s\n{json.dumps(found[name], ensure_ascii=False, indent=1)}", flush=True)
            if a.out:
                a.out.write_text(json.dumps(found, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    finally:
        world.leave()
        for _ in range(20):             # a browser leaves its files a little later than it ends
            shutil.rmtree(work, ignore_errors=True)
            if not work.exists():
                break
            time.sleep(.5)
        if work.exists():
            print(f"Not all is taken away: {work}", file=sys.stderr)


if __name__ == "__main__":
    main()
