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

import keeping
import leaving
import lodging
import mark
import starting
import texts

SERVER = "eyebright"
AT_ONCE = 4             # helpers that work at the same moment: a mistake of an architect must not spend a whole limit
MOST = 60               # helpers of one architect
JOBS = 60
LONG = 2000             # letters of a word about a job
FRESH = 60              # seconds after a message while the cards may still show what was before it
WAIT = 45               # an answer to the architect must come before its program loses patience
READS = 150             # seconds a call may wait until a board that has just started has read the chats; less than the patience of architect.py
PAUSES = (15, 30, 60, 120)      # seconds until a letter that was not taken is tried again
LETTER, WORDS = 10, 2000        # helpers in one letter and letters of all their words: read_chat gives the rest
PLAIN = re.compile(r"[\w.:-]{1,80}")
WORKS = ("works", "back")
ENDS = {"by_hand": "hand", "not_done": "undone"}        # how an architect calls the outcome of a job it has not accepted, and the state it gives
MARK = re.compile(r"(?<![\w./-])[a-z2-9]{5}(?![\w/-])")       # a number of a mark in the words of an architect: only those the board knows count
TOLD = {"done": lambda *a, **k: texts.say("board.lead_done", *a, **k), "asks": lambda *a, **k: texts.say("board.lead_asks", *a, **k),
        "stuck": lambda *a, **k: texts.say("board.lead_stuck", *a, **k), "stopped": lambda *a, **k: texts.say("board.lead_stopped", *a, **k)}


def helper_key(h):
    return h["agent"], h.get("account"), h["model"]


def short(text, long=LONG):
    text = str(text or "").strip()
    return text if len(text) <= long else text[:long - 1] + "…"


class Leads:
    def __init__(self, board, folder):
        self.board, self.file, self.folder = board, folder / "board-leads.json", folder / "leads"
        self.lodging = lodging.Lodging(folder / "architect")
        self.lock, self.lost, self.port = threading.RLock(), None, None
        self.coming = {}        # by the key of the press: a lead whose chat has not begun yet
        self.starting = {}      # jobs whose chats begin at this moment
        self.writing, self.later, self.stops = set(), {}, {}        # leads that are being written to; {lead: (when to try again, how often it was tried, why it is not woken)}; when a chat was stopped
        self.begin = lambda job: threading.Thread(target=job, daemon=True).start()
        self.shut = folder / "board-led.json"       # {chat: [when its work was put away, its name]}: they must not come out into the columns
        try:
            self.all = [x for x in keeping.read(self.file, list) if isinstance(x, dict) and x.get("id") and isinstance(x.get("jobs"), list)]
            self.away = {k: x for k, x in keeping.read(self.shut, dict).items() if isinstance(x, list) and len(x) == 2}
        except OSError as error:
            self.all, self.away, self.lost = [], {}, error
        self.known()

    def known(self):
        """The chats of the leads, for those who read logs: programs start them, but they are shown as chats of the person."""
        self.hired = {c["session"] for x in self.all for c in self.chats(x) if c.get("session")} | set(self.away)

    @staticmethod
    def past(lead):
        """Chats that others have replaced: earlier architects and earlier helpers of the same jobs."""
        return [*lead.get("past", []), *(c for j in lead["jobs"] for c in j.get("past", []))]

    def chats(self, lead):
        return [lead["chat"], *(j["chat"] for j in lead["jobs"] if j.get("chat")), *self.past(lead)]

    def keep(self):
        if self.lost:
            raise texts.Refusal("board.not_saved", error=self.lost)
        keeping.write(self.file, self.all)
        self.known()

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
        with contextlib.suppress(OSError):
            self.lodging.sweep()

    def tools(self, lead, agent):
        """Arguments that give the tools of an architect to its chat."""
        paper, server = self.write_paper(lead)
        if agent == "claude":
            return [f"--mcp-config={paper}", f"--allowedTools=mcp__{SERVER}"]
        quoted = json.dumps         # a string of JSON is a string of TOML too
        return [part for name, value in (("command", quoted(server["command"])), ("args", quoted(server["args"], ensure_ascii=False)), ("default_tools_approval_mode", '"approve"'), ("tool_timeout_sec", "240"))
                for part in ("-c", f"mcp_servers.{SERVER}.{name}={value}")]

    def arguments(self, session, agent):
        """The same for a chat that goes on: nothing for a chat that is not from here."""
        lead = next((x for x in self.all if x["chat"].get("session") == session), None)
        if lead and agent in ("claude", "codex"):
            return self.tools(lead, agent)
        return []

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
        rules = lambda lang: texts.say("board.lead_split_rules", lang) if split else texts.say("board.lead_rules", lang)
        lang, text = given.get("lang") or "ru", str(given.get("text") or "").strip()
        chat = {"agent": given["agent"], "account": given.get("account") if given["agent"] == "claude" else None, "model": given.get("model") or None}
        if old:
            cards = self.board.data.get("cards") or []
            if self.stage(old, cards)[0] in ("works", "waits"):
                raise texts.Refusal("board.lead_works")
            heard = {**old.get("heard", {}), **{j["id"]: key for j, key, _, _ in self.news(old, cards)}}        # the new one reads of them in its task
            lead = {**old, "token": token, "chat": chat, "past": [*old.get("past", []), old["chat"]], "may": may, "over": None, "halted": None, "wakes": True, "heard": heard, "letter": None, "reminded": False}
            text = "\n\n".join(filter(None, (rules(lang), texts.say("board.lead_again", lang, state=json.dumps(self.told(old), ensure_ascii=False, indent=1)), old["text"], text)))
        else:
            if not text:
                raise texts.Refusal("board.plan_empty")
            lead = {"id": key, "at": time.time(), "token": token, "place": given["place"], "folder": project["folder"], "project": project["project"], "git": bool(project.get("git")), "lang": lang,
                    "title": short(asked.get("title") or text.split("\n")[0], 120), "text": text, "chat": chat, "may": may, "marks": list(given.get("marks") or []), "jobs": [], "split": split, "put": [], "over": None, "wakes": True}
            text = rules(lang) + "\n\n" + text
        self.coming[key] = lead, text
        return lead, text

    def began(self, key, session):
        with self.lock:
            lead, _ = self.coming.pop(key)
            lead["chat"].update(session=session, asked=time.time())
            old = [x for x in self.all if x["id"] == lead["id"]]
            self.all = [*(x for x in self.all if x["id"] != lead["id"]), lead]
            self.keep()
        for x in old:
            self.paper(x).unlink(missing_ok=True)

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
        if chat.get("halted") and not (card and (card.get("user") or 0) > chat["halted"] + 5):        # the person may have gone on with it in its terminal
            return "stopped", ""
        if self.board.sender.answers(session):
            return "works", ""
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
        if lead.get("over"):
            return "done", lead["over"]["text"]
        how, words = self.look(lead["chat"], cards)
        if how == "done" and lead.get("wakes") and (not lead.get("reminded") or lead.get("letter") or self.works(lead, cards) or self.news(lead, cards)):
            return "waits", ""
        return ("works", "") if how == "works" else ("asks", words) if how == "asks" else ("stopped", words if how == "stuck" else "")

    def works(self, lead, cards):
        """Whether a helper works."""
        return any(self.job(j, cards)[0] in WORKS for j in lead["jobs"])

    # The architect sleeps while its helpers work, and is woken by a letter

    def event(self, job, cards):
        """What has happened to the helper of a job since the last message to it: (a name that does not change, state, words). None while it works."""
        if job["state"] != "given":
            return None
        how, words = self.look(job["chat"], cards)
        if how in WORKS:
            return None
        chat = job["chat"]
        kind = how if how in ("stuck", "stopped") else "waits" if self.board.waits(chat["session"]) else "said"        # whether the last words ask something is only a guess, and it may change
        return f"{chat['session']}|{chat.get('asked')}|{kind}|{self.said(chat)['at']}", how, words

    def news(self, lead, cards):
        """What the architect has not heard yet: [(job, name of the event, state, words)]."""
        found = [(j, self.event(j, cards)) for j in lead["jobs"]]
        return [(j, *e) for j, e in found if e and lead.get("heard", {}).get(j["id"]) != e[0]]

    def hear(self, lead, job, cards):
        """The architect knows it by itself, no letter is needed."""
        event = self.event(job, cards)
        if event and lead.get("wakes") and lead.get("heard", {}).get(job["id"]) != event[0]:
            with self.lock:
                lead.setdefault("heard", {})[job["id"]] = event[0]
                self.keep()

    def step(self, cards, now):
        """One look at the board: who is to be woken. Only one whose turn is over, and never one that the person has stopped or whose limit has run out."""
        for lead in list(self.all):
            key = lead["id"]
            if not lead.get("wakes") or lead.get("over") or key in self.writing:
                continue
            how, _ = self.look(lead["chat"], cards)
            if how in ("works", "stopped"):
                self.later.pop(key, None)
                continue
            if key in self.later and now < self.later[key][0]:
                continue
            if lead.get("letter"):      # the board was closed while it wrote, or could not see whether the letter had come
                self.write(lead, self.check)
            elif how in ("done", "asks") and not self.board.waits(lead["chat"]["session"]):       # a letter must not answer a question about a permission
                letter = self.letter(lead, cards, how)
                if letter:
                    self.write(lead, lambda lead, letter=letter: self.wake(lead, letter))
                else:
                    self.later.pop(key, None)

    def write(self, lead, job):
        """Beside the board: typing into a chat may take a minute."""
        self.writing.add(lead["id"])

        def run():
            try:
                job(lead)
            finally:
                self.writing.discard(lead["id"])
                self.board.show_leads()
        self.begin(run)

    def letter(self, lead, cards, how):
        lang, n, news = lead.get("lang") or "ru", lead.get("letters", 0) + 1, self.news(lead, cards)[:LETTER]
        if news:
            text = texts.say("board.lead_wake", lang, n=n, news="\n\n".join(
                "\n".join(filter(None, (TOLD[state](lang, job=j["id"], title=short(j["title"], 100)), short(words, WORDS // len(news))))) for j, _, state, words in news))
        elif how == "done" and not lead.get("reminded") and not self.works(lead, cards):
            left = "; ".join(j["title"] for j in lead["jobs"] if j["state"] != "ok")
            text = texts.say("board.lead_remind", lang, n=n) + (" " + texts.say("board.lead_left", lang, jobs=short(left, 500)) if left else "")
        else:
            return None
        return {"n": n, "text": text, "heard": {j["id"]: key for j, key, _, _ in news}}

    def wake(self, lead, letter):
        """The letter is written down before it is sent: when the board is closed in between, the log of the chat tells whether it has come."""
        chat, began = lead["chat"], time.time()
        letter["before"] = {k: chat.get(k) for k in ("asked", "was")}
        try:
            with self.lock:
                lead.update(letter=letter, letters=letter["n"])
                self.keep()
            told = self.board.sender.reply({"session": chat["session"], "text": letter["text"], "files": [], "key": "wake-" + secrets.token_hex(8)})["state"]
        except Exception as error:      # the letter must outlive any failure
            sure = isinstance(error, (ValueError, KeyError)) and getattr(error, "key", "") != "board.not_saved"        # surely nothing was sent
            self.put_off(lead, error)
            if getattr(error, "key", "") == "board.left_typed":
                letter["typed"] = True          # it stands in the line of the chat: only the same words can be sent on from there
            with self.lock, contextlib.suppress(texts.Refusal):
                if sure and not letter.get("typed"):
                    lead["letter"] = None
                self.keep()
            return
        if self.stops.get(chat["session"], 0) > began:
            self.touch(chat["session"], halted=self.stops[chat["session"]])         # the person was faster
        if told == "unknown":
            with self.lock, contextlib.suppress(texts.Refusal):
                letter["asked"] = chat.get("asked")
                self.keep()
            return self.put_off(lead)
        self.settle(lead, letter)

    def check(self, lead):
        """Whether a letter has come after all. If not, all is as before it, and what has happened is told in a new one."""
        letter, chat = lead["letter"], lead["chat"]
        if self.board.sender.came(chat["session"], letter["text"]):
            return self.settle(lead, letter)
        if letter.get("typed"):
            return self.wake(lead, letter)
        with self.lock, contextlib.suppress(texts.Refusal):
            if letter.get("asked", chat.get("asked")) == chat.get("asked"):          # nobody has written to it since
                chat.update(letter["before"])
            lead["letter"] = None
            self.keep()

    def settle(self, lead, letter):
        self.later.pop(lead["id"], None)
        with self.lock, contextlib.suppress(texts.Refusal):
            lead.update(letter=None, heard={**lead.get("heard", {}), **letter["heard"]}, reminded=not letter["heard"])
            self.keep()

    def put_off(self, lead, why=None):
        n = self.later.get(lead["id"], (0, 0, None))[1]
        if why is not None:
            why = {"code": why.key, "given": {k: str(v)[:300] for k, v in why.given.items()}} if isinstance(why, texts.Refusal) else {"code": "board.not_sent", "given": {"error": str(why)[:300] or type(why).__name__}}
        self.later[lead["id"]] = time.time() + PAUSES[min(n, len(PAUSES) - 1)], n + 1, why

    def job(self, job, cards):
        how, words = job["state"], ""
        if how == "given":
            how, words = self.look(job["chat"], cards)
            if how == "works" and job.get("back"):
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
        return {**{k: title for k, (_, title) in self.away.items() if title}, **{c.get("session"): j["title"] for x in self.all for j in x["jobs"] if j.get("chat") for c in [*j.get("past", []), j["chat"]]},
                **{c.get("session"): x["title"] for x in self.all for c in [*x.get("past", []), x["chat"]]}}

    def mark(self, cards):
        """What the board must know about these chats. aside: it is not in the columns; kept: an architect decides about it, or it was stopped on purpose, so nobody else goes on with it;
        waits: an architect that will be woken."""
        aside, kept, waits = set(), set(), set()
        for lead in self.all:
            stage = self.stage(lead, cards)[0]
            aside |= {c.get("session") for c in self.past(lead)}
            kept |= {c.get("session") for c in self.chats(lead) if c.get("halted")}
            if stage == "waits":
                waits.add(lead["chat"].get("session"))
            if lead.get("wakes") and stage in ("works", "waits"):
                kept |= {j["chat"].get("session") for j in lead["jobs"] if j.get("chat")}
        for card in cards:
            session = card.get("session")
            shut = self.away.get(session)
            if session and (session in aside or shut and not card.get("works") and (card.get("user") or 0) <= shut[0]):         # the person may go on with a chat of a work put away
                card["aside"] = card["kept"] = True
            if session in kept:
                card["kept"] = True
            if session in waits:
                card["waits"] = True

    def shown(self, cards):
        found = []
        for lead in self.all:
            how, words = self.stage(lead, cards)
            jobs = []
            for j in lead["jobs"]:
                state, said = self.outcome(lead, j, cards)
                jobs.append({"id": j["id"], "title": j["title"], "state": state, "yours": bool(j.get("yours")),
                             "said": short(j.get("said") if state in ("ok", "back") else said if state in ("stuck", "asks", "hand", "undone", "bug") else "", 300), "at": (j.get("chat") or {}).get("asked"),
                             **{k: (j.get("chat") or {}).get(k) for k in ("agent", "account", "model", "session")}})
            found.append({"id": lead["id"], "at": lead["at"], "project": lead["project"], "place": lead["place"], "folder": lead["folder"], "title": lead["title"], "stage": how, "text": short(words), "hand": (lead.get("over") or {}).get("hand") or "",
                          **{k: lead["chat"].get(k) for k in ("agent", "account", "model", "session")}, "may": lead["may"], "split": bool(lead.get("split")), "put": len(lead.get("put") or []), "jobs": jobs,
                          "marks": self.called(lead, [words, (lead.get("over") or {}).get("hand"), *(j["said"] for j in jobs)]),
                          "asleep": how in ("waits", "asks") and self.later.get(lead["id"], (0, 0, None))[2] or None, "busy": how in ("works", "waits") or any(self.look(c, cards)[0] == "works" for c in self.chats(lead)[1:])})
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
                names = self.names()
                away = {**self.away, **{c["session"]: [time.time(), names.get(c["session"])] for c in self.chats(lead) if c.get("session")}}
                keeping.write(self.shut, away)
                self.away = away
                self.all = [x for x in self.all if x is not lead]
                self.keep()
                self.paper(lead).unlink(missing_ok=True)
        elif what == "works":
            with self.lock:
                job = self.asked(lead, given)
                marks, checked = job.get("marks"), job["end"]["text"]
                job.update(state="ok", said=checked, yours=True, end=None, bug=None)
                self.keep()
            self.close_marks(lead, marks, checked)
        elif what == "bug":
            text = str(given.get("text") or "").strip()
            if not text:
                raise texts.Refusal("board.no_bug")
            job, lang = self.asked(lead, given) if given.get("job") else None, lead.get("lang") or "ru"
            end = job and job["end"]
            words = texts.say("board.lead_job_bug", lang, job=job["id"], title=job["title"], text=text) if job else texts.say("board.lead_bug", lang, text=text)
            told = self.board.sender.reply({"session": lead["chat"]["session"], "text": words, "files": [], "key": given["key"]})
            with self.lock:
                lead.update(over=None, reminded=False)
                if job and job.get("end") is end:           # the architect may have been faster and handed it out already
                    job.update(end=None, bug=short(text, 300))
                self.keep()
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
        self.stops[session] = time.time()
        self.touch(session, halted=self.stops[session])

    def touch(self, session, **what):
        with self.lock:
            chats = [c for x in self.all for c in self.chats(x) if c.get("session") == session]
            for chat in chats:
                chat.update(what)
            if chats:
                self.keep()

    # What an architect does

    def told(self, lead):
        cards, rows = self.board.data.get("cards") or [], []
        for j in lead["jobs"]:
            state, words = self.outcome(lead, j, cards)
            ended = state in ("hand", "undone", "bug")
            name = {"ok": "accepted by the person" if j.get("yours") else "accepted", "wait": "not started", "hand": "waits for the person to check", "undone": "not done", "left": "not accepted", "bug": "returned by the person"}
            rows.append({"job": j["id"], "title": j["title"], "state": name.get(state, state), "about": (words if ended else j.get("said")) or "", **({"last_words": short(words, 600)} if words and state != "ok" and not ended else {}),
                         **({"helper": self.name(j["chat"])} if j.get("chat") else {})})
        put = [self.board.items[m]["title"] for m in lead.get("put") or [] if m in self.board.items]
        return {"goal": lead["title"], "jobs": rows, **({"left_for_later": put} if put else {})}

    @staticmethod
    def name(h):
        return " ".join(filter(None, (h["agent"], (h.get("account") or "").split("@")[0], h["model"])))

    def call(self, given):
        token = given.get("token")
        lead = next((x for x in [*self.all, *(x for x, _ in self.coming.values())] if isinstance(token, str) and secrets.compare_digest(x["token"].encode(), token.encode())), None)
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
        return {"told": do(lead, {**a, "key": given.get("key")})}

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
        with self.lock:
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
            self.keep()
        self.board.show_leads()
        return self.told(lead)

    def helpers(self, lead, a):
        limits = self.board.data.get("limits") or []
        rows = []
        for n, h in enumerate(lead["may"], 1):
            mine = [x for x in limits if x["service"] == h["agent"] and (h["agent"] != "claude" or (x.get("email") or "").lower() == (h["account"] or "").lower())]
            left = [{"hours": round(w[0] / 60), "left_percent": 100 if w[2] and w[2] < time.time() else max(0, round(100 - w[1]))} for x in mine[:1] for w in x["windows"]]
            rows.append({"helper": str(n), "name": self.name(h), "limits": left})
        return {"helpers": rows, "at_once": AT_ONCE}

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
        with self.lock:
            busy = sum(self.job(j, cards)[0] in WORKS for j in lead["jobs"]) + sum(owner == lead["id"] for owner, _ in self.starting)
            if self.job(job, cards)[0] in WORKS or (lead["id"], job["id"]) in self.starting:
                raise texts.Refusal("board.lead_busy")
            if busy >= AT_ONCE:
                raise texts.Refusal("board.lead_many", n=AT_ONCE)
            if lead.get("used", 0) >= MOST:
                raise texts.Refusal("board.lead_enough", n=MOST)
            self.starting[lead["id"], job["id"]] = True
        try:
            self.replace(lead, job)
            text, at = task + "\n\n" + texts.say("board.lead_helper_rules", lead.get("lang") or "ru"), time.time()
            copy = h["agent"] == "claude" and lead.get("git") and a.get("copy") is not False
            told = self.board.start({"key": a["key"], "place": lead["place"], "folder": lead["folder"], "agent": h["agent"], "account": h["account"], "model": h["model"], "text": text, "copy": bool(copy), "planned": True}, quiet=True)
            if told.get("waits") or not told.get("session"):
                raise texts.Refusal("board.lead_unknown")
            with self.lock:
                job.update(state="given", back=0, said="", end=None, bug=None, yours=False, chat={**h, "session": told["session"], "asked": at}, past=[*job.get("past", []), *([job["chat"]] if job.get("chat") else [])])
                lead.update(used=lead.get("used", 0) + 1, reminded=False)
                self.keep()
        finally:
            self.starting.pop((lead["id"], job["id"]), None)
        self.board.show_leads()
        return {"job": job["id"], "state": "works", "own_copy": bool(copy)}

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
        job, text = self.begun(lead, a), str(a["text"]).strip()
        told = self.board.sender.reply({"session": job["chat"]["session"], "text": text, "files": [], "key": a["key"]})
        with self.lock:
            job.update(state="given", back=job.get("back", 0) + 1, said=short(a.get("why") or text, 300), end=None, bug=None, yours=False)
            lead["reminded"] = False
            self.keep()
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
        with self.lock:
            job.update(state="ok", said=checked, end=None, bug=None, yours=False, marks=self.marks(a))
            self.keep()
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
        with self.lock:
            put = lead.setdefault("put", [])
            key = next((m for m in put if (self.board.items.get(m) or {}).get("title") == title), None)
            if not key and len(put) >= JOBS:
                raise texts.Refusal("board.lead_enough", n=JOBS)
            key = key or "".join(random.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(5))
            if key not in put:
                put.append(key)
            self.keep()
        self.board.record([{"id": key, "col": "later", "at": time.time(), "title": title, "note": note, "project": mark.folder(lead["folder"]), "cwd": lead["folder"], "session": lead["chat"].get("session")}])
        return {"put": len(put)}

    def finish(self, lead, a):
        cards = self.board.data.get("cards") or []
        if self.works(lead, cards):
            raise texts.Refusal("board.lead_busy")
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
        with self.lock:
            for job in lead["jobs"]:
                if job["id"] in ends:
                    job.update(ends[job["id"]], bug=None)
            lead["heard"] = {**lead.get("heard", {}), **heard}
            lead["letter"], lead["over"] = None, {"at": time.time(), "text": words, "hand": short(a.get("by_hand"))}
            self.keep()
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
        out = self.board.run([*program, "models"], capture_output=True, timeout=60, stdin=-3, creationflags=0x08000000 if sys.platform == "win32" else 0).stdout.decode("utf-8", "replace")
        found = [line.split("\t") for line in out.splitlines() if "\t" in line]
        self.agy = [[k.strip(), re.sub(r"\s*\(High\)$", "", name.strip())] for k, name in found if name.strip().endswith("(High)") and PLAIN.fullmatch(k.strip())]

    def of(self, place):
        return {"claude": [["opus", "Opus"], ["sonnet", "Sonnet"], ["haiku", "Haiku"], ["fable", "Fable"]], "codex": self.codex(place.home), "antigravity": self.agy}
