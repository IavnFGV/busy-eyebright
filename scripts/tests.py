"""All the Python tests in several processes at once: a minute becomes a quarter of it. `python scripts/tests.py [part of a name] [--jobs 4]`"""
import argparse
import subprocess
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def names(suite):
    for test in suite:
        yield from names(test) if isinstance(test, unittest.TestSuite) else [test.id()]


sys.stdout.reconfigure(encoding="utf-8", errors="replace")
a = argparse.ArgumentParser()
a.add_argument("part", nargs="?", default="")
a.add_argument("--jobs", type=int, default=4)
a = a.parse_args()
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
began, found = time.time(), [n for n in names(unittest.defaultTestLoader.discover(str(ROOT / "tests"))) if a.part in n]
if not found or any("_FailedTest" in n for n in found):
    sys.exit(f"not loaded: {found}")
parts = [p for p in (found[i::a.jobs] for i in range(a.jobs)) if p]
runs = [subprocess.Popen([sys.executable, "-m", "unittest", *part], cwd=str(ROOT / "tests"), stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for part in parts]
bad = 0
for run in runs:
    said = run.communicate()[0].decode("utf-8", "replace")
    if run.returncode:
        bad += 1
        print(said)
print(f"{len(found)} tests, {time.time() - began:.0f} s, {'failed parts: ' + str(bad) if bad else 'ok'}")
sys.exit(bool(bad))
