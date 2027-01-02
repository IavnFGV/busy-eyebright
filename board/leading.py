"""An architect: a chat that does not do the tasks itself. Through the board it starts other chats for them, reads and corrects them and tells when all is done.

It is an MCP server for that chat: board/architect.py speaks to the chat, and passes every call here. A chat may do only what its token allows: start the helpers
the person has chosen, and write to those it has started itself. When it stops, another one goes on from what is kept here.

It does not wait for its helpers: it ends its turn, and step() writes to it when something has happened to them. docs/architect.md. Python 3.8+, no packages.
"""
import contextlib
import json
import random
import re
import secrets
import sys
import threading
import time

import joining
import journal
import keeping
import leaving
import lodging
import mark
import observing
import sending
import starting
import storing
import texts

SERVER = "eyebright"
AT_ONCE = 4             # helpers that work at the same moment: a mistake of an architect must not spend a whole limit
MOST = 60               # helpers of one architect
JOBS = 60
LONG = 2000             # letters of a word about a job
FRESH = 60              # seconds after a message while the cards may still show what was before it
WAIT = 45               # an answer to the architect must come before its program loses patience
READS = 150             # seconds a call may wait until a board that has just started has read the chats; less than the patience of architect.py
MENDS = 2               # letters in a row that may bring an architect its tools back; then the person is told
PAUSES = (15, 30, 60, 120)      # seconds until a letter that was not taken is tried again
LETTER, WORDS = 10, 2000        # helpers in one letter and letters of all their words: read_chat gives the rest
PLAIN = re.compile(r"[\w.:-]{1,80}")
WORKS = ("works", "back")
FIRST = 400             # lines of a log in which its first words are looked for
LATE = ("board.still_answers", "board.is_sending")      # why a chat cannot be written to now, but can when its turn is over
SAID = 12000            # letters of the person's words in one letter: news of the helpers must find room beside them
HEARS = 20              # seconds one question of an ear lasts
TAKES = 30              # and how long a letter may be on its way from the ear into the log of the chat
QUIET = 600             # seconds of silence after which a talk of the person with the helper of an accepted job is told to the architect: one letter, not one for every line
READ = 600              # seconds the page still says that a letter was read
ENDS = {"by_hand": "hand", "not_done": "undone"}        # how an architect calls the outcome of a job it has not accepted, and the state it gives
MARK = re.compile(r"(?<![\w./-])[a-z2-9]{5}(?![\w/-])")       # a number of a mark in the words of an architect: only those the board knows count
TOLD = {"done": lambda *a, **k: texts.say("board.lead_done", *a, **k), "asks": lambda *a, **k: texts.say("board.lead_asks", *a, **k),
        "stuck": lambda *a, **k: texts.say("board.lead_stuck", *a, **k), "stopped": lambda *a, **k: texts.say("board.lead_stopped", *a, **k),
        "talked": lambda *a, **k: texts.say("board.lead_talked", *a, **k)}


def helper_key(h):
    return h["agent"], h.get("account"), h["model"]


def short(text, long=LONG):
    text = str(text or "").strip()
    return text if len(text) <= long else text[:long - 1] + "…"


class Ears:
    """Claude takes words of a program beside its line, so a window that is open there and a draft in it do not matter: at the end of every turn its chat runs a hook that waits for a letter here, board/architect.py --ear.
    An architect was not woken for a whole night because its terminal was open (#197). Codex has a queue for that, and Antigravity answers without a window."""

    def __init__(self, leads):
        self.leads, self.lock, self.all = leads, threading.Condition(), {}        # {session: who listens there: id, began, at, letter}

    def session(self, token):
        return next((c["session"] for x in self.leads.all for c in self.leads.chats(x) if isinstance(token, str) and c.get("ear") and c.get("session") and secrets.compare_digest(c["ear"].encode(), token.encode())), None)

    def listen(self, given):
        """The ear of a chat asks: {letter}, {over} when it is not needed any more, or nothing for now."""
        token, me, began, end = given["token"], str(given["ear"]), float(given["began"]), time.time() + HEARS
        session = self.session(token)
        if not session:             # a chat begun a moment ago is not written down yet
            time.sleep(1)
            return {}
        with self.lock:
            one = self.all.get(session)
            if not one or one["id"] != me:
                if one and one["began"] > began:
                    return {"over": True}
                one = self.all[session] = {"id": me, "began": began, "letter": None}
                self.lock.notify_all()
            while time.time() < end:
                one["at"] = time.time()
                if self.all.get(session) is not one:
                    return {"over": True}
                if one["letter"] is not None:
                    del self.all[session]
                    return {"letter": one["letter"]}
                self.lock.wait(1)
            one["at"] = time.time()
        return {}

    def open(self, session):
        one = self.all.get(session)
        return bool(one) and time.time() - one["at"] < 10

    def tell(self, session, text, log):
        """Whether the chat has heard it, by its log. If not, the letter goes the way of all others."""
        with self.lock:
            if not self.open(session):
                return False
            one = self.all[session]
            one["letter"] = text
            self.lock.notify_all()
        if log.wait(text, TAKES):
            return True
        with self.lock:
            if self.all.get(session) is one:        # nobody has come for it
                del self.all[session]
        return log.has(text)


class Leads:
    def __init__(self, board, folder):
        self.board, self.folder, self.store = board, folder / "leads", None
        self.lodging = lodging.Lodging(folder / "architect")
        self.lock, self.lost, self.port = threading.RLock(), None, None
        self.ears, self.fresh = Ears(self), {}         # fresh: by the key of the press, the word of the ear of a chat that has not begun yet
        self.coming = {}        # by the key of the press: a lead whose chat has not begun yet
        self.starting = {}      # jobs whose chats begin at this moment
        self.begins, self.saw = {}, None        # leads whose chats begin at this moment, by the key: (the lead, the one it takes the place of); when the chats were read first
        self.checks = {}        # {lead: (the job whose answer the architect has read and has not decided about, since when)}
        self.writing, self.later, self.stops = set(), {}, {}        # leads that are being written to; {lead: (when to try again, how often it was tried, why it is not woken)}; when a chat was stopped
        self.begin = lambda job: threading.Thread(target=job, daemon=True).start()
        # away: {chat: [when its work was put away, its name]}: they must not come out into the columns. The architect itself stays there, it has 0 for the time and then its jobs
        try:
            self.store = storing.Store(folder, {"board-leads": list, "board-led": dict}, {"board-leads": joining.lead, "board-led": joining.put_away})
            self.all = list(self.store.read("board-leads", lambda x: isinstance(x, dict) and x.get("id") and isinstance(x.get("jobs"), list) and isinstance(x.get("chat"), dict)).values())
            self.away = self.store.read("board-led", lambda x: isinstance(x, list) and len(x) in (2, 3))
            live = {c.get("session") for x in self.all for c in self.chats(x)}
            self.away = {k: x for k, x in self.away.items() if k not in live}           # an earlier version has closed a work that went on here: it is not hidden
        except OSError as error:
            self.all, self.away, self.lost = [], {}, error
        self.known()

    def known(self):
        """The chats of the leads, for those who read logs: programs start them, but they are shown as chats of the person."""
        self.hired = {c["session"] for x in self.all for c in self.chats(x) if c.get("session")} | set(self.away)
        self.architects = {c["session"] for x in self.all for c in [x["chat"], *x.get("past", [])] if c.get("session")} | {k for k, x in self.away.items() if not x[0]}

    @staticmethod
    def past(lead):
        """Chats that others have replaced: earlier architects and earlier helpers of the same jobs."""
        return [*lead.get("past", []), *(c for j in lead["jobs"] for c in j.get("past", []))]

    def chats(self, lead):
        return [lead["chat"], *(j["chat"] for j in lead["jobs"] if j.get("chat")), *self.past(lead)]

    def keep(self, all=None, away=None):
        """Works and what was put away, in one step. Given ones take the place of the present only when they are on the disk."""
        all, away = self.all if all is None else all, self.away if away is None else away
        if self.lost:
            raise texts.Refusal("board.not_saved", error=self.lost)
        try:
            self.store.save({"board-leads": {x["id"]: x for x in all}, "board-led": away})
            self.all, self.away = all, away
        finally:
            self.known()

    def keep_done(self):
        """What is written here has happened already, in a chat: a full disk does not take that back, and nobody must do it again. step() tries until it is written."""
        with self.lock, contextlib.suppress(texts.Refusal):
            self.keep()

    @property
    def trouble(self):
        return texts.Refusal("board.not_saved", error=self.lost) if self.lost else self.store.trouble

    @contextlib.contextmanager
    def deciding(self, *rows):
        """A decision that could not be written down is none: who made it is told, and may make it again."""
        with self.lock:
            before = [(row, dict(row)) for row in rows]
            try:
                yield
                self.keep()
            except BaseException:
                for row, was in before:
                    row.clear()
                    row.update(was)
                raise

    def find(self, key):
        lead = next((x for x in self.all if x["id"] == key), None)
        if not lead:
            raise texts.Refusal("board.lead_gone")
        return lead

    # What the programs are started with

    def paper(self, lead):
        """The file by which the server of a chat knows its lead. It names no secrets of the person, only the word this board has made for it."""
        return self.folder / f"{lead['token'][:12]}.json"

    def write_paper(self, lead):
        paper = self.paper(lead)
        try:
            server = self.lodging.command(paper)
        except OSError as error:
            raise texts.Refusal("board.not_saved", error=error) from None
        self.hand_paper(lead, server)
        return paper, server

    def hand_paper(self, lead, server):
        keeping.write(self.paper(lead), {"port": self.port, "token": lead["token"], "wakes": bool(lead.get("wakes")), "mcpServers": {SERVER: server}})

    def ear_paper(self, token):
        return self.folder / f"ear-{token[:12]}.json"

    def hook(self, token):
        """What a chat of Claude runs at the end of every turn. The shell of the hooks is the one of Git, it reads these names with slashes."""
        paper = self.ear_paper(token)
        try:
            server = self.lodging.command(paper)
            keeping.write(paper, {"port": self.port, "token": token})
        except OSError as error:
            raise texts.Refusal("board.not_saved", error=error) from None
        command = " ".join(f'"{part}"' if set(part) & set(" \\/") else part for part in [server["command"], *server["args"], "--ear"]).replace("\\", "/")
        return {"Stop": [{"hooks": [{"type": "command", "command": command, "asyncRewake": True, "timeout": 7 * 86400}]}]}

    def hooks(self, key):
        """For a chat that begins now."""
        self.fresh[key] = self.fresh.get(key) or secrets.token_hex(16)
        return self.hook(self.fresh[key])

    def hear_again(self):
        """Ears know the board by their papers too; those of chats that are no longer here are sent away."""
        held = {self.ear_paper(c["ear"]) for x in self.all for c in self.chats(x) if c.get("ear")}
        for paper in self.folder.glob("ear-*.json"):
            with contextlib.suppress(OSError, ValueError, KeyError):
                if paper in held:
                    keeping.write(paper, {**json.loads(paper.read_text(encoding="utf-8")), "port": self.port})
                else:
                    paper.unlink()

    def serve(self, port):
        """The board may listen on another port after a new start. Those who work now read it from their papers."""
        self.port = port
        for lead in self.all:
            for pause in (.1, .3, 1, 0):
                try:
                    self.write_paper(lead)
                    break
                except texts.Refusal:           # Windows does not replace a paper at the moment it is read
                    time.sleep(pause)
            else:           # no room for a copy: who works now needs only the port
                with contextlib.suppress(OSError, ValueError, KeyError, texts.Refusal):
                    self.hand_paper(lead, json.loads(self.paper(lead).read_text(encoding="utf-8"))["mcpServers"][SERVER])
        self.hear_again()
        with contextlib.suppress(OSError):
            self.lodging.sweep(self.held_copies())

    def held_copies(self):
        """Chats begun by 1.27.0 and before call a guard, gate.py, from such a copy at every command. It stays while Claude keeps the chat, working or stopped."""
        homes = [folder for place in list(self.board.places.values()) for _, folder in place.settings()]
        return {c["gate"] for x in self.all for c in self.chats(x) if c.get("gate") and c.get("session") and any((home / "jobs" / c["session"][:8]).exists() for home in homes)}

    def tools(self, lead, agent):
        """Arguments that give the tools of an architect to its chat."""
        paper, server = self.write_paper(lead)
        if agent == "claude":
            return [f"--mcp-config={paper}", f"--allowedTools=mcp__{SERVER}"]
        quoted = json.dumps         # a string of JSON is a string of TOML too
        return [part for name, value in (("command", quoted(server["command"])), ("args", quoted(server["args"], ensure_ascii=False)), ("default_tools_approval_mode", '"approve"'), ("tool_timeout_sec", "240"))
                for part in ("-c", f"mcp_servers.{SERVER}.{name}={value}")]

    def arguments(self, session, agent):
        """The same for a chat that goes on, and how it must work without the person: nothing for a chat that is not from here."""
        lead = next((x for x in self.all if x["chat"].get("session") == session), None)
        chat = next((c for x in self.all for c in self.chats(x) if session and c.get("session") == session), None)
        alone = []
        if chat and agent == "claude":
            if not chat.get("ear"):         # begun before there were ears
                chat["ear"] = secrets.token_hex(16)
                self.keep_done()
            alone = starting.arguments(chat.get("copy"), True, self.hook(chat["ear"]))
        return [*alone, *(self.tools(lead, agent) if lead and agent in ("claude", "codex") else [])]

    # A lead begins

    def prepare(self, given, project):
        """What the person has chosen, checked: (lead, its task). Nothing is kept until its chat has begun."""
        asked, key = given["lead"], given["key"]
        split = isinstance(asked, dict) and asked.get("split") is True         # only puts tasks into the list of what is left
        if not isinstance(asked, dict) or not isinstance(asked.get("may"), list) or not split and not 0 < len(asked["may"]) <= 40:
            raise texts.Refusal("board.lead_nobody")
        if given["agent"] not in ("claude", "codex"):
            raise texts.Refusal("board.lead_agent")
        token = self.coming[key][0]["token"] if key in self.coming else secrets.token_hex(16)      # pressed again after a failure: what is chosen now counts
        may = []
        for h in [] if split else asked["may"]:
            h = {"agent": h["agent"], "account": h.get("account") if h["agent"] == "claude" else None, "model": h["model"]}
            self.board.helper_known(h, given["place"])
            if h not in may:
                may.append(h)
        old = self.find(asked["again"]) if asked.get("again") else None
        split = bool(old.get("split")) if old else split
        rules = lambda lang: "\n".join([texts.say("board.lead_split_rules", lang) if split else texts.say("board.lead_rules", lang), self.access(given["agent"], given["place"], lang)])
        lang, text, number = given.get("lang") or "ru", str(given.get("text") or "").strip(), texts.say("board.lead_number", given.get("lang") or "ru", number=key)
        chat = {"agent": given["agent"], "account": given.get("account") if given["agent"] == "claude" else None, "model": given.get("model") or None, "copy": False, **self.intent(key, given["agent"])}
        carried = []
        if old:
            cards = self.board.data.get("cards") or []
            if self.stage(old, cards)[0] in ("works", "waits"):
                raise texts.Refusal("board.lead_works")
            heard = {**old.get("heard", {}), **{j["id"]: key for j, key, how, _ in self.news(old, cards) if how != "talked"}}        # the new one reads of them in its task, but not of a talk
            lead = {**old, "token": token, "chat": chat, "past": [*old.get("past", []), old["chat"]], "may": may, "over": None, "halted": None, "wakes": True, "heard": heard, "letter": None, "reminded": False}
            self.sort(old, old["chat"])
            carried = self.unread(old, old["chat"])
            words = carried and texts.say("board.lead_words", lang, text=self.spoken(old, given["agent"], carried))
            chat.update(after=self.behind(old["chat"]), brings=[w["id"] for w in carried])
            text = "\n\n".join(filter(None, (rules(lang), number, texts.say("board.lead_again", lang, state=json.dumps(self.told(old), ensure_ascii=False, indent=1)), old["text"], words, text)))
        else:
            if not text:
                raise texts.Refusal("board.plan_empty")
            lead = {"id": key, "at": time.time(), "token": token, "place": given["place"], "folder": project["folder"], "project": project["project"], "git": bool(project.get("git")), "lang": lang,
                    "title": short(asked.get("title") or text.split("\n")[0], 120), "text": text, "chat": chat, "may": may, "marks": list(given.get("marks") or []), "jobs": [], "split": split, "put": [], "over": None, "wakes": True}
            text = "\n\n".join((rules(lang), number, text))
        self.coming[key] = lead, text
        with self.lock:
            self.keep([*(x for x in self.all if x["id"] != lead["id"]), lead])
            self.begins[key] = lead, old
        return lead, text

    # A chat is written down before it is begun, with the key of the try: {try: the key, it stands in the task too; begins: when; after: the chat it goes on from; brings: words of the person in its task}
    # and no session. 1.31.2 and before see a chat that they cannot find, and do not begin another one by themselves. docs/storing.md

    def intent(self, key, agent):
        if agent == "claude":
            self.fresh[key] = self.fresh.get(key) or secrets.token_hex(16)
        return {"session": None, "asked": time.time(), "begins": time.time(), "try": key, **({"ear": self.fresh[key]} if agent == "claude" else {})}

    @staticmethod
    def behind(chat):
        """The chat to which the person has written what a new one has to read."""
        return chat.get("session") or chat.get("after")

    @staticmethod
    def sure(error):
        """Nothing was begun. After any other error it is not known: a program may have been started and not have answered in time."""
        return isinstance(error, (ValueError, KeyError, FileNotFoundError))

    @contextlib.contextmanager
    def trying(self, key):
        """Around the start of a chat. A lead that prepare() has written down and that surely has no chat is taken away again."""
        try:
            yield
        except BaseException as error:
            self.undone(key, self.sure(error))
            raise
        self.undone(key, True)          # nothing when it has begun: Claude asks about the folder first

    def undone(self, key, sure):
        with self.lock:
            lead, old = self.begins.pop(key, (None, None))
            if lead and sure:
                self.all = [*(x for x in self.all if x is not lead), *([old] if old else [])]
                self.keep_done()

    def had(self, key):
        """The same press after a new start of the board."""
        chat = next((c for x in self.all for c in [x["chat"], *x.get("past", [])] if c.get("try") == key), None)
        if chat and not chat.get("session"):
            raise texts.Refusal("board.is_starting")
        return chat and {"session": chat["session"]}

    def began(self, key, session):
        with self.lock:
            lead = self.coming.pop(key)[0]
            old = self.begins.pop(key, (None, None))[1]
            self.fresh.pop(key, None)
            lead["chat"]["asked"] = time.time()
            if session:             # without it the chat is looked for by its key
                self.met(lead, lead["chat"], session)
            self.keep_done()
        if old:
            self.paper(old).unlink(missing_ok=True)

    def met(self, lead, chat, session):
        """A chat that was written down before its start has begun."""
        brings, after = chat.pop("brings", None) or [], chat.pop("after", None)
        chat.pop("begins", None)
        chat["session"] = session
        job = next((j for j in lead["jobs"] if j.get("chat") is chat), None)
        if lead.get("words") and (job or chat is lead["chat"]):             # what the earlier chat has not read is for this one
            lead["words"] = [{**w, "session": session, **({"read": time.time()} if w["id"] in brings else {})} if after and w["session"] == after and not w.get("read") else w for w in lead.get("words", [])]
        if job:
            self.reopen(lead)
            job.update(back=0, said="", end=None, bug=None, yours=False)
            lead.update(used=lead.get("used", 0) + 1, reminded=False)

    def hears(self, place):
        """Whether the computer or the Linux of a chat answers now. One that is silent does not say that there is no such chat, and its logs are not asked for: that would hold the board. docs/observing.md"""
        at = max([x.at for x in self.board.sights.values() if x.name == place], default=0 if place not in self.board.places else None)
        return at is None or observing.quality(at, time.time()) != "unknown"

    def find_begun(self):
        """Chats that have begun when the board was closed before it could write that down, or that did not tell their number: their first words hold the key."""
        busy = {*self.begins, *self.starting.values()}
        for lead in list(self.all):
            for chat in self.chats(lead) if self.hears(lead["place"]) else ():
                if chat.get("begins") and not chat.get("session") and chat.get("try") not in busy:
                    session = self.holder(chat, lead["place"])
                    if session:
                        with self.lock:
                            self.met(lead, chat, session)
                        self.keep_done()

    def holder(self, chat, place):
        """The chat whose first words hold the key of this one."""
        known = {c.get("session") for x in self.all for c in self.chats(x)}
        for path, c in list(self.board.chats.items()):
            if c.agent_name != chat["agent"] or c.main != c.session or c.session in known or getattr(c, "origin", None) or self.board.where.get(path) != place or (c.last or 0) < chat["begins"] - 60:
                continue
            with contextlib.suppress(OSError), open(self.board.sender.log(self.board.places[place], c) or path, encoding="utf-8", errors="replace") as log:
                for _, line in zip(range(FIRST), log):
                    with contextlib.suppress(ValueError, TypeError, AttributeError):
                        if any(chat["try"] in said for said in sending.told(json.loads(line), chat["agent"])):
                            return c.session
        return None

    # What the page shows

    @staticmethod
    def card(session, cards):
        return next((c for c in cards if session and c.get("session") == session), None)

    def said(self, chat):
        """The answer to the last message."""
        said = self.board.answer(chat.get("session"))
        if said["at"] < (chat.get("asked") or 0) - 1 or said["at"] <= (chat.get("was") or 0):         # that was before it
            return {"at": 0, "text": ""}
        return said

    def look(self, chat, cards):
        """How the last message to a chat goes: (works, asks, done, stuck or stopped; words)."""
        session, asked, now, card = chat.get("session"), chat.get("asked") or 0, time.time(), self.card(chat.get("session"), cards)
        if chat.get("begins") and not session:
            return ("works", "") if not self.saw or now - max(chat["begins"], self.saw) < 2 * FRESH or now - chat["begins"] < observing.FORGET and not self.hears(next((x["place"] for x in self.all if any(c is chat for c in self.chats(x))), None)) else ("stuck", texts.say("board.lead_not_seen"))
        if chat.get("halted") and not (card and (card.get("user") or 0) > chat["halted"] + 5):        # the person may have gone on with it in its terminal
            return "stopped", ""
        if self.board.sender.answers(session):
            return "works", ""
        since = chat.get("agent") == "claude" and self.board.permission(session)
        if since:           # it should not happen, see starting.UNASKED; the architect cannot answer for the person
            return ("stuck", texts.say("board.lead_permission")) if now - max(asked, since) > FRESH else ("works", "")
        said = self.said(chat)
        if not card or card.get("lost"):        # one that has ended long ago has no card
            if said["text"]:
                return "done", said["text"]
            return ("works", "") if now - asked < 2 * FRESH else ("stuck", texts.say("board.no_chat"))
        if card.get("works"):
            if chat.get("agent") != "claude" and not card.get("live") and now - max(asked, card["at"]) > FRESH:       # its program is gone, the log does not say so
                return "stuck", texts.say("board.lead_silent")
            return "works", ""
        if card["col"] == "stuck" and card["at"] >= asked - 5:
            return "stuck", card.get("note") or card.get("trouble") or ""
        if card["col"] == "ask" and card["at"] >= asked - 5:
            return "asks", said["text"] or "\n".join(card.get("q") or [])
        if said["text"]:
            return "done", said["text"]
        return ("works", "") if now - asked < FRESH else ("stuck", card.get("note") or texts.say("board.lead_silent"))

    def stage(self, lead, cards):
        """How the lead itself goes: works, waits for its helpers or for a letter about them, asks, done, or stopped before the end; words."""
        over = lead.get("over")
        if over and not self.again(lead, cards):
            return "done", over["text"]
        how, words = self.look(lead["chat"], cards)
        if over:            # it has finished, and the person talks with it: this is seen while it works or asks, then its result stands again
            return ("works", "") if how == "works" else ("asks", words) if how == "asks" else ("done", over["text"])
        if how == "stuck" and lead["chat"].get("agent") == "claude" and self.board.permission(lead["chat"].get("session")):
            words = texts.say("board.permission")           # nobody but the person can help the architect itself
        lost = self.toolless(lead)
        if lost and how in ("done", "asks") and lead["chat"].get("mended", 0) >= MENDS and lead.get("wakes") and not lead.get("letter") and not self.unread(lead, lead["chat"]):
            return "stopped", texts.say("board.lead_toolless")
        if how == "done" and lead.get("wakes") and (lost or not lead.get("reminded") or lead.get("letter") or self.unread(lead, lead["chat"]) or self.works(lead, cards) or self.news(lead, cards) or self.talks(lead, cards)):
            return "waits", ""
        return ("works", "") if how == "works" else ("asks", words) if how == "asks" else ("stopped", words if how == "stuck" else "")

    def again(self, lead, cards):
        """The person has written to an architect after it had finished."""
        card = self.card(lead["chat"].get("session"), cards) or {}
        return max(card.get("user") or 0, lead["chat"].get("asked") or 0) > lead["over"]["at"] or bool(self.unread(lead, lead["chat"]))

    @staticmethod
    def reopen(lead):
        """It hands out work after its end: it is not over, and what it had said stays in sight."""
        if lead.get("over"):
            lead.update(before=lead["over"]["text"], over=None, reminded=False)

    # The tools of an architect of Codex belong to the program that runs its turn. Another program that has opened its chat, to bring it a message of another chat for one, knows nothing of them

    def toolless(self, lead):
        """Whether the last turn of an architect had no tools. After a try to bring them back the log must say that they are there."""
        has = self.board.equipped(lead["chat"].get("session")) if lead["chat"].get("agent") == "codex" else True
        return has is False or has is None and bool(lead["chat"].get("mended"))

    def astray(self, session):
        """Whether a chat is an architect without its tools."""
        lead = next((x for x in self.all if session and x["chat"].get("session") == session), None)
        return bool(lead) and self.toolless(lead)

    def moved(self, old, new):
        """An architect goes on in a branch of its chat: all that was for the old one is for the new one."""
        with self.lock:
            for lead in self.all:
                chat = lead["chat"]
                if chat.get("session") == old:
                    lead["past"] = [*lead.get("past", []), {**chat, "moved": new}]
                    chat.update(session=new, asked=time.time(), was=0, halted=None)
                    for w in lead.get("words", []):
                        if w["session"] == old and not w.get("read"):
                            w["session"] = new
            self.known()
            with contextlib.suppress(OSError, texts.Refusal):       # it has begun: a full disk does not take that back
                self.keep()

    def branched(self, chat, letter):
        """The branch that has got a letter when the board was closed before it could write that down."""
        known = {c.get("session") for x in self.all for c in self.chats(x)}
        for path, c in list(self.board.chats.items()):
            if c.agent_name == "codex" and c.origin and c.origin == chat["session"] and c.session not in known:
                log = sending.Log(lambda path=path: path, "codex")
                log.at = 0
                if log.has(letter["text"]):
                    return c.session
        return None

    def works(self, lead, cards):
        """Whether a helper works, for the architect or for the person."""
        return any(self.job(j, cards)[0] in WORKS or (self.talk(lead, j, cards) or ("",))[0] in WORKS for j in lead["jobs"])

    # The person may go on with the helper of an accepted job by themselves, and the architect has to know what came of it

    @staticmethod
    def told_at(lead, job):
        """Up to what time the architect knows the chat of a job: its last event ends with the time of the words."""
        name = lead.get("heard", {}).get(job["id"], "")
        return float(name.rsplit("|", 1)[1]) if name.startswith(job["chat"]["session"] + "|") else 0

    @staticmethod
    def talked(lead, job):
        return "|talked|" in lead.get("heard", {}).get(job["id"], "")

    def talk(self, lead, job, cards):
        """What the person has begun with the helper of an accepted job and the architect has not heard: (works or talked, when the last word was said). None: nothing."""
        if job["state"] != "ok" or not lead.get("wakes") or not (job.get("chat") or {}).get("session"):
            return None
        since, chat = max(job.get("taken") or 0, self.told_at(lead, job)), job["chat"]
        wrote = (self.card(chat["session"], cards) or {}).get("user") or 0
        said = self.board.answer(chat["session"])["at"]
        if not since or max(wrote, said) <= since or not (wrote > since or self.talked(lead, job)):       # a command in the background may end after the job was accepted: nobody has asked for it
            return None
        how = self.look(chat, cards)[0]
        return ("works" if how in WORKS or self.owed(chat, how) else "talked"), max(wrote, said)

    def talks(self, lead, cards, quiet=float("-inf")):
        """[(job, name of the event, "talked", the last words of the helper)]."""
        found = [(j, self.talk(lead, j, cards)) for j in lead["jobs"]]
        return [(j, f"{j['chat']['session']}|{j['chat'].get('asked')}|talked|{t[1]}", "talked", self.board.answer(j["chat"]["session"])["text"]) for j, t in found
                if t and t[0] == "talked" and time.time() - t[1] >= quiet]

    def tell(self, lead, news, lang):
        """The news in words. Of a talk also what the person has said, the last of it when it is long."""
        room, found = WORDS // len(news), []
        for j, _, state, words in news:
            lines = [TOLD[state](lang, job=j["id"], title=short(j["title"], 100))]
            if state == "talked":
                mine = "\n".join(self.board.person_said(j["chat"]["session"], max(j.get("taken") or 0, self.told_at(lead, j))))
                most = max(room, LONG)
                lines += [mine if len(mine) <= most else "…" + mine[-most:], texts.say("board.lead_talked_end", lang)]
            found.append("\n".join(filter(None, [*lines, short(words, room)])))
        return "\n\n".join(found)

    # The architect sleeps while its helpers work, and is woken by a letter

    def event(self, job, cards):
        """What has happened to the helper of a job since the last message to it: (a name that does not change, state, words). None while it works."""
        if job["state"] != "given":
            return None
        how, words = self.look(job["chat"], cards)
        if how in WORKS or self.owed(job["chat"], how):
            return None
        chat = job["chat"]
        kind = how if how in ("stuck", "stopped") else "waits" if self.board.waits(chat["session"]) else "said"        # whether the last words ask something is only a guess, and it may change
        return f"{chat['session']}|{chat.get('asked')}|{kind}|{self.said(chat)['at']}", how, words

    def news(self, lead, cards):
        """What the architect has not heard yet: [(job, name of the event, state, words)]."""
        found = [(j, self.event(j, cards)) for j in lead["jobs"]]
        return [(j, *e) for j, e in found if e and lead.get("heard", {}).get(j["id"]) != e[0]] + self.talks(lead, cards, QUIET)

    def hear(self, lead, job, cards):
        """The architect knows it by itself, no letter is needed."""
        event = self.event(job, cards) or next((x[1:] for x in self.talks(lead, cards) if x[0] is job), None)
        if event and lead.get("wakes") and lead.get("heard", {}).get(job["id"]) != event[0]:
            with self.lock:
                lead.setdefault("heard", {})[job["id"]] = event[0]
                self.keep_done()

    def step(self, cards, now):
        """One look at the board: who is to be woken, and who gets the words of the person. Only a chat whose turn is over, and never one that the person has stopped or whose limit has run out."""
        self.saw = self.saw or now
        if self.trouble and not self.lost:
            self.keep_done()
        self.find_begun()
        for lead in list(self.all):
            if not lead["chat"].get("session"):
                continue            # nobody to write to yet
            for job in lead["jobs"]:
                chat = job.get("chat")
                if chat and chat.get("session") and (chat.get("letter") or self.unread(lead, chat)):
                    self.knock(lead, chat, cards, now, lambda how, lead=lead, chat=chat: self.parcel(self.due(lead, chat, how, cards)))
            if lead.get("wakes") and not lead.get("over") or lead.get("letter") or self.unread(lead, lead["chat"]):
                self.knock(lead, lead["chat"], cards, now, lambda how, lead=lead: self.letter(lead, cards, how))

    @staticmethod
    def desk(lead, chat):
        """(by what name it is known who is written to, where the letter on its way is kept)."""
        return (lead["id"], lead) if chat is lead["chat"] else (chat["session"], chat)

    def knock(self, lead, chat, cards, now, make):
        key, desk = self.desk(lead, chat)
        if key in self.writing:
            return
        how = self.look(chat, cards)[0]
        if how == "works" or how == "stopped" and not self.due(lead, chat, how, cards):
            self.later.pop(key, None)
            return
        if key in self.later and now < self.later[key][0]:
            return
        if desk.get("letter"):          # the board was closed while it wrote, or could not see whether the letter had come
            return self.write(key, lambda: self.check(lead, chat))
        letter = make(how)
        if letter:
            self.write(key, lambda: self.wake(lead, chat, letter))
        else:
            self.later.pop(key, None)

    def write(self, key, job):
        """Beside the board: typing into a chat may take a minute."""
        self.writing.add(key)

        def run():
            try:
                job()
            finally:
                self.writing.discard(key)
                self.board.show_leads()
        self.begin(run)

    def letter(self, lead, cards, how):
        lang, n, words = lead.get("lang") or "ru", lead.get("letters", 0) + 1, self.parcel(self.due(lead, lead["chat"], how, cards))
        calm = how in ("done", "asks") and lead.get("wakes") and not lead.get("over") and not self.board.waits(lead["chat"]["session"])        # a letter must not answer a question about a permission
        lost, tries = calm and self.toolless(lead), lead["chat"].get("mended", 0)
        if calm and tries and not lost:
            lead["chat"]["mended"] = tries = 0
        if lost and tries >= MENDS and not words:       # it could do nothing with news
            return None
        news, remind = self.news(lead, cards)[:LETTER] if calm else [], False
        if news and words and self.ears.open(lead["chat"]["session"]):        # the words of the person are typed, as their own, and may have to wait for the line; the news need not
            words = None
        if news:
            text = texts.say("board.lead_wake", lang, n=n, news=self.tell(lead, news, lang))
            if words:
                text += "\n\n" + texts.say("board.lead_words", lang, text=words["text"])
        elif words:
            text = words["text"]
        elif calm and how == "done" and not lead.get("reminded") and not self.works(lead, cards) and not self.talks(lead, cards):
            left = "; ".join(j["title"] for j in lead["jobs"] if j["state"] != "ok")
            remind, text = True, texts.say("board.lead_remind", lang, n=n) + (" " + texts.say("board.lead_left", lang, jobs=short(left, 500)) if left else "")
        elif lost:
            text = texts.say("board.lead_mend", lang, n=n)
        else:
            return None
        if lost and (news or words or remind):
            text += "\n\n" + texts.say("board.lead_tools", lang)
        return {**(words or {}), "n": n, "text": text, "heard": {j["id"]: key for j, key, _, _ in news}, "remind": remind, **({"mends": 1 if words else tries + 1} if lost else {})}

    def wake(self, lead, chat, letter):
        """The letter is written down before it is sent: when the board is closed in between, the log of the chat tells whether it has come."""
        (key, desk), began, session = self.desk(lead, chat), time.time(), chat["session"]
        letter.update(before={k: chat.get(k) for k in ("asked", "was")}, since=self.board.sender.size(session))
        try:
            with self.lock:
                if set(letter.get("words") or []) - {w["id"] for w in self.unread(lead, chat)}:
                    return          # the person has just taken it back
                desk["letter"] = letter
                if "n" in letter:
                    lead["letters"] = letter["n"]
                self.keep()
            with journal.asked("chat_wake", agent=chat.get("agent"), often=True):
                told = self.board.sender.reply({"session": session, "text": letter["text"], "files": letter.get("files") or [], "key": "wake-" + secrets.token_hex(8), "ours": not letter.get("words")})["state"]
        except Exception as error:      # the letter must outlive any failure
            sure = isinstance(error, (ValueError, KeyError)) and getattr(error, "key", "") != "board.not_saved"        # surely nothing was sent
            self.put_off(key, error)
            if getattr(error, "key", "") == "board.left_typed":
                letter["typed"] = True          # it stands in the line of the chat: only the same words can be sent on from there
            with self.lock, contextlib.suppress(texts.Refusal):
                if sure and not letter.get("typed"):
                    desk["letter"] = None
                self.keep()
            return
        if self.stops.get(session, 0) > began:
            self.touch(chat["session"], halted=self.stops[session])         # the person was faster
        if told == "unknown":
            with self.lock, contextlib.suppress(texts.Refusal):
                letter["asked"] = chat.get("asked")
                self.keep()
            return self.put_off(key)
        self.settle(lead, chat, letter)

    def has_come(self, chat, letter):
        return self.board.sender.came(chat["session"], letter["text"], letter.get("files") or [], letter.get("since") or 0)

    def check(self, lead, chat):
        """Whether a letter has come after all. If not, all is as before it, and what has happened is told in a new one."""
        desk = self.desk(lead, chat)[1]
        letter = desk["letter"]
        if self.has_come(chat, letter):
            return self.settle(lead, chat, letter)
        branch = desk is lead and self.branched(chat, letter)
        if branch:
            self.moved(chat["session"], branch)
            return self.settle(lead, chat, letter)
        if letter.get("typed"):
            return self.wake(lead, chat, letter)
        with self.lock, contextlib.suppress(texts.Refusal):
            if letter.get("asked", chat.get("asked")) == chat.get("asked"):          # nobody has written to it since
                chat.update(letter["before"])
            desk["letter"] = None
            self.keep()

    def settle(self, lead, chat, letter):
        key, desk = self.desk(lead, chat)
        self.later.pop(key, None)
        with self.lock, contextlib.suppress(texts.Refusal):
            desk["letter"] = None
            self.were_read(lead, letter.get("words") or [])
            if desk is lead:
                lead.update(heard={**lead.get("heard", {}), **letter["heard"]}, reminded=letter.get("remind", not letter["heard"]))
                if letter.get("mends"):
                    chat["mended"] = letter["mends"]
            self.keep()

    def put_off(self, key, why=None):
        n = self.later.get(key, (0, 0, None))[1]
        if why is not None:
            why = {"code": why.key, "given": {k: str(v)[:300] for k, v in why.given.items()}} if isinstance(why, texts.Refusal) else {"code": "board.not_sent", "given": {"error": str(why)[:300] or type(why).__name__}}
        self.later[key] = time.time() + PAUSES[min(n, len(PAUSES) - 1)], n + 1, why

    # The person may say something at any moment. A program of Codex or Antigravity does not hear it before its turn is over, and a second one beside it would split the chat:
    # the words wait here. words of a lead: [{id: the key of the press, session, text, files, at, now: written to a chat that does not work, read: when}]

    def whose(self, session):
        """The work a chat belongs to now, and the chat in it."""
        return next(((x, c) for x in list(self.all) for c in (x["chat"], *(j["chat"] for j in x["jobs"] if j.get("chat"))) if session and c.get("session") == session), (None, None))

    @staticmethod
    def unread(lead, chat):
        return [w for w in lead.get("words", []) if w["session"] == Leads.behind(chat) and not w.get("read")]

    @staticmethod
    def were_read(lead, ids, **more):
        for w in lead.get("words", []):
            if w["id"] in ids:
                w.update(read=time.time(), **more)

    def held(self):
        """Files of letters that wait."""
        return {f for x in list(self.all) for w in x.get("words", []) if not w.get("read") for f in w["files"]}

    def due(self, lead, chat, how, cards):
        """The words of the person that may go to a chat now."""
        words = self.unread(lead, chat)
        if not words or how == "works" or self.board.sender.answers(chat["session"]) or self.board.waits(chat["session"]):
            return []
        limit = ((self.card(chat["session"], cards) or {}).get("reply") or {}).get("how") == "limit"
        return words if how != "stopped" and not limit or any(w.get("now") for w in words) else []

    def owed(self, chat, how):
        """Its turn is over, but the words of the person are on their way to it: it is not done yet."""
        lead, _ = self.whose(chat.get("session"))
        return bool(lead) and how in ("done", "asks") and chat["session"] not in self.later and bool(chat.get("letter") or self.unread(lead, chat))

    @staticmethod
    def parcel(words):
        """One letter out of several, as much as a chat takes at once. The rest goes with the next one."""
        taken, size, files = [], 0, []
        for w in words:
            size += len(w["text"])
            if taken and (size > SAID or len(files) + len(w["files"]) > sending.FILES):
                break
            taken.append(w)
            files += w["files"]
        return {"text": "\n\n".join(w["text"] for w in taken if w["text"]), "files": files, "words": [w["id"] for w in taken], "heard": {}} if taken else None

    def spoken(self, lead, agent, words):
        """The same for a chat that gets them inside of something else, with the paths of the files."""
        files = [f for w in words for f in w["files"]]
        text = self.board.sender.whole(self.board.places[lead["place"]], agent, "\n\n".join(w["text"] for w in words if w["text"]), files)
        self.board.sender.files.sent([self.board.sender.files.get(f) for f in files])
        return text

    def sort(self, lead, chat):
        """A letter that was on its way when nobody writes any more: it has come, or its words wait again."""
        key, desk = self.desk(lead, chat)
        letter = desk.get("letter")
        if not letter:
            return
        if key in self.writing:
            raise texts.Refusal("board.is_sending")
        if self.has_come(chat, letter):
            self.settle(lead, chat, letter)
        else:
            desk["letter"] = None

    def reply(self, given):
        """The person writes to a chat. One that cannot hear it now gets it when its turn is over: {state: waits}."""
        session, text, files, key = self.board.sender.right(given)
        lead, chat = self.whose(session)
        if not lead:
            return self.board.sender.reply(given)

        def pressed():
            word = next((w for w in lead.get("words", []) if w["id"] == key), None)
            return word and {"state": "came" if word.get("read") else "waits"}
        if pressed():
            return pressed()
        if not self.unread(lead, chat) and not self.board.sender.answers(session):          # a chat begun a moment ago has no log yet, but its program is known
            try:
                return self.board.sender.reply({"session": session, "text": text, "files": files, "key": key})
            except texts.Refusal as error:
                if error.key not in LATE:
                    raise
        text = sending.clean(text)
        if not text and not files:
            raise ValueError("wrong request")
        if len(text) > SAID:
            raise texts.Refusal("board.long_reply", most=SAID)
        sending.readable([self.board.sender.files.get(f) for f in files])
        idle = not self.board.sender.answers(session) and session not in self.board.sender.busy
        with self.lock:
            lead, chat = self.whose(session)
            if not lead:            # the work has been put away meanwhile
                raise texts.Refusal("board.lead_gone")
            if pressed():
                return pressed()
            was = lead.get("words", [])
            lead["words"] = [*(w for w in was if not w.get("read") or time.time() - w["read"] < 86400), {"id": key, "session": session, "text": text, "files": list(dict.fromkeys(files)), "at": time.time(), **({"now": True} if idle else {})}]
            try:
                self.keep()
            except (OSError, texts.Refusal):
                lead["words"] = was
                raise
        if idle:
            self.later.pop(self.desk(lead, chat)[0], None)       # it goes at the next look, with all that has waited
        self.board.show_leads()
        return {"state": "waits"}

    def going(self, lead):
        return {i for x in (lead, *(j["chat"] for j in lead["jobs"] if j.get("chat"))) for i in (x.get("letter") or {}).get("words") or []}

    def unsend(self, given):
        """The person takes a letter back while it still waits."""
        with self.lock:
            lead, word = next(((x, w) for x in self.all for w in x.get("words", []) if w["id"] == given["key"]), (None, None))
            if not word or word.get("read") or word["id"] in self.going(lead):
                raise texts.Refusal("board.letter_gone")
            with self.deciding(lead):
                lead["words"] = [w for w in lead["words"] if w is not word]
        self.board.show_leads()

    def letters(self, lead, chat, cards):
        """What the page says about them. One that was read is named for a while, until something newer is said to the chat."""
        words = [w for w in lead.get("words", []) if w["session"] == chat.get("session") and (not w.get("read") or time.time() - w["read"] < READ and w["read"] >= (chat.get("asked") or 0))]
        if not words:
            return []
        how, going, why = self.look(chat, cards)[0], self.going(lead), self.later.get(self.desk(lead, chat)[0], (0, 0, None))[2]
        rests = how != "works" and not self.board.sender.answers(chat["session"]) and not self.due(lead, chat, how, cards)
        return [{"key": w["id"], "text": w["text"], "files": len(w["files"]), "at": w.get("read") or w["at"], "state": "read" if w.get("read") else "goes" if w["id"] in going else "rests" if rests else "waits",
                 **({"why": why} if why and not w.get("read") else {})} for w in words]

    def job(self, job, cards):
        how, words = job["state"], ""
        if how == "given":
            how, words = self.look(job["chat"], cards)
            if self.owed(job["chat"], how):
                how, words = "works", ""
            if how == "works" and job.get("back") and job.get("returns"):        # every letter counted as a return before 1.28.0: such a job just works
                how = "back"
        return how, words

    def outcome(self, lead, job, cards):
        """The same for the person and for the architect's list: when the architect is done, nobody checks the job any more. hand: it waits for the person; undone; left: a work finished before
        outcomes were asked for; bug: the person has returned it."""
        how, words = self.job(job, cards)
        if how == "ok" or how in WORKS:
            return how, words
        if job.get("end"):
            return job["end"]["how"], job["end"]["text"]
        if lead.get("over"):
            return "left", ""
        return ("bug", job["bug"]) if job.get("bug") else (how, words)

    def waiting(self, lead, cards):
        """Jobs the person has not checked yet."""
        return [j for j in lead["jobs"] if self.outcome(lead, j, cards)[0] == "hand"]

    def called(self, lead, words):
        """The marks that are named in these words by their numbers: {number: title, and where it leads}."""
        jobs = {m: j["id"] for j in lead["jobs"] for m in j.get("marks") or []}
        found = {m: self.board.items[m] for text in words for m in MARK.findall(text or "") if m in self.board.items}
        return {m: {"title": short(x["title"], 100), "job": jobs.get(m), "link": x["link"] if re.match("https?://", str(x.get("link") or "")) else None} for m, x in found.items() if x.get("title")}

    def names(self):
        """A chat of an architect or of a helper begins with our rules, they are no name for it."""
        return {**{k: x[1] for k, x in self.away.items() if x[1]}, **{c.get("session"): j["title"] for x in self.all for j in x["jobs"] if j.get("chat") for c in [*j.get("past", []), j["chat"]] if c.get("session")},
                **{c.get("session"): x["title"] for x in self.all for c in [*x.get("past", []), x["chat"]] if c.get("session")}}

    def mark(self, cards):
        """What the board must know about these chats. aside: it is not in the columns; kept: an architect decides about it, or it was stopped on purpose, so nobody else goes on with it;
        waits: an architect that will be woken."""
        aside, kept, waits = set(), set(), set()
        closed = {k: x[2] for k, x in self.away.items() if len(x) == 3}
        led = {j["session"]: {"session": k, "title": self.away[k][1]} for k, work in closed.items() for j in work["jobs"] if j.get("session")}
        for lead in self.all:
            stage = self.stage(lead, cards)[0]
            aside |= {c.get("session") for c in self.past(lead)}
            kept |= {c.get("session") for c in self.chats(lead) if c.get("halted")}
            if stage == "waits":
                waits.add(lead["chat"].get("session"))
            if lead.get("wakes") and stage in ("works", "waits"):
                kept |= {j["chat"].get("session") for j in lead["jobs"] if j.get("chat")}
            for chat in lead.get("past", []):
                card = chat.get("moved") and self.card(chat.get("session"), cards)
                if card:
                    card["moved"] = chat["moved"]
            for chat in (lead["chat"], *(j["chat"] for j in lead["jobs"] if j.get("chat"))):
                card = self.card(chat.get("session"), cards)
                if card:
                    card["letters"] = self.letters(lead, chat, cards)
                    if card.get("windowless"):
                        card["reply"] = {"how": "later"}
        for found in (aside, kept, waits):
            found.discard(None)         # a chat that is about to begin
        for card in cards:
            session = card.get("session")
            shut = self.away.get(session)
            if session in closed:
                card["kids"] = closed[session]
            if session in led:
                card["lead"] = led[session]
            if session and (session in aside or shut and not card.get("works") and (card.get("user") or 0) <= shut[0]):         # the person may go on with a chat of a work put away
                card["aside"] = card["kept"] = True
            if session in kept:
                card["kept"] = True
            if session in waits:
                card["waits"] = True

    def shown(self, cards):
        found, coming = [], [lead for lead, old in list(self.begins.values()) if not old]
        for lead in self.all:
            if any(lead is x for x in coming):
                continue            # it may still be refused
            how, words = self.stage(lead, cards)
            jobs, reads = [], self.checks.get(lead["id"], (None, 0)) if how == "works" else (None, 0)
            over = lead.get("over")
            for j in lead["jobs"]:
                state, said = self.outcome(lead, j, cards)
                ready = state == "done" and j.get("chat")
                jobs.append({"id": j["id"], "title": j["title"], "state": state, "yours": bool(j.get("yours")), "returns": j.get("returns", 0),
                             "said": short(j.get("said") if state in ("ok", "back") else said if state in ("stuck", "asks", "hand", "undone", "bug") else "", 300), "at": ready and self.said(j["chat"])["at"] or (j.get("chat") or {}).get("asked"), "checks": reads[1] if ready and reads[0] == j["id"] else None,
                             **{k: (j.get("chat") or {}).get(k) for k in ("agent", "account", "model", "session")}})
            found.append({"id": lead["id"], "at": lead["at"], "project": lead["project"], "place": lead["place"], "folder": lead["folder"], "title": lead["title"], "stage": how, "text": short(words), "again": bool(over) and how != "done", "before": short(lead.get("before") if not over else over["text"] if how != "done" else ""), "hand": (lead.get("over") or {}).get("hand") or "",
                          **{k: lead["chat"].get(k) for k in ("agent", "account", "model", "session")}, "may": lead["may"], "split": bool(lead.get("split")), "put": len(lead.get("put") or []), "jobs": jobs,
                          "marks": self.called(lead, [words, (lead.get("over") or {}).get("hand"), *(j["said"] for j in jobs)]),
                          "letters": len(self.unread(lead, lead["chat"])), "asleep": how in ("waits", "asks") and self.later.get(lead["id"], (0, 0, None))[2] or None, "busy": how in ("works", "waits") or any(self.look(c, cards)[0] == "works" for c in self.chats(lead)[1:])})
        return sorted(found, key=lambda x: -x["at"])

    # What the person does

    def press(self, given):
        lead = self.find(str(given["id"]))
        what = given["what"]
        cards = self.board.data.get("cards") or []
        if what == "stop":
            failed, past = None, self.past(lead)
            if self.look(lead["chat"], cards)[0] != "works":
                self.halted(lead["chat"]["session"])        # its turn is over, but it must not be woken
            for chat in [lead["chat"], *(j["chat"] for j in lead["jobs"] if j["state"] == "given"), *past]:
                how = self.look(chat, cards)[0]
                try:
                    if how == "works" or chat is not lead["chat"] and (how != "done" or chat in past) and self.board.runs(chat["session"]):
                        self.board.stop(chat["session"])
                except texts.Refusal as error:
                    failed = error
            if failed:
                raise failed
        elif what == "close":
            with self.lock:
                if self.stage(lead, cards)[0] in ("works", "waits") or any(self.look(c, cards)[0] == "works" for c in self.chats(lead)[1:]):
                    raise texts.Refusal("board.lead_works")
                hand = self.waiting(lead, cards)
                if hand and given.get("sure") is not True:
                    raise texts.Refusal("board.lead_unchecked", n=len(hand))
                names, told = self.names(), next(x for x in self.shown(cards) if x["id"] == lead["id"])
                away = {**self.away, **{c["session"]: [time.time(), names.get(c["session"])] for c in self.chats(lead) if c.get("session")}}
                if lead["chat"].get("session"):
                    away[lead["chat"]["session"]] = [0, lead["title"], {k: told[k] for k in ("id", "jobs", "marks")}]
                self.keep([x for x in self.all if x is not lead], away)
                self.paper(lead).unlink(missing_ok=True)
            self.board.put_away(lead["chat"].get("session"))
        elif what == "works":
            with self.lock:
                job = self.asked(lead, given)
                marks, checked = job.get("marks"), job["end"]["text"]
                with self.deciding(job):
                    job.update(state="ok", said=checked, yours=True, end=None, bug=None)
            self.close_marks(lead, marks, checked)
        elif what == "bug":
            text = str(given.get("text") or "").strip()
            if not text:
                raise texts.Refusal("board.no_bug")
            job, lang = self.asked(lead, given) if given.get("job") else None, lead.get("lang") or "ru"
            end = job and job["end"]
            words = texts.say("board.lead_job_bug", lang, job=job["id"], title=job["title"], text=text) if job else texts.say("board.lead_bug", lang, text=text)
            told = self.reply({"session": lead["chat"]["session"], "text": words, "files": [], "key": given["key"]})
            with self.lock:
                self.reopen(lead)
                lead["reminded"] = False
                if job and job.get("end") is end:           # the architect may have been faster and handed it out already
                    job.update(end=None, bug=short(text, 300))
                self.keep_done()
            return told
        else:
            raise ValueError("wrong request")
        return {}

    def asked(self, lead, given):
        """The job the person answers about: only one that waits for them."""
        job = self.one(lead, given)
        if job["state"] == "ok" or (job.get("end") or {}).get("how") != "hand":
            raise texts.Refusal("board.lead_not_asked")
        return job

    def close_marks(self, lead, marks, checked):
        marks = [m for m in marks or [] if m in lead.get("marks", []) and m in self.board.items and leaving.open_(self.board.items[m])]
        if marks:
            self.board.record([{"id": m, "col": "ok", "at": time.time(), "note": checked} for m in marks])

    def halted(self, session):
        """The person or the architect has stopped a chat."""
        if not session:
            return
        self.stops[session] = time.time()
        self.touch(session, halted=self.stops[session])

    def touch(self, session, **what):
        with self.lock:
            chats = [c for x in self.all for c in self.chats(x) if c.get("session") == session]
            for chat in chats:
                chat.update(what)
            if chats:
                self.keep_done()

    # What an architect does

    def told(self, lead):
        cards, rows = self.board.data.get("cards") or [], []
        for j in lead["jobs"]:
            state, words = self.outcome(lead, j, cards)
            ended = state in ("hand", "undone", "bug")
            name = {"ok": "accepted by the person" if j.get("yours") else "accepted", "wait": "not started", "hand": "waits for the person to check", "undone": "not done", "left": "not accepted", "bug": "returned by the person"}
            rows.append({"job": j["id"], "title": j["title"], "state": name.get(state, state), "about": (words if ended else j.get("said")) or "", **({"last_words": short(words, 600)} if words and state != "ok" and not ended else {}),
                         **({"helper": self.name(j["chat"])} if j.get("chat") else {}), **({"folder": j["folder"]} if j.get("folder") else {}),
                         **({"two_versions": [c.get("session") or c.get("try") for c in self.past({"jobs": [j]})]} if j.get("clash") else {})})
        put = [self.board.items[m]["title"] for m in lead.get("put") or [] if m in self.board.items]
        return {"goal": lead["title"], "jobs": rows, **({"left_for_later": put} if put else {})}

    @staticmethod
    def name(h):
        return " ".join(filter(None, (h["agent"], (h.get("account") or "").split("@")[0], h["model"])))

    def call(self, given):
        token = given.get("token")
        lead = next((x for x in [*self.all, *(x for x, *_ in self.coming.values())] if isinstance(token, str) and secrets.compare_digest(x["token"].encode(), token.encode())), None)
        if not lead:
            raise texts.Refusal("board.lead_gone")
        do = {"plan": self.plan, "helpers": self.helpers, "start_chat": self.start_chat, "read_chat": self.read_chat, "tell_chat": self.tell_chat, "stop_chat": self.stop_chat, "accept": self.accept, "leave": self.leave, "state": lambda lead, a: self.told(lead),
              "finish": self.finish}.get(given.get("tool"))
        a = given.get("given")
        if not do or not isinstance(a, dict):
            raise ValueError("wrong request")
        end = time.time() + READS
        while not self.board.data.get("ready") and time.time() < end:       # the architect asks at once after an update: a chat not read yet would look lost
            time.sleep(.2)
        told = do(lead, {**a, "key": given.get("key")})
        if given["tool"] == "read_chat" and told["state"] in ("done", "asks"):
            if self.checks.get(lead["id"], (None,))[0] != told["job"]:
                self.checks[lead["id"]] = told["job"], time.time()
                self.board.show_leads()
        elif given["tool"] in ("start_chat", "tell_chat", "stop_chat", "accept", "finish") and self.checks.pop(lead["id"], None):
            self.board.show_leads()
        return {"told": told}

    def one(self, lead, a):
        job = next((j for j in lead["jobs"] if j["id"] == str(a["job"])), None)
        if not job:
            raise texts.Refusal("board.lead_job")
        return job

    def plan(self, lead, a):
        """The whole list of jobs. Those that have begun stay, whatever the new list says."""
        if lead.get("split"):
            raise texts.Refusal("board.lead_split")
        titles = [short(t, 200) for t in a["jobs"]]
        if not 0 < len(titles) <= JOBS or not all(titles):
            raise ValueError("jobs: 1 to 60 titles")
        with self.deciding(lead, *lead["jobs"]):
            old = {j["title"]: j for j in lead["jobs"]}
            jobs = [old.pop(t, None) or {"title": t, "state": "wait"} for t in dict.fromkeys(titles)]
            jobs = [*(j for j in old.values() if j["state"] != "wait" or (j.get("end") or {}).get("how") == "hand"), *jobs]
            top = max([int(j["id"]) for j in jobs if j.get("id")] + [int(j["id"]) for j in lead["jobs"]] + [0])
            for j in jobs:
                if not j.get("id"):
                    top += 1
                    j["id"] = str(top)
            lead["jobs"] = jobs
            if a.get("goal"):
                lead["title"] = short(a["goal"], 120)
        self.board.show_leads()
        return self.told(lead)

    def helpers(self, lead, a):
        limits = self.board.data.get("limits") or []
        rows = []
        for n, h in enumerate(lead["may"], 1):
            mine = [x for x in limits if x["service"] == h["agent"] and (h["agent"] != "claude" or (x.get("email") or "").lower() == (h["account"] or "").lower())]
            left = [{"hours": round(w[0] / 60), "left_percent": 100 if w[2] and w[2] < time.time() else max(0, round(100 - w[1]))} for x in mine[:1] for w in x["windows"]]
            rows.append({"helper": str(n), "name": self.name(h), "limits": left, "access": self.access(h["agent"], lead["place"], lead.get("lang") or "ru")})
        return {"helpers": rows, "at_once": AT_ONCE}

    def access(self, agent, place, lang):
        return starting.access(agent, self.board.places[place].home, lang)

    def where(self, lead, folder):
        """(the folder a helper begins in, whether it has git). Another project than that of the lead must be known to the board."""
        if not folder:
            return lead["folder"], lead.get("git")
        here = next((c for c in self.board.choices() if c["place"] == lead["place"]), None)
        project = self.board.named(str(folder), here["projects"]) if here else None
        if not project:
            raise texts.Refusal("board.lead_folder", folder=short(folder, 300))
        return project["folder"], project.get("git")

    def start_chat(self, lead, a):
        job, task = self.one(lead, a), str(a["task"]).strip()
        if not task:
            raise ValueError("task is empty")
        n = str(a["helper"])
        if lead.get("split"):
            raise texts.Refusal("board.lead_split")
        if not n.isdigit() or not 0 < int(n) <= len(lead["may"]):
            raise texts.Refusal("board.lead_helper")
        h, cards = lead["may"][int(n) - 1], self.board.data.get("cards") or []
        folder, git = self.where(lead, a.get("folder") or job.get("folder"))          # another helper of the same job goes on in the same project
        key, place = a["key"], (lead["id"], job["id"])
        with self.lock:
            if self.job(job, cards)[0] in WORKS or place in self.starting:
                raise texts.Refusal("board.lead_busy")
            if job.get("clash") in (True, key):          # the same call may come twice; only another one says that it was understood
                with self.deciding(job):
                    job["clash"] = key
                raise texts.Refusal("board.lead_clash", chats=", ".join(c["session"] or c.get("try") or "?" for c in [*job.get("past", []), *([job["chat"]] if job.get("chat") else [])]) or "–")
            if sum(self.job(j, cards)[0] in WORKS or (lead["id"], j["id"]) in self.starting for j in lead["jobs"]) >= AT_ONCE:
                raise texts.Refusal("board.lead_many", n=AT_ONCE)
            if lead.get("used", 0) >= MOST:
                raise texts.Refusal("board.lead_enough", n=MOST)
            self.starting[place] = key
        try:
            lang, words, before = lead.get("lang") or "ru", self.unread(lead, job["chat"]) if job.get("chat") else [], dict(job)
            said = words and self.spoken(lead, h["agent"], words)          # the person wrote to the earlier chat, and it has not read it
            text = "\n\n".join(filter(None, (task, said and texts.say("board.lead_words", lang, text=said), texts.say("board.lead_number", lang, number=key), texts.say("board.lead_helper_rules", lang), self.access(h["agent"], lead["place"], lang))))
            copy = bool(h["agent"] == "claude" and git and a.get("copy") is not False)
            earlier = job.get("chat")
            chat = {**h, "copy": copy, **self.intent(key, h["agent"]), **({"after": self.behind(earlier)} if earlier else {}), **({"brings": [w["id"] for w in words]} if words else {})}
            with self.deciding(job):        # not written down – not begun
                job.pop("clash", None)
                job.update(state="given", folder=folder if folder != lead["folder"] else None, chat=chat, past=[*job.get("past", []), *([earlier] if earlier else [])])
            session, tried = None, False
            try:
                self.replace(lead, before)
                tried = True
                told = self.board.start({"key": key, "place": lead["place"], "folder": folder, "agent": h["agent"], "account": h["account"], "model": h["model"], "text": text, "copy": copy, "planned": True}, quiet=True)
                if told.get("waits"):
                    raise texts.Refusal("board.lead_unknown")
                session = told.get("session")
            except Exception as error:
                done = self.board.made.get(key)
                if not done and (not tried or self.sure(error)):
                    with self.lock:
                        job.clear()
                        job.update(before)
                        self.keep_done()
                    raise
                session = done and done.get("session")
            with self.lock:
                if session:
                    self.met(lead, chat, session)
                self.keep_done()
        finally:
            self.starting.pop(place, None)
            self.fresh.pop(key, None)
        self.board.show_leads()
        return {"job": job["id"], "state": "works", "own_copy": copy, **({"the_person_wrote": said} if said else {}),
                **({} if session else {"next": "The chat was begun but has not told its number yet. Do not begin another one: the board looks for it and calls you."})}

    def replace(self, lead, job):
        """The earlier chat of a job is stopped before another one begins: two would change the same files."""
        session = (job.get("chat") or {}).get("session")
        if session and self.board.runs(session):
            self.board.stop(session)
            self.hear(lead, job, self.board.data.get("cards") or [])

    def begun(self, lead, a):
        job = self.one(lead, a)
        if not (job.get("chat") or {}).get("session"):
            raise texts.Refusal("board.lead_not_begun")
        return job

    def read_chat(self, lead, a):
        job = self.begun(lead, a)
        end = time.time() + (0 if lead.get("wakes") else min(WAIT, max(0, float(a.get("wait") or 0))))
        while True:
            state, words = self.job(job, self.board.data.get("cards") or [])
            if state not in WORKS or time.time() >= end or job["state"] == "ok":
                break
            time.sleep(.5)
        if job["state"] == "ok":
            words = self.board.answer(job["chat"]["session"])["text"]
        if state not in WORKS:
            self.hear(lead, job, self.board.data.get("cards") or [])
        return {"job": job["id"], "state": state, "words": short(words, 20000), **({"next": "Do not wait: end your turn, you will be called."} if lead.get("wakes") and state in WORKS else {})}

    def tell_chat(self, lead, a):
        job, text, why = self.begun(lead, a), str(a["text"]).strip(), short(a.get("why"), 300)
        if job["chat"]["agent"] == "claude":        # it may come as the word of a hook, and nobody must do what a hook says
            text = texts.say("board.lead_told", lead.get("lang") or "ru", text=text)
        told = self.board.sender.reply({"session": job["chat"]["session"], "text": text, "files": [], "key": a["key"], "ours": True})
        with self.lock:
            self.reopen(lead)
            job.update(state="given", end=None, bug=None, yours=False)
            if why:        # a mistake; an answer or one more thing to do is no return, and it does not end a correction that goes on
                job.update(back=1, returns=job.get("returns", 0) + 1, said=why)
            lead["reminded"] = False
            self.keep_done()
        self.board.show_leads()
        return {"job": job["id"], "sent": told["state"]}

    def stop_chat(self, lead, a):
        job = self.begun(lead, a)
        self.board.stop(job["chat"]["session"])
        self.hear(lead, job, self.board.data.get("cards") or [])
        return {"job": job["id"], "state": "stopped"}

    def accept(self, lead, a):
        job, checked = self.one(lead, a), short(a["checked"], 300)
        if not checked:
            raise ValueError("checked is empty: say how you have checked the result yourself")
        if self.job(job, self.board.data.get("cards") or [])[0] in WORKS:
            raise texts.Refusal("board.lead_busy")
        with self.deciding(job):
            if job["state"] != "ok":            # what the helper says from now on, it says to the person
                chat = job.get("chat") or {}
                read = lead.get("heard", {}).get(job["id"], "").startswith(f"{chat.get('session')}|{chat.get('asked')}|")
                card = self.card(chat.get("session"), self.board.data.get("cards") or []) or {}
                job["taken"] = read and self.told_at(lead, job) or max(time.time(), card.get("user") or 0, self.board.answer(chat.get("session"))["at"])
            job.pop("clash", None)
            job.update(state="ok", said=checked, end=None, bug=None, yours=False, marks=self.marks(a))
        self.close_marks(lead, job["marks"], checked)
        self.board.show_leads()
        return self.told(lead)

    @staticmethod
    def marks(a):
        return [m for m in a.get("marks") or [] if isinstance(m, str)][:JOBS]

    def leave(self, lead, a):
        """A task for later, in the list of what is left. The same one said twice is one."""
        title, note = short(a["title"], 200), short(a.get("note"))
        if not title:
            raise ValueError("title is empty")
        with self.deciding(lead):
            put = list(lead.get("put") or [])
            key = next((m for m in put if (self.board.items.get(m) or {}).get("title") == title), None)
            if not key and len(put) >= JOBS:
                raise texts.Refusal("board.lead_enough", n=JOBS)
            key = key or "".join(random.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(5))
            if key not in put:
                put.append(key)
            lead["put"], lead["title"] = put, short(a.get("goal"), 120) or lead["title"]
        self.board.record([{"id": key, "col": "later", "at": time.time(), "title": title, "note": note, "project": mark.folder(lead["folder"]), "cwd": lead["folder"], "session": lead["chat"].get("session")}])
        return {"put": len(put)}

    def hand_over(self, lead, key):
        """The work does not end while the architect has not read all that the person has said. The same call may come again when its answer was lost."""
        chat = lead["chat"]
        self.sort(lead, chat)
        with self.lock:
            words = [w for w in lead.get("words", []) if key and w.get("by") == key] or self.unread(lead, chat)
            if words:
                said = self.spoken(lead, chat["agent"], words)
                self.were_read(lead, [w["id"] for w in words], by=key)
                self.keep_done()            # the words go out with this answer, whatever the disk says
                raise texts.Refusal("board.lead_unread", text=said)

    def tell_talks(self, lead, key, cards):
        """The same for a talk of the person with a helper: it may be the very end of the work."""
        was, news = lead.get("talked") or {}, self.talks(lead, cards)
        if news:
            was = {"key": key, "text": self.tell(lead, news, lead.get("lang") or "ru")}
            with self.lock:
                lead["talked"] = was
                lead.setdefault("heard", {}).update({j["id"]: name for j, name, _, _ in news})
                self.keep_done()
        if news or key and was.get("key") == key:
            raise texts.Refusal("board.lead_talks", text=was["text"])

    def finish(self, lead, a):
        self.hand_over(lead, a.get("key"))
        cards = self.board.data.get("cards") or []
        if self.works(lead, cards):
            raise texts.Refusal("board.lead_busy")
        self.tell_talks(lead, a.get("key"), cards)
        rows, ends = a.get("outcomes") or [], {}
        rows = json.loads(rows) if isinstance(rows, str) else rows          # a program begun before an update does not know this field and may send it as text
        if not isinstance(rows, list) or not all(isinstance(x, dict) for x in rows):
            raise ValueError("outcomes: a list of {job, outcome, text}")
        for x in rows:
            job, text = self.one(lead, x), short(x.get("text"), 300)
            if job["state"] == "ok":
                raise texts.Refusal("board.lead_taken", job=job["id"], title=short(job["title"], 100))
            if x.get("outcome") in ENDS and text:
                ends[job["id"]] = {"end": {"how": ENDS[x["outcome"]], "text": text}, "marks": self.marks(x)}
        left = [f"{j['id']} «{short(j['title'], 100)}»" for j in lead["jobs"] if j["state"] != "ok" and j["id"] not in ends]
        if left:
            raise texts.Refusal("board.lead_left", jobs="; ".join(left))
        words = "\n".join(filter(None, (short(a["summary"]), short(a.get("not_done")))))
        if not words:
            raise ValueError("summary is empty")
        heard = {j["id"]: key for j, key, _, _ in self.news(lead, cards)}        # all is settled: if the person returns one job, the others are no news
        with self.deciding(lead, *lead["jobs"]):
            for job in lead["jobs"]:
                if job["id"] in ends:
                    job.update(ends[job["id"]], bug=None)
            lead["heard"] = {**lead.get("heard", {}), **heard}
            lead["title"] = short(a.get("goal"), 120) or lead["title"]
            lead["letter"], lead["before"], lead["over"] = None, None, {"at": time.time(), "text": words, "hand": short(a.get("by_hand"))}
        self.board.show_leads()
        return {"finished": True}


class Models:
    """The models the programs offer, by the agents: [[what to start with, how to call it]]."""

    def __init__(self, board):
        self.board, self.agy, self.at = board, [], 0

    def codex(self, home):
        """The newest of every family, in the order of Codex itself."""
        try:
            rows = json.loads((home / ".codex" / "models_cache.json").read_text(encoding="utf-8"))["models"]
            found = {}
            for m in sorted((m for m in rows if m.get("visibility") == "list" and PLAIN.fullmatch(str(m.get("slug")))), key=lambda m: m.get("priority") or 0):
                known = re.fullmatch(r"gpt-([\d.]+)-(\w+)", m["slug"])
                number, family = known.groups() if known else (None, m.get("display_name") or m["slug"])
                found.setdefault(family, [m["slug"], f"{family.capitalize()} {number}" if number else family])
            return list(found.values())
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return []

    def ask(self):
        """Antigravity tells its models only by itself, in seconds: once a day."""
        if time.time() - self.at < 86400:
            return
        self.at = time.time()
        program = starting.direct("agy", self.board.program)
        if not program:
            return
        self.at -= 86400 - 600          # no answer on a busy computer: again in ten minutes, not tomorrow
        out = self.board.run([*program, "models"], capture_output=True, timeout=180, stdin=-3, creationflags=0x08000000 if sys.platform == "win32" else 0).stdout.decode("utf-8", "replace")
        found = [line.split("\t") for line in out.splitlines() if "\t" in line]
        self.agy = [[k.strip(), re.sub(r"\s*\(High\)$", "", name.strip())] for k, name in found if name.strip().endswith("(High)") and PLAIN.fullmatch(k.strip())]
        if self.agy:
            self.at = time.time()

    def of(self, place):
        return {"claude": [["opus", "Opus"], ["sonnet", "Sonnet"], ["haiku", "Haiku"], ["fable", "Fable"]], "codex": self.codex(place.home), "antigravity": self.agy}
