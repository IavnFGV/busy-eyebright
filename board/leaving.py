"""What is left to do: the marks that agents have put aside or want the person to check, and what has become of them. Python 3.8+, no packages.

A mark keeps its column, so an older board and mark.py still understand it. What is new lies beside it in the same log:
wait – the person asked not to begin yet; planned – it stands in "Planned"; given – the chat it was handed to; bug – what the person has found wrong;
reason – why it is not wanted.
"""
import time

import mark
import texts

KINDS = {"hand": "h", "later": "a"}      # h: only the person can do it, a: an agent can
BEGINS = 600            # a chat in a window may ask to sign in first, and its card comes only after that
REMEMBERED = 90 * 86400
MOST = 300              # marks of one press
LONG = 2000             # letters of a reason


def open_(x):
    return x["col"] in KINDS


def holder(x, cards, now):
    """The card of the chat a mark was given to, True while it has none yet, None when nobody has it. A chat that is over does not hold what it has left open."""
    given = x.get("given")
    if not isinstance(given, dict) or not isinstance(given.get("at"), (int, float)):
        return None
    if given.get("session"):
        card = next((c for c in cards if c.get("session") == given["session"]), None)
    else:               # Codex and Antigravity do not tell the number of a new chat
        card = next((c for c in cards if c.get("agent") == given.get("agent") and c.get("project") == given.get("project") and c.get("user", 0) >= given["at"] - 5), None)
    if card:
        return card if card["works"] or card["col"] in ("now", "ask", "stuck") else None
    return True if now - given["at"] < BEGINS else None


def born(key, x):
    """When a mark has come to the list. The mark of a chat itself comes and goes with it: there only the last move counts."""
    first = x.get("born")
    return first if isinstance(first, (int, float)) and not key.startswith("s:") else x["at"]


def listed(items, cards, project, now, whose=lambda session: (None, None)):
    """All that is left, the newest first. project: how the board calls the project of a mark; whose: the agent of a chat and the e-mail of its account. Cards of the chats that hold marks learn how many of them are done."""
    found, chats = [], {c["session"]: c for c in cards if c.get("session")}

    def add(key, x, card, name):
        if holder(x, cards, now):
            return
        given = x.get("given") if isinstance(x.get("given"), dict) else {}
        agent, email = whose(x["session"]) if x.get("session") else (None, None)
        found.append({"id": key, "project": name, "kind": KINDS[x["col"]], "title": x["title"], "at": born(key, x), "chat": bool(card and not card.get("lost")), "session": x.get("session"), "agent": agent, "email": email,
                      "note": x.get("note") or " ".join(x.get("q") or []) or None, "again": given.get("at"),
                      **{k: x.get(k) for k in ("why", "link", "bug")}, "wait": bool(x.get("wait")), "planned": x.get("planned") or None})
    for key, x in items.items():
        if not key.startswith("s:") and open_(x):
            add(key, x, chats.get(x.get("session")), project(x))
    for card in cards:          # a chat that the person has put aside itself, when no mark says it better
        x = items.get(card.get("own") or "")
        if x and open_(x) and card["col"] in KINDS and not any(open_(n) for n in card["notes"]):
            add(x["id"], {**x, "title": card["title"], "session": card["session"]}, card, card["project"])
    for card in chats.values():
        mine = [x for x in items.values() if isinstance(x.get("given"), dict) and x["given"].get("session") == card["session"]]
        if mine:
            card["tasks"] = [sum(not open_(x) for x in mine), len(mine)]
    return sorted(found, key=lambda x: -x["at"])


def unwanted(items, project, now):
    """What the person has turned down and why: the next chat of the project must not offer it again."""
    return [{"project": project(x), "title": x["title"], "reason": x["reason"]} for x in sorted(items.values(), key=lambda x: -x["at"])
            if x["col"] == "ok" and x.get("closed") == "unwanted" and x.get("reason") and x["at"] > now - REMEMBERED]


def events(what, ids, items, text=""):
    """What to write for a press of the person, and what would take it back."""
    if not isinstance(ids, list) or not 0 < len(ids) <= MOST or not all(isinstance(i, str) for i in ids) or not isinstance(text, str):
        raise ValueError("wrong request")
    if not all(i in items and open_(items[i]) for i in ids):
        raise texts.Refusal("board.no_card")
    at, text = time.time(), text.strip()[:LONG]
    if what == "bug" and not text:
        raise texts.Refusal("board.no_bug")
    new = {"plan": {"planned": at}, "unplan": {"planned": None}, "done": {"col": "ok", "at": at}, "drop": {"col": "ok", "at": at, "closed": "unwanted", "reason": text or None},
           "bug": {"col": "later", "at": at, "bug": text, "planned": None, "given": None, "wait": None}}[what]
    return [{"id": i, **new} for i in ids], [{"id": i, **{k: items[i].get(k) for k in new}} for i in ids]
