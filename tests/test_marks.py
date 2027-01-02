"""The file of the marks: many programs add to it at once, and some of them stop in the middle of a line."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "skills" / "board"))
import mark

NOTE = "полить грядку " * 100         # more than a page of the disk: a short line is hardly ever torn
# The program begins when it is told to, and says every mark that is surely written.
WRITER = """
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
import mark
print("ready", flush=True)
sys.stdin.readline()
for i in range(int(sys.argv[4])):
    mark.write(sys.argv[2], {"id": f"{sys.argv[3]}-{i}", "col": "later", "at": i, "title": "Дело", "note": sys.argv[5]})
    print(f"{sys.argv[3]}-{i}", flush=True)
"""
# Half of a mark is in the file, the file is open, and the program does nothing more.
STUCK = """
import sys, time
file = open(sys.argv[1], "ab", buffering=0)
file.write(b'{"id": "half", "col": "later", "title": "\\xd0')
print("ready", flush=True)
time.sleep(600)
"""


def old_write(path, event):
    """As version 1.31.2 wrote."""
    with open(path, "a", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(event, ensure_ascii=False) + "\n")


def old_read(path):
    """As version 1.31.2 read: the events that it understood."""
    found = []
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        try:
            found.append(json.loads(line))
        except ValueError:
            continue
    return found


class Marks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "дом" / "board.jsonl"

    def one(self, key, **more):
        return {"id": key, "col": "later", "at": 1, "title": "Дело " + key, **more}

    def program(self, text, *args):
        run = subprocess.Popen([sys.executable, "-X", "utf8", "-c", text, *map(str, args)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(lambda: (run.kill(), run.communicate()))
        return run

    def writers(self, count, each):
        runs = [self.program(WRITER, ROOT / "skills" / "board", self.file, f"w{n}", each, NOTE) for n in range(count)]
        for run in runs:
            self.assertEqual(run.stdout.readline().strip(), b"ready")
        for run in runs:
            run.stdin.write(b"\n")
            run.stdin.flush()
        return runs

    def test_many_programs_write_at_once(self):
        for count in (2, 8):
            with self.subTest(programs=count):
                self.file.unlink(missing_ok=True)
                runs = self.writers(count, 50)
                seen = 0
                while any(run.poll() is None for run in runs):          # the board reads all the time
                    now = len(mark.read(self.file))
                    self.assertGreaterEqual(now, seen)
                    seen = now
                    time.sleep(.005)
                self.assertEqual([run.returncode for run in runs], [0] * count)
                self.assertEqual(set(mark.read(self.file)), {f"w{n}-{i}" for n in range(count) for i in range(50)})
                lines = [line for line in self.file.read_bytes().split(b"\n") if line]          # an empty one may be left, it means nothing
                self.assertEqual(len(lines), count * 50)
                self.assertTrue(all(json.loads(line)["note"] == NOTE for line in lines))

    def test_programs_are_killed_while_they_write(self):
        runs, told = self.writers(4, 1_000_000), set()
        for run in runs:
            told |= {run.stdout.readline().strip().decode() for _ in range(20)}
            run.kill()
            told |= {line.strip().decode() for line in run.communicate()[0].splitlines(True) if line.endswith(b"\n")}
        mark.write(self.file, self.one("after"))
        self.assertEqual((told | {"after"}) - set(mark.read(self.file)), set())

    def test_a_program_that_has_stopped_holds_nobody(self):
        mark.write(self.file, self.one("before"))
        self.assertEqual(self.program(STUCK, self.file).stdout.readline().strip(), b"ready")
        runs = self.writers(2, 5)
        self.assertEqual([run.wait(timeout=30) for run in runs], [0, 0])
        self.assertEqual(set(mark.read(self.file)), {"before", *(f"w{n}-{i}" for n in range(2) for i in range(5))})

    def test_a_torn_end_does_not_take_the_next_mark(self):
        whole = json.dumps(self.one("torn"), ensure_ascii=False).encode()
        letter = whole.index("Д".encode()) + 1
        for end, left in ((whole[:20], ()), (whole[:letter], ()), (whole, ("torn",)), (b"\0" * 40, ()), (b"\n", ()), (b"", ())):
            with self.subTest(end=end):
                self.file.parent.mkdir(exist_ok=True)
                self.file.write_bytes(json.dumps(self.one("a")).encode() + b"\n" + end)
                self.assertEqual(set(mark.read(self.file)), {"a", *left})
                mark.write(self.file, self.one("b"))
                mark.write(self.file, self.one("c"))
                self.assertEqual(set(mark.read(self.file)), {"a", "b", "c", *left})

    def test_half_a_line_comes_right_before_the_write(self):
        """Another program is stopped in the middle of its line after this one has begun to write, whatever this one has looked at before."""
        append = mark.append

        def late(path, body):
            with open(path, "ab") as out:
                out.write(b'{"id":"interrupted')
            return append(path, body)
        with unittest.mock.patch.object(mark, "append", late):
            for key in "abc":               # the first one comes to a file that is not there yet
                mark.write(self.file, self.one(key))
                self.assertIn(key, mark.read(self.file))
        self.assertEqual(set(mark.read(self.file)), set("abc"))
        self.assertEqual([x["id"] for x in old_read(self.file)], list("abc"))

    def test_a_torn_letter_in_the_middle(self):
        mark.write(self.file, self.one("a"))
        with open(self.file, "ab") as out:
            out.write(b'{"id": "half", "col": "la\xd0\n' + json.dumps(self.one("spoilt"), ensure_ascii=False).encode().replace("Д".encode(), b"\xd0") + b"\n")
        mark.write(self.file, self.one("b"))
        items = mark.read(self.file)
        self.assertEqual(set(items), {"a", "spoilt", "b"})
        self.assertEqual(items["spoilt"]["title"], "\ufffdело spoilt")          # the person still sees the question

    def test_a_spoilt_event_does_not_take_away_what_was_told(self):
        mark.write(self.file, self.one("a"))
        for spoilt in ({"id": "a", "col": "o\ufffd", "at": 2}, {"id": "a", "col": "ok", "at": "2\ufffd"}, {"id": "a", "title": None}, {"id": ["a"], "col": "ok", "at": 2}):
            mark.write(self.file, spoilt)
        self.assertEqual({k: (x["col"], x["title"]) for k, x in mark.read(self.file).items()}, {"a": ("later", "Дело a")})

    def test_a_mark_that_did_not_fit(self):
        mark.write(self.file, self.one("a"))
        append = mark.append
        with unittest.mock.patch.object(mark, "append", lambda path, body: append(path, body[:len(body) // 2])), self.assertRaises(OSError):
            mark.write(self.file, self.one("lost"))
        mark.write(self.file, self.one("b"))
        self.assertEqual(set(mark.read(self.file)), {"a", "b"})

    def test_other_ends_of_lines_inside_a_title(self):
        title = "Одно\u2028два\u0085три\x0cчетыре\r\nпять"
        mark.write(self.file, self.one("a", title=title))
        mark.write(self.file, self.one("b", title="Имя \udcd0"))         # a letter that Linux could not read: it cannot be written either
        self.assertEqual({k: x["title"] for k, x in mark.read(self.file).items()}, {"a": title, "b": "Имя ?"})

    def test_the_version_before_reads_and_writes_the_same_file(self):
        self.file.parent.mkdir()
        old_write(self.file, self.one("a", note="ссылка"))
        mark.write(self.file, self.one("b"))
        old_write(self.file, {"id": "b", "col": "ok", "at": 2})
        mark.write(self.file, {"id": "a", "col": "hand", "at": 3})
        self.assertEqual([(x["id"], x["col"]) for x in old_read(self.file)], [("a", "later"), ("b", "later"), ("b", "ok"), ("a", "hand")])
        self.assertEqual({k: (x["col"], x["title"]) for k, x in mark.read(self.file).items()}, {"a": ("hand", "Дело a"), "b": ("ok", "Дело b")})
        new = self.file.with_name("new.jsonl")
        for event in old_read(self.file):
            mark.write(new, event)
        whole = lambda path: [line for line in path.read_bytes().split(b"\n") if line]
        self.assertEqual(whole(new), whole(self.file))          # the lines are the same to a byte

    def test_what_cannot_be_opened_is_told(self):
        self.file.mkdir(parents=True)
        with self.assertRaises(OSError):
            mark.write(self.file, self.one("a"))
        self.assertEqual(mark.read(self.file.with_name("none.jsonl")), {})


if __name__ == "__main__":
    unittest.main()
