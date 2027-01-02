"""Two versions have gone on from the same data: this one in the database, an earlier one in a file that was behind it. Here both changes become one. docs/storing.md

Everything gets (what both began with, what is here, what the other has made of it); None: there is no such thing. What only one has changed is taken from that one.
Where both have changed the same, ours stays and the caller is told: it keeps both on the disk and shows that to the person. A chat is never dropped, and a job with a doubt is not begun anew by mistake.
Python 3.8+, no packages.
"""
import json

GONE = object()
QUIET = {"asked", "was", "letter", "letters", "heard", "reminded", "mended", "ear", "taken", "talked", "used", "returns", "back", "begins", "after", "brings", "halted", "gate", "wakes", "read", "now", "by", "clash"}        # the board keeps these for itself
JOB = ("state", "said", "end", "bug", "yours", "back", "folder", "taken")         # go together with the chat of a job
LEAD = ("token", "over", "halted", "letter", "reminded", "wakes", "before")       # and with the chat of an architect


def same(a, b):
    return a is b or a is not GONE and b is not GONE and json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def plain(what):
    """What is left of it without the notes of the board: whether somebody has decided anything."""
    if isinstance(what, dict):
        return {k: [w.get("id") for w in x if isinstance(w, dict)] if k == "words" and isinstance(x, list) else plain(x) for k, x in what.items() if k not in QUIET}
    return [plain(x) for x in what] if isinstance(what, list) else what


def one_chat(a, b):
    """Whether these are the same chat. It is known by its number, and before it has one by the key of its try."""
    if not a or not b:
        return not a and not b
    if a.get("session") and b.get("session"):
        return a["session"] == b["session"]
    return bool(a.get("try")) and a.get("try") == b.get("try")


def fields(base, ours, theirs, keys=None, loud=True):
    """(the merged fields, whether both have changed the same one)."""
    made, clash = {}, False
    for key in dict.fromkeys([*ours, *theirs]) if keys is None else keys:
        b, o, t = (x.get(key, GONE) for x in (base, ours, theirs))
        if same(o, t) or same(b, t):
            new = o
        elif same(b, o):
            new = t
        elif key not in QUIET:
            new, clash = o if o is not GONE else t, True
        elif isinstance(o, (int, float)) and isinstance(t, (int, float)):
            new = max(o, t)
        else:
            new = t if o is GONE or key == "halted" and not o else o
        if new is not GONE:
            made[key] = new
    return made, clash and loud


def strings(base, ours, theirs):
    return [*(x for x in ours if x in theirs or x not in base), *(x for x in theirs if x not in base and x not in ours)]


def with_chat(base, ours, theirs, tied):
    """A job or a lead: its chat and what belongs to it come from one side, and the chat of the other is kept among the past ones."""
    chats = bc, oc, tc = [x.get("chat") for x in (base, ours, theirs)]
    rest = [k for k in dict.fromkeys([*ours, *theirs]) if k not in (*tied, "chat", "past", "jobs", "words", "heard", "put", "marks")]
    made, clash = fields(base, ours, theirs, rest)
    mine, other = (any(not same(base.get(k, GONE), x.get(k, GONE)) for k in tied if k not in QUIET) for x in (ours, theirs))
    differ = any(not same(ours.get(k, GONE), theirs.get(k, GONE)) for k in tied if k not in QUIET)
    if one_chat(oc, tc):
        chat = fields(bc if one_chat(bc, oc) and bc else {}, oc, tc, loud=False)[0] if oc else oc
        side = None if not mine and not other else theirs if other and not mine else ours
        clash |= mine and other and differ
    else:
        side = theirs if not oc or tc and one_chat(bc, oc) else ours
        chat = dict(side["chat"])
        clash |= bool(oc and tc) and not one_chat(bc, oc) and not one_chat(bc, tc) or (mine if side is theirs else other)
    made.update(fields(base, ours, theirs, tied)[0] if side is None else {k: side[k] for k in tied if k in side})
    if any("chat" in x for x in (ours, theirs)):
        made["chat"] = chat
    past = []
    for c in [*(ours.get("past") or []), *(theirs.get("past") or []), *(c for c in chats if c)]:
        if not one_chat(c, chat) and not any(one_chat(c, x) for x in past):
            past.append(c)
    if past or "past" in ours or "past" in theirs:
        made["past"] = past
    for key in ("put", "marks"):
        if key in ours or key in theirs:
            made[key] = strings(*(x.get(key) or [] for x in (base, ours, theirs)))
    return made, clash


def job(base, ours, theirs):
    if ours is None or theirs is None:
        left = ours or theirs
        return (None, False) if same(plain(base), plain(left)) else ({**left, "clash": True}, True)       # taken out of the plan by one, begun by the other
    made, clash = with_chat(base or {}, ours, theirs, JOB)
    return ({**made, "clash": True} if clash else made), clash


def jobs(base, ours, theirs):
    """(the jobs, {number of a job there: its number now}, whether something is in doubt). A job never changes its title, and a number may have been given twice."""
    sides = b, o, t = [{(j["id"], j["title"]): j for j in x} for x in (base, ours, theirs)]
    made, moved, doubt = [], {}, False
    for key in dict.fromkeys([*o, *t]):
        x, y, z = (side.get(key) for side in sides)
        new, clash = (y, False) if same(y, z) or same(x, z) else (z, False) if same(x, y) else job(x, y, z)
        if new and any(j["id"] == new["id"] for j in made):
            number = str(max(int(j["id"]) for side in (made, *(s.values() for s in sides)) for j in side if str(j["id"]).isdigit()) + 1)
            moved[new["id"]], new, clash = number, {**new, "id": number, "clash": True}, True
        doubt |= clash
        if new:
            made.append(new)
    return made, moved, doubt


def words(base, ours, theirs):
    """What the person has written. One that was taken back or read long ago stays away."""
    sides = b, o, t = [{w["id"]: w for w in x} for x in (base, ours, theirs)]
    made = []
    for key in dict.fromkeys([*o, *t]):
        x, y, z = (side.get(key) for side in sides)
        if y and z:
            made.append(fields(x or {}, y, z, loud=False)[0])
        elif not x:
            made.append(y or z)
    return made


def lead(base, ours, theirs):
    """A work that both have changed."""
    if ours is None or theirs is None:
        left = ours or theirs
        return (None, False) if same(plain(base), plain(left)) else (ours, True)        # closed by one. Closed here: it stays so, the chats begun there are in the columns
    if not all(isinstance(x, dict) and isinstance(x.get("jobs"), list) and isinstance(x.get("chat"), dict) for x in (ours, theirs)):
        return ours, True
    base = base or {}
    made, clash = with_chat(base, ours, theirs, LEAD)
    made["jobs"], moved, doubt = jobs(base.get("jobs") or [], ours["jobs"], theirs["jobs"])
    heard = [dict(x.get("heard") or {}) for x in (base, ours, theirs)]
    for was, number in moved.items():
        if was in heard[2]:
            heard[2][number] = heard[2].pop(was)
            if was in heard[0]:
                heard[2][was] = heard[0][was]
    if any("heard" in x for x in (ours, theirs)):
        made["heard"] = fields(*heard, loud=False)[0]
    if any("words" in x for x in (ours, theirs)):
        made["words"] = words(*(x.get("words") or [] for x in (base, ours, theirs)))
        for row in (made, *made["jobs"]):           # what the chat that is no longer there has not read is for the one that is
            chat, past = row.get("chat"), {c["session"] for c in row.get("past") or [] if c.get("session")}
            for n, w in enumerate(made["words"]):
                if chat and w.get("session") in past and not w.get("read"):
                    if not chat.get("session") and not chat.get("after"):
                        chat["after"] = w["session"]
                    made["words"][n] = {**w, "session": chat.get("session") or chat["after"]}
    return made, clash or doubt


def put_away(base, ours, theirs):
    """Both say that a chat is put away, only the time differs; or one of them has forgotten it."""
    return (ours or theirs), False


def night(ours, theirs):
    """A night is one consent, never halves of two. The latest counts, and it is over whoever has written it: nobody has asked this program to turn anything off."""
    at = lambda x: x["since"] if isinstance(x.get("since"), (int, float)) else 0
    if at(ours) != at(theirs):
        made = dict(max(ours, theirs, key=at))
    else:
        made = {**ours, **({k: theirs[k] for k in ("over", "why") if k in theirs} if not ours.get("over") else {})}
        if not theirs.get("off"):
            made.update(off=False, force=False)
    if made.get("since") and not made.get("over"):
        made.update(over=made.get("seen") or made["since"], why="closed")
    made.pop("count", None)
    return made
