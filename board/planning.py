"""Tasks that are written but not started: everything a start needs, kept on the disk until the chat has begun. Python 3.8+, no packages."""
import re
import threading
import time

import keeping
import linking
import sending
import starting
import texts

FIELDS = ("place", "folder", "agent", "account", "text", "copy", "hold", "files", "model")


class Plans:
    """The number of a task is also the key of its start: pressed twice, it begins one chat."""

    def __init__(self, file):
        self.file, self.lock, self.lost, self.busy = file, threading.RLock(), None, set()      # busy: they are being started now
        try:
            kept = keeping.read(file, list)
        except OSError as error:
            kept, self.lost = [], error         # nothing is written over what could not be read
        self.all = [task for task in kept if isinstance(task, dict) and all(isinstance(task.get(k), str) for k in ("id", "place", "folder", "agent", "text"))]

    def keep(self, all):
        if self.lost:
            raise texts.Refusal("board.not_saved", error=self.lost)
        keeping.write(self.file, all)
        self.all = all

    def find(self, key):
        task = next((t for t in self.all if t["id"] == key), None)
        if not task:
            raise texts.Refusal("board.no_card")
        return task

    def save(self, key, what, new):
        """Write a new task down, or change one. A press that is repeated after a lost answer finds its task and does not make another."""
        with self.lock:
            old = next((t for t in self.all if t["id"] == key), None)
            if not old and not new:
                raise texts.Refusal("board.no_card")
            self.free(key)
            task = {"id": key, "at": old["at"] if old else time.time(), **what}
            self.keep([task if t["id"] == key else t for t in self.all] if old else [*self.all, task])

    def ask(self, key, what):
        """Claude asks the person about the folder of this task: it waits on the disk, a new one too, and the answer starts it."""
        with self.lock:
            old = next((t for t in self.all if t["id"] == key), None)
            task = {**({k: v for k, v in old.items() if k != "error"} if old else {"id": key, "at": time.time(), **what}), "trust": time.time()}
            if not old or not old.get("trust"):
                self.keep([task if t["id"] == key else t for t in self.all] if old else [*self.all, task])

    def asked(self, key):
        return next((t for t in self.all if t["id"] == key and t.get("trust")), None)

    def drop(self, key):
        with self.lock:
            self.find(key)
            self.free(key)
            self.keep([t for t in self.all if t["id"] != key])

    def free(self, key):
        if key in self.busy:
            raise texts.Refusal("board.is_starting")

    def held(self):
        """Numbers of the files that wait with their tasks."""
        return [f["id"] for t in self.all for f in t.get("files") or [] if isinstance(f, dict) and "id" in f]

    def begin(self, key):
        with self.lock:
            task = self.find(key)
            self.busy.add(key)
            return task

    def end(self, key, done=False, error=None):
        """done: the chat has begun and the task goes; error: why it has not, for its card."""
        with self.lock:
            self.busy.discard(key)
            if done:
                self.keep([t for t in self.all if t["id"] != key])
            elif any(t["id"] == key and t.get("error") != error for t in self.all):
                self.keep([{**{k: v for k, v in t.items() if k != "error" and not (error and k == "trust")}, **({"error": error} if error else {})} if t["id"] == key else t for t in self.all])

    def move(self, old, new):
        """Tasks go to the new folder with their project; old and new: (place, folder)."""
        with self.lock:
            here = lambda t: t["place"] == old[0] and linking.flat(t["folder"]) == linking.flat(old[1])
            if any(map(here, self.all)):
                self.keep([{**t, "place": new[0], "folder": new[1]} if here(t) else t for t in self.all])


def tidy(files):
    """Files of a task: the number of each and what the page shows of it."""
    if files is None:
        return []
    if not isinstance(files, list) or len(files) > sending.FILES or not all(isinstance(f, dict) and isinstance(f.get("id"), str) for f in files):
        raise ValueError("wrong request")
    return [{"id": f["id"], "name": str(f.get("name") or "")[:200], "type": str(f.get("type") or "")[:100], "size": f["size"] if isinstance(f.get("size"), int) else 0} for f in files]


def checked(given, empty=False):
    """What the page wants to keep, or a refusal: a task that could never start is told about now and not later. empty: a chat may begin without words, a planned task may not."""
    what = {k: given.get(k) for k in FIELDS}
    if given["agent"] not in ("claude", *starting.OTHERS) or not all(isinstance(what[k], str) for k in ("place", "folder", "text")) or given["agent"] == "claude" and not isinstance(what["account"], str):
        raise ValueError("wrong request")
    if what["model"] is not None and not (isinstance(what["model"], str) and re.fullmatch(r"[\w.:-]{1,80}", what["model"])):
        raise ValueError("wrong request")
    what["files"] = tidy(given.get("files"))
    if not empty and not what["text"].strip() and not what["files"]:
        raise texts.Refusal("board.plan_empty")
    if len(what["text"]) > starting.LONGEST or given["agent"] != "claude" and len(what["text"].encode("utf-16-le", "replace")) // 2 > starting.LINE:
        raise texts.Refusal("board.too_long")
    claude = given["agent"] == "claude"
    return {**what, "account": what["account"] if claude else None, "copy": claude and bool(what["copy"]), "hold": bool(what["hold"])}
