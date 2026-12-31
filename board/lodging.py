"""Where the server of an architect and the gate of its chats live: a copy of board/architect.py, board/gate.py and of our Python among the data, not in the folder of the program.

So an update replaces the program while architects work. Every build has a copy of its own, named by what is in it; an old one stays as long as somebody works from it.
The keeper of terminals lives in the same way, src/BusyEyebright/Keepers.cs. docs/architect.md. Python 3.8+, no packages.
"""
import hashlib
import os
import shutil
import sys
import threading
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "architect.py"


class Lodging:
    def __init__(self, folder, python=sys.executable, script=SCRIPT):
        self.folder, self.python, self.script = Path(folder), Path(python), Path(script)
        self.lock, self.known = threading.Lock(), None

    def files(self):
        """{place in the copy: where it is now}. A Python that the person has installed is not replaced with the program and stays where it is."""
        found, home = {"architect.py": self.script, "gate.py": self.script.with_name("gate.py")}, self.python.parent
        if any(home.glob("python*._pth")):          # the embedded one, it came with the program
            found.update({"python/" + p.relative_to(home).as_posix(): p for p in home.rglob("*") if p.is_file() and "__pycache__" not in p.parts})
        return found

    def own(self):
        """(the folder of this build, its files)."""
        if not self.known:
            files, digest = self.files(), hashlib.sha256()
            for name in sorted(files):
                digest.update(f"{name}\n{files[name].stat().st_size}\n".encode())
                digest.update(files[name].read_bytes())
            self.known = self.folder / digest.hexdigest()[:12], files
        return self.known

    def name(self):
        """Of the copy that who begins now works from."""
        return self.own()[0].name

    def command(self, paper):
        """How to start the server with this paper."""
        return self.start("architect.py", str(paper))

    def gate(self):
        """How Claude is to start the gate, before every command of a chat."""
        return self.start("gate.py")

    def start(self, script, *more):
        """The copy is made, or made whole, before anybody hears of it."""
        with self.lock:
            home, files = self.own()
            for name, source in files.items():
                target = home / name
                if target.is_file() and target.stat().st_size == source.stat().st_size:
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                part = target.with_name(f"{target.name}.{os.getpid()}")
                try:
                    shutil.copyfile(source, part)
                    os.replace(part, target)        # never half of a file under the right name
                finally:
                    part.unlink(missing_ok=True)
        python = home / "python" / self.python.name
        return {"command": str(python if f"python/{self.python.name}" in files else self.python), "args": ["-X", "utf8", str(home / script), *more]}

    def sweep(self, held=()):
        """Take away the copies nobody works from. held: names of those that chats will call again, though nothing of them runs at this moment. Windows does not give up the program of a live one, so it goes first: the rest of such a copy must stay whole."""
        with self.lock:
            if not self.folder.is_dir():
                return
            own = self.own()[0]
            for old in self.folder.iterdir():
                if old == own or old.name in held or not old.is_dir():
                    continue
                try:
                    for program in (old / "python").glob("*.exe"):
                        program.unlink()
                except OSError:
                    continue
                shutil.rmtree(old, ignore_errors=True)
