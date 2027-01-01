"""Plays claude, codex and agy for --stand: the answers are made up, <name>.json beside says how late they come and whether they come at all."""
import json
import shutil
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path


def later(hours):
    return datetime.now(timezone.utc) + timedelta(hours=hours)


def say(what):
    print(what if isinstance(what, str) else json.dumps(what), flush=True)


def talk(text):
    """A new chat of Codex in its terminal: the log comes with the first message, the answer a little later. With an empty task it waits for one."""
    key, home = f"{int(time.time() * 1000):012x}"[:8] + "-" + f"{int(time.time() * 1000):012x}"[8:] + "-7000-8000-" + uuid.uuid4().hex[:12], Path.home() / ".codex" / "sessions"
    print("Codex (played)", flush=True)
    if json.loads(Path(sys.argv[1], "codex.json").read_text(encoding="utf-8")).get("trust"):
        print("Do you trust the contents of this directory?\n1. Yes, continue\n2. No, quit", flush=True)
        if input().strip() == "2":
            sys.exit(1)
        print("\x1b[2J\x1b[HCodex (played)", flush=True)
    text = text or input("> ").strip()
    file = home / time.strftime("%Y/%m/%d") / f"rollout-{time.strftime('%Y-%m-%dT%H-%M-%S')}-{key}.jsonl"
    file.parent.mkdir(parents=True, exist_ok=True)

    def write(kind, **what):
        with open(file, "a", encoding="utf-8", newline="\n") as out:
            out.write(json.dumps({"timestamp": later(0).isoformat(timespec="milliseconds").replace("+00:00", "Z"), "type": kind, "payload": what}, ensure_ascii=False, separators=(",", ":")) + "\n")

    def said(who, what):
        write("event_msg", type="item_completed", thread_id=key, turn_id="t1", item={"type": who, "id": "i", "content": [{"type": "text", "text": what}]})
    time.sleep(2)
    write("session_meta", id=key, originator="codex-tui", source="cli", cwd=str(Path.cwd()))
    write("event_msg", type="task_started", turn_id="t1")
    write("turn_context", cwd=str(Path.cwd()), model="gpt-played")
    said("UserMessage", text)
    time.sleep(6)
    said("AgentMessage", "Принято.")
    print("Принято.", flush=True)
    time.sleep(8)
    write("event_msg", type="task_complete", turn_id="t1", last_agent_message="Принято.")
    input("> ")


def work(args, seconds):
    """`codex exec`: works without a terminal and says a word every three seconds. The chat is locked while it goes on, as by the real one."""
    import msvcrt
    now, root = f"{int(time.time() * 1000):012x}", Path.home() / ".codex"
    key = args[-2] if "resume" in args else f"{now[:8]}-{now[8:]}-7000-8000-{uuid.uuid4().hex[:12]}"
    text, turn = sys.stdin.buffer.read().decode("utf-8").strip(), uuid.uuid4().hex
    file = next((root / "sessions").rglob(f"*{key}.jsonl"), None) or root / "sessions" / time.strftime("%Y/%m/%d") / f"rollout-{time.strftime('%Y-%m-%dT%H-%M-%S')}-{key}.jsonl"
    new, lock = not file.exists(), root / "thread-writer-locks" / f"{key}.lock"
    file.parent.mkdir(parents=True, exist_ok=True)
    lock.parent.mkdir(exist_ok=True)

    def write(kind, **what):
        with open(file, "a", encoding="utf-8", newline="\n") as out:
            out.write(json.dumps({"timestamp": later(0).isoformat(timespec="milliseconds").replace("+00:00", "Z"), "type": kind, "payload": what}, ensure_ascii=False, separators=(",", ":")) + "\n")

    def said(who, what):
        write("event_msg", type="item_completed", thread_id=key, turn_id=turn, item={"type": who, "id": "i", "content": [{"type": "text", "text": what}]})
    with open(lock, "wb") as held:
        msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
        say({"type": "thread.started", "thread_id": key})
        if new:
            write("session_meta", id=key, originator="codex-tui", source="cli", cwd=str(Path.cwd()))
        write("event_msg", type="task_started", turn_id=turn)
        write("turn_context", cwd=str(Path.cwd()), model="gpt-played")
        said("UserMessage", text)
        for n in range(1, seconds // 3 + 1):
            time.sleep(3)
            said("AgentMessage", f"Шаг {n}.")
        write("event_msg", type="task_complete", turn_id=turn, last_agent_message="Готово.")


def show(frames, inline):
    """A closed chat of Claude goes on: a whole screen drawn anew again and again, as the real one does while it works, so that the keeper has a long past. Inline, as Codex does, all of it stays above and can be scrolled."""
    sys.stdout.reconfigure(encoding="utf-8")
    if not inline:
        print("\x1b[?1049h", end="")
    for n in range(1, frames + 1):
        print(("" if inline else "\x1b[H") + "".join(f"\x1b[38;2;{n % 200};180;90mframe {n:05} line {line:02} {'работа ' * 9}\x1b[0m\x1b[K\r\n" for line in range(20)) + ("LAST PAGE" if n == frames else "") + "\x1b[K", end="", flush=True)
    input()


def tell(lines):
    """Claude without its whole-screen mode: prints all of the conversation at the start, and its last pages again for another width."""
    sys.stdout.reconfigure(encoding="utf-8")

    def page(first):
        print("".join(f"frame {n:05} {'разговор ' * 9}\r\n" for n in range(first, lines + 1)) + "LAST PAGE", end="", flush=True)
    page(1)
    threading.Thread(target=input, daemon=False).start()
    width = shutil.get_terminal_size().columns
    while threading.active_count() > 1:
        time.sleep(0.1)
        now = shutil.get_terminal_size().columns
        if now != width:
            width = now
            page(max(1, lines - 130))


def grab(file):
    """Claude with its whole screen: takes the mouse, asks for it again every second and writes down all that it hears."""
    import ctypes
    kernel = ctypes.windll.kernel32
    kernel.GetStdHandle.restype = ctypes.c_void_p
    kernel.SetConsoleMode(ctypes.c_void_p(kernel.GetStdHandle(-10)), 0x200)        # keys come as they are
    sys.stdout.reconfigure(encoding="utf-8")
    print("\x1b[?1049h\x1b[?2004h\x1b[2J\x1b[3;1Hfirst words of the agent\x1b[4;1Hsecond line\x1b[6;1H> ", end="", flush=True)

    def again():
        while True:
            print("\x1b[?1000h\x1b[?1002h\x1b[?1003h\x1b[?1006h", end="", flush=True)
            time.sleep(1)
    threading.Thread(target=again, daemon=True).start()
    with open(file, "ab", buffering=0) as out:
        while True:
            out.write(sys.stdin.buffer.raw.read(4096))


def trusted():
    """The settings of Claude in the home of the stand, and whether the person lets it into this folder."""
    file = Path.home() / ".claude.json"
    known = json.loads(file.read_text(encoding="utf-8"))
    return file, known, known.get("projects", {}).get(Path.cwd().as_posix(), {}).get("hasTrustDialogAccepted")


def ask():
    """Claude in a new folder: asks whether to trust it, writes the answer down and goes on as an ordinary chat."""
    import msvcrt
    sys.stdout.reconfigure(encoding="utf-8")
    print(f"Accessing workspace:\n\n{Path.cwd()}\n\nQuick safety check: Is this a project you created or one you trust?\n\n❯ 1. Yes, I trust this folder\n  2. No, exit\n\nEnter to confirm · Esc to cancel", flush=True)
    while (key := msvcrt.getwch()) not in "\r\x1b2":
        pass
    if key != "\r":
        sys.exit(1)
    file, known, _ = trusted()
    known.setdefault("projects", {})[Path.cwd().as_posix()] = {"hasTrustDialogAccepted": True}
    file.write_text(json.dumps(known), encoding="utf-8")
    print("\x1b[2J\x1b[HWelcome (played)\n> ", end="", flush=True)
    input()


def main():
    folder, name, *args = sys.argv[1:]
    if args == ["--version"]:
        return say("0.0.0 (played)")
    file = Path(folder, f"{name}.json")

    def wait():
        how = json.loads(file.read_text(encoding="utf-8"))      # read every time: it may be changed while the program is open
        time.sleep(how.get("ms", 0) / 1000)
        if how.get("fails"):
            sys.exit(1)
    if name == "agy":
        wait()
        times = {"5h": later(3), "weekly": later(70)}
        return say({"command": {"data": {"groups": [{"buckets": [{"id": "gemini", "window": w, "remaining_fraction": 0.7, "reset_time": at.isoformat()} for w, at in times.items()]}]}}})
    if name == "codex" and (not args or args[0] == "--"):
        wait()
        return talk(" ".join(args[1:]))
    if name == "codex" and args[0] == "exec":
        return work(args, json.loads(file.read_text(encoding="utf-8")).get("works", 60))
    if name == "claude" and json.loads(file.read_text(encoding="utf-8")).get("trust"):     # a folder the person has not been asked about yet
        if not args:
            return ask()
        if "--bg" in args and trusted()[2]:
            return say("backgrounded · 0a1b2c3d · played")
        if args[0] == "agents":
            return say([])
    if name == "claude" and "--bg" in args:        # so a closed chat goes to the keeper, as those of Codex do
        sys.exit("Workspace not trusted.")
    if name == "claude" and "--resume" in args and "stream-json" not in args:
        how = json.loads(file.read_text(encoding="utf-8"))
        if how.get("mouse"):
            return grab(Path(folder, "heard.txt"))
        if how.get("lines"):
            return tell(how["lines"])
        return show(how.get("frames", 700), how.get("inline"))
    if "stream-json" not in args and args[:1] != ["app-server"]:
        wait()
        print("The stand has no such answer.", file=sys.stderr)
        return sys.exit(1)
    for line in sys.stdin:
        asked = json.loads(line)
        if "id" not in asked and "request_id" not in asked:
            continue
        wait()
        if name == "codex":
            windows = {"primary": {"usedPercent": 20, "windowDurationMins": 300, "resetsAt": int(later(3).timestamp())}, "secondary": {"usedPercent": 40, "windowDurationMins": 10080, "resetsAt": int(later(70).timestamp())}}
            say({"id": asked["id"], "result": {"rateLimits": windows} if asked["method"].startswith("account") else {}})
        else:
            told = {"account": {"email": "anna@example.com"}} if asked["request"]["subtype"] == "initialize" else {
                "rate_limits": {"five_hour": {"utilization": 30, "resets_at": later(3).isoformat()}, "seven_day": {"utilization": 50, "resets_at": later(70).isoformat()}}}
            say({"type": "control_response", "response": {"subtype": "success", "request_id": asked["request_id"], "response": told}})


main()
