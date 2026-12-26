"""What is said and done in one chat, read from its log in pieces: the end first, then what is new or older.

Everything here is shown as text. Nothing is written, and what the tools have printed is left out. Python 3.8+, no packages.
"""
import json
import os
import re
from datetime import datetime

PIECE = 512 * 1024      # bytes read at once
MOST = 16 * PIECE       # and at most for one answer: a log may hold hundreds of megabytes of what the tools printed
ENOUGH = 40             # things to show at first
LONG = 20_000           # letters of one message
TOOLS = {"Bash": "run", "PowerShell": "run", "Monitor": "run", "Read": "read", "Grep": "find", "Glob": "find", "ToolSearch": "find", "Edit": "edit", "NotebookEdit": "edit",
         "run_command": "run", "read_file": "read", "edit_file": "edit", "write_file": "write", "search_web": "web", "invoke_subagent": "helper",
         "Write": "write", "WebSearch": "web", "WebFetch": "web", "Agent": "helper", "Task": "helper", "Skill": "skill"}
NAMED = ("description", "command", "file_path", "notebook_path", "pattern", "query", "url", "skill", "toolSummary", "CommandLine", "Path", "Role")
SKIPPED = ("<", "This session is being continued", "Caveat:")
CHANGES = {"add": "write", "delete": "delete", "update": "edit"}


def line(text, size=200):
    text = " ".join(str(text or "").split())
    return text if len(text) <= size else text[:size - 1] + "…"


def near(path, home):
    """A path as it is seen from the folder of the chat."""
    path = str(path or "").replace("\\\\?\\", "", 1)
    head = (home or "").rstrip("\\/")
    return path[len(head) + 1:] if head and re.split(r"[\\/]", path[len(head):] or "x")[0] == "" and os.path.normcase(path).startswith(os.path.normcase(head)) else path


def written(content):
    if isinstance(content, str):
        return content.strip()
    return "\n".join(x.get("text") or "" for x in content or [] if isinstance(x, dict) and x.get("type") == "text").strip()


def asked(given):
    """Questions with their choices, a line each."""
    return "\n".join("\n".join([str(q.get("question") or q.get("title") or ""), *("– " + str(o.get("label")) for o in q.get("options") or [] if isinstance(o, dict) and o.get("label"))])
                     for q in given.get("questions") or [] if isinstance(q, dict)).strip()


MARK = re.compile(r"\bmark\.(?:sh|cmd|py)\b[\"']?\s+ask\b")
ASKED = re.compile(r"""--(q|link)[ =]+(?:"((?:[^"\\]|\\.)*)"|'([^']*)'|([^\s"';&|]+))""")


def ran(command):
    """The question a chat has put on the board by a command, or nothing."""
    found = MARK.search(command)
    said = [(key, re.sub(r'\\(["\\$`])', r"\1", a) or b or c) for key, a, b, c in ASKED.findall(command[found.end():])] if found else []
    if not any(key == "q" for key, _ in said):
        return ""
    return "\n".join(text if key == "q" or "://" in text else f"`{text}`" for key, text in sorted(said, key=lambda x: x[0] == "link"))


def claude(d, home):
    if d.get("type") not in ("user", "assistant") or d.get("isMeta"):
        return
    message = d["message"]
    content, text = message.get("content"), written(message.get("content"))
    if d["type"] == "user":
        if text.startswith("[Request interrupted"):
            yield "cut", ""
        elif text and not text.startswith(SKIPPED) and not (isinstance(content, list) and any(isinstance(x, dict) and x.get("type") == "tool_result" for x in content)):
            yield "me", text
        return
    if d.get("isApiErrorMessage"):
        yield "stop", line(text, 500)
        return
    for x in content if isinstance(content, list) else [{"type": "text", "text": content}]:
        if not isinstance(x, dict):
            continue
        if x.get("type") == "text" and (x.get("text") or "").strip():
            yield "say", x["text"].strip()
        elif x.get("type") == "tool_use":
            name, given = x.get("name") or "", x.get("input") or {}
            if name == "AskUserQuestion":
                yield "ask", asked(given)
                continue
            question = ran(str(given.get("command") or ""))
            if question:
                yield "ask", question
                continue
            key = next((k for k in NAMED if given.get(k)), None)
            yield "did", [TOOLS.get(name, "other"), line(near(given[key], home) if key and key.endswith("path") else given[key]) if key else line(name.replace("mcp__", "").replace("__", ": "))]


def codex(d, home):
    p = d.get("payload") or {}
    kind, item = p.get("type"), p.get("item") or {}
    if d.get("type") == "response_item" and kind in ("function_call", "custom_tool_call") and "request_user_input" in (p.get("name") or ""):
        yield "ask", asked(json.loads(p.get("arguments") or p.get("input") or "{}"))
    elif d.get("type") != "event_msg":
        return
    elif kind == "turn_aborted":
        yield "cut", ""
    elif kind == "task_complete" and p.get("error"):
        yield "stop", line(p["error"].get("message") or p["error"].get("codex_error_info"), 500)
    elif kind == "item_completed":
        what = item.get("type")
        if what in ("UserMessage", "AgentMessage"):
            text = "\n".join(x.get("text") or "" for x in item.get("content") or [] if isinstance(x, dict)).strip()
            if text:
                yield "me" if what == "UserMessage" else "say", text
        elif what == "CommandExecution":
            command = item.get("command") or ""
            command = str(command[-1] if isinstance(command, list) and command else command)
            yield ("ask", ran(command)) if ran(command) else ("did", ["run", line(command)])
        elif what == "FileChange":
            for path, change in (item.get("changes") or {}).items():
                yield "did", [CHANGES.get((change or {}).get("type"), "edit"), line(near(path, home))]
        elif what == "McpToolCall":
            yield "did", ["other", line(f"{item.get('server')}: {item.get('tool')}")]
        elif what == "WebSearch":
            yield "did", ["web", line(item.get("query"))]


def antigravity(d, home):
    """A step that has failed is not the end: the agent sees it and goes on. Why a chat has stopped stands on its card."""
    kind, text = d.get("type"), (d.get("content") or "").strip()
    if d.get("status") == "CANCELED":
        yield "cut", ""
    elif kind == "USER_INPUT":
        found = re.search(r"<USER_REQUEST>\s*(.*?)\s*(</USER_REQUEST>|$)", text, re.S)
        if found[1] if found else text:
            yield "me", found[1] if found else text
    elif kind == "PLANNER_RESPONSE":
        if text:
            yield "say", text
        for call in d.get("tool_calls") or []:
            name, given = call.get("name") or "", call.get("args") or {}
            question = ran(str(given.get("CommandLine") or ""))
            if question:
                yield "ask", question
                continue
            key = next((k for k in NAMED if given.get(k)), None)
            yield "did", [TOOLS.get(name, "other"), line(near(given[key], home) if key == "Path" else given[key]) if key else line(name)]


KINDS = {"claude": claude, "codex": codex, "antigravity": antigravity}


def wanted(raw, agent):
    """Only the lines that may be shown are taken apart: the rest is most of a log."""
    if agent == "codex":
        return b'"item_completed"' in raw[:400] or b"request_user_input" in raw or b'"turn_aborted"' in raw[:400] or b'"task_complete"' in raw[:400]
    if agent == "antigravity":
        return b'"USER_INPUT"' in raw or b'"PLANNER_RESPONSE"' in raw or b'"CANCELED"' in raw
    return b'"type":"assistant"' in raw or b'"type":"user"' in raw or b'"type": "assistant"' in raw or b'"type": "user"' in raw


def items(raw, agent, home):
    if not wanted(raw, agent):
        return []
    try:
        d = json.loads(raw)
        at = datetime.fromisoformat(d["created_at" if agent == "antigravity" else "timestamp"].replace("Z", "+00:00")).timestamp()
        moved = {"cwd": d["cwd"]} if agent == "claude" and d.get("cwd") and d["cwd"] != home else {}        # paths in the words are told from there
        return [{"kind": kind, "at": at, "what": what[:LONG] + "…" if isinstance(what, str) and len(what) > LONG else what, **(moved if kind != "did" else {})} for kind, what in KINDS[agent](d, home)]
    except (ValueError, KeyError, TypeError, AttributeError):
        return []


def read(path, agent, home, before=None, after=None):
    """{items, start, end, older}: start and end are places in the log, the next question names them as before and after."""
    size = os.path.getsize(path)
    with open(path, "rb") as file:
        if after is not None and 0 <= after <= size:
            file.seek(after)
            body = file.read(MOST)
            whole = body.rfind(b"\n") + 1       # the last line may be written only in part
            if whole or len(body) < MOST:
                return {"items": [i for raw in body[:whole].splitlines() for i in items(raw, agent, home)], "start": after, "end": after + whole, "older": after > 0}
        # A log that became shorter was written anew, one line longer than all we read is a picture: both are read from the end.
        end = size if before is None else max(0, min(before, size))
        start, tail, found = end, b"", []
        while start > 0 and len(found) < ENOUGH and end - start < MOST:
            step = min(PIECE, start)
            start -= step
            file.seek(start)
            body = file.read(step) + tail
            cut = 0 if start == 0 else body.find(b"\n") + 1
            if start and not cut:
                tail = body
                continue
            tail, lines = body[:cut], body[cut:]
            if end == size and before is None and not lines.endswith(b"\n"):       # still being written
                keep = lines.rfind(b"\n") + 1
                end, lines = end - (len(lines) - keep), lines[:keep]
            found = [i for raw in lines.splitlines() for i in items(raw, agent, home)] + found
        start += len(tail)
        return {"items": found, "start": start, "end": end, "older": start > 0}
