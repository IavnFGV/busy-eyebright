"""An architect and the chats it begins: board/leading.py and board/architect.py."""
import http.server
import io
import json
import shutil
import subprocess
import sys
import threading
import time
import types
import unittest
import unittest.mock
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_board  # noqa: E402

board, texts, starting = test_board.board, test_board.texts, test_board.starting
leading, sending = board.leading, board.sending
sys.path.insert(0, str(test_board.ROOT / "board"))
import architect  # noqa: E402

CODEX = "01a2c7ef-0000-7000-8000-00000000000{}"


class Helped(test_board.Case):
    """The tests of the board itself are not run again."""


for name in [n for n in dir(test_board.Case) if n.startswith("test_")]:
    setattr(Helped, name, None)


class LeadCase(Helped):
    def setUp(self):
        super().setUp()
        self.full, self.given = self.project()
        self.installed()
        (self.home / ".codex").mkdir(exist_ok=True)
        (self.home / ".codex" / "models_cache.json").write_text(json.dumps({"models": [
            {"slug": "gpt-6.3-astra", "visibility": "list", "priority": 1}, {"slug": "gpt-6.2-astra", "visibility": "list", "priority": 2},
            {"slug": "gpt-6-luna", "visibility": "list", "priority": 3}, {"slug": "gpt-reserve", "visibility": "hide", "priority": 0}]}))
        self.board.awake, self.begun, self.replies, self.processes = lambda: None, [], [], []
        self.board.leads.port = 8770
        self.board.leads.begin = lambda job: job()          # a letter is written at once, not beside the board

        def begin(start, options, words):
            key = CODEX.format(len(self.begun))
            self.begun.append((start, words.decode()))
            process = types.SimpleNamespace(over=None, pid=1)
            process.poll, process.wait = lambda: process.over, lambda t: None
            self.processes.append(process)
            self.board.sender.running[key] = process
            return key
        self.board.sender.begin = begin
        self.board.sender.write = lambda given: self.replies.append(given) or {"state": "came"}
        for patch in (unittest.mock.patch.object(board, "WIN", True), unittest.mock.patch.object(board, "alive_windows", lambda pid: True)):
            patch.start()
            self.addCleanup(patch.stop)

    def lead(self, may=(("codex", None, "gpt-6-luna"), ("claude", "anna@example.com", "sonnet")), **more):
        asked = {"may": [dict(zip(("agent", "account", "model"), h)) for h in may], **more.pop("lead", {})}
        told = self.board.start({**self.given, "agent": "codex", "account": None, "model": "gpt-6.3-astra", "text": "Полей сад", "lead": asked, **more})
        return told["session"]

    def ask(self, tool, token=None, **given):
        token = token or self.board.leads.all[-1]["token"]
        return self.board.leads.call({"token": token, "tool": tool, "given": given, "key": f"call-{uuid.uuid4().hex}"})["told"]

    def refused(self, why, call, *args, **more):
        with self.assertRaises(texts.Refusal) as said:
            call(*args, **more)
        self.assertEqual(said.exception.key, why)

    def shown(self):
        self.board.show_leads()
        return self.board.data["leads"][0]

    def answered(self, n, text, day="2026/12/24"):
        """A chat of Codex without a terminal has done its turn."""
        key = CODEX.format(n)
        self.codex_id = lambda _: key
        self.now = time.time() + 1
        self.codex(n, (0.01, "user", "делай"), (0, "end", text), entry="codex_exec", source="exec", cwd=self.given["folder"], day=day)
        self.processes[n].over = 0
        self.board.refresh()

    def test_models(self):
        self.assertEqual(self.board.choices()[0]["models"]["codex"], [["gpt-6.3-astra", "Astra 6.3"], ["gpt-6-luna", "Luna 6"]])
        out = "Fetching\ngemini-4-carbon-high\tGemini Carbon (High)\ngemini-4-carbon-low\tGemini Carbon (Low)\n"
        self.board.run = lambda args, **o: subprocess.CompletedProcess(args, 0, out.encode(), b"")
        self.board.models.ask()
        self.assertEqual(self.board.choices()[0]["models"]["antigravity"], [["gemini-4-carbon-high", "Gemini Carbon"]])

    def test_the_whole_way(self):
        session = self.lead()
        start, words = self.begun[0]
        self.assertEqual(start[2:7], ["exec", "--json", "--skip-git-repo-check", "--model", "gpt-6.3-astra"])
        self.assertIn('mcp_servers.eyebright.default_tools_approval_mode="approve"', start)
        self.assertTrue(words.startswith(texts.say("board.lead_rules")) and words.endswith("Полей сад"))
        self.assertEqual(self.shown()["stage"], "works")
        jobs = self.ask("plan", jobs=["Полить", "Проверить"], goal="Сад полит")["jobs"]
        self.assertEqual([(j["job"], j["state"]) for j in jobs], [("1", "not started"), ("2", "not started")])
        self.assertEqual([h["name"] for h in self.ask("helpers")["helpers"]], ["codex gpt-6-luna", "claude anna sonnet"])
        self.assertEqual(self.ask("start_chat", job="1", helper="1", task="Полей помидоры")["state"], "works")
        self.assertTrue(self.begun[1][1].endswith(texts.say("board.lead_helper_rules") + "\n\n" + starting.access("codex", self.home, "ru")))
        self.assertFalse([a for a in self.begun[1][0] if "mcp_servers" in a])           # a helper cannot begin others
        self.refused("board.lead_busy", self.ask, "start_chat", job="1", helper="1", task="ещё")
        self.refused("board.lead_busy", self.ask, "accept", job="1", checked="посмотрел")
        self.refused("board.lead_busy", self.ask, "finish", summary="всё")
        self.answered(1, "Полил всё, кроме перца.")
        self.assertEqual(self.ask("read_chat", job="1"), {"job": "1", "state": "done", "words": "Полил всё, кроме перца."})
        self.assertEqual(self.ask("tell_chat", job="1", text="Полей и перец", why="перец сухой")["sent"], "came")
        self.assertEqual((self.replies[0]["session"], self.replies[0]["text"]), (CODEX.format(1), "Полей и перец"))
        self.assertEqual([(j["state"], j["said"]) for j in self.shown()["jobs"]], [("back", "перец сухой"), ("wait", "")])
        self.assertEqual(self.shown()["jobs"][0]["returns"], 1)
        self.answered(1, "Полил и перец.")
        self.assertEqual(self.ask("read_chat", job="1")["state"], "done")
        self.ask("accept", job="1", checked="земля мокрая")
        self.refused("board.lead_left", self.ask, "finish", summary="всё")
        self.ask("finish", summary="Полито", outcomes=[{"job": "2", "outcome": "not_done", "text": "Проверка не нужна"}], by_hand="Посмотреть на перец")
        told = self.shown()
        self.assertEqual((told["stage"], told["text"], told["hand"], told["title"], told["session"]), ("done", "Полито", "Посмотреть на перец", "Сад полит", session))
        self.assertEqual([(j["state"], j["said"]) for j in told["jobs"]], [("ok", "земля мокрая"), ("undone", "Проверка не нужна")])
        # The person has found something wrong: the same architect goes on.
        self.processes[0].over = 0
        self.board.leads.press({"id": told["id"], "what": "bug", "text": "Перец завял", "key": "press-bug-1"})
        self.assertIn("Перец завял", self.replies[-1]["text"])
        self.assertEqual(self.shown()["stage"], "works")

    def test_a_helper_of_claude(self):
        self.lead()
        self.ask("plan", jobs=["Полить"])
        self.calls.clear()
        self.board.wait = lambda *a: self.full
        self.assertTrue(self.ask("start_chat", job="1", helper="2", task="Полей")["own_copy"])
        args = self.calls[0][0]
        self.assertEqual(args[-2:], ["--model", "sonnet"])
        settings = json.loads(args[args.index("--settings") + 1])
        hook = settings.pop("hooks")["Stop"][0]["hooks"][0]
        self.assertTrue(hook["asyncRewake"] and hook["command"].endswith("--ear") and "\\" not in hook["command"])
        self.assertEqual(settings, {"worktree": {"bgIsolation": "worktree"}, "permissions": {"denyInsteadOfPrompting": True}})
        self.assertTrue({"--permission-mode=auto", "--disallowedTools=AskUserQuestion"} < set(args))
        self.assertTrue(self.calls[0][1]["input"].decode().endswith(starting.access("claude", self.home, "ru")))
        self.assertFalse([a for a in args if "bypass" in a.lower() or "dangerously" in a])
        # It goes on as it began, after a new start of the board too.
        again_leads = leading.Leads(self.board, self.home)
        again_leads.port, again_leads.begin = 8770, lambda job: job()
        again = again_leads.arguments(self.full, "claude")
        self.assertEqual(again, args[args.index("--settings"):args.index("--model")])
        # Claude makes a copy of a chat it still keeps when it is given anything beside its number.
        self.board.leads, place = again_leads, next(iter(self.board.places.values()))
        chat = types.SimpleNamespace(session=self.full, home=None)
        for kept in (False, True):
            self.calls.clear()
            self.answer = (0, "backgrounded · " + self.full[:8], "")
            self.board.sender.background(place, chat, None, "Полей ещё")
            self.assertEqual(self.calls[0][0][1:], ["--bg", "--resume", self.full, *([] if kept else again)])
            job = self.home / ".claude" / "jobs" / self.full[:8]
            job.mkdir(parents=True, exist_ok=True)
            (job / "state.json").write_text(json.dumps({"sessionId": self.full}))
        self.board.leads.all[0]["jobs"][0]["chat"].pop("copy")          # begun before this was kept: nothing is said about its copy
        self.assertEqual({k: x for k, x in json.loads(self.board.leads.arguments(self.full, "claude")[1]).items() if k != "hooks"}, {"permissions": {"denyInsteadOfPrompting": True}})
        self.answer = (1, "", "Workspace not trusted")
        self.ask("plan", jobs=["Полить", "Ещё"])
        self.refused("board.not_trusted", self.ask, "start_chat", job="2", helper="2", task="Полей")
        self.assertEqual(self.windows, [])          # nobody asked for a window

    def test_claude_works_as_a_usual_chat(self):
        """No list of commands, no hook and no ban of ours beside the settings of the person: such a list has once stopped all the helpers."""
        settings = json.loads(starting.arguments(None, True)[1])
        self.assertEqual(settings, {"permissions": {"denyInsteadOfPrompting": True}})
        self.assertEqual(starting.UNASKED, ["--permission-mode=auto", "--disallowedTools=AskUserQuestion"])
        self.assertEqual(starting.arguments(True), ["--settings", '{"worktree": {"bgIsolation": "worktree"}}'])      # a chat of the person keeps its own mode

    def test_the_sandbox_of_codex(self):
        """What the person has set stays, and without it the usual work is possible."""
        folder, file = Path(self.given["folder"]), self.home / ".codex" / "config.toml"
        told = starting.careful(self.home)
        self.assertTrue({'sandbox_mode="workspace-write"', 'approval_policy="on-request"', 'approvals_reviewer="auto_review"', "sandbox_workspace_write.network_access=true"} < set(told))
        self.assertNotIn("writable_roots", str(told))          # Windows sets the rights on every file of such a folder, and Codex hangs
        for text, full in (('sandbox_mode = "danger-full-access" # так', True), ('profile = "a"\n[profiles.a]\nsandbox_mode = "danger-full-access"', True), ('[profiles.a]\nsandbox_mode = "danger-full-access"', False),
                           ("не toml", False)):
            file.write_text(text, encoding="utf-8")
            self.assertEqual(starting.careful(self.home) == ["-c", 'approval_policy="never"'], full, text)
            self.assertEqual(starting.access("codex", self.home, "ru"), texts.say("board.lead_access_codex_full" if full else "board.lead_access_codex", "ru"))
        file.write_text('[sandbox_workspace_write]\nwritable_roots = ["D:/x"]\n', encoding="utf-8")
        self.assertFalse([a for a in starting.careful(self.home) if "writable_roots" in a])
        for text, kind in (('sandbox_mode = "read-only"', "reads"), ("[sandbox_workspace_write]\nnetwork_access = false", "alone"), ("sandbox_workspace_write = { network_access = false }", "alone")):
            file.write_text(text, encoding="utf-8")
            self.assertFalse([a for a in starting.careful(self.home) if "network_access" in a], text)
            self.assertEqual(starting.access("codex", self.home, "ru"), texts.say("board.lead_access_codex_" + kind, "ru"))
        moved = self.home / "moved"
        moved.mkdir()
        (moved / "config.toml").write_text('sandbox_mode = "danger-full-access"', encoding="utf-8")
        with unittest.mock.patch.dict("os.environ", {"CODEX_HOME": str(moved)}), unittest.mock.patch.object(Path, "home", lambda: self.home):
            self.assertEqual(starting.careful(self.home), ["-c", 'approval_policy="never"'])
        # The same when the chat goes on.
        file.unlink()
        session, seen = self.lead(), []
        self.assertTrue(set(told) < set(self.begun[0][0]))
        sender, place = self.board.sender, next(iter(self.board.places.values()))
        chat = types.SimpleNamespace(session=session, home=str(folder), hired=True, turn=None, tool=None)
        sender.follow = lambda letter, chat, start, *_: seen.append(start) or ("came", "")
        with unittest.mock.patch.object(board.sending, "Server", lambda *a: types.SimpleNamespace(ask=lambda *a, **k: {}, close=lambda: None)):
            sender.codex({}, place, chat, None, "Полей ещё", [], None)
        self.assertTrue(set(told) < set(seen[0]))

    def test_a_job_in_another_project(self):
        other = self.home / "projects" / "orchard"
        (other / ".git").mkdir(parents=True)
        self.chat("seen-orchard", (9, "user", "делай"), (8, "agent", "Готово."), cwd=str(other))
        self.board.refresh()
        self.lead()
        self.ask("plan", jobs=["Полить", "Обрезать"])
        self.calls.clear()
        self.board.wait = lambda *a: self.full
        self.refused("board.lead_folder", self.ask, "start_chat", job="1", helper="2", task="x", folder=str(self.home / "secret"))
        self.assertEqual(self.calls, [])
        self.assertTrue(self.ask("start_chat", job="1", helper="2", task="x", folder=str(other))["own_copy"])
        self.assertEqual(Path(self.calls[0][1]["cwd"]), other)
        self.assertEqual([Path(j["folder"]) if "folder" in j else None for j in self.ask("state")["jobs"]], [other, None])
        # Another helper of the same job begins there too, though nobody says it again.
        self.calls.clear()
        with unittest.mock.patch.object(self.board.leads, "job", lambda job, cards: ("stopped", "")), unittest.mock.patch.object(self.board.leads, "replace", lambda *a: None):
            self.ask("start_chat", job="1", helper="2", task="x")
        self.assertEqual(Path(self.calls[0][1]["cwd"]), other)

    def test_everyone_hears_what_is_open(self):
        self.lead(may=(("codex", None, "gpt-6-luna"), ("claude", "anna@example.com", "sonnet")))
        for h, agent in zip(self.ask("helpers")["helpers"], ("codex", "claude")):
            self.assertEqual(h["access"], starting.access(agent, self.home, "ru"))
        for lang in ("ru", "en"):
            for agent in ("claude", "codex", "antigravity"):
                self.assertNotIn("{", starting.access(agent, self.home, lang))

    def test_claude_as_an_architect(self):
        self.board.wait = lambda *a: self.full
        told = self.board.start({**self.given, "model": "opus", "text": "Полей", "lead": {"may": [{"agent": "codex", "account": None, "model": "gpt-6-luna"}]}})
        self.assertEqual(told["session"], self.full)
        args = self.calls[0][0]
        self.assertEqual(args[-1], "--allowedTools=mcp__eyebright")
        paper = json.loads(Path(args[-2].partition("=")[2]).read_text(encoding="utf-8"))
        self.assertEqual((paper["port"], paper["token"]), (8770, self.board.leads.all[0]["token"]))
        self.assertEqual(self.board.leads.arguments(self.full, "claude"), args[args.index("--settings"):args.index("--model")] + args[-2:])          # the same when it is woken
        self.assertIn("--permission-mode=auto", args)
        self.assertTrue(self.calls[0][1]["input"].decode().startswith(texts.say("board.lead_rules") + "\n" + starting.access("claude", self.home, "ru")))
        self.assertEqual(self.board.leads.arguments("other", "claude"), [])

    def test_what_is_not_allowed(self):
        self.refused("board.lead_nobody", self.lead, may=())
        self.refused("board.lead_unknown", self.lead, may=(("claude", "eve@example.com", "opus"),))
        self.refused("board.lead_unknown", self.lead, may=(("codex", None, "gpt-reserve"),))
        self.refused("board.lead_agent", self.lead, agent="antigravity")
        self.assertRaises(ValueError, self.lead, model="x; del")
        self.assertEqual((self.begun, self.board.leads.all), ([], []))
        self.lead()
        self.refused("board.lead_gone", self.ask, "state", token="0" * 32)
        self.refused("board.lead_gone", self.ask, "state", token="я")
        self.refused("board.lead_job", self.ask, "start_chat", job="7", helper="1", task="x")
        self.ask("plan", jobs=[str(n) for n in range(9)])
        self.refused("board.lead_helper", self.ask, "start_chat", job="1", helper="3", task="x")
        self.refused("board.lead_not_begun", self.ask, "read_chat", job="1")
        for n in range(leading.AT_ONCE):
            self.ask("start_chat", job=str(n + 1), helper="1", task="x")
        self.refused("board.lead_many", self.ask, "start_chat", job="6", helper="1", task="x")

    def test_another_goes_on(self):
        self.lead()
        first = self.board.leads.all[0]["token"]
        self.ask("plan", jobs=["Полить", "Проверить"])
        self.ask("start_chat", job="1", helper="1", task="x")
        self.answered(1, "Полил.")
        self.ask("accept", job="1", checked="мокро")
        key = self.shown()["id"]
        self.refused("board.lead_works", self.lead, key="press-0002", lead={"again": key})
        self.board.leads.all[0]["reminded"] = True
        self.answered(0, "Лимит")
        self.assertEqual(self.shown()["stage"], "stopped")
        self.lead(key="press-0002", text="", lead={"again": key})
        self.assertIn('"accepted"', self.begun[2][1])
        self.assertIn("Полей сад", self.begun[2][1])
        self.assertEqual([(x["id"], len(x["jobs"]), len(x["past"])) for x in self.board.leads.all], [(key, 2, 1)])
        self.refused("board.lead_gone", self.ask, "state", token=first)          # the first one leads no more
        # All of it outlives the board.
        again = leading.Leads(self.board, self.home)
        self.assertEqual((again.all[0]["jobs"][0]["state"], len(again.hired)), ("ok", 3))

    def test_another_choice_after_a_failure(self):
        good = self.board.sender.begin

        def fails(*_):
            raise texts.Refusal("board.not_started", error="x")
        self.board.sender.begin = fails
        self.refused("board.not_started", self.lead)
        self.assertEqual(self.board.leads.all, [])
        self.board.sender.begin = good
        self.lead(may=(("claude", "anna@example.com", "haiku"),))
        self.assertEqual([h["model"] for h in self.board.leads.all[0]["may"]], ["haiku"])
        self.assertEqual(len(list((self.home / "leads").glob("*.json"))), 1)

    def test_stop(self):
        self.lead()
        self.ask("plan", jobs=["Полить"])
        self.ask("start_chat", job="1", helper="1", task="x")
        killed = []

        def kill(process):
            killed.append(process)
            process.over = 1
        self.board.sender.kill = kill
        self.board.leads.press({"id": self.shown()["id"], "what": "stop"})
        told = self.shown()
        self.assertEqual((killed, told["stage"], told["jobs"][0]["state"]), (self.processes, "stopped", "stopped"))
        self.board.leads.press({"id": told["id"], "what": "close"})
        self.board.show_leads()
        self.assertEqual((self.board.data["leads"], list((self.home / "leads").glob("*.json"))), ([], []))

    def test_a_chat_without_a_window_says_so(self):
        session = self.lead()
        self.codex_id = lambda _: session
        self.now = time.time()
        self.codex(0, (0.01, "user", "Полей сад"), entry="codex_exec", source="exec", cwd=self.given["folder"])
        with unittest.mock.patch.object(board.Place, "codex_open", lambda place, key: True):
            self.board.refresh()
            card = next(c for c in self.board.data["cards"] if c["session"] == session)
            self.assertEqual((card["live"], card["job"], card["windowless"], card["col"]), (True, None, True, "now"))
            self.board.sender.running.clear()           # the same chat in a terminal of somebody
            self.board.refresh()
            card = next(c for c in self.board.data["cards"] if c["session"] == session)
            self.assertEqual((card["live"], card["windowless"]), (True, False))
        # Stopped from the chat itself: its log goes on saying that it works.
        self.board.sender.running[session] = self.processes[0]
        self.board.refresh()
        self.board.sender.kill = lambda process: setattr(process, "over", 1)
        self.board.stop(session)
        card = next(c for c in self.board.data["cards"] if c["session"] == session)
        self.assertEqual((card["windowless"], card["col"], card["note"]), (False, "stuck", texts.say("board.cut")))

    def woken(self):
        """What the board has written to the architect by itself."""
        return [r["text"] for r in self.replies if r["session"] == self.board.leads.all[0]["chat"]["session"] and r["key"].startswith("wake-")]

    def led(self, jobs=2):
        """An architect that has handed out its jobs."""
        session = self.lead()
        self.ask("plan", jobs=[f"Грядка {n + 1}" for n in range(jobs)])
        for n in range(jobs):
            self.ask("start_chat", job=str(n + 1), helper="1", task="Полей")
        return session

    def turn(self, text="Раздал.", n=0):
        """The architect ends its turn. After a letter that is a later one."""
        self.board.leads.all[0]["chat"].update(asked=time.time(), was=0)
        self.answered(n, text)

    def ear(self):
        """The architect is a chat of Claude in the background; its window is open and somebody has left a letter in its line."""
        self.board.wait = lambda *a: self.full
        self.board.start({**self.given, "model": "opus", "text": "Полей", "lead": {"may": [{"agent": "codex", "account": None, "model": "gpt-6-luna"}]}})
        args = self.calls[0][0]
        command = json.loads(args[args.index("--settings") + 1])["hooks"]["Stop"][0]["hooks"][0]["command"]
        self.log = self.home / "chat.jsonl"
        self.log.write_text("", encoding="utf-8")
        return next(p for p in self.board.leads.folder.glob("ear-*.json") if p.name in command)

    def says(self, text):
        """As Claude 2.1.358 writes down what a hook has said."""
        words = f'<task-notification>\n<summary>Stop hook feedback</summary>\n</task-notification>\n<system-reminder>\nStop hook blocking error from command "Stop": {text}\n</system-reminder>'
        with self.log.open("a", encoding="utf-8") as file:
            file.write(json.dumps({"type": "user", "message": {"content": words}}) + "\n")

    def test_a_letter_comes_beside_the_line(self):
        paper, ears, got = self.ear(), self.board.leads.ears, []
        token = json.loads(paper.read_text(encoding="utf-8"))["token"]
        text = "Письмо 1 от Очанки.\n\n«Полита»: <b> & \"всё\""

        def listen(me, began):
            told = ears.listen({"token": token, "ear": me, "began": began})
            got.append((me, told))
            if told.get("letter"):
                self.says(told["letter"])
        log = sending.Log(lambda: self.log, "claude")
        with unittest.mock.patch.object(leading, "HEARS", 4), unittest.mock.patch.object(leading, "TAKES", 3):
            self.assertFalse(ears.tell(self.full, text, log))           # nobody listens: the letter goes the old way
            old = threading.Thread(target=listen, args=("old", 1))
            old.start()
            time.sleep(.3)
            new = threading.Thread(target=listen, args=("new", 2))      # the chat has had another turn
            new.start()
            time.sleep(.3)
            listen("older", 0)          # it must not take the place of the right one
            self.assertTrue(ears.tell(self.full, text, log))
            old.join()
            new.join()
            self.assertEqual(dict(got), {"old": {"over": True}, "older": {"over": True}, "new": {"letter": text}})
            self.assertFalse(ears.open(self.full))
            # Whoever has taken a letter and died with it has not delivered it.
            deaf = threading.Thread(target=lambda: ears.listen({"token": token, "ear": "deaf", "began": 3}))
            deaf.start()
            time.sleep(.3)
            self.assertFalse(ears.tell(self.full, "другое", log))
            deaf.join()
        self.assertEqual(ears.session("чужое"), None)

    def test_the_ear_outlives_the_board(self):
        """The program that the hook runs: a board that is away is waited for, and a letter wakes the chat with the code 2."""
        paper, said = self.ear(), [b"{}", json.dumps({"letter": "Полита."}).encode()]

        class Server(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                body = said.pop(0)
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass
        server = http.server.HTTPServer(("127.0.0.1", 0), Server)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        run = lambda: subprocess.Popen([sys.executable, "-X", "utf8", str(test_board.ROOT / "board" / "architect.py"), str(paper), "--ear"], stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
        ear = run()
        time.sleep(1)
        self.assertIsNone(ear.poll())
        self.board.leads.port = server.server_address[1]
        self.board.leads.hear_again()           # the board is back on another port
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.assertEqual((ear.communicate(timeout=20)[1].decode("utf-8"), ear.returncode), ("Полита.", 2))
        self.board.leads.all = []
        self.board.leads.hear_again()
        self.assertFalse(paper.exists())
        ear = run()
        self.assertEqual((ear.communicate(timeout=20)[1], ear.returncode), (b"", 0))

    def test_an_architect_is_woken_once(self):
        self.led()
        self.turn()
        self.assertEqual((self.shown()["stage"], self.shown()["busy"], self.woken()), ("waits", True, []))
        self.refused("board.lead_works", self.board.leads.press, {"id": self.shown()["id"], "what": "close"})
        self.assertTrue(next(c for c in self.board.data["cards"] if c["session"] == CODEX.format(0))["waits"])
        self.answered(1, "Полил всё, кроме перца.")
        self.assertEqual(len(self.woken()), 1)
        for part in ("Письмо 1 ", "Дело 1 «Грядка 1» – помощник закончил", "Полил всё, кроме перца."):
            self.assertIn(part, self.woken()[0])
        self.assertNotIn("Грядка 2", self.woken()[0])
        self.assertEqual(self.shown()["stage"], "works")           # it has got the letter
        self.board.refresh()
        self.turn("Принял первое.")
        self.assertEqual((len(self.woken()), self.shown()["stage"]), (1, "waits"))
        # Returned to the helper, it is news again when that is done.
        self.ask("tell_chat", job="1", text="Полей и перец")
        self.answered(1, "Полил и перец.")
        self.assertIn("Полил и перец.", self.woken()[1])
        self.assertEqual(len(self.woken()), 2)

    def test_only_a_mistake_is_a_return(self):
        self.led(1)
        job = lambda: [self.shown()["jobs"][0][k] for k in ("state", "said", "returns")]
        self.answered(1, "Не знаю, поливать ли перец.")
        self.ask("tell_chat", job="1", text="Да, полей")
        self.assertEqual(job(), ["works", "", 0])                       # an answer
        for n, why in ((1, "перец сухой"), (2, "огурцы сухие")):
            self.board.leads.all[0]["jobs"][0]["chat"]["asked"] -= 600
            self.answered(1, "Полил.")
            self.ask("tell_chat", job="1", text="Полей ещё", why=why)
            self.assertLess(time.time() - self.shown()["jobs"][0]["at"], 60)          # how long it corrects, not how long it has worked
            self.assertEqual(job(), ["back", why, n])
        self.answered(1, "Шланга нет, есть лейка.")
        self.ask("tell_chat", job="1", text="Да")
        self.assertEqual(job(), ["back", "огурцы сухие", 2])            # it still corrects the same mistake
        self.board.leads = leading.Leads(self.board, self.home)
        self.assertEqual(job(), ["back", "огурцы сухие", 2])
        self.board.leads.all[0]["jobs"][0].pop("returns")               # written before returns were counted
        self.assertEqual(job(), ["works", "", 0])
        self.board.leads.all[0]["jobs"][0]["returns"] = 2
        self.answered(1, "Не могу.")
        self.ask("start_chat", job="1", helper="1", task="Полей огурцы")
        self.assertEqual(job(), ["works", "", 2])                       # another chat, the same job
        self.answered(2, "Полил.")
        self.ask("tell_chat", job="1", text="Полей ещё", why="сухо")
        self.assertEqual(job(), ["back", "сухо", 3])

    def test_a_program_that_does_not_leave(self):
        self.led(1)
        self.turn()
        killed, process = [], self.processes[1]
        self.board.sender.kill = lambda p: killed.append(p) or setattr(p, "over", 1)
        process.since = time.time() - 300
        self.answered(1, "Полита.")
        process.over, self.board.leads.all[0]["heard"] = None, {}
        self.board.refresh()
        self.assertEqual(killed, [])            # it has a minute to leave
        with unittest.mock.patch.object(board.sending, "LEAVES", -5):
            process.since = time.time() + 300           # it has been started for the next message
            self.board.refresh()
            self.assertEqual(killed, [])
            process.since = time.time() - 300
            self.board.refresh()
        self.assertEqual((killed, self.shown()["jobs"][0]["state"]), ([process], "done"))

    def test_two_events_are_one_letter(self):
        self.led()
        self.answered(1, "Первая полита.")
        self.answered(2, "Чем поливать вторую?")
        self.assertEqual(self.woken(), [])          # its turn goes on
        self.turn()
        self.assertEqual(len(self.woken()), 1)
        for part in ("Дело 1 «Грядка 1» – помощник закончил.\nПервая полита.", "Дело 2 «Грядка 2» – помощник спрашивает.\nЧем поливать вторую?"):
            self.assertIn(part, self.woken()[0])

    def test_what_the_architect_has_read_is_no_news(self):
        self.led()
        self.answered(1, "Полита.")
        self.assertEqual(self.ask("read_chat", job="1", wait=45)["state"], "done")
        self.assertIn("end your turn", self.ask("read_chat", job="2", wait=45)["next"])         # and it does not wait
        self.turn()
        self.assertEqual((self.woken(), self.shown()["stage"]), ([], "waits"))

    def test_the_end_without_finish(self):
        self.led(1)
        self.answered(1, "Полита.")
        self.ask("accept", job="1", checked="мокро")
        self.turn("Всё.")
        self.assertEqual(len(self.woken()), 1)
        self.assertIn("finish", self.woken()[0])
        self.turn("Точно всё.")
        for _ in range(3):
            self.board.refresh()
        self.assertEqual((len(self.woken()), self.shown()["stage"]), (1, "stopped"))

    def test_a_question_to_the_person_is_no_end(self):
        self.led(1)
        self.answered(1, "Полита.")
        self.ask("read_chat", job="1")
        self.turn("Какую лейку взять?")
        self.assertEqual((self.woken(), self.shown()["stage"]), ([], "asks"))

    def accepted(self, end="Слышно музыку?"):
        """The architect has accepted its only job and ended its turn."""
        self.led(1)
        self.answered(1, "Полита.")
        self.ask("read_chat", job="1")
        self.ask("accept", job="1", checked="мокро")
        self.turn(end)

    def talked(self, *lines):
        """The person writes to the helper without the board, as in its terminal."""
        self.talks_at = getattr(self, "talks_at", 0) + 5          # later than all that was said before
        self.codex_id, self.now = lambda _: CODEX.format(1), time.time() + self.talks_at
        self.codex(1, *lines, entry="codex_exec", source="exec", cwd=self.given["folder"])
        self.board.refresh()

    def silence(self, seconds=-60):
        """As if so much had to pass; below nothing, the talk is over at once."""
        patch = unittest.mock.patch.object(leading, "QUIET", seconds)
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_person_goes_on_with_the_helper_of_an_accepted_job(self):
        self.accepted()
        self.assertEqual((self.woken(), self.shown()["stage"]), ([], "asks"))
        self.talked((0.02, "user", "звук пошёл"), (0.01, "end", "Отлично."), (0.005, "user", "час прошёл, обрывов нет"), (0, "end", "Замер снят."))
        self.assertEqual(self.woken(), [])          # the talk may go on
        self.silence()
        self.board.refresh()
        self.assertEqual(len(self.woken()), 1)
        for part in ("Дело 1 «Грядка 1» ты уже принял", "звук пошёл\nчас прошёл, обрывов нет\n" + texts.say("board.lead_talked_end") + "\nЗамер снят."):
            self.assertIn(part, self.woken()[0])
        self.assertNotIn("делай", self.woken()[0])
        self.assertEqual(self.shown()["jobs"][0]["state"], "ok")
        self.turn("Какую лейку взять?")
        self.anew()
        self.assertEqual(len(self.woken()), 1)      # once, after a new start too
        self.talked((0.01, "user", "и громкость проверь"), (0, "end", "Проверил."))
        self.assertEqual(len(self.woken()), 2)
        self.assertIn("и громкость проверь", self.woken()[1])
        self.assertNotIn("звук пошёл", self.woken()[1])

    def test_nobody_hurries_while_the_person_talks_with_a_helper(self):
        self.accepted("Всё.")
        self.assertEqual(len(self.woken()), 1)      # the reminder
        self.board.leads.all[0]["reminded"] = False
        self.talked((0.01, "user", "погоди, проверяю"))
        self.turn("Жду.")
        self.assertEqual((len(self.woken()), self.shown()["stage"]), (1, "waits"))
        self.refused("board.lead_busy", self.ask, "finish", summary="всё")
        self.talked((0, "end", "Проверил."))
        self.assertEqual((len(self.woken()), self.shown()["stage"]), (1, "waits"))

    def test_finish_tells_of_the_talk_first(self):
        self.accepted()
        self.talked((0.01, "user", "обрывов нет"), (0, "end", "Замер снят."))
        call = {"token": self.board.leads.all[0]["token"], "tool": "finish", "given": {"summary": "всё"}, "key": "call-finish-1"}
        for _ in range(2):          # the answer was lost on its way
            with self.assertRaises(texts.Refusal) as said:
                self.board.leads.call(call)
            self.assertIn("обрывов нет", str(said.exception))
        self.ask("finish", summary="всё")
        self.board.leads.all[0]["over"]["at"] += 5           # the made-up log of its turn is ahead of the clock
        self.silence()
        self.talked((0.01, "user", "спасибо"), (0, "end", "Пожалуйста."))
        self.assertEqual((self.woken(), self.shown()["stage"]), ([], "done"))         # a finished one is not woken

    def test_a_helper_that_ends_later_by_itself_is_no_talk(self):
        self.accepted()
        self.silence()
        self.talked((0, "end", "Фоновая команда закончилась."))
        self.assertEqual(self.woken(), [])

    def test_a_talk_begun_before_the_update(self):
        self.accepted()
        self.board.leads.all[0]["jobs"][0].pop("taken")
        self.silence()
        self.talked((0.01, "user", "звук пошёл"), (0, "end", "Отлично."))
        self.assertIn("звук пошёл", self.woken()[0])

    def test_a_letter_does_not_answer_a_permission(self):
        self.led(1)
        self.turn()
        with unittest.mock.patch.object(self.board, "waits", lambda session: session == CODEX.format(0)):
            self.answered(1, "Полита.")
            self.assertEqual(self.woken(), [])
        self.board.refresh()
        self.assertEqual(len(self.woken()), 1)

    def tools(self, n, whole=False, **names):
        """What the log of a chat says of its tools: None for lost ones."""
        file = next((self.home / ".codex" / "sessions").rglob(f"*{CODEX.format(n)}.jsonl"))
        with open(file, "a", encoding="utf-8") as out:
            out.write(json.dumps({"timestamp": "2026-12-24T10:00:00.000Z", "ordinal": 1, "type": "world_state", "payload": {"full": whole, "state": {"tools": names}}}, separators=(",", ":")) + "\n")

    def equipped(self, n, text, **names):
        """A chat has done its turn, and its log says which tools it had."""
        with unittest.mock.patch.object(self.board.leads, "step", lambda *_: None):
            self.answered(n, text)
        self.tools(n, True, **names)
        self.board.leads.all[0]["chat"].update(asked=time.time() - 2, was=0)
        self.board.refresh()

    def strayed(self, held=True):
        """Another program of Codex has opened the chat of the architect and has answered in it, without our tools."""
        session = self.led(1)
        self.board.sender.write = types.MethodType(sending.Sender.write, self.board.sender)
        opened = unittest.mock.patch.object(board.Place, "codex_open", lambda place, key: held and key != CODEX.format(1))
        opened.start()
        self.addCleanup(opened.stop)
        self.turn()
        self.tools(0, mcp__eyebright=None, mcp__codex_tui="")
        return session

    def test_a_chat_that_another_program_holds(self):
        """#187: a message of another chat had opened the architect in the window of that chat, and every letter was answered there, without the tools."""
        session, lead = self.strayed(), self.board.leads.all[0]
        token = lead["token"]
        self.board.refresh()
        self.assertEqual(len(self.begun), 3)            # the architect, its helper and the branch
        start, words = self.begun[2]
        self.assertEqual(start[2:6], ["exec", "fork", "--json", "--skip-git-repo-check"])
        self.assertEqual(start[-2:], [session, "-"])
        self.assertTrue(any(a.startswith("mcp_servers.eyebright.command=") for a in start) and 'approvals_reviewer="auto_review"' in start)
        self.assertEqual(words, texts.say("board.lead_mend", n=1))
        self.assertEqual((lead["chat"]["session"], [c["session"] for c in lead["past"]], lead["token"], lead["letter"]), (CODEX.format(2), [session], token, None))
        self.assertEqual(self.shown()["stage"], "works")
        self.assertEqual(len(self.board.leads.all[0]["jobs"]), 1)           # the same plan, nobody is begun anew
        self.assertEqual(next(c for c in self.board.data["cards"] if c["session"] == session)["moved"], CODEX.format(2))
        # It has its tools, and the next news goes the usual way.
        self.equipped(2, "Жду помощника.", mcp__eyebright="Tools")
        self.assertEqual((self.shown()["stage"], len(self.begun)), ("waits", 3))
        self.board.sender.codex = lambda letter, place, chat, held, text, pictures, log: self.replies.append((chat.session, text)) or "came"
        self.answered(1, "Полита.")
        self.assertEqual([(r[0], "Полита." in r[1], texts.say("board.lead_tools") in r[1]) for r in self.replies], [(CODEX.format(2), True, False)])
        self.assertEqual(self.board.leads.all[0]["chat"]["mended"], 0)

    def test_news_and_words_reach_the_branch(self):
        session = self.strayed()
        self.board.leads.step, step = (lambda *_: None), self.board.leads.step
        self.answered(1, "Полита.")
        self.board.leads.step = step
        self.assertEqual(self.board.leads.reply({"session": session, "text": "Поспеши", "files": [], "key": "press-word-1"}), {"state": "came", "session": CODEX.format(2)})
        self.assertEqual((self.begun[2][1], len(self.begun)), ("Поспеши", 3))
        self.board.sender.codex = lambda letter, place, chat, held, text, pictures, log: self.replies.append(text) or "came"
        self.equipped(2, "Спешу.", mcp__eyebright="Tools")
        self.assertEqual(["Полита." in r for r in self.replies], [True])

    def test_lost_tools_come_back_in_the_same_chat(self):
        """Nobody holds it any more: the usual way gives the tools."""
        session = self.strayed(held=False)
        self.board.sender.codex = lambda letter, place, chat, held, text, pictures, log: self.replies.append((chat.session, text)) or "came"
        self.board.refresh()
        self.assertEqual(self.replies, [(session, texts.say("board.lead_mend", n=1))])
        self.assertEqual(self.shown()["session"], session)

    def test_tools_that_do_not_come_back(self):
        """No endless letters about a finish that cannot be called: the person is told why and what to do."""
        self.strayed()
        self.board.refresh()
        for n in (2, 3):
            self.assertEqual(len(self.begun), n + 1)
            self.equipped(n, "Инструментов нет.", mcp__codex_tui="")
            for _ in range(3):
                self.board.refresh()
        self.assertEqual(len(self.begun), 4)
        self.assertEqual((self.shown()["stage"], self.shown()["text"]), ("stopped", texts.say("board.lead_toolless")))
        self.answered(1, "Полита.")
        self.board.refresh()
        self.assertEqual((len(self.begun), self.shown()["stage"]), (4, "stopped"))
        # The person has closed the other window and writes: it is tried again.
        self.board.leads.reply({"session": CODEX.format(3), "text": "продолжай", "files": [], "key": "press-word-2"})
        self.assertEqual((len(self.begun), self.shown()["stage"]), (5, "works"))

    def test_a_branch_begun_when_the_board_was_closed(self):
        """The branch works already, but the board had no time to write its number down: a second one would do all twice."""
        session = self.strayed()
        lead = self.board.leads.all[0]
        lead["letter"] = {"n": 1, "text": "Письмо 1", "heard": {}, "mends": 1, "before": {"asked": lead["chat"]["asked"], "was": 0}}
        self.codex_id = lambda _: CODEX.format(7)
        self.now = time.time()
        self.codex(7, (0.01, "user", "Письмо 1"), entry="codex_exec", source="exec", cwd=self.given["folder"], forked_from_id=session, history_base={"x": 1})
        self.board.refresh()
        self.assertEqual((len(self.begun), lead["chat"]["session"], lead["chat"]["mended"], lead["letter"]), (2, CODEX.format(7), 1, None))

    def test_an_old_cache_says_nothing_of_the_tools(self):
        """After the update the log of an architect is read anew: what it had lost before is known too."""
        session = self.strayed()
        self.board.leads.step = lambda *_: None
        self.board.refresh()
        self.assertIs(self.board.equipped(session), False)
        self.board.saved = 0
        self.board.keep()
        cache = json.loads(self.board.cache.read_text(encoding="utf-8"))
        for _, chat in cache["chats"].values():
            chat.pop("equipped", None)
        self.board.cache.write_text(json.dumps(cache), encoding="utf-8")
        again = board.Board(self.board.fixed, self.home / "cache.json", self.home)
        self.addCleanup(again.ledger.db.close)
        self.assertIsNone(again.equipped(session))
        again.leads.step = lambda *_: None
        again.refresh()
        self.assertIs(again.equipped(session), False)

    def test_the_board_was_closed(self):
        """Between the event and the letter, and then between the letter and its mark."""
        self.led(1)
        self.turn()
        leads = self.board.leads
        leads.step = lambda *_: None            # it is closed at this moment
        self.answered(1, "Полита.")

        def anew():
            again = self.board.leads = leading.Leads(self.board, self.home)
            again.port, again.begin = 8770, lambda job: job()
            self.board.refresh()
        anew()
        self.assertEqual(len(self.woken()), 1)
        lead = self.board.leads.all[0]
        self.assertEqual((lead["letter"], lead["heard"]["1"].split("|")[0]), (None, CODEX.format(1)))
        anew()
        self.assertEqual(len(self.woken()), 1)
        for came, letters in ((True, 1), (False, 2)):
            lead = self.board.leads.all[0]
            lead.update(letter={"n": 1, "text": self.woken()[0], "heard": lead["heard"], "before": {"asked": lead["chat"]["asked"], "was": 0}}, heard={}, reminded=True)
            lead["chat"].update(asked=time.time() - 300, was=0)
            self.board.leads.keep()
            self.board.sender.came = lambda session, text, *_: came
            anew()
            self.board.refresh()
            self.assertEqual((len([w for w in self.woken() if "Полита." in w]), self.board.leads.all[0]["letter"]), (letters, None))

    def test_a_letter_that_is_not_taken(self):
        self.led(1)
        self.turn()
        good, tried = self.board.sender.write, []

        def drafted(given):
            tried.append(given)
            raise texts.Refusal("board.has_draft")
        self.board.sender.write = drafted
        self.answered(1, "Полита.")
        told = self.shown()
        self.assertEqual((told["stage"], told["asleep"]["code"], len(tried)), ("waits", "board.has_draft", 1))
        self.board.refresh()
        self.assertEqual(len(tried), 1)         # not at every look
        self.board.sender.write = good
        self.board.leads.later = {k: (0, *x[1:]) for k, x in self.board.leads.later.items()}
        self.board.refresh()
        self.assertIn("Полита.", self.woken()[0])
        self.assertEqual((self.shown()["asleep"], len(self.woken())), (None, 1))

    def test_a_letter_left_in_the_line(self):
        """The same words go on from there: a new letter would find somebody's draft."""
        self.led(1)
        self.turn()
        tried = []

        def left(given):
            tried.append(given["text"])
            raise texts.Refusal("board.left_typed" if len(tried) == 1 else "board.has_draft")
        good, self.board.sender.write, self.board.sender.came = self.board.sender.write, left, lambda session, text, *_: False
        self.answered(1, "Полита.")
        for n in range(3):
            if n == 2:
                self.board.sender.write = good
            self.board.leads.later = {k: (0, *x[1:]) for k, x in self.board.leads.later.items()}
            self.board.refresh()
        self.assertEqual((len(tried), self.woken(), self.shown()["asleep"], self.board.leads.all[0]["letter"]), (3, [tried[0]], None, None))
        self.assertEqual(len(set(tried)), 1)

    def test_nobody_knows_whether_a_letter_has_come(self):
        self.led(1)
        self.turn()
        good, self.board.sender.write = self.board.sender.write, lambda given: {"state": "unknown"}
        asked = self.board.leads.all[0]["chat"]["asked"]
        self.answered(1, "Полита.")
        self.board.sender.write, self.board.sender.came = good, lambda session, text, *_: False
        self.board.refresh()
        self.assertEqual((self.shown()["stage"], self.woken()), ("works", []))       # it may still come
        self.board.leads.all[0]["chat"]["asked"] = self.board.leads.all[0]["letter"]["asked"] = time.time() - 300
        self.board.refresh()
        self.assertEqual(self.board.leads.all[0]["chat"]["asked"], asked)
        self.board.refresh()
        self.assertIn("Полита.", self.woken()[0])

    def test_who_was_stopped_is_not_woken(self):
        self.led()
        self.turn()
        self.board.sender.kill = lambda process: setattr(process, "over", 1)
        self.board.leads.press({"id": self.shown()["id"], "what": "stop"})
        for _ in range(3):
            self.board.refresh()
        told = self.shown()
        self.assertEqual((self.woken(), told["stage"], [j["state"] for j in told["jobs"]]), ([], "stopped", ["stopped"] * 2))
        self.assertEqual({c["session"] for c in self.board.data["cards"] if c.get("kept")}, {CODEX.format(0)})       # the night does not wake it either
        # The person stops one of the helpers: that is news.
        self.board.leads.all[0]["chat"]["halted"] = None
        self.board.refresh()
        self.assertIn("помощник остановлен", self.woken()[0])

    def test_a_limit_is_not_knocked_at(self):
        self.led(1)
        self.board.leads.all[0]["chat"].update(asked=time.time(), was=0)
        self.codex_id, self.now = lambda _: CODEX.format(0), time.time() + 1
        self.codex(0, (0.01, "user", "делай"), (0, "error", {"codex_error_info": "usage_limit_exceeded"}), entry="codex_exec", source="exec", cwd=self.given["folder"])
        self.processes[0].over = 0
        self.answered(1, "Полита.")
        for _ in range(3):
            self.board.refresh()
        self.assertEqual((self.woken(), self.shown()["stage"], self.shown()["text"]), ([], "stopped", texts.say("board.codex_limit")))

    # The person says something at any moment

    def say(self, text, n=0, key=None, **more):
        """As the real sender does it: a chat whose program is still there refuses."""
        write = self.board.sender.write

        def real(given):
            if self.board.sender.answers(given["session"]):
                raise texts.Refusal("board.still_answers")
            return write(given)
        with unittest.mock.patch.object(self.board.sender, "write", real):
            return self.board.leads.reply({"session": CODEX.format(n), "text": text, "key": key or f"press-{uuid.uuid4().hex}", **more})["state"]

    def letters(self, n=0):
        self.board.show_leads()
        return [(w["text"], w["state"]) for w in next(c for c in self.board.data["cards"] if c.get("session") == CODEX.format(n)).get("letters", [])]

    def heard(self, n=0):
        return [r["text"] for r in self.replies if r["session"] == CODEX.format(n)]

    def anew(self):
        self.board.leads = leading.Leads(self.board, self.home)
        self.board.leads.port, self.board.leads.begin = 8770, lambda job: job()
        self.board.refresh()

    def begun_log(self, n=0):
        """The chat is in the middle of its turn, and the board sees it."""
        self.codex_id, self.now = lambda _: CODEX.format(n), time.time()
        self.codex(n, (0.01, "user", "делай"), entry="codex_exec", source="exec", cwd=self.given["folder"])
        self.board.refresh()

    def test_a_word_to_an_architect_that_waits_goes_at_once(self):
        self.led(1)
        self.turn()
        self.assertEqual((self.say("Поливай из бочки"), self.heard()), ("came", ["Поливай из бочки"]))
        self.assertNotIn("words", self.board.leads.all[0])

    def test_a_word_in_the_middle_of_a_turn(self):
        self.led(1)
        self.begun_log()
        for _ in range(2):          # the same press twice
            self.assertEqual(self.say("Поливай из бочки", key="press-word-1"), "waits")
        self.assertEqual((self.heard(), self.letters(), self.shown()["letters"]), ([], [("Поливай из бочки", "waits")], 1))
        self.assertEqual(next(c for c in self.board.data["cards"] if c["session"] == CODEX.format(0))["reply"], {"how": "later"})
        self.anew()
        self.assertEqual((self.heard(), self.letters()), ([], [("Поливай из бочки", "waits")]))
        self.assertEqual(self.say("И розы тоже"), "waits")
        self.turn()
        self.assertEqual(self.heard(), ["Поливай из бочки\n\nИ розы тоже"])
        self.assertEqual([state for _, state in self.letters()], ["read"] * 2)
        self.assertEqual(self.say("Поливай из бочки", key="press-word-1"), "came")          # pressed once more after a new start
        self.anew()
        self.turn()
        self.assertEqual(len([h for h in self.heard() if "бочки" in h]), 1)

    def test_a_word_to_a_chat_that_has_no_log_yet(self):
        self.lead()
        self.assertEqual(self.board.leads.reply({"session": CODEX.format(0), "text": "Из бочки", "key": "press-word-1"}), {"state": "waits"})

    def test_a_word_goes_with_the_news(self):
        self.led(1)
        self.say("Поливай из бочки")
        self.answered(1, "Полита.")
        self.assertEqual(self.heard(), [])
        self.turn()
        self.assertEqual(len(self.heard()), 1)
        self.assertLess(self.heard()[0].index("Полита."), self.heard()[0].index(texts.say("board.lead_words", text="Поливай из бочки")))

    def test_finish_hands_the_word_over(self):
        self.led(1)
        self.answered(1, "Полита.")
        self.ask("accept", job="1", checked="мокро")
        self.say("Ещё розы")
        call = lambda key: self.board.leads.call({"token": self.board.leads.all[0]["token"], "tool": "finish", "given": {"summary": "Всё"}, "key": key})
        for _ in range(2):          # its answer was lost, and the program of the architect has asked again
            with self.assertRaises(texts.Refusal) as said:
                call("call-finish-1")
            self.assertEqual((said.exception.key, "Ещё розы" in str(said.exception)), ("board.lead_unread", True))
        self.assertIsNone(self.board.leads.all[0]["over"])
        call("call-finish-2")
        self.turn()
        self.assertEqual((self.shown()["stage"], self.heard()), ("done", []))

    def test_a_word_after_the_end(self):
        """The program is still there for a moment after finish."""
        self.led(1)
        self.answered(1, "Полита.")
        self.ask("accept", job="1", checked="мокро")
        self.ask("finish", summary="Всё")
        self.assertEqual(self.say("Спасибо, а розы?"), "waits")
        self.turn()
        self.assertEqual(self.heard(), ["Спасибо, а розы?"])

    def test_a_word_is_taken_back(self):
        self.led(1)
        self.begun_log()
        self.say("Поливай из бочки", key="press-word-1")
        self.board.leads.unsend({"key": "press-word-1"})
        self.assertEqual(self.letters(), [])
        self.say("Поливай из лейки", key="press-word-2")
        self.turn()
        self.assertEqual(self.heard(), ["Поливай из лейки"])
        for key in ("press-word-1", "press-word-2"):
            self.refused("board.letter_gone", self.board.leads.unsend, {"key": key})

    def test_a_word_to_a_helper(self):
        """Its turn is over, but it is not done: the word comes first, and the architect hears only what was answered to it."""
        self.led(1)
        self.turn()
        self.begun_log(1)
        self.assertEqual((self.say("Из бочки", 1), self.letters(1)), ("waits", [("Из бочки", "waits")]))
        self.answered(1, "Полита из шланга.")
        self.assertEqual((self.heard(1), self.heard(), self.shown()["jobs"][0]["state"]), (["Из бочки"], [], "works"))
        self.answered(1, "Полита из бочки.")
        self.assertEqual((len(self.heard(1)), len(self.woken())), (1, 1))
        self.assertIn("из бочки", self.woken()[0])

    def test_a_word_to_a_helper_whose_job_goes_to_another(self):
        self.led(1)
        self.begun_log(1)
        self.say("Из бочки", 1)
        self.board.sender.kill = lambda process: setattr(process, "over", 1)
        self.ask("stop_chat", job="1")
        self.board.refresh()
        self.assertEqual((self.heard(1), self.letters(1)), ([], [("Из бочки", "rests")]))        # the person or the architect has stopped it: it is not woken
        self.assertIn("Из бочки", self.ask("start_chat", job="1", helper="1", task="Полей")["the_person_wrote"])
        self.assertIn(texts.say("board.lead_words", text="Из бочки"), self.begun[-1][1])
        self.assertEqual(self.board.leads.unread(self.board.leads.all[0], {"session": CODEX.format(1)}), [])

    def test_words_to_a_stopped_chat_go_with_the_next_one(self):
        self.led(1)
        self.begun_log()
        self.say("Из бочки")
        self.board.sender.kill = lambda process: setattr(process, "over", 1)
        self.board.stop(CODEX.format(0))
        self.board.refresh()
        self.assertEqual((self.heard(), self.letters()), ([], [("Из бочки", "rests")]))
        self.say("Продолжай")
        self.board.refresh()
        self.assertEqual(self.heard(), ["Из бочки\n\nПродолжай"])

    def test_another_architect_reads_the_word(self):
        self.led(1)
        self.begun_log()
        self.say("Из бочки")
        self.board.sender.kill = lambda process: setattr(process, "over", 1)
        self.board.leads.press({"id": self.shown()["id"], "what": "stop"})
        self.board.refresh()
        self.lead(key="press-0002", lead={"again": self.shown()["id"]})
        self.assertIn(texts.say("board.lead_words", text="Из бочки"), self.begun[-1][1])
        self.assertTrue(all(w["read"] for w in self.board.leads.all[0]["words"]))

    def closed_while_sent(self, came):
        self.led(1)
        self.begun_log()
        self.say("Из бочки")
        self.board.sender.reply, reply = lambda given: self.replies.append(given) or sys.exit(), self.board.sender.reply        # it dies just after the message has gone
        with self.assertRaises(SystemExit):
            self.turn()
        self.board.sender.reply, self.board.sender.came = reply, lambda *_: came
        self.refused("board.letter_gone", self.board.leads.unsend, {"key": self.board.leads.all[0]["words"][0]["id"]})
        self.anew()
        self.board.refresh()
        self.assertEqual(self.letters()[0][1], "read")
        return self.heard().count("Из бочки")

    def test_the_board_was_closed_and_the_word_has_come(self):
        self.assertEqual(self.closed_while_sent(True), 1)

    def test_the_board_was_closed_and_the_word_has_not_come(self):
        self.assertEqual(self.closed_while_sent(False), 2)

    def test_the_same_words_said_earlier_are_not_this_letter(self):
        self.led(1)
        self.begun_log()
        came = lambda text, since=0: self.board.sender.came(CODEX.format(0), text, (), since)
        self.assertEqual((came("делай"), came("делай", self.board.sender.size(CODEX.format(0))), came("поливай")), (True, False, False))

    def test_a_limit_keeps_the_word(self):
        self.led(1)
        self.say("Из бочки")
        self.board.leads.all[0]["chat"].update(asked=time.time(), was=0)
        self.codex_id, self.now = lambda _: CODEX.format(0), time.time() + 1
        self.codex(0, (0.01, "user", "делай"), (0, "error", {"codex_error_info": "usage_limit_exceeded"}), entry="codex_exec", source="exec", cwd=self.given["folder"])
        self.processes[0].over = 0
        for _ in range(2):
            self.board.refresh()
        self.assertEqual((self.heard(), self.letters()), ([], [("Из бочки", "rests")]))

    def test_a_word_that_is_not_taken(self):
        self.led(1)
        self.begun_log(1)
        self.turn()
        self.say("Из бочки", 1)
        with unittest.mock.patch.object(self.board.sender, "write", side_effect=texts.Refusal("board.already_open")):
            self.answered(1, "Полита.")
            self.board.show_leads()
            told = next(c for c in self.board.data["cards"] if c["session"] == CODEX.format(1))["letters"][0]
        self.assertEqual((told["state"], told["why"]["code"]), ("waits", "board.already_open"))
        self.board.leads.later = {k: (0, *x[1:]) for k, x in self.board.leads.later.items()}
        self.board.refresh()
        self.assertEqual(self.heard(1), ["Из бочки"])

    def test_files_and_limits_of_words(self):
        self.led(1)
        body = io.BytesIO(b"text")
        file = self.board.sender.files.put("a.txt", body.read, 4)
        self.board.run = lambda args, **o: subprocess.CompletedProcess(args, 0, b"", b"")
        self.assertEqual(self.say("", files=[file]), "waits")
        self.assertIn(file, self.board.leads.held())
        self.refused("board.long_reply", self.say, "я" * (leading.SAID + 1))
        self.assertRaises(ValueError, self.say, "  ")
        self.say("я" * leading.SAID)
        self.turn()
        self.assertEqual((self.replies[-1]["files"], len(self.heard()[-1])), ([file], leading.SAID))
        self.assertEqual(self.board.leads.held(), set())

    def test_other_chats_are_written_to_as_before(self):
        self.led(1)
        with unittest.mock.patch.object(self.board.sender, "reply", side_effect=texts.Refusal("board.still_answers")):
            self.refused("board.still_answers", self.board.leads.reply, {"session": "other", "text": "а", "key": "press-other"})

    def test_a_helper_that_stands_at_a_permission(self):
        """After a minute it is stuck, and the architect hears why; the person is not called."""
        self.board.wait = lambda *a: self.full
        self.lead()
        self.ask("plan", jobs=["Полить"])
        self.ask("start_chat", job="1", helper="2", task="Полей")
        self.turn()
        chat = self.board.leads.all[0]["jobs"][0]["chat"]
        state = lambda: self.board.leads.look(chat, self.board.data["cards"])
        for waits, ago, how in (("permission prompt", 10, "works"), ("permission prompt", 90, "stuck"), ("dialog open", 90, "stuck")):
            chat["asked"] = time.time() - ago
            self.board.lives[self.full] = {"status": "waiting", "waits": waits, "at": time.time() - ago, "job": "1", "folder": self.home}
            self.assertEqual(state()[0], how)
        self.assertEqual(state()[1], texts.say("board.lead_permission"))
        self.board.leads.step(self.board.data["cards"], time.time())
        self.assertIn(texts.say("board.lead_permission"), self.woken()[-1])
        # The architect itself stands so: that is for the person.
        lead = {**self.board.leads.all[0], "chat": {**chat}, "jobs": []}
        self.assertEqual(self.board.leads.stage(lead, self.board.data["cards"]), ("stopped", texts.say("board.permission")))
        self.board.lives[self.full]["waits"] = "input needed"
        self.assertEqual(self.board.permission(self.full), 0)

    def test_an_architect_of_an_earlier_version(self):
        self.led(1)
        lead = self.board.leads.all[0]
        del lead["wakes"]
        self.board.leads.serve(9000)
        with unittest.mock.patch.object(architect, "open", open, create=True):
            self.assertIn("wait", next(t for t in architect.tools(self.board.leads.paper(lead)) if t["name"] == "read_chat")["inputSchema"]["properties"])
        with unittest.mock.patch.object(leading.time, "sleep", side_effect=lambda _: self.answered(1, "Полита.")):
            self.assertEqual(self.ask("read_chat", job="1", wait=45)["words"], "Полита.")
        self.turn()
        self.assertEqual((self.woken(), self.shown()["stage"]), ([], "stopped"))
        lead["wakes"] = True
        self.board.leads.serve(9000)
        self.assertNotIn("wait", next(t for t in architect.tools(self.board.leads.paper(lead)) if t["name"] == "read_chat")["inputSchema"]["properties"])

    def test_an_earlier_chat_of_a_job(self):
        self.led(1)
        killed = []
        self.board.sender.kill = lambda process: killed.append(process) or setattr(process, "over", 1)
        self.answered(1, "Чем поливать?")
        self.processes[1].over = None           # it has asked, and its program is still there
        with unittest.mock.patch.object(leading.Leads, "look", lambda leads, chat, cards: ("asks", "Чем поливать?") if chat["session"] == CODEX.format(1) and not chat.get("halted") else ("works", "")):
            self.ask("start_chat", job="1", helper="1", task="Полей из лейки")
        self.assertEqual(killed, [self.processes[1]])
        again = self.board.leads = leading.Leads(self.board, self.home)
        self.assertEqual((again.all[0]["jobs"][0]["chat"]["session"], [c["session"] for c in again.all[0]["jobs"][0]["past"]]), (CODEX.format(2), [CODEX.format(1)]))
        self.assertIn(CODEX.format(1), again.hired)
        self.board.refresh()
        card = next(c for c in self.board.data["cards"] if c["session"] == CODEX.format(1))
        self.assertEqual((card["aside"], card["title"], [w for w in self.board.state()["waits"] if w["title"] == card["title"]]), (True, "Грядка 1", []))
        # It has come to life again: "stop all" is about it too.
        self.processes[1].over = None
        again.all[0]["jobs"][0]["past"][0]["halted"] = None
        self.board.sender.running[CODEX.format(1)] = self.processes[1]
        again.press({"id": again.all[0]["id"], "what": "stop"})
        self.assertEqual(killed.count(self.processes[1]), 2)

    def test_chats_of_a_closed_work_stay_away(self):
        self.led()
        for n in (1, 2):
            self.answered(n, "Полита?")
            self.ask("accept", job=str(n), checked="мокро")
        self.ask("finish", summary="Полито")
        self.turn("Всё.")
        with unittest.mock.patch.object(leading.time, "time", lambda at=time.time() + 5: at):        # the made-up logs are a second ahead
            self.board.leads.press({"id": self.shown()["id"], "what": "close"})
        for _ in range(2):
            self.board.refresh()
            self.assertEqual((self.board.data["leads"], {c["session"]: c.get("aside") for c in self.board.data["cards"] if c["session"] in self.board.leads.away}), ([], {CODEX.format(0): None, CODEX.format(1): True, CODEX.format(2): True}))
            self.board.leads = leading.Leads(self.board, self.home)
        # The person goes on with one of them.
        self.board.leads.away[CODEX.format(1)][0] -= 100
        self.board.refresh()
        self.assertEqual({c["session"] for c in self.board.data["cards"] if not c.get("aside") and c["session"] in self.board.leads.away}, {CODEX.format(0), CODEX.format(1)})

    def in_columns(self):
        """What the page shows in the columns: {chat: (column, whether it is signed as an architect)}."""
        self.board.refresh()
        led = {s for x in self.board.data["leads"] for s in (x["session"], *(j["session"] for j in x["jobs"]))}
        return {c["session"]: (c["col"], c["architect"]) for c in self.board.data["cards"] if not c.get("aside") and c["session"] not in {*led, "seen-garden"}}

    def test_an_architect_is_signed_and_stays_when_its_work_is_closed(self):
        session = self.led(1)
        self.answered(1, "Полита.")
        self.assertFalse(next(c for c in self.board.data["cards"] if c["session"] == CODEX.format(1))["architect"])
        self.ask("accept", job="1", checked="мокро")
        self.ask("finish", summary="Полито")
        self.turn("Полито. Посеять ли укроп?")           # the person has read it and pressed "Done" all the same
        with unittest.mock.patch.object(leading.time, "time", lambda at=time.time() + 5: at):
            self.board.leads.press({"id": self.shown()["id"], "what": "close"})
        for _ in range(2):
            self.assertEqual(self.in_columns(), {session: ("ok", True)})
            self.assertFalse([c for c in self.board.data["cards"] if c.get("lost")])
            self.board.leads = leading.Leads(self.board, self.home)

    def test_a_work_closed_days_later_leaves_the_chat_for_a_day(self):
        session = self.lead()
        self.ask("finish", summary="Полито")
        self.turn("Полито.")
        self.board.leads.all[0]["over"]["at"] = 0
        with unittest.mock.patch.object(leading.time, "time", lambda at=time.time() + 2 * board.DAY: at):
            self.board.refresh()
            self.assertFalse([c for c in self.board.data["cards"] if c["session"] == session])
            self.board.leads.press({"id": self.board.data["leads"][0]["id"], "what": "close"})
            self.assertEqual(self.in_columns(), {session: ("ok", True)})

    def test_an_architect_of_a_work_closed_in_an_earlier_version(self):
        """1.26.0 and 1.26.1 forgot the chats of a closed work. An architect is known by the words its task began with, and they must stay the same."""
        old = ("Ты архитектор: доведи дела ниже до конца, но сам их не делай. Дела делают другие чаты", "Разбери задачу ниже на дела, но ничего не делай и файлы не меняй. Инструменты даёт Очанка (eyebright).",
               "You are the architect: bring the tasks below to the end, but do not do them yourself. Other chats do them", "Split the task below into smaller ones, but do none of them and change no files. Eyebright gives you the tools")
        for n, rules in enumerate(old):
            self.codex(n, (5, "user", rules + "\n1. Посмотри проект.\n\nПолей сад"), (4, "end", "Полито."), entry="codex_exec", source="exec")
        self.codex(5, (5, "user", "Полей помидоры. Ты архитектор: доведи дела ниже до конца"), (4, "end", "Полил."), entry="codex_exec", source="exec")          # its helper
        self.codex(6, (5, "user", old[0]), (4, "end", "Посмотрел."), source={"subagent": {"thread_spawn": {"parent_thread_id": self.codex_id(0)}}})        # it began with a copy of the talk
        claude, person = "lead", "own"
        self.chat(claude, (5, "user", old[0] + "\n\nПолей сад"), (4, "assistant", "Полито."))
        self.chat(person, (5, "user", "Полей сад"), (4, "assistant", "Полито."))
        self.assertEqual(self.in_columns(), {**{self.codex_id(n): ("ok", True) for n in range(4)}, claude: ("ok", True), person: ("ok", False)})

    def test_the_page_signs_an_architect(self):
        page = (test_board.ROOT / "board" / "page.html").read_text(encoding="utf-8")
        for name in ("card", "head"):
            body = page[page.index(f"function {name}(c"):]
            self.assertIn("led_by_it(c)", body[:body.index("\nfunction ")])
        self.assertNotIn("led.has(", page)          # the chats of an open work stand in the columns too, and the counters know them

    def test_the_chats_of_a_closed_work_are_still_listed(self):
        """While the work is open the page takes them from its block."""
        session = self.led(2)
        self.answered(1, "Полита.")
        self.ask("accept", job="1", checked="мокро")
        self.answered(2, "Нет воды.")
        self.ask("finish", summary="Полито", outcomes=[{"job": "2", "outcome": "not_done", "text": "Нет воды"}])
        self.turn("Полито.")
        self.assertFalse([c for c in self.board.data["cards"] if c.get("kids") or c.get("lead")])
        with unittest.mock.patch.object(leading.time, "time", lambda at=time.time() + 5: at):
            self.board.leads.press({"id": self.shown()["id"], "what": "close"})
        for _ in range(2):
            self.board.refresh()
            cards = {c["session"]: c for c in self.board.data["cards"]}
            self.assertEqual([(j["title"], j["state"], j["session"]) for j in cards[session]["kids"]["jobs"]], [("Грядка 1", "ok", CODEX.format(1)), ("Грядка 2", "undone", CODEX.format(2))])
            self.assertEqual((cards[CODEX.format(1)]["lead"], cards[CODEX.format(1)]["aside"], cards[session].get("aside")), ({"session": session, "title": "Полей сад"}, True, None))
            self.board.leads = leading.Leads(self.board, self.home)

    def ended(self):
        """Four jobs: one accepted, two wait for the person, one is not done."""
        board.mark.write(self.board.marks, {"id": "k7m2p", "col": "later", "at": self.now, "title": "Стерео по проводу", "cwd": self.given["folder"], "project": "garden"})
        self.board.refresh()
        self.led(4)
        for n in range(1, 5):
            self.answered(n, f"Полита {n}.")
        self.board.leads.all[0]["marks"] = ["k7m2p"]
        self.ask("accept", job="1", checked="мокро")
        self.ask("finish", summary="Остался k7m2p и слово where1", outcomes=[
            {"job": "2", "outcome": "by_hand", "text": "30 минут стерео", "marks": ["k7m2p"]}, {"job": "3", "outcome": "by_hand", "text": "Понюхать"}, {"job": "4", "outcome": "not_done", "text": "Нет воды"}])
        return self.board.leads.all[0]

    def states(self):
        return [(j["state"], j["said"]) for j in self.shown()["jobs"]]

    def test_a_finished_architect_is_written_to(self):
        """It is seen to work again, its result stays, and it is over again when it only answers."""
        self.led(1)
        self.answered(1, "Полита.")
        self.ask("accept", job="1", checked="мокро")
        self.ask("finish", summary="Полито", goal="Полив")
        self.answered(0, "Всё.")
        look = lambda: [self.shown()[k] for k in ("stage", "again", "before", "text", "title")]
        self.board.leads.all[0]["over"]["at"] = time.time() + 2
        done = ["done", False, "", "Полито", "Полив"]
        self.assertEqual(look(), done)
        self.board.leads.all[0]["over"]["at"] = time.time() - 60
        self.begun_log()
        self.processes[0].over = None
        self.assertEqual(look(), ["works", True, "Полито", "", "Полив"])
        self.refused("board.lead_works", self.board.leads.press, {"id": self.shown()["id"], "what": "close"})
        self.answered(0, "Грядка одна.")
        self.assertEqual(look(), done)
        self.ask("plan", jobs=["Перец"])
        self.ask("start_chat", job="2", helper="1", task="Полей перец")
        self.assertEqual((look()[1:3], self.board.leads.all[0]["over"]), ([False, "Полито"], None))         # there is new work
        self.answered(2, "Полит.")
        self.ask("accept", job="2", checked="мокро")
        self.ask("finish", summary="Полит и перец")
        self.assertIsNone(self.board.leads.all[0]["before"])

    def test_the_job_that_is_checked(self):
        self.led(2)
        for n in (1, 2):
            self.answered(n, "Полита.")
        self.processes[0].over = None           # the architect is in its turn
        jobs = lambda: [(j["state"], bool(j["checks"])) for j in self.shown()["jobs"]]
        self.assertEqual(jobs(), [("done", False), ("done", False)])
        self.ask("read_chat", job="2")
        self.assertEqual(jobs(), [("done", False), ("done", True)])
        self.ask("accept", job="2", checked="мокро")
        self.assertEqual(jobs(), [("done", False), ("ok", False)])

    def test_every_job_needs_an_outcome(self):
        self.led(3)
        for n in (1, 2, 3):
            self.answered(n, "Полита.")
        self.ask("accept", job="1", checked="мокро")
        hand = {"job": "2", "outcome": "by_hand", "text": "Понюхать"}
        for wrong in ([], [hand], [hand, {"job": "3", "outcome": "by_hand", "text": " "}], [hand, {"job": "3", "outcome": "ok", "text": "x"}]):
            with self.assertRaises(texts.Refusal) as said:
                self.ask("finish", summary="Всё", not_done="Прочее потом", outcomes=wrong)
            self.assertEqual((said.exception.key, "3 «Грядка 3»" in str(said.exception), "2 «Грядка 2»" in str(said.exception), "Грядка 1" in str(said.exception)), ("board.lead_left", True, not wrong, False))
        self.refused("board.lead_taken", self.ask, "finish", summary="Всё", outcomes=[{"job": "1", "outcome": "by_hand", "text": "x"}])
        self.refused("board.lead_job", self.ask, "finish", summary="Всё", outcomes=[{"job": "9", "outcome": "by_hand", "text": "x"}])
        self.assertRaises(ValueError, self.ask, "finish", summary="Всё", outcomes="{}")
        self.assertIsNone(self.board.leads.all[0]["over"])
        self.assertEqual(self.states()[1], ("done", ""))
        self.ask("finish", summary="Всё", outcomes=json.dumps([hand, {"job": "3", "outcome": "not_done", "text": "Нет воды"}]))      # as a program begun before an update may send it
        self.assertEqual(self.states(), [("ok", "мокро"), ("hand", "Понюхать"), ("undone", "Нет воды")])

    def test_outcomes_outlive_a_new_start(self):
        self.ended()
        states = [("ok", "мокро"), ("hand", "30 минут стерео"), ("hand", "Понюхать"), ("undone", "Нет воды")]
        self.assertEqual(self.states(), states)
        self.board.leads = leading.Leads(self.board, self.home)
        told = self.shown()
        self.assertEqual((self.states(), told["stage"], told["marks"]), (states, "done", {"k7m2p": {"title": "Стерео по проводу", "job": "2", "link": None}}))
        self.assertEqual([(j["state"], j["about"]) for j in self.ask("state")["jobs"]][1:], [("waits for the person to check", "30 минут стерео"), ("waits for the person to check", "Понюхать"), ("not done", "Нет воды")])

    def test_the_person_says_that_a_job_works(self):
        lead = self.ended()
        press = lambda **given: self.board.leads.press({"id": lead["id"], **given})
        press(what="works", job="2")
        job = self.shown()["jobs"][1]
        self.assertEqual((job["state"], job["yours"], job["said"], self.board.items["k7m2p"]["col"]), ("ok", True, "30 минут стерео", "ok"))
        self.assertEqual(self.shown()["stage"], "done")
        for wrong in ("1", "2", "4"):
            self.refused("board.lead_not_asked", press, what="works", job=wrong)
        # The rest is not closed in silence.
        with unittest.mock.patch.object(leading.time, "time", lambda at=time.time() + 5: at):
            self.refused("board.lead_unchecked", press, what="close")
            press(what="close", sure=True)
        self.assertEqual(self.board.leads.all, [])

    def test_one_job_goes_back(self):
        lead = self.ended()
        self.processes[0].over = 0
        press = lambda **given: self.board.leads.press({"id": lead["id"], "what": "bug", "key": "press-bug-2", **given})
        self.refused("board.no_bug", press, job="2", text=" ")
        self.refused("board.lead_not_asked", press, job="4", text="Сухо")
        with unittest.mock.patch.object(self.board.sender, "write", side_effect=texts.Refusal("board.has_draft")):
            self.refused("board.has_draft", press, job="2", text="Трещит")
        self.assertEqual((self.states()[1][0], bool(lead["over"])), ("hand", True))         # nothing was sent, nothing has changed
        press(job="2", text="Трещит")
        self.assertEqual((self.replies[-1]["session"], self.replies[-1]["text"]), (CODEX.format(0), texts.say("board.lead_job_bug", job="2", title="Грядка 2", text="Трещит")))
        self.assertEqual((self.shown()["stage"], self.states()), ("works", [("ok", "мокро"), ("bug", "Трещит"), ("hand", "Понюхать"), ("undone", "Нет воды")]))
        self.assertEqual(self.board.leads.news(lead, self.board.data["cards"]), [])
        self.ask("tell_chat", job="2", text="Убери треск", why="трещит")
        self.assertEqual(self.states()[1:3], [("back", "трещит"), ("hand", "Понюхать")])
        self.answered(2, "Тихо.")
        self.ask("accept", job="2", checked="тихо")
        self.refused("board.lead_left", self.ask, "finish", summary="Всё")
        self.ask("finish", summary="Всё", outcomes=[{"job": "3", "outcome": "by_hand", "text": "Понюхать"}, {"job": "4", "outcome": "not_done", "text": "Нет воды"}])
        self.assertEqual([s for s, _ in self.states()], ["ok", "ok", "hand", "undone"])

    def test_a_work_finished_before_outcomes(self):
        lead = self.ended()
        for job in lead["jobs"]:
            for key in ("end", "bug", "yours", "marks"):
                job.pop(key, None)
        lead["over"]["text"] = "Готово.\nОстальное ждёт телефона"
        self.board.leads.keep()
        self.board.leads = leading.Leads(self.board, self.home)
        self.assertEqual((self.states(), self.shown()["text"]), ([("ok", "мокро"), *[("left", "")] * 3], "Готово.\nОстальное ждёт телефона"))
        with unittest.mock.patch.object(leading.time, "time", lambda at=time.time() + 5: at):
            self.board.leads.press({"id": lead["id"], "what": "close"})

    @unittest.skipUnless(shutil.which("node"), "node runs the script of the page")
    def test_the_page_names_outcomes(self):
        folder = test_board.ROOT / "board"
        script = f"const LANG='ru',TEXTS={json.dumps(texts.WORDS)};" + next(x for x in (folder / "page.html").read_text(encoding="utf-8").splitlines() if x.startswith("const tr=")) + "\n" + (folder / "architects.js").read_text(encoding="utf-8") + """
const A=ARCHITECTS({},{tr,LOC:'ru',long:()=>'',aim:()=>null,el:(t,c,x)=>({x,setAttribute(){}})},{}),{JOB,job_says,lead_sum,named}=A.words;A.hear({left:[{id:'rnp4g'}],now:0});
const J=(...s)=>s.map(state=>({state,said:'x'})),said=(t,own)=>{const out=[];named({append:(...a)=>out.push(...a.map(x=>x.x?'<'+x.x+'>':x))},t,{id:'l',jobs:[{id:'2'}],marks:{k7m2p:{title:'Стерео',job:'2'},rnp4g:{title:'Провод',job:null},z5fhx:{title:'Закрыто',job:null}}},own);return out.join('')};
console.log(JSON.stringify([lead_sum(J('ok','works','wait')),lead_sum(J('ok','ok','ok','ok','hand','hand')),lead_sum(J('ok','hand','undone','left','works')),said('Дело [k7m2p], (k7m2p) и where, a/k7m2p.'),said('k7m2p','2'),said('rnp4g z5fhx'),said('rnp4g','2'),
J('wait','works','back','done','asks','stuck','stopped','ok','hand','undone','left','bug').every(j=>JOB[j.state]&&job_says(j))]))"""
        done = subprocess.run([shutil.which("node"), "-"], input=script.encode(), capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        self.assertEqual(json.loads(done.stdout.decode()), ["сделано 1 из 3", "готово 4, ждут вас 2", "готово 1, ждёт вас 1, не сделано 1, не принято 1, ещё в работе 1",
                                                            "Дело <«Стерео»>, (<«Стерео»>) и where, a/k7m2p.", "«Стерео»", "<«Провод»> «Закрыто»", "<«Провод»>", True])

    @unittest.skipUnless(shutil.which("node"), "node runs the script of the page")
    def test_the_page_keeps_the_words_that_wait(self):
        """The service knows them: they are there after a reload, a refused one stays beside them, and one taken back in another window goes away."""
        source = (test_board.ROOT / "board" / "page.html").read_text(encoding="utf-8")
        script = "let D={now:100},drawn=0;const mail={a:[{key:'r',state:'refused',at:50,files:[]},{key:'w',state:'waits',at:60,files:['f']},{key:'gone',state:'waits',at:60,files:[]},{key:'new',state:'waits',at:101,files:[]}]},key=c=>c.k,api={},draw=()=>drawn++;" \
            + source[source.index(" const KEPT=["):source.index(" async function unsend(")] + """
const c={k:'a',session:'s',letters:[{key:'w',text:'x',files:1,at:70,state:'read'},{key:'o',text:'other window',files:0,at:80,state:'waits'}]};sync(c);sync(c);
console.log(JSON.stringify([mail.a.map(m=>[m.key,m.state,m.files.length]),drawn,mail.a[3].text]))"""
        done = subprocess.run([shutil.which("node"), "-"], input=script.encode(), capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        self.assertEqual(json.loads(done.stdout.decode()), [[["r", "refused", 0], ["new", "waits", 0], ["w", "read", 1], ["o", "waits", 0]], 1, "other window"])

    def test_marks_are_closed_by_accept(self):
        board.mark.write(self.board.marks, {"id": "k7m2p", "col": "later", "at": self.now, "title": "Полить", "cwd": self.given["folder"], "project": "garden"})
        self.board.refresh()
        self.lead(marks=["k7m2p"])
        self.ask("plan", jobs=["Полить"])
        self.ask("accept", job="1", checked="мокро", marks=["k7m2p", "other"])
        self.assertEqual((self.board.items["k7m2p"]["col"], self.board.items["k7m2p"]["note"]), ("ok", "мокро"))

    def test_left_tasks_outlive_done_and_the_architect(self):
        session = self.lead(may=(), lead={"split": True})
        self.ask("leave", title="Полить помидоры", note="Лейка в сарае")
        later = self.board.leads.all[0]["put"][0]
        board.mark.write(self.board.marks, {"id": "h4nd2", "col": "hand", "at": self.now, "title": "Посмотреть на перец", "cwd": self.given["folder"], "project": "garden", "session": session})
        self.ask("finish", summary="Два дела")
        self.answered(0, "Разобрал на дела.")
        card = lambda: next(c for c in self.board.data["cards"] if c["session"] == session)
        self.assertEqual(sorted(n["id"] for n in card()["notes"]), sorted([later, "h4nd2"]))
        for _ in range(2):
            self.assertTrue(self.board.move(card()["id"], "ok"))
        with unittest.mock.patch.object(leading.time, "time", lambda at=time.time() + 5: at):
            self.board.leads.press({"id": self.shown()["id"], "what": "close"})
        self.board.refresh()
        self.assertEqual({k: x["col"] for k, x in board.mark.read(self.board.marks).items() if k in (later, "h4nd2")}, {later: "later", "h4nd2": "hand"})
        self.assertEqual(sorted(x["id"] for x in self.board.data["left"]), sorted([later, "h4nd2"]))

    def test_only_split(self):
        session = self.lead(may=(), lead={"split": True})
        self.assertTrue(self.begun[0][1].startswith(texts.say("board.lead_split_rules")))
        self.refused("board.lead_split", self.ask, "plan", jobs=["Полить"])
        self.refused("board.lead_job", self.ask, "start_chat", job="1", helper="1", task="x")
        self.assertEqual(self.ask("leave", title="Полить помидоры", note="Лейка в сарае")["put"], 1)
        self.assertEqual(self.ask("leave", title="Полить помидоры", note="Лейка у бочки")["put"], 1)        # said twice, it is one
        self.assertEqual(self.ask("leave", title="Купить лейку")["put"], 2)
        left = {x["title"]: x for x in self.board.items.values() if x.get("col") == "later"}
        self.assertEqual({t: (x["note"], x["project"], x["session"]) for t, x in left.items()}, {"Полить помидоры": ("Лейка у бочки", "garden", session), "Купить лейку": ("", "garden", session)})
        self.assertEqual(self.ask("state")["left_for_later"], ["Полить помидоры", "Купить лейку"])
        self.ask("finish", summary="Два дела")
        told = self.shown()
        self.assertEqual((told["stage"], told["split"], told["put"], told["jobs"]), ("done", True, 2, []))

    @unittest.skipUnless(sys.platform == "win32", "programs of Windows")
    def test_a_program_is_known_after_the_board_starts_anew(self):
        process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], creationflags=0x08000000)
        self.addCleanup(process.wait, 10)
        self.addCleanup(process.kill)
        self.board.sender.runs("chat", process)
        anew = board.sending.Sender(self.board, self.home)
        self.assertTrue(anew.answers("chat"))
        self.board.run = subprocess.run
        anew.end("chat")
        self.assertFalse(anew.answers("chat"))
        anew.running["chat"] = board.sending.Left(__import__("os").getpid(), 1)       # the number is given to another program
        self.assertFalse(anew.answers("chat"))

    def fake_python(self, words=b"3.14"):
        """The embedded Python as it lies in the installed program."""
        home = self.home / "Programs" / "app" / "python"
        (home / "Lib" / "__pycache__").mkdir(parents=True, exist_ok=True)
        for name, body in {"python.exe": words, "python314._pth": b".", "Lib/a.py": b"a", "Lib/__pycache__/a.pyc": b"x"}.items():
            (home / name).write_bytes(body)
        return home / "python.exe"

    def paper(self):
        return json.loads(self.board.leads.paper(self.board.leads.all[0]).read_text(encoding="utf-8"))

    def test_an_architect_does_not_live_in_the_program(self):
        leads = self.board.leads
        leads.lodging = board.leading.lodging.Lodging(self.home / "data" / "architect", self.fake_python())
        self.lead()
        server = self.paper()["mcpServers"]["eyebright"]
        for path in (Path(server["command"]), Path(server["args"][2])):
            self.assertTrue(path.is_file())
            self.assertIn(self.home / "data" / "architect", path.parents)
            self.assertFalse({self.home / "Programs", test_board.ROOT} & set(path.parents))
        self.assertIn(json.dumps(server["command"]), " ".join(self.begun[0][0]))         # Codex is told the same
        self.assertEqual(sorted(p.name for p in Path(server["command"]).parent.rglob("*") if p.is_file()), ["a.py", "python.exe", "python314._pth"])
        self.assertEqual(Path(server["args"][2]).read_bytes(), (test_board.ROOT / "board" / "architect.py").read_bytes())
        # The next build has another Python: a new copy, and nobody works from the old one.
        leads.lodging = board.leading.lodging.Lodging(self.home / "data" / "architect", self.fake_python(b"3.15"))
        leads.serve(9000)
        now = self.paper()
        self.assertEqual((now["port"], now["mcpServers"]["eyebright"]["command"] == server["command"]), (9000, False))
        self.assertEqual([p for p in (self.home / "data" / "architect").iterdir()], [Path(now["mcpServers"]["eyebright"]["args"][2]).parent])

    def test_the_guard_of_an_old_chat_outlives_an_update(self):
        """A chat begun by 1.27.0 calls gate.py from its copy as long as Claude keeps the chat."""
        leads, folder = self.board.leads, self.home / "data" / "architect"
        leads.lodging = board.leading.lodging.Lodging(folder, self.fake_python())
        self.lead()
        self.ask("plan", jobs=["Полить"])
        self.board.wait = lambda *a: self.full
        self.ask("start_chat", job="1", helper="2", task="Полей")
        chat = leads.all[0]["jobs"][0]["chat"]
        self.assertNotIn("gate", chat)
        chat["gate"], old = "0123456789ab", folder / "0123456789ab"
        old.mkdir()
        (old / "gate.py").write_text("")
        job = self.home / ".claude" / "jobs" / self.full[:8]
        job.mkdir(parents=True)
        leads.serve(9000)
        self.assertTrue((old / "gate.py").is_file())
        job.rmdir()
        leads.serve(9000)
        self.assertEqual([p.name for p in folder.iterdir()], [leads.lodging.name()])

    @unittest.skipUnless(sys.platform == "win32", "Windows holds the program of a live process")
    def test_a_copy_somebody_works_from_stays_whole(self):
        import shutil
        lodge = board.leading.lodging.Lodging(self.home / "architect", self.fake_python())
        lodge.command("x")
        old = lodge.own()[0]
        exe = old / "python" / "python.exe"
        shutil.copyfile(Path(__import__("os").environ["SystemRoot"]) / "System32" / "PING.EXE", exe)
        whole = sorted(old.rglob("*"))
        process = subprocess.Popen([str(exe), "-n", "60", "127.0.0.1"], stdout=subprocess.DEVNULL, creationflags=0x08000000)
        try:
            newer = board.leading.lodging.Lodging(self.home / "architect", self.fake_python(b"3.15"))
            newer.sweep()
            self.assertEqual(sorted(old.rglob("*")), whole)
        finally:
            process.kill()
            process.wait(10)
        newer.sweep()
        self.assertFalse(old.exists())

    def test_no_room_for_a_copy(self):
        self.lead()
        was, leads = self.paper(), self.board.leads
        with unittest.mock.patch.object(leads.lodging, "command", side_effect=OSError("full")), unittest.mock.patch.object(leading.time, "sleep"):
            leads.serve(9000)
            self.assertEqual(self.paper(), {**was, "port": 9000})
            self.refused("board.not_saved", self.lead, key="press-0002")

    def test_a_question_waits_for_the_first_reading(self):
        self.lead()
        ready = self.board.data
        self.board.data = {"ready": False}
        with unittest.mock.patch.object(leading.time, "sleep", side_effect=lambda _: setattr(self.board, "data", ready)) as slept:
            self.ask("state")
        self.assertEqual(slept.call_count, 1)

    def test_the_board_is_away_for_a_while(self):
        """An update: the board leaves in the middle of an answer, then nobody listens, then it is on another port."""
        paper, asked, closed = self.home / "paper.json", [], []

        class Board(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                asked.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                if self.server.leaves:
                    self.server.leaves = False
                    return self.connection.close()
                body = json.dumps({"told": {"port": self.server.server_port}}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        def serve(leaves):
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Board)
            server.leaves = leaves
            threading.Thread(target=server.serve_forever, args=(.05,), daemon=True).start()
            closed.append(server)
            paper.write_text(json.dumps({"token": "t", "port": server.server_port}))
            return server

        def stop(server):
            server.shutdown()
            server.server_close()
        serve(True)

        def pause(_):
            if len(closed) == 1:
                stop(closed[0])
                closed.append(None)
            elif len(closed) == 2:
                serve(False)
        with unittest.mock.patch.object(architect.time, "sleep", pause):
            text, bad = architect.pass_on(paper, "read_chat", {"job": "1"}, "key-1")
        self.assertEqual((json.loads(text), bad), ({"port": closed[-1].server_port}, False))
        self.assertEqual([a["key"] for a in asked], ["key-1"] * 2)
        # What must not be done twice is not repeated by itself.
        closed[-1].leaves = True
        with unittest.mock.patch.object(architect.time, "sleep", side_effect=AssertionError):
            text, bad = architect.pass_on(paper, "start_chat", {"job": "1"}, "key-2")
        self.assertTrue(bad and "not known" in text)
        self.assertEqual(len(asked), 3)
        # But when nobody has heard it, it waits too, and not for ever.
        stop(closed[-1])
        clock = iter(range(0, 10000, 50))
        with unittest.mock.patch.object(architect, "time", types.SimpleNamespace(time=lambda: next(clock), sleep=lambda _: None)):
            text, bad = architect.pass_on(paper, "start_chat", {"job": "1"}, "key-3")
        self.assertTrue(bad and "does not answer" in text)
        self.assertLess(architect.PATIENCE, architect.LONG)
        self.assertLess(architect.LONG, 240)        # tool_timeout_sec of Codex
        paper.unlink()
        self.assertTrue(architect.pass_on(paper, "state", {}, "key-4")[1])

    def test_the_chats_are_named_by_their_jobs(self):
        session = self.lead()
        self.ask("plan", jobs=["Полить"], goal="Сад полит")
        self.answered(0, "Готово.")
        self.assertEqual([c["title"] for c in self.board.data["cards"] if c.get("session") == session], ["Сад полит"])

    def test_the_server_speaks_mcp(self):
        rows = [{"id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}, {"method": "notifications/initialized"}, {"id": 2, "method": "tools/list"},
                {"id": 3, "method": "tools/call", "params": {"name": "state", "arguments": {}}}, {"id": 4, "method": "other"}]
        out = io.BytesIO()
        with unittest.mock.patch.object(architect.sys, "stdin", types.SimpleNamespace(buffer=io.BytesIO(b"".join(json.dumps(r).encode() + b"\n" for r in rows)))), \
                unittest.mock.patch.object(architect.sys, "stdout", types.SimpleNamespace(buffer=out)), unittest.mock.patch.object(architect, "pass_on", lambda paper, name, given, key: (name, False)):
            architect.main("x")
        said = {r["id"]: r for r in map(json.loads, out.getvalue().splitlines())}
        self.assertEqual((list(said), said[3]["result"]["content"][0]["text"], said[4]["error"]["code"]), ([1, 2, 3, 4], "state", -32601))
        self.assertEqual({t["name"] for t in said[2]["result"]["tools"]}, {"plan", "helpers", "start_chat", "read_chat", "tell_chat", "stop_chat", "accept", "leave", "state", "finish"})

    # A chat is written down before it begins, board/storing.py

    def no_room(self, after=0):
        """The disk takes so many more changes, and then none."""
        real, left = board.storing.Store.commit, [after]

        def commit(store, *a):
            left[0] -= 1
            if left[0] < 0:
                raise OSError(28, "No space left on device")
            return real(store, *a)
        return unittest.mock.patch.object(board.storing.Store, "commit", commit)

    def restarted(self):
        """The board is started again: it knows only what is on the disk."""
        token, leads = self.board.leads.all[-1]["token"] if self.board.leads.all else None, leading.Leads(self.board, self.home)
        leads.port, leads.begin = 8770, lambda job: job()
        self.board.leads = leads
        self.board.made.clear()
        return token

    def later(self, seconds):
        clock, real = unittest.mock.patch("time.time", lambda: real() + seconds), time.time
        clock.start()
        self.addCleanup(clock.stop)

    def in_log(self, n, text=None):
        """The log of a chat that was begun: its first words are those it was given."""
        self.codex_id, self.now = lambda _: CODEX.format(n), time.time()
        self.codex(n, (0.01, "user", text or self.begun[n][1]), entry="codex_exec", source="exec", cwd=self.given["folder"])
        self.board.refresh()

    def earlier(self, change, name="board-leads"):
        """An earlier version has gone on from its file."""
        file = self.home / f"{name}.json"
        what = json.loads(file.read_text(encoding="utf-8"))
        file.write_text(json.dumps(change(what) or what, ensure_ascii=False, indent=1), encoding="utf-8")

    def not_seen(self, own):
        """A helper is begun when the file for an earlier version is behind by this, and then that version changes the work."""
        self.lead()
        self.ask("plan", jobs=["Полить", "Посадить"])
        with unittest.mock.patch.object(board.storing.Store, "prepare", return_value=False):
            self.ask("start_chat", job="1", helper="1", task="Полей")
        key, begun = self.board.leads.all[-1]["jobs"][0]["chat"]["try"], len(self.begun)

        def change(leads):
            leads[-1]["title"] = "Из прежней версии"
            if own:
                leads[-1]["jobs"][0].update(state="given", chat={"agent": "codex", "account": None, "model": "gpt-6-luna", "session": CODEX.format(77), "asked": time.time()})
        self.earlier(change)
        self.restarted()
        self.board.refresh()
        lead = self.board.leads.all[-1]
        self.assertEqual((lead["title"], lead["jobs"][0]["chat"]["try"], len(self.begun)), ("Из прежней версии", key, begun))
        self.refused("board.lead_busy", self.ask, "start_chat", job="1", helper="1", task="Полей")
        self.assertEqual((self.board.unsaid() or {}).get("code"), "board.two_versions" if own else None)
        return lead, begun

    def test_an_earlier_version_did_not_see_the_helper(self):
        self.not_seen(False)

    def test_an_earlier_version_began_a_second_helper(self):
        """Nobody begins a third one here without having heard of both."""
        lead, begun = self.not_seen(True)
        self.assertEqual(self.ask("state")["jobs"][0]["two_versions"], [CODEX.format(77)])
        self.later(600)             # the chat is not seen: now another one could be begun
        self.board.sender.running.clear()
        call = {"token": lead["token"], "tool": "start_chat", "given": {"job": "1", "helper": "1", "task": "Полей"}, "key": "call-again"}
        for _ in range(2):          # an answer may be lost, and the same call comes again
            self.board.leads.saw = 1        # the logs were read long ago
            self.refused("board.lead_clash", self.board.leads.call, call)
            self.restarted()
        self.board.leads.saw = 1
        self.assertEqual(len(self.begun), begun)
        self.board.leads.call({**call, "key": "call-sure"})
        self.assertEqual((len(self.begun), self.board.leads.all[-1]["jobs"][0].get("clash")), (begun + 1, None))

    def test_closed_by_an_earlier_version_while_a_helper_begins(self):
        """It did not see the chat, and put the work away: the work stays, and its chats are not hidden."""
        self.lead()
        self.ask("plan", jobs=["Полить"])
        architect = self.board.leads.all[0]["chat"]["session"]
        with unittest.mock.patch.object(board.storing.Store, "prepare", return_value=False):
            self.ask("start_chat", job="1", helper="1", task="Полей")
        self.earlier(lambda leads: leads.clear())
        board.keeping.write(self.home / "board-led.json", {architect: [0, "Сад", {"id": "x", "jobs": [], "marks": {}}], "other": [1, "Другая"]})
        for _ in range(2):
            self.restarted()
            self.assertEqual(([j["state"] for j in self.board.leads.all[0]["jobs"]], list(self.board.leads.away)), (["given"], ["other"]))
            self.assertEqual(self.board.unsaid()["code"], "board.two_versions")
            self.board.leads.keep()
        self.assertEqual(json.loads((self.home / "board-led.json").read_text(encoding="utf-8")), {"other": [1, "Другая"]})

    def test_no_room_no_helper(self):
        self.lead()
        self.ask("plan", jobs=["Полить"])
        with self.no_room():
            self.refused("board.not_saved", self.ask, "start_chat", job="1", helper="1", task="Полей")
            self.assertEqual((len(self.begun), self.shown()["jobs"][0]["state"]), (1, "wait"))
            self.assertEqual(self.board.data["unsaved"]["code"], "board.not_saved")
            self.board.refresh()            # nothing else stops
            self.restarted()
            self.assertEqual(self.shown()["jobs"][0]["state"], "wait")
        self.assertEqual(self.ask("start_chat", job="1", helper="1", task="Полей")["state"], "works")
        self.shown()
        self.assertEqual((len(self.begun), self.board.data["unsaved"]), (2, None))

    def test_the_disk_is_full_when_a_helper_has_begun(self):
        """It has begun: nobody is told to begin it again, neither now nor after a new start, and its chat is found by the key."""
        self.lead()
        self.ask("plan", jobs=["Полить"])
        with self.no_room(1):
            self.assertEqual(self.ask("start_chat", job="1", helper="1", task="Полей")["state"], "works")
            self.shown()
            self.assertEqual(self.board.data["unsaved"]["code"], "board.not_saved")
            self.restarted()
        self.assertIsNone(self.board.leads.all[0]["jobs"][0]["chat"]["session"])
        self.refused("board.lead_busy", self.ask, "start_chat", job="1", helper="1", task="Полей")
        self.refused("board.lead_not_begun", self.ask, "tell_chat", job="1", text="Полей и перец")
        self.in_log(1)
        for _ in range(2):
            chat = self.board.leads.all[0]["jobs"][0]["chat"]
            self.assertEqual((chat["session"], "begins" in chat, self.board.leads.all[0]["used"]), (CODEX.format(1), False, 1))
            self.restarted()
        self.answered(1, "Полил.")
        self.assertEqual((self.ask("read_chat", job="1")["words"], len(self.begun)), ("Полил.", 2))

    def test_a_helper_that_is_not_seen_is_asked_about(self):
        """The board was closed between the word about a chat and the chat: the architect decides, the board begins nothing by itself."""
        self.lead()
        self.ask("plan", jobs=["Полить"])
        with self.no_room(1):
            self.ask("start_chat", job="1", helper="1", task="Полей")
            self.restarted()
        self.answered(0, "Раздал.")
        self.in_log(7, "Полей")              # the same words of the person without the key
        self.assertEqual((self.woken(), self.shown()["jobs"][0]["state"]), ([], "works"))
        self.later(3 * leading.FRESH)
        self.board.refresh()
        self.board.refresh()
        self.assertEqual(len(self.woken()), 1)
        self.assertIn(texts.say("board.lead_not_seen"), self.woken()[0])
        self.assertEqual((len(self.begun), self.shown()["jobs"][0]["state"]), (2, "stuck"))
        self.assertEqual(self.ask("start_chat", job="1", helper="1", task="Полей")["state"], "works")       # it has looked and wants another one
        self.assertEqual((len(self.begun), len(self.board.leads.all[0]["jobs"][0]["past"])), (3, 1))

    def test_a_start_of_unknown_end(self):
        self.lead()
        self.ask("plan", jobs=["Полить"])
        run = self.board.run

        def slow(args, **o):
            if "--bg" in args:
                self.calls.append((args, o))
                raise subprocess.TimeoutExpired(args, 120)
            return run(args, **o)
        self.board.run = slow
        self.calls.clear()
        told = self.ask("start_chat", job="1", helper="2", task="Полей")
        self.assertIn("Do not begin another one", told["next"])
        self.refused("board.lead_busy", self.ask, "start_chat", job="1", helper="2", task="Полей")
        key, ear = (self.board.leads.all[0]["jobs"][0]["chat"][k] for k in ("try", "ear"))
        words = self.calls[0][1]["input"].decode()
        self.assertIn(key, words)
        self.assertIn(self.board.leads.ear_paper(ear).name, " ".join(self.calls[0][0]))
        self.chat(self.full, (0.01, "user", words), (0, "agent", "Полил."), cwd=self.given["folder"])
        self.board.refresh()
        chat = self.board.leads.all[0]["jobs"][0]["chat"]
        self.assertEqual((chat["session"], self.board.leads.ears.session(ear)), (self.full, self.full))

    def test_a_refused_start_leaves_all_as_it_was(self):
        self.lead()
        self.ask("plan", jobs=["Полить"])
        self.ask("start_chat", job="1", helper="1", task="Полей")
        self.answered(1, "Полил.")
        before = json.dumps(self.board.leads.all[0]["jobs"])
        self.answer = (1, "", "Workspace not trusted")
        self.refused("board.not_trusted", self.ask, "start_chat", job="1", helper="2", task="Ещё")
        self.assertEqual(json.dumps(self.board.leads.all[0]["jobs"]), before)
        self.restarted()
        self.assertEqual(json.dumps(self.board.leads.all[0]["jobs"]), before)
        with unittest.mock.patch.object(self.board.leads, "replace", side_effect=subprocess.TimeoutExpired("claude stop", 40)), self.assertRaises(subprocess.TimeoutExpired):
            self.ask("start_chat", job="1", helper="2", task="Ещё")         # the earlier chat could not be stopped: no other one was begun
        self.assertEqual(json.dumps(self.board.leads.all[0]["jobs"]), before)

    def test_an_architect_is_written_down_first(self):
        with self.no_room():
            self.refused("board.not_saved", self.lead)
        self.assertEqual((self.begun, self.board.leads.all), ([], []))
        with self.no_room(1):
            session = self.lead()
            self.restarted()
        self.assertEqual((len(self.begun), self.board.leads.all[0]["chat"]["session"]), (1, None))
        self.refused("board.is_starting", self.lead)         # the same press after a new start
        self.assertEqual(self.shown()["stage"], "works")
        self.in_log(0)
        self.assertEqual(self.board.leads.all[0]["chat"]["session"], session)
        self.assertEqual((self.lead(), len(self.begun)), (session, 1))

    def test_a_silent_linux_does_not_say_that_no_helper_has_begun(self):
        self.lead()
        self.ask("plan", jobs=["Полить"])
        with self.no_room(1):
            self.ask("start_chat", job="1", helper="1", task="Полей")
            self.restarted()
        self.board.sender.running.clear()
        self.board.refresh()
        lead = self.board.leads.all[0]
        job = lambda: self.board.leads.job(lead["jobs"][0], self.board.data["cards"])[0]
        self.later(600)
        with unittest.mock.patch.object(self.board.leads, "holder", side_effect=AssertionError("its logs are asked for")):
            self.board.leads.find_begun()           # what was heard is ten minutes old
        self.assertEqual(job(), "works")
        self.refused("board.lead_busy", self.ask, "start_chat", job="1", helper="1", task="Полей")
        self.board.refresh()            # it answers again, and there is no such chat
        self.assertEqual(job(), "stuck")

    def test_an_architect_that_is_not_seen(self):
        """The person sees why, and may close the work or go on with another one."""
        with self.no_room(1):
            self.lead()
            self.restarted()
        self.board.refresh()
        self.later(3 * leading.FRESH)
        self.board.refresh()
        told = self.shown()
        self.assertEqual((told["stage"], told["text"]), ("stopped", texts.say("board.lead_not_seen")))
        self.board.refresh()
        self.board.leads.press({"id": told["id"], "what": "stop"})
        self.lead(key="press-0002", lead={"again": told["id"]})
        self.assertEqual((len(self.begun), len(self.board.leads.all), len(self.board.leads.all[0]["past"])), (2, 1, 1))

    def test_another_architect_that_is_refused(self):
        """The earlier one stays, with the words it has not read."""
        self.led(1)
        self.board.sender.kill = lambda process: setattr(process, "over", 1)
        self.assertEqual(self.board.leads.reply({"session": CODEX.format(0), "text": "И розы", "files": [], "key": "press-word-1"})["state"], "waits")
        self.board.leads.press({"id": self.shown()["id"], "what": "stop"})
        before, begin = json.dumps(self.board.leads.all), self.board.sender.begin
        self.board.sender.begin = unittest.mock.Mock(side_effect=texts.Refusal("board.not_started", error="x"))
        again = lambda: self.lead(key="press-0002", lead={"again": self.board.leads.all[0]["id"]})
        self.refused("board.not_started", again)
        self.assertEqual(json.dumps(self.board.leads.all), before)
        self.board.sender.begin = begin
        session = again()
        words = self.board.leads.all[0]["words"]
        self.assertEqual([(w["session"], bool(w.get("read"))) for w in words], [(session, True)])
        self.assertIn("И розы", self.begun[-1][1])

    def test_a_decision_that_is_not_written_is_none(self):
        self.led(1)
        self.answered(0, "Раздал.")
        self.answered(1, "Полил.")
        with self.no_room():
            self.refused("board.not_saved", self.ask, "accept", job="1", checked="мокро")
            self.refused("board.not_saved", self.ask, "finish", summary="Всё", outcomes=[{"job": "1", "outcome": "by_hand", "text": "Посмотреть"}])
            self.assertEqual((self.shown()["jobs"][0]["state"], self.shown()["stage"] == "done"), ("done", False))
        self.ask("finish", summary="Всё", outcomes=[{"job": "1", "outcome": "by_hand", "text": "Посмотреть"}])
        self.board.leads.all[0]["over"]["at"] += 10          # the made-up logs are a second ahead
        lead = self.shown()["id"]
        with self.no_room():
            self.refused("board.not_saved", self.board.leads.press, {"id": lead, "what": "works", "job": "1"})
            self.refused("board.not_saved", self.board.leads.press, {"id": lead, "what": "close", "sure": True})
        self.assertEqual((len(self.board.leads.all), self.board.leads.away), (1, {}))
        self.board.leads.press({"id": lead, "what": "works", "job": "1"})
        self.board.leads.press({"id": lead, "what": "close"})
        self.restarted()
        self.assertEqual((self.board.leads.all, set(self.board.leads.away)), ([], {CODEX.format(0), CODEX.format(1)}))

    def test_a_word_that_has_gone_is_not_sent_twice(self):
        self.led(1)
        self.answered(1, "Полил.")
        with self.no_room():
            self.assertEqual(self.ask("tell_chat", job="1", text="И перец", why="сухой")["sent"], "came")
        self.board.refresh()            # there is room: written by itself
        self.restarted()
        self.assertEqual((self.board.leads.all[0]["jobs"][0]["returns"], len(self.replies)), (1, 1))


if __name__ == "__main__":
    unittest.main()
