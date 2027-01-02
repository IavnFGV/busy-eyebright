"""Whom a chat has called for help and what it is busy with: helpers, commands that go on, a request to the model without an answer.

The lines come from the board, which reads every log once; here they only leave a small note, `run`, that is kept with the chat.
Times are those of the records: the file of a log may change without a new word in it. Python 3.8+, no packages.
"""
import json
import os
import posixpath
import re
from functools import lru_cache
from pathlib import Path

import feed

DAY = 86400
SHOWN = 20              # finished helpers of a chat that are shown; the working ones are shown all
FILES, RUNS, OVER = 60, 60, 100         # how much of everything a note keeps
EDITS = ("Edit", "Write", "NotebookEdit")
STAMP = re.compile(rb'"timestamp":"([^"]+)"')
CALL = re.compile(rb'"call_id":"([^"]+)"')
TASK = re.compile(r"<task-notification>(.*?)(?:</task-notification>|$)", re.S)
# A chat calls another agent by a command. Nothing in the logs names the chat, so the time and the folder must agree too.
OTHERS = {"codex": re.compile(r"\bcodex(?:\.(?:cmd|exe|ps1))?[\"']?\s(?:[^\n|;&]*?\s)?exec\b"),
          "antigravity": re.compile(r"\bagy(?:\.(?:cmd|exe))?[\"']?\s(?:[^\n]*?\s)?(?:-p|--print|--prompt)\b")}
FOLDER = re.compile(r"""(?:\s(?:-C|--cd)[ =]+|(?:^|[;&\n(]\s*)(?:cd|pushd|Set-Location)\s+)(?:"([^"]+)"|'([^']+)'|([^\s"';&]+))""")


def empty():
    """began, last: times of the first and the last record. calls: {id: [tool, at, what]} without a result. tasks: commands in the background,
    {id: [at, what, file of its output, until]}. asked: when the model was asked, 0 after its answer. over: {helper: [how it ended, at]}.
    runs: commands that start another agent, [program, began, ended, folders, id]. files: what the chat has changed."""
    return {"began": 0, "last": 0, "calls": {}, "tasks": {}, "asked": 0, "did": None, "goal": "", "cut": False, "over": {}, "runs": [], "files": []}


def seconds(stamp):
    return feed.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def same(path, base=""):
    """One spelling of a folder: D:\\a, /d/a and /mnt/d/a are the same."""
    path = str(path or "").replace("\\\\?\\", "", 1).replace("\\", "/")
    path = re.sub(r"^/(?:mnt/)?([A-Za-z])(?=/|$)", r"\1:", path)
    if base and not re.match(r"[A-Za-z]:|/|~|\$", path):
        path = same(base) + "/" + path
    path = posixpath.normpath(path) if path else ""
    return path.lower() if re.match(r"[A-Za-z]:", path) else path


def heard(run, agent, d):
    """One line of a log. A strange one changes nothing."""
    try:
        (claude if agent == "claude" else codex)(run, d)
    except (ValueError, KeyError, TypeError, AttributeError):
        pass


def requested(run, raw):
    """The copy of a request to the model: only its time is read. One older than the last words has its answer already."""
    found = STAMP.search(raw[:600])
    at = seconds(found[1].decode()) if found else 0
    if at >= run["last"]:
        run["asked"] = at


def ended(run, text, at):
    """What Claude tells a chat about its commands and helpers in the background."""
    for told in TASK.findall(text or ""):
        status = re.search(r"<status>([^<]*)", told)
        for key in re.findall(r"<task-id>([^<]+)", told) if status else ():
            finish(run, key, at)
            run["over"].pop(key, None)
            run["over"][key] = [status[1], at]
            while len(run["over"]) > OVER:
                del run["over"][next(iter(run["over"]))]


def finish(run, key, at):
    run["tasks"].pop(key, None)
    for r in run["runs"]:
        if r[4] == key and not r[2]:
            r[2] = at


def changed(run, path):
    if path in run["files"]:
        run["files"].remove(path)
    run["files"] = [*run["files"], path][-FILES:]


def claude(run, d):
    kind, given = d.get("type"), d.get("attachment") or {}
    if kind == "queue-operation" and d.get("operation") == "enqueue":
        return ended(run, d.get("content"), seconds(d["timestamp"]))
    if kind == "attachment" and given.get("type") == "queued_command":
        return ended(run, feed.written(given.get("prompt")), seconds(d["timestamp"]))
    if kind not in ("user", "assistant"):
        return
    at, content = seconds(d["timestamp"]), d["message"].get("content")
    parts = [x for x in content if isinstance(x, dict)] if isinstance(content, list) else []
    run["began"], run["last"] = run["began"] or at, max(run["last"], at)
    if kind == "assistant":
        run["asked"], run["cut"] = 0, False
        for x in parts:
            if x.get("type") == "tool_use":
                called(run, x, at, d.get("cwd"))
        return
    results = [x["tool_use_id"] for x in parts if x.get("type") == "tool_result"]
    text = feed.written(content)
    if results:
        told = d.get("toolUseResult") if isinstance(d.get("toolUseResult"), dict) else {}
        for key in results:
            answered(run, key, told, at)
        if not run["calls"]:
            run["asked"] = at
    elif text.startswith("[Request interrupted"):
        run["cut"], run["asked"], run["calls"] = True, 0, {}
    elif "<task-notification>" in text:
        ended(run, text, at)
        run["asked"] = at
    elif not d.get("isMeta") and text and not text.startswith(feed.SKIPPED):
        run["asked"], run["cut"], run["calls"] = at, False, {}
        run["goal"] = run["goal"] or feed.line(feed.mine(text)[0], 400)


def called(run, x, at, home):
    name, given = x.get("name") or "", x.get("input") or {}
    key = next((k for k in feed.NAMED if given.get(k)), None)
    what = feed.line(feed.near(given[key], home) if key and key.endswith("path") else given[key], 120) if key else feed.line(name.replace("mcp__", "").replace("__", ": "), 120)
    run["calls"][x["id"]] = [name, at, what]
    if name != "SubagentHandback":
        run["did"] = [feed.TOOLS.get(name, "other"), what]
    path = given.get("file_path") or given.get("notebook_path")
    if name in EDITS and path:
        changed(run, path)
    command = str(given.get("command") or "")
    for program, words in OTHERS.items():
        if words.search(command):
            folders = [same(home), *(same(a or b or c, home) for a, b, c in FOLDER.findall(command))]
            run["runs"] = [*run["runs"], [program, at, 0, sorted(set(folders)), x["id"]]][-RUNS:]


def answered(run, key, told, at):
    call = run["calls"].pop(key, None)
    task = told.get("backgroundTaskId") or told.get("taskId")
    if task and call:
        until = at + told["timeoutMs"] / 1000 if told.get("timeoutMs") and not told.get("persistent") else 0
        run["tasks"][task] = [call[1], call[2], told.get("backgroundOutputPath"), until]
        for r in run["runs"]:
            if r[4] == key:
                r[4] = task
        return
    finish(run, key, at)
    if call and call[0] == "TaskStop" and told.get("task_id"):
        ended(run, f"<task-notification><task-id>{told['task_id']}</task-id><status>stopped</status>", at)


def codex_head(run, inner, raw, stamp):
    """A call of Codex by the first words of its line: what the tools have printed is not taken apart."""
    at = seconds(stamp.decode())
    if inner in (b"reasoning", b"function_call", b"custom_tool_call"):
        run["asked"] = 0
    if inner in (b"function_call", b"custom_tool_call"):
        found = CALL.findall(raw)
        if found:
            what = called_by_codex(raw)
            run["calls"][found[-1].decode()] = ["call", at, what]
            run["did"] = ["run", what] if " " in what else run["did"]
    elif inner in (b"function_call_output", b"custom_tool_call_output"):
        found = CALL.search(raw[:600])
        if found and run["calls"].pop(found[1].decode(), None) and not run["calls"]:
            run["asked"] = at


def called_by_codex(raw):
    try:
        p = json.loads(raw)["payload"] if len(raw) < 20_000 else {}
        given = p.get("arguments") or p.get("input") or ""
        code = re.search(r'\bcmd"?\s*:\s*("(?:[^"\\]|\\.)*")', given)          # commands come inside a piece of code
        given = {"cmd": json.loads(code[1])} if code else json.loads(given) if given[:1] == "{" else {}
        command = given.get("command") or given.get("cmd") or ""
        return feed.line(command[-1] if isinstance(command, list) else command, 120) or p.get("name") or ""
    except (ValueError, KeyError, TypeError, AttributeError):
        return ""


def codex(run, d):
    p, at = d.get("payload") or {}, seconds(d["timestamp"])
    kind, item = p.get("type"), p.get("item") or {}
    run["began"], run["last"] = run["began"] or at, max(run["last"], at)
    if kind in ("task_started", "task_complete", "turn_aborted"):
        run["calls"], run["asked"], run["cut"] = {}, at if kind == "task_started" else 0, kind == "turn_aborted"
    elif kind == "item_completed" and item.get("type") == "UserMessage":
        run["asked"] = at
        run["goal"] = run["goal"] or feed.line(feed.written([{**x, "type": "text"} for x in item.get("content") or []]), 400)
    elif kind == "item_completed" and item.get("type") == "AgentMessage":
        run["asked"] = 0
    elif kind == "item_completed" and item.get("type") == "FileChange":
        for path in item.get("changes") or {}:
            changed(run, path)
            run["did"] = ["edit", feed.line(path, 120)]


def commands(run, since=0):
    """Commands that have begun and not ended, the oldest first. since: when the program of the chat was started, it cannot have older ones."""
    calls = [{"what": what, "at": at, "back": False} for name, at, what in run["calls"].values() if name not in ("Agent", "Task", "AskUserQuestion")]
    tasks = [{"what": what, "at": at, "back": True, "file": file, "until": until} for at, what, file, until in run["tasks"].values()]
    return sorted((c for c in calls + tasks if c["at"] >= since - 5), key=lambda c: c["at"])


@lru_cache(4096)        # asked for every card every few seconds
def stems(text):
    return {w[:4] for w in re.findall(r"\w{4,}", str(text or "").lower())}


def alike(a, b):
    """Whether half of the first text is said in the second one already."""
    a, b = stems(a), stems(b)
    return not a or len(a & b) * 2 >= len(a)


@lru_cache(4096)
def sentence(text):
    return feed.line(re.sub(r"[*`#]", "", re.split(r"(?<=[.!?…])\s", text)[0]), 140)


def purpose(run, *said):
    """What the chat is for, in its first words. Nothing when the card says it already."""
    text = sentence(run["goal"])
    return None if any(alike(text, x) for x in said) else text


def doing(run, *said):
    return run["did"] if run["did"] and run["did"][1] and not any(alike(run["did"][1], x) for x in said) else None


class Helpers:
    """All helpers of all chats. Asked for at every look at the board: a file is read only when a helper has written or may have just finished."""

    def __init__(self):
        self.metas, self.found, self.matched, self.mains = {}, {}, {}, {}      # path: [what was seen, meta]; chat: {helper: path}; helper: chat; the chats that are no helpers

    def meta(self, path, offset, live):
        """What Claude itself writes about a helper: its task, its model and whether it has finished."""
        seen, meta = self.metas.get(path, (None, {}))
        if seen and seen[0] == offset and (not live and not seen[2] or meta.get("finished") or meta.get("stoppedByUser")):
            return meta
        file = path[:-len(".jsonl")] + ".meta.json"
        try:
            stamp = [offset, os.stat(file).st_mtime_ns, live]
            if not seen or seen[1] != stamp[1]:
                with open(file, encoding="utf-8") as text:
                    told = json.load(text)
                meta = {k: told.get(k) for k in ("description", "agentType", "model", "finished", "stoppedByUser", "sweptByStop")}
            self.metas[path] = [stamp, meta]
        except (OSError, ValueError, AttributeError):
            self.metas[path] = [[offset, 0, live], meta]
        return meta

    def look(self, chats, where, lives, metas=None):
        """{chat: its helpers, the working ones first}. chats: every log by its path; where: the place of each; lives: Claude chats that are open.
        metas: what is known from the files of the helpers already; without it they are asked for here."""
        mains = self.mains = {c.session: c for c in chats.values() if not c.helper}
        starts = [(c.main, where[p], r) for p, c in chats.items() if c.agent_name == "claude" for r in c.run["runs"]]
        above = {c.session: c.main for c in chats.values() if c.agent_name != "claude" and c.main != c.session}
        items, self.found = {}, {}
        for path, chat in chats.items():
            if not chat.helper or not chat.run["began"] and chat.agent_name == "claude":
                continue
            if chat.agent_name == "claude":
                main, item = chat.main, self.of_claude(path, chat, mains.get(chat.main), chat.main in lives, metas)
            else:
                main, item = self.of_others(chat, where[path], starts, mains, above, lives)
            if main and item:
                items.setdefault(main, []).append(item)
                self.found.setdefault(main, {})[item["id"]] = path
        for own in items.values():
            own.sort(key=lambda i: (i["state"] != "works", -i["began"]))
            del own[SHOWN + sum(i["state"] == "works" for i in own):]
        self.metas = {p: m for p, m in self.metas.items() if p in chats}
        return items

    def of_claude(self, path, chat, main, live, metas=None):
        run, name = chat.run, Path(path).stem
        meta, over = self.meta(path, chat.offset, live) if metas is None else metas.get(path) or {}, main.run["over"].get(name[len("agent-"):]) if main else None
        if over and over[1] < run["last"] - 5:       # it was called again after that
            over = None
        if meta.get("finished") or over and over[0] == "completed":
            state = "done"
        else:       # one that was cut off never gets the mark of the end
            state = "cut" if meta.get("stoppedByUser") or meta.get("sweptByStop") or over or run["cut"] or not live else "works"
        return {"id": name, "agent": "claude", "kind": meta.get("agentType"), "task": meta.get("description") or feed.line(run["goal"], 120), "model": chat.model or meta.get("model"),
                "began": run["began"], "last": run["last"], "state": state}

    def of_others(self, chat, place, starts, mains, above, lives):
        key, turn, began, last = chat.session, chat.turn, chat.run["began"] or (chat.seg[0][0] if chat.seg else 0), chat.last
        main, launch = chat.main if chat.main != key else None, None
        for _ in range(9):
            main = above.get(main, main)
        if not main and (chat.agent_name == "antigravity" or chat.source == "exec"):
            main, launch = self.starter(chat, place, began, starts, mains, lives)
        if not main or main not in mains or not last:
            return None, None
        gone = launch and launch[2] or mains[main].agent_name == "claude" and main not in lives or mains[main].agent_name == "codex" and not mains[main].turn
        cut = chat.run["cut"] or getattr(chat, "stopped", False) or chat.error or turn and gone
        return main, {"id": key, "agent": chat.agent_name, "kind": None, "task": feed.line(chat.title or chat.first or chat.run["goal"], 120), "model": chat.model,
                      "began": began, "last": last, "state": "cut" if cut else "works" if turn else "done"}

    def starter(self, chat, place, began, starts, mains, lives):
        """The chat whose command has started this one: the only one that ran such a command in this folder at that time. Two of them are none."""
        home, fit = same(chat.home), {}
        for main, at_place, run in starts:
            program, at, end, folders, _ = run
            if program != chat.agent_name or at_place != place or home not in folders or main not in mains:
                continue
            if at - 3 <= began <= (end or (float("inf") if main in lives else mains[main].last)) + 3:
                fit[main] = run
        known = self.matched.get(chat.session)
        if len(fit) == 1:
            known = self.matched[chat.session] = next(iter(fit))
        return (known, fit.get(known)) if known and len(fit) < 2 else (None, None)
