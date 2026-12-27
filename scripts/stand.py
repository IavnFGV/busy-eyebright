"""Makes a folder for --stand: a home with made-up chats, and programs that play claude, codex and agy. docs/journal.md

python -X utf8 scripts/stand.py <a new folder> [--chats 40] [--kb 200] [--days 6]
python -X utf8 scripts/stand.py <a ready folder> --play 12      # for so many minutes two of its chats work, a line in each every five seconds
"""
import argparse
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLAYED = {name: {"ms": 300, "fails": False} for name in ("claude", "codex", "agy")}
SETTINGS = {"Theme": "Light", "Adopted": True, "CheckUpdates": True, "BoardMaximized": False}


def stamp(at):
    return datetime.fromtimestamp(at, timezone.utc).isoformat().replace("+00:00", "Z")


def chat(file, key, last, size, title):
    """A log of Claude Code: a person asks, the agent works until the log has the size it should, then it is done."""
    at, step, n = last - 3600, 0, 0
    with open(file, "w", encoding="utf-8", newline="\n") as out:
        def row(**what):
            nonlocal n
            n += 1
            out.write(json.dumps({"timestamp": stamp(at), "uuid": f"{key}-{n}", "sessionId": key, "entrypoint": "cli", "cwd": "D:\\projects\\garden", **what}, ensure_ascii=False) + "\n")
        out.write(json.dumps({"type": "session-owner", "accountUuid": "u1"}) + "\n" + json.dumps({"type": "ai-title", "aiTitle": title}) + "\n")
        row(type="user", message={"content": [{"type": "text", "text": "Сделай список покупок"}]})
        while out.tell() < size:
            step += 1
            at = min(last - 1, at + 5)
            row(type="assistant", requestId=f"r{key}{step}", message={"id": f"m{key}{step}", "model": "claude-opus-5-6", "content": [{"type": "text", "text": "Работаю. " * 1500}],
                                                                     "usage": {"input_tokens": 10, "output_tokens": 200, "cache_read_input_tokens": 30000, "cache_creation_input_tokens": 500}})
        at = last
        row(type="assistant", message={"id": f"m{key}", "model": "claude-opus-5-6", "content": [{"type": "text", "text": "Готово."}]})
    os.utime(file, (last, last))


def play(home, minutes):
    """Two chats work: an agent calls its tools and reads the answers."""
    logs, end, step = sorted((home / ".claude" / "projects").glob("*/*.jsonl"))[:2], time.time() + minutes * 60, 0
    while time.time() < end:
        step += 1
        for log in logs:
            key, call = log.stem, f"{log.stem}-{step}"
            row = {"timestamp": stamp(time.time()), "uuid": f"play-{call}", "sessionId": key, "entrypoint": "cli", "cwd": "D:\\projects\\garden"}
            asks = {"type": "assistant", "requestId": f"r{call}", "message": {"id": f"m{call}", "model": "claude-opus-5-6", "usage": {"input_tokens": 10, "output_tokens": 200, "cache_read_input_tokens": 30000},
                                                                             "content": [{"type": "tool_use", "id": f"t{call}", "name": "Bash", "input": {"command": "ls"}}]}}
            told = {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": f"t{call}", "content": "готово " * 200}]}}
            with open(log, "a", encoding="utf-8", newline="\n") as out:
                out.write(json.dumps({**row, **asks}, ensure_ascii=False) + "\n" + json.dumps({**row, "uuid": f"told-{call}", **told}, ensure_ascii=False) + "\n")
        time.sleep(5)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--chats", type=int, default=40)
    parser.add_argument("--kb", type=int, default=200, help="of one log")
    parser.add_argument("--days", type=float, default=6, help="how old the oldest chat is")
    parser.add_argument("--play", type=float, metavar="MINUTES", help="two chats of a ready folder work so long")
    a = parser.parse_args()
    folder = a.folder.absolute()
    if a.play:
        return play(folder / "home", a.play)
    if folder.exists() and any(folder.iterdir()):
        sys.exit("The folder must be new.")
    home, programs = folder / "home", folder / "programs"
    projects = home / ".claude" / "projects" / "D--projects-garden"
    for each in (projects, home / ".codex", programs):
        each.mkdir(parents=True)
    now = time.time()
    (home / ".claude.json").write_text(json.dumps({"oauthAccount": {"accountUuid": "u1", "emailAddress": "anna@example.com"}}), encoding="utf-8")
    (home / ".claude" / ".credentials.json").write_text("{}", encoding="utf-8")
    for i in range(a.chats):
        key = str(uuid.UUID(int=i + 1))
        chat(projects / f"{key}.jsonl", key, now - 60 - i * a.days * 86400 / a.chats, a.kb * 1024, f"Выдуманный чат {i + 1}")
    (folder / "settings.json").write_text(json.dumps(SETTINGS), encoding="utf-8")
    (folder / "stand.json").write_text(json.dumps({"updates": "none", "updates_ms": 0, "window": False, "video_card": True}, indent=1), encoding="utf-8")
    for name, how in PLAYED.items():
        (programs / f"{name}.json").write_text(json.dumps(how), encoding="utf-8")
    # A real .exe: Windows does not start a .cmd by the name alone.
    source, compiler = programs / "played.cs", Path(os.environ["WINDIR"], "Microsoft.NET", "Framework64", "v4.0.30319", "csc.exe")
    line = subprocess.list2cmdline([sys.executable, str(ROOT / "scripts" / "played.py"), str(programs)]).replace('"', '""')
    source.write_text(f'''using System; using System.Diagnostics; using System.IO; using System.Text.RegularExpressions;
static class Played {{ static int Main() {{
    var name = Path.GetFileNameWithoutExtension(Process.GetCurrentProcess().MainModule.FileName);
    var rest = Regex.Replace(Environment.CommandLine, "^(\\"[^\\"]*\\"|[^ ]+)", "");
    var command = Regex.Match(@"{line}", "^(\\"[^\\"]*\\"|[^ ]+) (.*)$");
    var start = new ProcessStartInfo(command.Groups[1].Value.Trim('"'), command.Groups[2].Value + " " + name + rest) {{ UseShellExecute = false }};
    using (var process = Process.Start(start)) {{ process.WaitForExit(); return process.ExitCode; }} }} }}''', encoding="utf-8-sig")
    for name in PLAYED:
        subprocess.run([str(compiler), "/nologo", "/target:exe", f"/out:{programs / (name + '.exe')}", str(source)], check=True, stdout=subprocess.DEVNULL)
    print(f"Ready. Start the program with: --stand \"{folder}\"")


if __name__ == "__main__":
    main()
