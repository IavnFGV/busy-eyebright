"""Builds that the board waits for instead of the chats, with a made-up gh."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
import unittest.mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "board"), str(ROOT / "skills" / "board")]
import building
import mark
import night
import texts
from test_helpers import Made

AT, SHA = 1_800_000_000, "a" * 40
ISO = "2027-01-15T08:00:00Z"        # the same moment


class GitHubSays(unittest.TestCase):
    """What the answers of gh mean."""

    def setUp(self):
        self.says, self.calls = {}, []
        found = unittest.mock.patch("building.shutil.which", lambda name: "gh")
        found.start()
        self.addCleanup(found.stop)
        self.github = building.GitHub(self.run_gh)

    def run_gh(self, args, **options):
        self.calls.append(args[1:])
        said = next((v for k, v in self.says.items() if " ".join(args[1:]).startswith(k)), None)
        if isinstance(said, tuple):
            return types.SimpleNamespace(returncode=said[0], stdout=b"", stderr=said[1].encode())
        return types.SimpleNamespace(returncode=0, stdout=(said if isinstance(said, str) else json.dumps(said)).encode(), stderr=b"")

    def pull(self, *checks, state="OPEN", head=SHA, runs=(), later=60):
        rows = [{"name": name, "status": "COMPLETED" if how else "IN_PROGRESS", "conclusion": how, "detailsUrl": "https://github.com/a/b/actions/runs/5/job/77"} for name, how in checks]
        self.says.update({"pr view": {"state": state, "headRefOid": head, "url": "https://github.com/a/b/pull/7", "statusCheckRollup": rows},
                          "run list": [{"status": s, "conclusion": c} for s, c in runs]})
        return self.github.ask({"repo": "a/b", "pr": 7, "commit": SHA, "at": AT}, AT + later)

    def test_a_pull_request(self):
        done = ("completed", "success")
        self.assertEqual(self.pull(("tests", "SUCCESS"), ("app", "SKIPPED"), runs=[done])["state"], "green")
        self.assertEqual(self.pull(("tests", "SUCCESS"), ("app", ""))["state"], "goes")
        self.assertEqual(self.pull(("changes", "SUCCESS"), runs=[("in_progress", "")])["state"], "goes")        # a job that waits for another one is not told yet
        self.assertEqual(self.pull(("tests", "SUCCESS"), state="MERGED", runs=[done])["state"], "green")
        self.assertEqual(self.pull(state="OPEN")["state"], "goes")
        self.assertEqual(self.pull(later=building.EMPTY)["why"], "none")
        self.assertEqual(self.pull(("tests", "CANCELLED"), runs=[("completed", "cancelled")])["why"], "cancelled")
        self.assertEqual(self.pull(("tests", "FAILURE"), head="b" * 40)["why"], "replaced")
        self.assertEqual(self.pull(("tests", ""), state="CLOSED")["why"], "closed")

    def test_a_failure_is_told_at_once_with_the_end_of_its_log(self):
        self.says["api"] = "\n".join([f"2027-01-15T08:00:00.1234567Z \x1b[31mline {i}\x1b[0m" for i in range(200)] + ["2027-01-15T08:00:01.0Z ##[error]Process completed with exit code 1.", "2027-01-15T08:00:02.0Z Post job cleanup."])
        found = self.pull(("tests", "FAILURE"), ("app", ""))
        self.assertEqual((found["state"], found["failed"]), ("red", ["tests"]))
        self.assertTrue(found["log"].endswith("line 199\n##[error]Process completed with exit code 1."))
        self.assertEqual(len(found["log"].splitlines()), building.LINES)
        self.says["api"] = (1, "unknown flag")
        self.assertEqual(self.pull(("tests", "FAILURE"))["log"], "")

    def test_a_status_without_a_job(self):
        self.pull()
        self.says["pr view"]["statusCheckRollup"] = [{"context": "scan", "state": "FAILURE", "targetUrl": "https://example.com"}]
        self.assertEqual(self.github.ask({"repo": "a/b", "pr": 7, "at": AT}, AT)["failed"], ["scan"])
        self.says["pr view"]["statusCheckRollup"] = [{"context": "scan", "state": "PENDING"}]
        self.assertEqual(self.github.ask({"repo": "a/b", "pr": 7, "at": AT}, AT)["state"], "goes")

    def test_a_release_that_starts_itself_again_on_its_tag(self):
        run = {"status": "completed", "conclusion": "success", "url": "u", "event": "workflow_dispatch", "createdAt": ISO, "updatedAt": ISO, "workflowDatabaseId": 3, "jobs": [{"name": "prepare", "conclusion": "success", "url": ""}]}
        by = lambda key, who, flow=3: {"id": key, "workflow_id": flow, "created_at": ISO, "triggering_actor": {"login": who}}
        self.says.update({"run list": [{"databaseId": 4, "createdAt": "2027-01-15T07:00:00Z", "headBranch": "main"}, {"databaseId": 5, "createdAt": ISO, "headBranch": "main"}],
                          "run view": run, "api": {"workflow_runs": [by(5, "anna"), by(6, "github-actions[bot]"), by(8, "github-actions[bot]", 9)]}})
        build = {"repo": "a/b", "workflow": "release.yml", "at": AT}
        found = self.github.ask(build, AT)
        self.assertEqual((found["state"], found["follows"]), ("goes", 6))
        self.says["api"] = {"workflow_runs": [by(5, "anna"), by(6, "github-actions[bot]")]}
        found = self.github.ask({**build, **found}, AT)
        self.assertEqual((found["state"], found["follows"]), ("green", 6))
        self.assertIn(["run", "view", "6"], [c[:3] for c in self.calls])
        run["headBranch"], self.says["release view"] = "v1.4.0", {"url": "https://github.com/a/b/releases/tag/v1.4.0", "isDraft": False}
        found = self.github.ask({**build, **found}, AT)
        self.assertEqual((found["out"], found["url"]), (True, "https://github.com/a/b/releases/tag/v1.4.0"))
        run.update(conclusion="failure", jobs=[{"name": "app", "conclusion": "failure", "url": ""}])
        self.assertEqual(self.github.ask(build, AT)["failed"], ["app"])
        self.says["run list"] = []
        self.assertEqual(self.github.ask(build, AT)["state"], "goes")
        self.assertEqual(self.github.ask(build, AT + building.EMPTY)["why"], "none")

    def test_a_merge(self):
        build = {"repo": "a/b", "pr": 7, "commit": SHA, "at": AT}
        pr = {"state": "OPEN", "isDraft": False, "mergeable": "MERGEABLE", "mergedAt": None, "headRefOid": SHA}
        self.says.update({"pr view": pr, "repo view": {"viewerDefaultMergeMethod": "MERGE", "mergeCommitAllowed": False, "squashMergeAllowed": True, "rebaseMergeAllowed": True}, "pr merge": ""})
        self.assertEqual(self.github.merge(build), {"why": "merge"})         # asked, and a queue of GitHub has not taken it yet
        self.assertIn(["pr", "merge", "7", "-R", "a/b", "--squash", "--match-head-commit", SHA], self.calls)
        self.calls.clear()
        for change, words in (({"isDraft": True}, "draft"), ({"mergeable": "CONFLICTING"}, "conflict"), ({"state": "CLOSED"}, "closed")):
            self.says["pr view"] = {**pr, **change}
            with self.assertRaisesRegex(building.Refused, words):
                self.github.merge(build)
        self.says["pr view"] = {**pr, "mergeable": "UNKNOWN"}
        self.assertEqual(self.github.merge(build), {"why": "merge"})
        self.says["pr view"] = {**pr, "headRefOid": "b" * 40}
        self.assertEqual(self.github.merge(build)["why"], "replaced")
        self.assertFalse([c for c in self.calls if c[:2] == ["pr", "merge"]])
        self.says.update({"pr view": pr, "pr merge": (1, "the base branch policy prohibits the merge")})
        with self.assertRaisesRegex(building.Refused, "policy"):
            self.github.merge(build)
        self.says["pr merge"] = (1, "dial tcp: no route")
        with self.assertRaises(building.Unseen):
            self.github.merge(build)
        self.says["pr view"] = {**pr, "state": "MERGED", "mergedAt": ISO}
        self.assertEqual(self.github.merge(build), {"merged": AT})

    def test_why_github_is_not_seen(self):
        for code, said, why in ((4, "To get started", "login"), (1, "HTTP 401: Bad credentials", "login"), (1, "HTTP 404: Not Found", "gone"), (1, "GraphQL: Could not resolve to a PullRequest", "gone"),
                                (1, "proxyconnect tcp", "net")):
            self.says["pr view"] = (code, said)
            with self.assertRaises(building.Unseen) as error:
                self.github.ask({"repo": "a/b", "pr": 7, "at": AT}, AT)
            self.assertEqual(str(error.exception), why)
        with unittest.mock.patch("building.shutil.which", lambda name: None), unittest.mock.patch("building.os.path.isfile", lambda file: False), self.assertRaises(building.Unseen) as error:
            self.github.gh("x")
        self.assertEqual(str(error.exception), "no_gh")


class Stand(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder, self.sent, self.at, self.asked = Path(temp.name), [], AT, 0
        self.answer, self.state, self.arrived, self.silent = {"state": "goes", "url": "u"}, "came", False, False
        self.sender = types.SimpleNamespace(size=lambda session: 10, came=lambda *a, **k: self.arrived, reply=self.reply)
        self.card = {"session": "s1", "col": "ok", "works": False, "reply": {"how": "closed"}}
        self.said = []
        self.builds = self.made()

    def made(self):
        builds = building.Builds(types.SimpleNamespace(sender=self.sender, waits=lambda session: self.silent), self.folder, types.SimpleNamespace(ask=self.ask))
        builds.begin = lambda job: job()
        return builds

    def ask(self, build, now):
        self.asked += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return dict(self.answer)

    def reply(self, given):
        if isinstance(self.state, Exception):
            raise self.state
        self.sent.append(given)
        return {"state": self.state}

    def tell(self, key="b1", **more):
        self.said.append({"id": key, "at": self.at, "repo": "a/b", "pr": 7, "commit": SHA, "title": "Рецепты 1.4.0", "session": "s1", **more})

    def go(self, seconds=60, step=30):
        for _ in range(seconds // step):
            self.at += step
            self.builds.step(self.said, [self.card] if self.card else [], self.at)

    def last(self):
        return self.builds.all[-1]

    def red(self):
        self.answer = {"state": "red", "url": "https://github.com/a/b/pull/7", "failed": ["tests"], "log": "AssertionError"}


class Watching(Stand):
    def test_nothing_is_asked_without_a_build_and_rarely_with_one(self):
        self.go(600)
        self.assertEqual(self.asked, 0)
        self.tell()
        self.go(600)
        self.assertEqual(self.asked, 10)
        self.assertTrue(self.builds.pending(self.at))
        self.answer = {"state": "green", "url": "u"}
        self.go(600)
        self.assertEqual((self.asked, self.last()["state"], self.sent), (11, "green", []))
        self.assertFalse(self.builds.pending(self.at))

    def test_a_failure_wakes_the_chat_once_and_the_second_one_calls_the_person(self):
        self.tell()
        self.red()
        self.go(600)
        self.assertEqual(len(self.sent), 1)
        for words in ("tests", "AssertionError", "PR 7", "Рецепты 1.4.0", "человек его не писал"):
            self.assertIn(words, self.sent[0]["text"])
        self.builds = self.made()           # after a new start nothing is told again
        self.go(600)
        self.assertEqual(len(self.sent), 1)
        self.tell("b2", commit="b" * 40)
        self.go(600)
        self.assertEqual((len(self.sent), self.last()["call"], self.last()["fails"]), (1, "twice", 2))
        self.answer = {"state": "green", "url": "u"}
        self.tell("b3")
        self.go(120)
        self.red()
        self.tell("b4")
        self.go(600)
        self.assertEqual((len(self.sent), self.last()["fails"]), (2, 1))          # a good one between them begins the count anew

    def test_who_is_not_woken(self):
        for card, why in (({**self.card, "reply": {"how": "limit"}, "col": "stuck"}, "limit"), ({**self.card, "col": "stuck"}, "stopped"), (None, "lost"), ({**self.card, "reply": {"how": "no"}}, "refused")):
            self.setUp()
            self.card = card
            self.tell()
            self.red()
            self.go(building.PATIENCE + 120)
            self.assertEqual((self.last().get("call"), self.sent), (why, []))
            self.assertFalse(self.builds.pending(self.at))

    def test_a_chat_that_works_gets_the_letter_when_its_turn_is_over(self):
        self.card.update(works=True, col="now")
        self.tell()
        self.red()
        self.go(3600)
        self.assertEqual(self.sent, [])
        self.assertTrue(self.builds.pending(self.at))
        self.card.update(works=False, col="ok")
        self.go(60)
        self.assertEqual(len(self.sent), 1)

    def test_the_chat_has_corrected_it_before_the_letter(self):
        self.card.update(works=True, col="now")
        self.tell()
        self.red()
        self.go(60)
        self.answer = {"state": "goes", "url": "u"}
        self.tell("b2", commit="b" * 40)
        self.card.update(works=False, col="ok")
        self.go(600)
        self.assertEqual(self.sent, [])

    def test_a_letter_that_nobody_saw_come(self):
        self.state = "unknown"
        self.tell()
        self.red()
        self.go(90)
        self.arrived = True
        self.builds = self.made()
        self.go(600)
        self.assertEqual(len(self.sent), 1)
        self.assertTrue(self.last()["told"])
        self.setUp()
        self.state = "unknown"
        self.tell()
        self.red()
        self.go(1800)
        self.assertEqual((len(self.sent), self.last()["call"]), (building.TRIES, "refused"))
        self.setUp()
        self.state = ValueError("no")
        self.tell()
        self.red()
        self.go(1800)
        self.assertEqual(self.last()["call"], "refused")

    def test_what_is_not_seen_is_neither_good_nor_bad(self):
        self.tell()
        self.answer = building.Unseen("net")
        self.go(3600)
        self.assertEqual((self.last()["state"], self.last()["blind"][0], self.sent), ("goes", "net", []))
        self.assertLess(self.asked, 14)
        self.assertFalse(self.builds.pending(self.at))          # the computer is not kept on for it
        self.answer = {"state": "green", "url": "u"}
        self.go(600)
        self.assertEqual((self.last()["state"], self.last()["blind"]), ("green", None))
        self.tell("b2", pr=8)
        self.answer = building.Unseen("gone")
        self.go(60)
        self.assertEqual((self.last()["state"], self.last()["why"]), ("off", "gone"))
        self.tell("b3", pr=9)
        self.answer = {}
        self.go(60)
        self.assertEqual(self.last()["blind"][0], "net")

    def test_the_computer_was_off(self):
        self.tell()
        self.go(60)
        self.builds, self.at = self.made(), self.at + 3 * 86400
        self.answer = {"state": "green", "url": "u"}
        self.go(60)
        self.assertEqual(self.last()["state"], "green")
        self.tell("b2")
        self.answer = {"state": "goes", "url": "u"}
        self.go(60)
        self.at += building.LONGEST
        self.go(60)
        self.assertEqual(self.last()["why"], "long")
        self.at += building.KEPT
        self.go(60)
        self.assertEqual(self.builds.all, [])

    def test_a_night_waits_for_a_build(self):
        offs = []
        with unittest.mock.patch("night.time.time", lambda: AT):
            watch = night.Night(self.folder / "night.json", None, lambda key: "", lambda key: True, None, lambda key: 0, offs.append, lambda now: self.builds.pending(now))
            watch.start([{**self.card, "col": "now", "works": True}], False, True)
        self.tell()
        for _ in range(60):
            self.go(30)
            watch.step([self.card], self.at)
        self.assertEqual(offs, [])
        self.answer = {"state": "green", "url": "u"}
        for _ in range(60):
            self.go(30)
            watch.step([self.card], self.at)
        self.assertEqual(len(offs), 1)


class Releasing(Stand):
    """What a chat has allowed: merge, and one release for all that is ready."""

    def setUp(self):
        super().setUp()
        self.merged, self.started, self.goes, self.last_run, self.refuses = [], [], False, 0, None
        self.states = {}            # {pr: what GitHub says of it}; the release is asked with a build that is dispatched
        self.builds.github = self.hub()

    def hub(self):
        return types.SimpleNamespace(ask=self.hears, merge=self.merge, releases=lambda repo, flow: ("main", self.goes, self.last_run), start=self.start)

    def hears(self, build, now):
        self.asked += 1
        if build.get("dispatched"):
            return {"state": self.states.get("release", "goes"), "url": "r", "follows": 9, **({"out": True} if self.states.get("release") == "green" else {"failed": ["app"], "log": ""} if self.states.get("release") == "red" else {})}
        return {"state": self.states.get(build["pr"], "goes"), "url": "u"}

    def merge(self, build):
        if self.refuses:
            raise self.refuses
        self.merged.append(build["pr"])
        return {"merged": self.at}

    def start(self, repo, flow, branch):
        if isinstance(self.goes, Exception):
            raise self.goes
        self.started.append((repo, flow, branch))

    def allow(self, key, pr, **more):
        self.tell(key, pr=pr, merge=True, release="release.yml", what=[f"Дело {pr}"], **more)

    def why(self):
        return [b.get("why") for b in self.builds.all]

    def test_without_a_word_nothing_is_merged(self):
        self.tell()
        self.states[7] = "green"
        self.go(600)
        self.assertEqual((self.merged, self.started, self.last()["state"]), ([], [], "green"))

    def test_only_merged(self):
        self.tell(merge=True)
        self.states[7] = "green"
        self.go(600)
        self.assertEqual((self.merged, self.started, self.last()["state"]), ([7], [], "green"))

    def test_two_chats_go_out_in_one_release_and_it_is_told_once(self):
        self.allow("b1", 7)
        self.allow("b2", 8, session="s2")
        self.states[7] = "green"
        self.go(300)
        self.assertEqual((self.merged, self.started, self.why()), ([7], [], ["together", None]))
        self.states[8] = "green"
        self.go(300)
        self.assertEqual((self.merged, self.started), ([7, 8], [("a/b", "release.yml", "main")]))
        self.assertTrue(self.builds.pending(self.at))
        self.builds = self.made()           # a new start does not begin it again
        self.builds.github = self.hub()
        self.states["release"] = "green"
        self.go(300)
        self.assertEqual((len(self.started), [b["state"] for b in self.builds.all]), (1, ["green", "green"]))
        rows = [{**r, "shown": "garden"} for r in self.builds.shown(self.at)]
        news = self.builds.news(rows, {})
        self.assertEqual([(x["why"], sorted(x["more"].splitlines())) for x in news], [("build-out", ["• Дело 7", "• Дело 8"])])
        self.assertEqual(self.builds.news(rows, {news[0]["id"]: 1}), [])

    def test_a_common_release_that_fails_wakes_one_chat(self):
        self.allow("b1", 7, session="s2")
        self.allow("b2", 8)
        self.states.update({7: "green", 8: "green", "release": "red"})
        self.go(600)
        self.assertEqual([x["session"] for x in self.sent], ["s1"])
        self.assertEqual([b["state"] for b in self.builds.all], ["red", "red"])

    def test_who_is_late_does_not_hold_the_release_for_ever(self):
        self.allow("b1", 7)
        self.allow("b2", 8, session="s2")
        self.states[7] = "green"
        self.go(building.TOGETHER + 300)
        self.assertEqual(len(self.started), 1)

    def test_a_release_goes_on_already(self):
        self.goes = True
        self.allow("b1", 7)
        self.states[7] = "green"
        self.go(600)
        self.assertEqual((self.started, self.why()), ([], ["queue"]))
        self.goes = False
        self.go(120)
        self.assertEqual(len(self.started), 1)

    def test_somebody_has_released_it_by_hand(self):
        self.goes = True
        self.allow("b1", 7)
        self.states[7] = "green"
        self.go(120)
        self.last_run = self.at + 5
        self.go(120)
        self.assertEqual((self.started, self.last()["dispatched"]), ([], self.last_run))

    def test_the_person_wants_to_wait(self):
        self.said.append({"id": "h1", "at": self.at, "repo": "a/b", "hold": True})
        self.allow("b1", 7)
        self.states[7] = "green"
        self.go(600)
        self.builds.fold(True)
        self.builds = self.made()
        self.builds.github = self.hub()
        self.go(3600)
        self.assertEqual((self.merged, self.started, self.why(), self.builds.pending(self.at)), ([7], [], ["hold"], False))
        self.said.append({"id": "h2", "at": self.at, "repo": "a/b", "hold": False})
        self.go(120)
        self.assertEqual(len(self.started), 1)

    def test_what_github_refuses_goes_to_the_chat(self):
        self.refuses = building.Refused("the pull request is in conflict with the main branch")
        self.allow("b1", 7)
        self.states[7] = "green"
        self.go(300)
        self.assertEqual((self.started, len(self.sent)), ([], 1))
        self.assertIn("in conflict", self.sent[0]["text"])
        self.assertIn("слияние PR", self.sent[0]["text"])
        self.setUp()
        self.builds.github.start = unittest.mock.Mock(side_effect=building.Refused("HTTP 422"))
        self.allow("b1", 7)
        self.states[7] = "green"
        self.go(300)
        self.assertIn("запуск выпуска", self.sent[0]["text"])
        self.assertEqual((self.last()["state"], self.last()["fails"]), ("red", 1))

    def test_no_room_no_release_and_no_letter(self):
        """What is not written down is not done, and the look of the board goes on to the next one."""
        full = unittest.mock.patch.object(building.keeping, "write", side_effect=texts.Refusal("board.not_saved", error="full"))
        self.allow("b1", 7)
        self.states[7] = "green"
        with full:
            self.go(600)
            self.assertEqual((self.started, self.builds.trouble.key, bool(self.last().get("dispatched"))), ([], "board.not_saved", False))
        self.go(300)
        self.assertEqual((self.started, self.builds.trouble), ([("a/b", "release.yml", "main")], None))
        self.builds = self.made()
        self.builds.github = self.hub()
        self.go(300)
        self.assertEqual(len(self.started), 1)
        self.states["release"] = "red"
        with full:
            self.go(300)
            self.assertEqual(self.sent, [])
        self.go(300)
        self.assertEqual(len(self.sent), 1)


    def test_damaged_lines_neither_release_nor_begin_anything(self):
        file, line = self.folder / "builds.jsonl", lambda **x: json.dumps({"at": AT + 5, "repo": "a/b", **x}).encode()
        ready = dict(pr=7, commit=SHA, merge=True, release="release.yml", title="x")
        go = line(id="h2", hold=False)
        file.write_bytes(b"\n".join([line(id="h1", at=AT, hold=True), go[:-1], go[:-4], go.replace(b"h2", b"h\xd0"), go.replace(b"a/b", b"a/b\xd0"), line(id="h3", hold=None, **ready), line(id="h4", hold="false", **ready),
                                     line(id="b1", **{**ready, "title": "@"}).replace(b"@", b"\xd0"), line(id="b2", **ready)[:-1], go[:20] + line(id="b3", **ready)]) + b"\n")
        self.said = building.told(file)
        self.states[7] = "green"
        self.go(600)
        self.assertEqual(([x["id"] for x in self.said], self.builds.holds["a/b"][1], self.builds.all, self.merged, self.started), (["h1"], True, [], [], []))
        mark.write(file, json.loads(go))            # the whole word is heard
        self.said = building.told(file)
        self.go()
        self.assertFalse(self.builds.holds["a/b"][1])


class InTheBoard(Made):
    def test_a_finished_chat_hears_of_its_build(self):
        key, sent = "0" * 8 + "-0000-0000-0000-" + "0" * 12, []
        self.log(key, (5, "user", "Сделай печать"), (4, "text", "Готово."))
        self.assertEqual(self.card(key)["col"], "ok")
        self.board.builds.begin = lambda job: job()
        self.board.builds.github = types.SimpleNamespace(ask=lambda build, now: {"state": "red", "url": "u", "failed": ["tests"], "log": ""})
        self.board.sender.reply = lambda given: sent.append(given) or {"state": "came"}
        (self.home / "builds.jsonl").write_text(json.dumps({"id": "b1", "at": self.now - 60, "repo": "a/b", "pr": 7, "title": "Печать", "session": key}) + "\n", encoding="utf-8")
        for _ in range(3):
            self.board.refresh()
        self.assertEqual([x["session"] for x in sent], [key], self.board.builds.all)
        data = self.board.data
        self.assertEqual(([r["kind"] for r in data["builds"]["rows"]], data["cards"][0]["build"]["kind"]), (["fix"], "fix"))
        self.assertTrue(json.loads((self.home / "board-builds.json").read_text(encoding="utf-8"))[0]["told"])


    def test_a_build_the_chat_cannot_mend_waits_for_the_person(self):
        key, answer = "0" * 8 + "-0000-0000-0000-" + "0" * 12, {"state": "red", "url": "https://github.com/a/b/pull/7", "failed": ["tests"], "log": "", "fails": 2}
        self.log(key, (5, "user", "Сделай печать"), (4, "text", "Готово."))
        self.board.builds.begin = lambda job: job()
        self.board.builds.github = types.SimpleNamespace(ask=lambda build, now: dict(answer))
        row = {"id": "b1", "at": self.now - 60, "repo": "a/b", "pr": 7, "title": "Печать", "session": key, "what": ["На одной странице"], "state": "goes", "fails": 1}
        self.board.builds.all = [row]
        self.card(key)
        card = self.card(key)
        self.assertEqual((card["col"], card["build"]["why"], card["watch"], night.stage(card)), ("stuck", "twice", None, "asks"))
        state = self.board.state()
        self.assertEqual([w["why"] for w in state["waits"]], ["stuck"])
        self.assertEqual([(t["why"], t["more"]) for t in state["troubles"]], [("build-bad", "tests")])
        self.board.told_of.add([t["id"] for t in state["troubles"]], self.now)
        self.assertNotIn("troubles", self.board.state())
        self.log(key, (-1, "user", "Дальше"), (-1.1, "text", "Исправил."))           # the person has answered
        self.assertEqual(self.card(key)["col"], "ok")
        row.update(state="green", call=None, out=True)
        self.card(key)
        self.assertEqual([(t["why"], t["more"], t["url"]) for t in self.board.state()["troubles"]], [("build-out", "• На одной странице", "https://github.com/a/b/pull/7")])
        self.board.builds.fold(True)
        self.assertTrue(self.restarted().builds.folded)


class Saying(unittest.TestCase):
    """mark.py build, and how its line is read."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        for patch in (unittest.mock.patch("mark.data", lambda: self.home), unittest.mock.patch("mark.store", lambda home=None: self.home / "board.jsonl"),
                      unittest.mock.patch("mark.asked", lambda *command: SHA if "HEAD" in command else "https://github.com/a/b.git"),
                      unittest.mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "s1"})):
            patch.start()
            self.addCleanup(patch.stop)
        (self.home / "board-builds.json").write_text("[]")

    def say(self, *words):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                return mark.main(["build", *words]), out.getvalue()
            except SystemExit as end:
                return end.code, out.getvalue()

    def test_it_is_told_and_read(self):
        self.assertEqual(self.say("--pr", "7", "--title", "Рецепты 1.4.0", "--what", "Печать", "--what", "Список")[0], 0)
        self.assertEqual(self.say("--workflow", "release.yml", "--title", "Выпуск")[0], 0)
        first, second = building.told(self.home / "builds.jsonl")
        self.assertEqual({k: first[k] for k in ("repo", "pr", "commit", "what", "session")}, {"repo": "a/b", "pr": 7, "commit": SHA, "what": ["Печать", "Список"], "session": "s1"})
        self.assertEqual((second["workflow"], "commit" in second), ("release.yml", False))

    def test_what_is_allowed_and_the_word_to_wait(self):
        self.assertEqual(self.say("--pr", "7", "--title", "x", "--merge", "--release", "release.yml")[0], 0)
        with contextlib.redirect_stdout(io.StringIO()):
            mark.main(["hold"])
            mark.main(["go"])
        one, hold, go = building.told(self.home / "builds.jsonl")
        self.assertEqual((one["merge"], one["release"], hold["hold"], go["hold"], go["repo"]), (True, "release.yml", True, False, "a/b"))
        for words in (["--merge", "--run", "5", "--title", "x"], ["--pr", "7", "--title", "x", "--release", "release.yml"], ["--pr", "7", "--title", "x", "--merge", "--commit", "abc"]):
            self.assertEqual(self.say(*words)[0], 2, words)

    def test_what_is_refused(self):
        for words in (["--pr", "7"], ["--title", "x"], ["--pr", "7", "--run", "8", "--title", "x"], ["--workflow", "../x", "--title", "x"], ["--pr", "7", "--title", "x", "--repo", "b"]):
            self.assertEqual(self.say(*words)[0], 2, words)
        self.assertFalse((self.home / "builds.jsonl").exists())

    @unittest.skipUnless(os.name == "nt", "only there the program is surely the one that watches")
    def test_nobody_watches(self):
        (self.home / "board-builds.json").unlink()
        code, said = self.say("--pr", "7", "--title", "x")
        self.assertEqual(code, 1)
        self.assertIn("Дождись сборки сам", said)

    def test_a_damaged_line_is_passed_over(self):
        good = {"id": "x", "at": AT, "repo": "a/b", "run": 5, "title": "x"}
        rows = ["{", "[]", json.dumps({**good, "repo": "-x"}), json.dumps({**good, "pr": 7}), json.dumps({**good, "what": [1]}), json.dumps({**good, "merge": True}), json.dumps(good)]
        (self.home / "builds.jsonl").write_text("\n".join(rows), encoding="utf-8")
        self.assertEqual(building.told(self.home / "builds.jsonl"), [good])
        self.assertEqual(building.told(self.home / "none"), [])

    def test_a_torn_line_between_whole_ones(self):
        file, append = self.home / "builds.jsonl", mark.append
        good = {"id": "x", "at": AT, "repo": "a/b", "run": 5, "title": "Печать\u2028и\u0085список"}
        mark.write(file, good)
        with open(file, "ab") as out:
            out.write(json.dumps({**good, "id": "spoilt"}, ensure_ascii=False).encode().replace("П".encode(), b"\xd0") + b'\n\n{"id": "half')

        def late(path, body):
            with open(path, "ab") as out:
                out.write(b'{"id":"interrupted')
            return append(path, body)
        with unittest.mock.patch.object(mark, "append", late):
            mark.write(file, {**good, "id": "y"})
        self.assertEqual(building.told(file), [good, {**good, "id": "y"}])


if __name__ == "__main__":
    unittest.main()
