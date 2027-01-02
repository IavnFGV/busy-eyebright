"""The MCP server of an architect, started by its own program: Claude Code or Codex. It knows nothing itself and passes every call to the board. docs/architect.md

python -X utf8 architect.py <the paper the board has written>. Alone, without the rest of the board. Python 3.8+, no packages.

With --ear it is no server but the ear of one chat of Claude, a hook at the end of every turn (asyncRewake): it waits for a letter beside the chat and wakes it by leaving with the code 2.
Nothing is typed into the line of the chat, so its window and a draft there do not matter.
"""
import http.client
import json
import sys
import time
import urllib.error
import urllib.request
import uuid

LONG = 230              # Codex waits 240 seconds for an answer, board/leading.py
PATIENCE = 180          # the board is away while the program is updated
PAUSE = 3
ONCE = ("start_chat", "tell_chat")      # done twice they would do harm, all the others may be asked again
TEXT, JOB = {"type": "string"}, {"type": "string", "description": "number of the job, from plan or state"}


def tool(name, about, need=(), **fields):
    return {"name": name, "description": about, "inputSchema": {"type": "object", "properties": fields, "required": list(need)}}


TOOLS = [
    tool("plan", "Write down the whole list of jobs: one job is one result that can be checked. Call it first, and again when the list changes; jobs that have begun stay. Returns the jobs with their numbers.", ["jobs"],
         jobs={"type": "array", "items": TEXT, "description": "short titles, in the language of the person"}, goal={**TEXT, "description": "the whole goal in a few words, for the person: the name of this work on the board"}),
    tool("helpers", "The models the person allows you to use, with what is left of their limits and what each of them can reach."),
    tool("start_chat", "Start a new chat for a job. It sees only what you write here: say briefly what result you expect, its borders and how you will accept it. How to work it decides itself. Returns at once.", ["job", "helper", "task"],
         job=JOB, helper={**TEXT, "description": "number of the helper, from helpers"}, task=TEXT, folder={**TEXT, "description": "the full path of another project, only when the task of the person names it; without it the chat begins in this project"}, copy={"type": "boolean", "description": "work in a git worktree of its own; true unless you say false, only for Claude"}),
    tool("read_chat", "State and last words of the chat of a job: works, back (works on your correction), done, asks (it needs an answer), stuck, stopped. "
         "Returns at once. Do not call it again and again: when all jobs are handed out, end your turn, and you will be called when a helper is done, asks or is stuck.", ["job"], job=JOB),
    tool("tell_chat", "Write to the chat of a job: return a mistake or answer its question.", ["job", "text"], job=JOB, text=TEXT, why={**TEXT, "description": "only when you return a mistake: one line for the person, what is wrong. The person sees how many times a job was returned, so leave it out of an answer or a further task"}),
    tool("stop_chat", "Stop the chat of a job that hangs or does something wrong.", ["job"], job=JOB),
    tool("accept", "The job is done and you have checked it yourself.", ["job", "checked"], job=JOB, checked={**TEXT, "description": "one line for the person: how you have checked it"},
         marks={"type": "array", "items": TEXT, "description": "numbers in square brackets from the task that are done with this job"}),
    tool("leave", "Put a task into the list of what is left to do, for later: the person will hand it to another chat. Not for the jobs you lead now.", ["title"], title={**TEXT, "description": "what is to be done, in the language of the person"},
         note={**TEXT, "description": "all that another chat needs to begin without questions: what is known, files, how to check, what goes before it"}, goal={**TEXT, "description": "the whole goal in a few words, for the person: the name of this work on the board"}),
    tool("state", "All jobs as they are now."),
    tool("finish", "All that you can do is done. The person gets your summary. Every job you have not accepted needs an outcome of its own, or this is refused.", ["summary"],
         summary={**TEXT, "description": "for the person: call jobs and marks by their names, not by their numbers"},
         outcomes={"type": "array", "description": "one for every job that is not accepted", "items": {"type": "object", "required": ["job", "outcome", "text"], "properties": {
             "job": JOB, "outcome": {"type": "string", "enum": ["by_hand", "not_done"], "description": "by_hand: ready, only the person can check it; not_done: it is not done"},
             "text": {**TEXT, "description": "one line for the person: what exactly to check, or why it is not done"},
             "marks": {"type": "array", "items": TEXT, "description": "numbers in square brackets from the task that belong to this job; they are closed when the person says that it works"}}}},
         by_hand={**TEXT, "description": "what only the person can check about the whole, if no job says it already"}, goal={**TEXT, "description": "the whole goal in a few words, for the person: the name of this work on the board"}),
]


# An architect that has begun before the board could wake it waits inside its turn, as its rules say.
WAITS = tool("read_chat", "State and last words of the chat of a job: works, back (works on your correction), done, asks (it needs an answer), stuck, stopped.", ["job"],
             job=JOB, wait={"type": "number", "description": "seconds to wait until it is done, 45 at most"})


def tools(paper):
    try:
        with open(paper, encoding="utf-8") as file:
            wakes = json.load(file).get("wakes")
    except (OSError, ValueError):
        wakes = True
    return TOOLS if wakes else [WAITS if t["name"] == "read_chat" else t for t in TOOLS]


def pass_on(paper, name, given, key):
    """The paper is read every time: the board may have started anew on another port, after an update too."""
    began = time.time()
    while True:
        late, sent = time.time() - began, False
        try:
            with open(paper, encoding="utf-8") as file:
                known = json.load(file)
            body = json.dumps({"token": known["token"], "tool": name, "given": given, "key": key}).encode()
            request = urllib.request.Request(f"http://127.0.0.1:{known['port']}/api/lead", body, {"Content-Type": "application/json"})
            sent = True
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=max(5, LONG - late)) as answer:
                return json.dumps(json.load(answer)["told"], ensure_ascii=False), False
        except urllib.error.HTTPError as error:
            return json.loads(error.read()).get("error") or str(error), True
        except FileNotFoundError:
            return "The person has closed this work, or another architect goes on with it. You lead it no more.", True
        except (OSError, http.client.HTTPException) as error:
            reason = getattr(error, "reason", error)
            if sent and name in ONCE and not isinstance(reason, ConnectionRefusedError):
                return f"The board has gone while it was answering: {reason}. It is not known whether this was done. Call state and read_chat first, do not simply repeat it.", True
            if late > PATIENCE or isinstance(reason, TimeoutError):
                return f"The board does not answer: {reason}. The person may have closed it. Try again a little later.", True
            time.sleep(PAUSE)


def ear(paper):
    """Waits as long as it takes: the board may be closed for the night. The latest ear of a chat is the right one, the earlier ones are sent away."""
    me, began = uuid.uuid4().hex, time.time()
    while True:
        try:
            with open(paper, encoding="utf-8") as file:
                known = json.load(file)
            body = json.dumps({"token": known["token"], "ear": me, "began": began}).encode()
            request = urllib.request.Request(f"http://127.0.0.1:{known['port']}/api/ear", body, {"Content-Type": "application/json"})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=60) as answer:
                told = json.load(answer)
        except FileNotFoundError:           # the work is put away
            return 0
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            time.sleep(PAUSE)
            continue
        if told.get("over"):
            return 0
        if told.get("letter"):
            sys.stderr.buffer.write(told["letter"].encode("utf-8"))
            sys.stderr.buffer.flush()
            return 2


def main(paper):
    for line in sys.stdin.buffer:
        try:
            asked = json.loads(line)
        except ValueError:
            continue
        if not isinstance(asked, dict) or "id" not in asked or "method" not in asked:
            continue
        what, given, answer = asked["method"], asked.get("params") or {}, {}
        if what == "initialize":
            answer["result"] = {"protocolVersion": given.get("protocolVersion") or "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "eyebright", "version": "1"}}
        elif what == "ping":
            answer["result"] = {}
        elif what == "tools/list":
            answer["result"] = {"tools": tools(paper)}
        elif what == "tools/call":
            try:
                text, bad = pass_on(paper, given.get("name"), given.get("arguments") or {}, uuid.uuid4().hex)
            except (OSError, ValueError, KeyError) as error:
                text, bad = f"{type(error).__name__}: {error}", True
            answer["result"] = {"content": [{"type": "text", "text": text}], "isError": bad}
        else:
            answer["error"] = {"code": -32601, "message": "unknown method"}
        sys.stdout.buffer.write(json.dumps({"jsonrpc": "2.0", "id": asked["id"], **answer}, ensure_ascii=False).encode() + b"\n")
        sys.stdout.buffer.flush()


if __name__ == "__main__":
    sys.exit(ear(sys.argv[1]) if sys.argv[2:] == ["--ear"] else main(sys.argv[1]))
