"""An architect and the chats it begins: board/leading.py and board/architect.py."""
import io
import json
import subprocess
import sys
import time
import types
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_board  # noqa: E402

board, texts, starting = test_board.board, test_board.texts, test_board.starting
leading = board.leading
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
        return self.board.leads.call({"token": token, "tool": tool, "given": given, "key": f"call-{time.time_ns()}"})["told"]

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
        self.assertTrue(self.begun[1][1].endswith(texts.say("board.lead_helper_rules")))
        self.assertFalse([a for a in self.begun[1][0] if "mcp_servers" in a])           # a helper cannot begin others
        self.refused("board.lead_busy", self.ask, "start_chat", job="1", helper="1", task="ещё")
        self.refused("board.lead_busy", self.ask, "accept", job="1", checked="посмотрел")
        self.refused("board.lead_busy", self.ask, "finish", summary="всё")
        self.answered(1, "Полил всё, кроме перца.")
        self.assertEqual(self.ask("read_chat", job="1"), {"job": "1", "state": "done", "words": "Полил всё, кроме перца."})
        self.assertEqual(self.ask("tell_chat", job="1", text="Полей и перец", why="перец сухой")["sent"], "came")
        self.assertEqual((self.replies[0]["session"], self.replies[0]["text"]), (CODEX.format(1), "Полей и перец"))
        self.assertEqual([(j["state"], j["said"]) for j in self.shown()["jobs"]], [("back", "перец сухой"), ("wait", "")])
        self.answered(1, "Полил и перец.")
        self.assertEqual(self.ask("read_chat", job="1")["state"], "done")
        self.ask("accept", job="1", checked="земля мокрая")
        self.refused("board.lead_left", self.ask, "finish", summary="всё")
        self.ask("finish", summary="Полито", not_done="Проверка не нужна", by_hand="Посмотреть на перец")
        told = self.shown()
        self.assertEqual((told["stage"], told["text"], told["hand"], told["title"], told["session"]), ("done", "Полито\nПроверка не нужна", "Посмотреть на перец", "Сад полит", session))
        # The person has found something wrong: the same architect goes on.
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
        self.assertEqual(json.loads(args[args.index("--settings") + 1]), {"worktree": {"bgIsolation": "worktree"}})
        self.answer = (1, "", "Workspace not trusted")
        self.ask("plan", jobs=["Полить", "Ещё"])
        self.refused("board.not_trusted", self.ask, "start_chat", job="2", helper="2", task="Полей")
        self.assertEqual(self.windows, [])          # nobody asked for a window

    def test_claude_as_an_architect(self):
        self.board.wait = lambda *a: self.full
        told = self.board.start({**self.given, "model": "opus", "text": "Полей", "lead": {"may": [{"agent": "codex", "account": None, "model": "gpt-6-luna"}]}})
        self.assertEqual(told["session"], self.full)
        args = self.calls[0][0]
        self.assertEqual(args[-1], "--allowedTools=mcp__eyebright")
        paper = json.loads(Path(args[-2].partition("=")[2]).read_text(encoding="utf-8"))
        self.assertEqual((paper["port"], paper["token"]), (8770, self.board.leads.all[0]["token"]))
        self.assertEqual(self.board.leads.arguments(self.full, "claude"), args[-2:])          # the same when it is woken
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

    def test_marks_are_closed_by_accept(self):
        board.mark.write(self.board.marks, {"id": "k7m2p", "col": "later", "at": self.now, "title": "Полить", "cwd": self.given["folder"], "project": "garden"})
        self.board.refresh()
        self.lead(marks=["k7m2p"])
        self.ask("plan", jobs=["Полить"])
        self.ask("accept", job="1", checked="мокро", marks=["k7m2p", "other"])
        self.assertEqual((self.board.items["k7m2p"]["col"], self.board.items["k7m2p"]["note"]), ("ok", "мокро"))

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


if __name__ == "__main__":
    unittest.main()
