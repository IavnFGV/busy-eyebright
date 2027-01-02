"""The board looks after the chats while nobody is here: it writes down how each of them ends, goes on with those that have stopped halfway,
and turns the computer off when nobody can go on without the person. One night at a time, and only after the person has asked for it. Python 3.8+, no packages.

A question, a failure and a limit wait till the morning with the computer off: the summary keeps them. Every doubt keeps it on: a chat that is not seen
any more or goes in an unclear way, and whatever a chat has begun and has not ended. Nobody is ever answered for the person.
With `force` a doubt is waited for only an hour after the last sign of life, the whole night has an end, and programs are closed whatever is not saved in them.
"""
import threading
import time

import joining
import storing
import texts

TRIES, LIMITS = 2, 6        # how often one chat is continued after a stop; and after a limit that has run out
CALM = 300                  # everything has been done for so long: a chat may go on by itself after its last word
COUNT = 300                 # the last chance to say no
GRACE = 180                 # a continued chat gets so long to begin
AGAIN = 3600                # when a limit renews is not known
GAP = 120                   # nobody has looked for so long: the computer slept, or the board could not read the chats
LONGEST = 16 * 3600         # one night
DOUBT = 3600                # by force: so long a chat, its helpers and commands may be silent or unseen
WORDS, KEPT = 80, 1500      # letters: a shorter last word is no report; how much of it is kept
FINAL = ("done",)
HELD = ("asks", "stuck", "limit", "failed")      # without the person, or a restart that is still to come, these go no further
BROKEN = ("works", "doubt", "stuck", "limit", "failed", "goes")        # these may be continued after the computer was turned off


def stage(card):
    """How a chat goes, by its card. Whatever is not known for sure is `gone`."""
    if not card or card.get("lost"):
        return "gone"
    column, level = card["col"], (card.get("watch") or {}).get("level")
    # A chat may write its question down and go on with the rest. A hung one is not continued then: the question would count as answered.
    if card.get("works") and not (column == "ask" and level == "stuck"):
        return level if level in ("doubt", "stuck") else "works"
    if column == "ask" or card.get("stays"):       # a build that the chat could not mend waits for the person
        return "asks"
    if column == "stuck":
        return "limit" if (card.get("reply") or {}).get("how") == "limit" else "failed"
    return "done" if column in ("ok", "hand", "later") else "gone"


class Night:
    """act(session, stops): continue a chat, stopping the hung one first; it may take minutes and raises when nothing came of it.
    power(force): turn the computer off; None where that must never happen. renews(card): when the limit of a chat renews, or None.
    words(session): the last words of a chat. idle(session): whether neither a command nor a helper of the chat goes on.
    sign(session): when the chat, a helper or a command of it wrote last, 0 when that is not known. builds(now): whether a build may still wake a chat."""

    def __init__(self, file, act, words, idle, renews, sign, power=None, builds=lambda now: False):
        self.file, self.act, self.words, self.idle, self.renews, self.sign, self.power, self.builds = file, act, words, idle, renews, sign, power, builds
        self.lock, self.acting, self.last, self.lost = threading.RLock(), set(), 0, None
        self.begin = lambda job: threading.Thread(target=job, daemon=True).start()
        try:
            self.store = storing.Store(file.parent, {file.stem: dict}, whole=joining.night)
            self.now = self.store.read(file.stem)
        except OSError as error:
            self.now, self.lost = {}, texts.Refusal("board.not_saved", error=error)
        if not isinstance(self.now.get("chats"), dict) or not self.now.get("since"):
            self.now = {}
        if self.on:                 # the program or the computer was turned off meanwhile: nothing goes on by itself, the person sees what is left
            self.close("closed", self.now.get("seen") or self.now["since"])

    @property
    def on(self):
        return bool(self.now) and not self.now.get("over")

    def keep(self):
        """Whether it is on the disk. If not, the night goes on, and the next look tries again; only the computer is not turned off then."""
        try:
            if not self.lost:
                self.store.save({self.file.stem: self.now})
            return not self.lost
        except texts.Refusal:
            return False

    @property
    def trouble(self):
        return self.lost or self.store.trouble

    def start(self, cards, restart, off, force=False):
        """False when nobody works."""
        with self.lock:
            busy = [c for c in cards if c.get("works") and c.get("session") and not c.get("opens")]
            if not busy:
                return False
            at, before = time.time(), self.now
            self.now = {"since": at, "seen": at, "restart": bool(restart), "off": bool(off and self.power), "force": bool(force and off and self.power), "chats": {}}
            if not self.keep():         # a consent that is not written down is none
                self.now = before
                raise self.trouble
            self.step(cards, at)
            return True

    def close(self, why, at=None):
        with self.lock:
            if self.on:
                self.now.pop("count", None)
                self.now.update(over=at or time.time(), why=why)
                return self.keep()

    def stay(self):
        """The computer is not turned off; the watching goes on."""
        with self.lock:
            if self.on:
                self.now.update(off=False, force=False)
                self.now.pop("count", None)
                self.keep()

    @property
    def busy(self):
        """Somebody still works or is going to be continued, or the computer is about to be turned off: it must not fall asleep."""
        return self.on and (self.now.get("force") or self.now["off"] and "calm" in self.now or any(c["stage"] in ("works", "goes") or c["stage"] in ("stuck", "limit", "failed") and c.get("next") for c in self.now["chats"].values()))

    def step(self, cards, now):
        """One look at the board."""
        with self.lock:
            if not self.on:
                return
            before = repr([self.now.get("count"), self.now.get("calm"), self.now["chats"]])
            if now - self.last > GAP:           # a countdown does not go on from before a sleep: the person may be here
                self.now.pop("calm", None)
                self.now.pop("count", None)
            self.last = now
            here, chats = {c["session"]: c for c in cards if c.get("session")}, self.now["chats"]
            for key, card in here.items():
                if card.get("works") and key not in chats:          # begun later: it counts too
                    chats[key] = {"stage": "works", "at": now, "tries": 0, "limits": 0}
            for key, chat in chats.items():
                self.look(key, chat, here.get(key), now)
            self.finish(now)
            if before != repr([self.now.get("count"), self.now.get("calm"), chats]) or now - self.now["seen"] > 300 or self.trouble:
                self.now["seen"] = now
                self.keep()

    def look(self, key, chat, card, now):
        if card:
            chat.update({k: card.get(k) for k in ("title", "project", "agent", "place")})
        if key in self.acting:
            return
        found = stage(card)
        if found == "done" and (card.get("waits") or not self.idle(key)):
            found = "works"         # the chat has said its last word, but what it has begun still goes on; an architect will be woken by the board
            chat.setdefault("tail", now)
        else:
            chat.pop("tail", None)
        if chat.get("went") and found in ("stuck", "limit", "failed", "doubt", "gone") and now - chat["went"] < GRACE:
            found = "goes"          # the card still tells about the time before
        if found != chat["stage"]:
            chat.update(stage=found, at=now)
            for k in ("next", "report", "note"):
                chat.pop(k, None)
            if found == "done":
                text = (self.words(key) or "").strip()
                chat["report"] = text[:KEPT] if len(text) >= WORDS else ""
            elif found == "asks":
                chat["note"] = "\n".join(card.get("q") or [])[:KEPT]
            elif found in ("stuck", "limit", "failed"):
                chat["note"] = str(card.get("trouble") or card.get("note") or "")[:300]
                if self.now["restart"] and not card.get("kept") and (chat["limits"] < LIMITS if found == "limit" else chat["tries"] < TRIES):
                    after = max(now, (self.renews(card) or now + AGAIN) + 60) if found == "limit" else now
                    if after < self.now["since"] + LONGEST:         # a weekly limit may renew in days, nobody waits for it
                        chat["next"] = after
        if chat.get("next") and chat["next"] <= now:
            hung = found == "stuck"
            how = (card.get("reply") or {}).get("how")
            # A chat in a window of the person cannot be stopped from here, and a restart would break off a command or a helper that still goes on.
            if hung and not (card.get("job") and self.idle(key)) or not hung and how not in ("closed", "wait", "limit"):
                chat.pop("next")
                chat["left"] = "window" if not hung or not card.get("job") else "busy"
                return
            chat.pop("next")
            chat["limits" if found == "limit" else "tries"] += 1
            chat.update(stage="goes", went=now, at=now)
            self.acting.add(key)
            self.begin(lambda: self.go(key, hung))

    def go(self, key, hung):
        failed = None
        try:
            self.act(key, hung)
        except Exception as error:      # the night must outlive one chat
            failed = str(error)[:300] or type(error).__name__
        with self.lock:
            chat = self.now.get("chats", {}).get(key)
            self.acting.discard(key)
            if chat:
                chat["went"] = 0 if failed else time.time()
                if failed:
                    chat["error"] = failed
                else:
                    chat.pop("error", None)
                self.keep()

    def rests(self, key, chat, now):
        """Nothing more comes of this chat tonight. While the computer stays on, a question may still be answered, so there only the done ones count."""
        if chat["stage"] in FINAL or not self.now["off"] or chat.get("next"):
            return chat["stage"] in FINAL
        since = chat.get("tail") or (chat["at"] if chat["stage"] in (*HELD, "doubt", "gone") else now)
        if chat["stage"] in HELD and self.idle(key):
            return True
        # A forgotten command is told from a working one by its output.
        return bool(self.now.get("force")) and now - since >= DOUBT and now - self.sign(key) >= DOUBT

    def finish(self, now):
        """Is everything over? Then the night ends, or the computer is turned off after a countdown that any change stops."""
        late = now - self.now["since"] > LONGEST
        if not (late and self.now.get("force")) and (self.acting or self.builds(now) or not all(self.rests(key, chat, now) for key, chat in self.now["chats"].items())):
            self.now.pop("calm", None)
            self.now.pop("count", None)
            if late:
                self.close("long", now)
            return
        calm = self.now.setdefault("calm", now)
        if now - calm < CALM:
            return
        if not self.now["off"]:
            return self.close("done", now)
        count = self.now.setdefault("count", now)
        if now - count >= COUNT:
            if self.close("off", now):          # written first: after the start the person finds the whole story
                return self.power(bool(self.now.get("force")))
            for key in ("over", "why", "calm"):         # not written, not turned off: the night goes on, and it is counted down anew
                self.now.pop(key, None)

    def told(self, now):
        """For the page and the app."""
        with self.lock:
            if not self.now:
                return {"able": bool(self.power)}
            left = max(0, int(self.now["count"] + COUNT - now)) if self.on and "count" in self.now else None
            return {"able": bool(self.power), "on": self.on, "since": self.now["since"], "over": self.now.get("over"), "why": self.now.get("why"), "off": self.now["off"], "force": bool(self.now.get("force")), "restart": self.now["restart"], "left": left, "off_at": int(self.now["count"] + COUNT) if left is not None else None,
                    "chats": [{"session": key, **{k: c.get(k) for k in ("title", "project", "agent", "place", "stage", "at", "next", "note", "report", "left", "error")}, "again": c["tries"] + c["limits"],
                               "broken": not self.on and c["stage"] in BROKEN} for key, c in sorted(self.now["chats"].items(), key=lambda one: not self.on and one[1]["stage"] in FINAL)]}


def power_off(run, force=False):
    """Without a delay of its own: with one Windows closes programs by force, and what is not saved in them is lost. That is only for the one who has asked."""
    run(["shutdown.exe", "/s", *(["/f"] if force else []), "/t", "0"], creationflags=0x08000000)


def renewal(limits, card, now):
    """When all the full limits of the account of a chat are new again."""
    mine = [x for x in limits if x["service"] == card.get("agent") and (x["service"] != "claude" or x.get("email") and x["email"] == card.get("email"))]
    ends = [w[2] for x in mine for w in x["windows"] if w[1] >= 98 and w[2] and w[2] > now]
    return max(ends) if ends else None
