"""What the board tells the program near the clock for its journal: whom it asked, how that ended and how long it took. docs/journal.md

Only words and numbers named in the code go there: no names of chats, projects, folders and accounts, and no text of an error.
Without the program nobody listens, and nothing is written.
"""
import json
import subprocess
import threading
import time
import traceback
from contextlib import contextmanager, suppress
from pathlib import Path

LONG = 10       # seconds: whatever goes on longer is written before it ends too, or nobody would know where it stopped
# The board works as it should and tells the person what to do. This is not a failure: such a line says "refused", and reports do not count it as an error.
ORDINARY = {"board." + key for key in ("already_open", "elsewhere", "file_big", "file_empty", "file_kind", "has_draft", "has_queue", "has_window", "is_opening",
                                       "is_sending", "is_starting", "long_reply", "many_questions", "not_agreed", "too_long")}
hear = None     # takes one line of text; set by --child
lock = threading.Lock()


def tell(did, problem=None, ms=None, **fields):
    if hear:
        with lock, suppress(OSError, ValueError):      # the program may be gone already
            hear(json.dumps({"did": did, "problem": problem, "ms": ms, **fields}))


def kind(error):
    """The name of a refusal or of an error, never its text."""
    return getattr(error, "key", None) or type(error).__name__


def place(error):
    """The deepest place in the code of the board."""
    own = [f for f in traceback.extract_tb(error.__traceback__) if Path(f.filename).parent.name in ("bin", "board")]
    return f"{Path(own[-1].filename).name}:{own[-1].lineno}" if own else None


@contextmanager
def asked(did, **fields):
    """Around a question to somebody outside. More can be put into what it gives. often=True: the program writes it only when the end or the time is another."""
    began, problem = time.monotonic(), None
    passed = lambda: round((time.monotonic() - began) * 1000)
    long = threading.Timer(LONG, lambda: tell(did, None, passed(), **{**fields, "goes_on": True}))
    long.daemon = True
    if hear:
        long.start()
    try:
        yield fields
    except Exception as error:
        problem = kind(error)
        if problem in ORDINARY:
            problem = None
            fields.update(refused=error.key, **error.facts)
        elif getattr(error, "key", None):
            fields.update(error.facts)
        else:
            fields.update({"at": place(error), **({"limit": error.timeout} if isinstance(error, subprocess.TimeoutExpired) else {})})
        raise
    finally:
        long.cancel()
        tell(did, problem, passed(), **fields)
