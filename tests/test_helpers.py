"""Helpers of the chats and what a chat is busy with, on made-up logs."""
import json
import os
import shutil
import subprocess
import unittest
import unittest.mock
from datetime import datetime, timezone

import test_board
from test_board import ROOT, board, texts

helpers = board.helpers


class Made(unittest.TestCase):
    """The made-up computer of test_board without its tests."""
    setUp, live, codex, antigravity, restarted = (getattr(test_board.Case, name) for name in ("setUp", "live", "codex", "antigravity", "restarted"))
    codex_id = staticmethod(test_board.Case.codex_id)

    def at(self, ago):
        return datetime.fromtimestamp(self.now - ago * 60, timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

    def log(self, key, *rows, helper=None, cwd="D:\\projects\\garden"):
        """rows: (minutes ago, kind, what). A helper writes beside its chat."""
        file = self.home / ".claude" / "projects" / "p" / (f"{key}/subagents/agent-{helper}.jsonl" if helper else f"{key}.jsonl")
        file.parent.mkdir(parents=True, exist_ok=True)
        with open(file, "a", encoding="utf-8") as out:
            for ago, kind, what in rows:
                row = {"type": "assistant", "timestamp": self.at(ago), "uuid": f"{key}{ago}", "entrypoint": "cli", "cwd": cwd, "isSidechain": bool(helper), "message": {"model": "claude-x"}}
                if kind == "request":
                    row = {"type": "api-request", "sessionId": key, "id": "r", "timestamp": self.at(ago), "querySource": "repl_main_thread", "params": {"timestamp": "no"}}
                elif kind == "told":
                    row = {"type": "queue-operation", "operation": "enqueue", "timestamp": self.at(ago), "content":
                           f"<task-notification>\n<task-id>{what[0]}</task-id>\n<status>{what[1]}</status>\n<summary>x</summary></task-notification>"}
                elif kind == "tool":
                    row["message"]["content"] = [{"type": "tool_use", "id": what[0], "name": what[1], "input": what[2]}]
                elif kind == "result":
                    row.update(type="user", toolUseResult=what[1])
                    row["message"] = {"content": [{"type": "tool_result", "tool_use_id": what[0], "content": "ok"}]}
                else:
                    row["type"] = "user" if kind == "user" else "assistant"
                    row["message"]["content"] = [{"type": "text", "text": what}]
                out.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
        return file

    def meta(self, key, helper, **told):
        file = self.home / ".claude" / "projects" / "p" / key / "subagents" / f"agent-{helper}.meta.json"
        file.write_text(json.dumps({"agentType": "general-purpose", "description": "Считает " + helper, "model": "claude-x", "toolUseId": "t", **told}, ensure_ascii=False), encoding="utf-8")
        return file

    def card(self, key):
        self.board.refresh()
        return next(c for c in self.board.data["cards"] if c.get("session") == key)

    def states(self, key):
        return {h["id"].replace("agent-", ""): h["state"] for h in self.card(key)["helpers"]}


class Helping(Made):
    def test_helpers_of_claude(self):
        self.log("a", (30, "user", "Посчитай грядки. Потом поливай."), (29, "tool", ("t1", "Agent", {"description": "Считает", "prompt": "x"})), (28, "agent", "Жду помощников."))
        for name in ("works", "done", "stopped", "broken"):
            self.log("a", (28, "user", "Посчитай " + name), (20, "agent", "Считаю."), helper=name)
        self.meta("a", "works")
        self.meta("a", "done", finished=True)
        self.meta("a", "stopped", stoppedByUser=True)
        self.meta("a", "broken")
        self.log("a", (19, "told", ("broken", "killed")))
        self.live("a", "busy")
        self.assertEqual(self.states("a"), {"works": "works", "done": "done", "stopped": "cut", "broken": "cut"})
        card = self.card("a")
        first = card["helpers"][0]
        self.assertEqual((first["agent"], first["task"], first["model"], round((self.now - first["began"]) / 60), round((self.now - first["last"]) / 60)), ("claude", "Считает works", "claude-x", 28, 20))
        self.assertEqual(len(self.board.data["cards"]), 1)          # helpers have no cards
        # The feed of a helper is its own, and only that of its chat.
        said = [i["what"] for i in self.board.feed("a", helper="agent-works")["items"]]
        self.assertEqual(said, ["Посчитай works", "Считаю."])
        for wrong in (("a", None, None, "agent-nobody"), ("b", None, None, "agent-works"), ("a", None, None, "../a")):
            self.assertRaises(texts.Refusal, self.board.feed, *wrong)
        # The mark of the end comes a little later than the last record; a closed chat has no working helpers.
        self.meta("a", "works", finished=True)
        self.assertEqual(self.states("a")["works"], "done")
        self.meta("a", "works")
        (self.home / ".claude" / "sessions" / "a.json").unlink()
        self.assertEqual(self.restarted() and self.states("a")["works"], "done")        # what has ended is not asked about again

    def test_an_interrupted_helper(self):
        """Claude writes no end for it: the last line, or the closed chat, tells."""
        self.log("a", (30, "user", "делай"), (28, "agent", "Жду."))
        self.log("a", (28, "user", "Считай"), (20, "tool", ("t", "Bash", {"command": "count"})), (19, "user", "[Request interrupted by user]"), helper="one")
        self.log("a", (28, "user", "Считай"), (20, "tool", ("t", "Bash", {"command": "count"})), helper="two")
        self.meta("a", "one"), self.meta("a", "two")
        self.live("a", "busy")
        self.assertEqual(self.states("a"), {"one": "cut", "two": "works"})
        (self.home / ".claude" / "sessions" / "a.json").unlink()
        self.assertEqual(self.states("a"), {"one": "cut", "two": "cut"})
        self.log("a", (1, "user", "Продолжай"), (0.5, "agent", "Считаю дальше."), helper="one")       # called again
        self.live("a", "busy")
        self.assertEqual(self.states("a")["one"], "works")

    def test_commands_and_a_request_without_an_answer(self):
        self.log("a", (30, "user", "делай"), (29.5, "request", ""), (29, "tool", ("t1", "Bash", {"command": "make", "description": "Собрать"})))
        self.live("a", "busy")
        card = self.card("a")
        self.assertEqual(([(c["what"], c["back"]) for c in card["commands"]], card["asked"]), ([("Собрать", False)], None))
        self.log("a", (28, "result", ("t1", {"backgroundTaskId": "b1", "backgroundOutputPath": "x"})), (27.9, "request", ""))
        card = self.card("a")
        self.assertEqual([(c["what"], c["back"], round((self.now - c["at"]) / 60)) for c in card["commands"]], [("Собрать", True, 29)])
        self.assertAlmostEqual(card["asked"], self.now - 27.9 * 60, delta=1)
        self.assertEqual(self.restarted() and self.card("a")["commands"], card["commands"])       # kept with the chat
        self.log("a", (27, "agent", "Собирается."), (26, "told", ("b1", "completed")))
        card = self.card("a")
        self.assertEqual((card["commands"], card["asked"]), ([], None))
        self.log("a", (25, "tool", ("t2", "Bash", {"command": "sleep"})), (24, "result", ("t2", {"stdout": ""})))
        self.assertAlmostEqual(self.card("a")["asked"], self.now - 24 * 60, delta=1)       # an older Claude writes no requests
        # A program started anew has none of the commands of the old one.
        self.log("a", (23, "tool", ("t3", "Bash", {"command": "sleep"})))
        (self.home / ".claude" / "sessions" / "a.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": "a", "status": "busy", "startedAt": (self.now - 60) * 1000}))
        self.assertEqual(self.card("a")["commands"], [])

    def test_codex_and_antigravity_called_by_a_command(self):
        run = {"command": 'cd /d/projects/garden && codex exec -m x "Полей"'}
        self.log("a", (30, "user", "делай"), (20, "tool", ("t1", "Bash", run)), (10, "result", ("t1", {"stdout": ""})), (9, "tool", ("t2", "Bash", {"command": 'agy -p "Полей"'})), cwd="D:\\projects\\garden")
        self.log("b", (30, "user", "делай"), (20, "tool", ("t1", "Bash", {"command": "make"})))
        self.live("a", "busy"), self.live("b", "busy")
        self.codex(1, (19.9, "user", "Полей"), (15, "end", "Полил."), entry="codex_exec", source="exec")
        self.codex(2, (19.9, "user", "Полей"), (15, "end", "Полил."), entry="codex_exec", source="exec", cwd="D:\\projects\\other")      # another folder
        self.codex(3, (5, "user", "Полей"), entry="codex_exec", source="exec")         # the command has ended by then
        self.antigravity("полив", (8.9, "user", "Полей"), (8, "call", "a.md"), non_top_level=1, workspace_uris='["file:///D:/projects/garden"]')
        self.antigravity("чужой", (18, "user", "Полей"), (8, "call", "a.md"), non_top_level=1, workspace_uris='["file:///D:/projects/garden"]')
        self.assertEqual([(h["agent"], h["state"]) for h in self.card("a")["helpers"]], [("antigravity", "works"), ("codex", "done")])
        self.assertEqual(self.card("b")["helpers"], [])
        self.assertEqual([i["what"] for i in self.board.feed("a", helper=self.codex_id(1))["items"]], ["Полей", "Полил."])
        # Two chats with the same command in the same folder: nobody knows whose it is.
        self.log("c", (30, "user", "делай"), (20, "tool", ("t1", "Bash", run)))
        self.live("c", "busy")
        self.codex(4, (12, "user", "Полей"), (11, "end", "Полил."), entry="codex_exec", source="exec")
        found = [h["id"] for key in "ac" for h in self.card(key)["helpers"]]
        self.assertNotIn(self.codex_id(4), found)

    def test_a_helper_of_codex(self):
        main = self.codex(1, (30, "user", "делай"), (29, "item", {"type": "function_call", "name": "shell", "arguments": '{"command":["bash","-lc","make all"]}', "call_id": "c1"}))
        child = {"subagent": {"thread_spawn": {"parent_thread_id": main, "depth": 1}}}
        self.codex(2, (28, "user", "Считай"), (20, "agent", "Считаю."), source=child)
        self.codex(3, (28, "user", "Поливай"), (20, "event", {"type": "turn_aborted", "turn_id": "x"}), source=child)
        card = self.card(main)
        self.assertEqual([(h["agent"], h["task"], h["state"]) for h in card["helpers"]], [("codex", "Считай", "works"), ("codex", "Поливай", "cut")])
        self.assertEqual([c["what"] for c in card["commands"]], ["make all"])
        self.codex(1, (18, "item", {"type": "function_call_output", "call_id": "c1", "output": "x"}))
        card = self.card(main)
        self.assertEqual(card["commands"], [])
        self.assertAlmostEqual(card["asked"], self.now - 18 * 60, delta=1)

    def test_why_and_now(self):
        self.log("a", (30, "user", "Чтобы розы не засохли, настрой полив. И ещё кое-что."), (2, "agent", "Начинаю."), (1, "tool", ("t1", "Edit", {"file_path": "D:\\projects\\garden\\water.py"})))
        self.live("a", "busy")
        with open(self.home / ".claude" / "projects" / "p" / "a.jsonl", "a", encoding="utf-8") as out:
            out.write(json.dumps({"type": "ai-title", "aiTitle": "Расписание теплицы"}) + "\n")
        card = self.card("a")
        self.assertEqual((card["goal"], card["doing"]), ("Чтобы розы не засохли, настрой полив.", ["edit", "water.py"]))
        self.assertIsNone(helpers.purpose({"goal": "Настрой полив роз"}, "Полив роз"))         # the title says it
        self.assertIsNone(helpers.doing({"did": ["run", "Собрать программу"]}, "x", "Собираю программу"))
        self.live("a", "idle")
        self.assertIsNone(self.card("a")["doing"])

    def test_strange_lines_change_nothing(self):
        for d in ({}, {"type": "user"}, {"type": "user", "timestamp": "x", "message": 1}, {"type": "queue-operation", "operation": "enqueue", "content": 5, "timestamp": self.at(1)}, {"type": "attachment", "attachment": []}):
            run = helpers.empty()
            helpers.heard(run, "claude", d)
            self.assertEqual(run, helpers.empty())

    def test_at_rest_nothing_is_read(self):
        """Half a hundred chats with helpers: when nobody writes, no file of a chat or a helper is opened."""
        for n in range(50):
            self.log(f"c{n}", (30, "user", "делай"), (20, "tool", ("t", "Bash", {"command": "codex exec x"})), (19, "agent", "Готово."))
            for helper in ("one", "two"):
                self.log(f"c{n}", (29, "user", "Считай"), (25, "agent", "Посчитал."), helper=helper)
                self.meta(f"c{n}", helper, **({"finished": True} if helper == "one" else {}))
        self.board.refresh()
        opened, real = [], open

        def counted(file, *a, **k):
            opened.append(str(file))
            return real(file, *a, **k)
        with unittest.mock.patch("builtins.open", counted):
            for _ in range(3):
                self.board.refresh()
        self.assertEqual([f for f in opened if "subagents" in f or f.endswith(".jsonl") and "projects" in f], [])

    @unittest.skipUnless(shutil.which("node"), "no node")
    def test_the_page_shows_them_as_text(self):
        source = (ROOT / "board" / "page.html").read_text(encoding="utf-8")
        evil = "<img src=x>"
        item = {"id": "h1", "agent": "claude", "kind": "Explore", "task": evil, "model": "m", "began": 0, "last": 600, "state": "done"}
        card = {"goal": evil, "doing": ["run", evil], "helpers": [{**item, "state": "works"}, *({**item, "id": f"d{n}"} for n in range(4))]}
        script = """const node=(t,c,x)=>({t,c,kids:x==null?[]:[x],dataset:{},append(...a){this.kids.push(...a)},prepend(...a){this.kids.unshift(...a)},setAttribute(){}}),el=node,D={now:7200},H={querySelector:()=>null};
const flat=n=>typeof n=='string'?n:n.kids.map(flat).join('|');const TEXTS=""" + json.dumps(texts.WORDS) + ",LANG='en',LOC='en-GB';\n" + "\n".join(next(x for x in source.splitlines() if x.startswith(s)) for s in ("const tr=", "const AGENT=")) + "\n" \
            + source[source.index("function aside("):source.index("function helped(")] + f"const c={json.dumps(card)},b=el('x');aside(b,c);const t=team(c,H,()=>0);console.log(JSON.stringify([b.kids.map(flat),t.kids.map(flat)]))"
        done = subprocess.run([shutil.which("node"), "-"], input=script.encode(), capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        lines, rows = json.loads(done.stdout)
        self.assertEqual(lines, [f"Why: |{evil}", f"Now: |runs {evil}", "Helpers: 1"])
        self.assertEqual(rows[1], f"Claude · Explore: |{evil}|working for 2 h|Look")
        self.assertTrue(rows[2].startswith("Finished earlier: 4|"))
        self.assertIn("finished in 10 min", rows[2])


if __name__ == "__main__":
    unittest.main()
