"""An architect: a chat that does not do the tasks itself. Through the board it starts other chats for them, reads and corrects them and tells when all is done.

It is an MCP server for that chat: board/architect.py speaks to the chat, and passes every call here. A chat may do only what its token allows: start the helpers
the person has chosen, and write to those it has started itself. When it stops, another one goes on from what is kept here. docs/architect.md. Python 3.8+, no packages.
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
PLAIN = re.compile(r"[\w.:-]{1,80}")
WORKS = ("works", "back")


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
        try:
            self.all = [x for x in keeping.read(self.file, list) if isinstance(x, dict) and x.get("id") and isinstance(x.get("jobs"), list)]
        except OSError as error:
            self.all, self.lost = [], error
        self.known()

    def known(self):
        """The chats of the leads, for those who read logs: programs start them, but they are shown as chats of the person."""
        self.hired = {c["session"] for x in self.all for c in [x["chat"], *x.get("past", []), *(j["chat"] for j in x["jobs"] if j.get("chat"))] if c.get("session")}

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
        keeping.write(self.paper(lead), {"port": self.port, "token": lead["token"], "mcpServers": {SERVER: server}})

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
            if self.stage(old, self.board.data.get("cards") or [])[0] == "works":
                raise texts.Refusal("board.lead_works")
            lead = {**old, "token": token, "chat": chat, "past": [*old.get("past", []), old["chat"]][-20:], "may": may, "over": None, "halted": None}
            text = "\n\n".join(filter(None, (rules(lang), texts.say("board.lead_again", lang, state=json.dumps(self.told(old), ensure_ascii=False, indent=1)), old["text"], text)))
        else:
            if not text:
                raise texts.Refusal("board.plan_empty")
            lead = {"id": key, "at": time.time(), "token": token, "place": given["place"], "folder": project["folder"], "project": project["project"], "git": bool(project.get("git")), "lang": lang,
                    "title": short(asked.get("title") or text.split("\n")[0], 120), "text": text, "chat": chat, "may": may, "marks": list(given.get("marks") or []), "jobs": [], "split": split, "put": [], "over": None}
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

    def look(self, chat, cards):
        """How the last message to a chat goes: (works, asks, done, stuck or stopped; words)."""
        session, asked, now = chat.get("session"), chat.get("asked") or 0, time.time()
        if chat.get("halted"):
            return "stopped", ""
        if self.board.sender.answers(session):
            return "works", ""
        card, said = self.card(session, cards), self.board.answer(session)
        if said["at"] < asked - 1 or said["at"] <= (chat.get("was") or 0):         # that was before the last message
            said = {"at": 0, "text": ""}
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
        """How the lead itself goes: works, asks, done, or stopped before the end; words."""
        if lead.get("over"):
            return "done", lead["over"]["text"]
        how, words = self.look(lead["chat"], cards)
        return ("works", "") if how == "works" else ("asks", words) if how == "asks" else ("stopped", words if how == "stuck" else "")

    def job(self, job, cards):
        how, words = job["state"], ""
        if how == "given":
            how, words = self.look(job["chat"], cards)
            if how == "works" and job.get("back"):
                how = "back"
        return how, words

    def names(self):
        """A chat of an architect or of a helper begins with our rules, they are no name for it."""
        return {**{j["chat"].get("session"): j["title"] for x in self.all for j in x["jobs"] if j.get("chat")}, **{x["chat"].get("session"): x["title"] for x in self.all}}

    def shown(self, cards):
        found = []
        for lead in self.all:
            how, words = self.stage(lead, cards)
            jobs = []
            for j in lead["jobs"]:
                state, said = self.job(j, cards)
                jobs.append({"id": j["id"], "title": j["title"], "state": state, "said": short(j.get("said") if state in ("ok", "back") else said if state in ("stuck", "asks") else "", 300), "at": (j.get("chat") or {}).get("asked"),
                             **{k: (j.get("chat") or {}).get(k) for k in ("agent", "account", "model", "session")}})
            found.append({"id": lead["id"], "at": lead["at"], "project": lead["project"], "place": lead["place"], "folder": lead["folder"], "title": lead["title"], "stage": how, "text": short(words), "hand": (lead.get("over") or {}).get("hand") or "",
                          **{k: lead["chat"].get(k) for k in ("agent", "account", "model", "session")}, "may": lead["may"], "split": bool(lead.get("split")), "put": len(lead.get("put") or []), "jobs": jobs})
        return sorted(found, key=lambda x: -x["at"])

    # What the person does

    def press(self, given):
        lead = self.find(str(given["id"]))
        what = given["what"]
        if what == "stop":
            failed = None
            for chat in [lead["chat"], *(j["chat"] for j in lead["jobs"] if j["state"] == "given")]:
                if self.look(chat, self.board.data.get("cards") or [])[0] == "works":
                    try:
                        self.board.stop(chat["session"])
                    except texts.Refusal as error:
                        failed = error
            if failed:
                raise failed
        elif what == "close":
            with self.lock:
                if self.stage(lead, self.board.data.get("cards") or [])[0] == "works":
                    raise texts.Refusal("board.lead_works")
                self.all = [x for x in self.all if x is not lead]
                self.keep()
                self.paper(lead).unlink(missing_ok=True)
        elif what == "bug":
            text = str(given.get("text") or "").strip()
            if not text:
                raise texts.Refusal("board.no_bug")
            told = self.board.sender.reply({"session": lead["chat"]["session"], "text": texts.say("board.lead_bug", lead.get("lang") or "ru", text=text), "files": [], "key": given["key"]})
            with self.lock:
                lead["over"] = None
                self.keep()
            return told
        else:
            raise ValueError("wrong request")
        return {}

    def halted(self, session):
        """The person or the architect has stopped a chat."""
        self.touch(session, halted=time.time())

    def touch(self, session, **what):
        with self.lock:
            chats = [c for x in self.all for c in [x["chat"], *(j["chat"] for j in x["jobs"] if j.get("chat"))] if c.get("session") == session]
            for chat in chats:
                chat.update(what)
            if chats:
                self.keep()

    # What an architect does

    def told(self, lead):
        cards, rows = self.board.data.get("cards") or [], []
        for j in lead["jobs"]:
            state, words = self.job(j, cards)
            rows.append({"job": j["id"], "title": j["title"], "state": {"ok": "accepted", "wait": "not started"}.get(state, state), "about": j.get("said") or "", **({"last_words": short(words, 600)} if words and state != "ok" else {}),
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
            jobs = [*(j for j in old.values() if j["state"] != "wait"), *jobs]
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
            text, at = task + "\n\n" + texts.say("board.lead_helper_rules", lead.get("lang") or "ru"), time.time()
            copy = h["agent"] == "claude" and lead.get("git") and a.get("copy") is not False
            told = self.board.start({"key": a["key"], "place": lead["place"], "folder": lead["folder"], "agent": h["agent"], "account": h["account"], "model": h["model"], "text": text, "copy": bool(copy), "planned": True}, quiet=True)
            if told.get("waits") or not told.get("session"):
                raise texts.Refusal("board.lead_unknown")
            with self.lock:
                job.update(state="given", back=0, said="", chat={**h, "session": told["session"], "asked": at})
                lead["used"] = lead.get("used", 0) + 1
                self.keep()
        finally:
            self.starting.pop((lead["id"], job["id"]), None)
        self.board.show_leads()
        return {"job": job["id"], "state": "works", "own_copy": bool(copy)}

    def begun(self, lead, a):
        job = self.one(lead, a)
        if not (job.get("chat") or {}).get("session"):
            raise texts.Refusal("board.lead_not_begun")
        return job

    def read_chat(self, lead, a):
        job = self.begun(lead, a)
        end = time.time() + min(WAIT, max(0, float(a.get("wait") or 0)))
        while True:
            state, words = self.job(job, self.board.data.get("cards") or [])
            if state not in WORKS or time.time() >= end or job["state"] == "ok":
                break
            time.sleep(.5)
        if job["state"] == "ok":
            words = self.board.answer(job["chat"]["session"])["text"]
        return {"job": job["id"], "state": state, "words": short(words, 20000)}

    def tell_chat(self, lead, a):
        job, text = self.begun(lead, a), str(a["text"]).strip()
        told = self.board.sender.reply({"session": job["chat"]["session"], "text": text, "files": [], "key": a["key"]})
        with self.lock:
            job.update(state="given", back=job.get("back", 0) + 1, said=short(a.get("why") or text, 300))
            self.keep()
        self.board.show_leads()
        return {"job": job["id"], "sent": told["state"]}

    def stop_chat(self, lead, a):
        job = self.begun(lead, a)
        self.board.stop(job["chat"]["session"])
        return {"job": job["id"], "state": "stopped"}

    def accept(self, lead, a):
        job, checked = self.one(lead, a), short(a["checked"], 300)
        if not checked:
            raise ValueError("checked is empty: say how you have checked the result yourself")
        if self.job(job, self.board.data.get("cards") or [])[0] in WORKS:
            raise texts.Refusal("board.lead_busy")
        with self.lock:
            job.update(state="ok", said=checked)
            self.keep()
        marks = [m for m in a.get("marks") or [] if m in lead.get("marks", []) and m in self.board.items and leaving.open_(self.board.items[m])]
        if marks:
            self.board.record([{"id": m, "col": "ok", "at": time.time(), "note": checked} for m in marks])
        self.board.show_leads()
        return self.told(lead)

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
        left = [j["title"] for j in lead["jobs"] if j["state"] != "ok"]
        if any(self.job(j, cards)[0] in WORKS for j in lead["jobs"]):
            raise texts.Refusal("board.lead_busy")
        if left and not a.get("not_done"):
            raise texts.Refusal("board.lead_left", jobs="; ".join(left)[:500])
        words = "\n".join(filter(None, (short(a["summary"]), short(a.get("not_done")))))
        if not words:
            raise ValueError("summary is empty")
        with self.lock:
            lead["over"] = {"at": time.time(), "text": words, "hand": short(a.get("by_hand"))}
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
