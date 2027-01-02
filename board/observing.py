"""What the board knows about its sources, and how old that is. A source is this computer or one Linux inside it. docs/observing.md

"It did not answer" is never "it has finished": an answer that has not come changes nothing, what was seen before only grows old.
One reader for a source, and never a second one beside it: a thread that hangs in a Linux cannot be taken away. Python 3.8+, no packages.
"""
import threading
import time

FRESH, LATE = 10, 60    # seconds since a reading began: so long it is fresh, and then late; older than that nobody knows how it is now
PATIENCE = 1            # seconds the board waits for a Linux after it has read its own computer; what comes later goes into the next reading
FORGET = 86400          # a chat of a source that is not seen counts as open for so long: longer than the longest night
ENDS = {"now": "works", "ask": "asks", "stuck": "stuck"}        # a column by the chat itself; with any other, or none, its turn is over


def quality(at, now):
    """A sleep of the computer counts: what was seen before it says nothing of now, till the source answers again."""
    if not at or now < at - FRESH:      # never seen, or the clock was set back
        return "unknown"
    age = now - at
    return "fresh" if age <= FRESH else "late" if age <= LATE else "unknown"


class Sight:
    """What one reading of one source has seen. It is not changed after it is given to the board."""

    def __init__(self, name, linux, turn=0, at=0, place=None, lives=None):
        self.name, self.linux, self.turn, self.at, self.place = name, linux, turn, at, place      # at: when the reading began; turn: their order, whatever the clock does
        self.lives, self.items, self.said, self.store = lives or {}, {}, [], None
        self.chats, self.gone, self.found = {}, [], set()
        self.names, self.codex_names, self.told, self.metas, self.walked = {}, {}, None, {}, 0


class Reader:
    """Reads one source beside the board. Its answer is taken by the board itself, whenever it comes."""

    def __init__(self):
        self.lock, self.over, self.busy, self.answer = threading.Lock(), threading.Event(), False, None
        self.over.set()

    def ask(self, read):
        """False when the last question has no answer yet, or nobody has taken it."""
        with self.lock:
            if self.busy or self.answer:
                return False
            self.busy = True
            self.over.clear()

        def run():
            found = problem = None
            try:
                found = read()
            except Exception as error:      # of the source, not of the board
                problem = error
            with self.lock:
                self.answer, self.busy = (found, problem), False
            self.over.set()
        threading.Thread(target=run, daemon=True).start()
        return True

    def wait(self, end):
        self.over.wait(max(0, end - time.monotonic()))

    def take(self):
        """(what was read, error), or None."""
        with self.lock:
            answer, self.answer = self.answer, None
        return answer
