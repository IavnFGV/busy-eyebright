"""What a chat of Claude under an architect may do for a pull request without the person: board/gate.py"""
import json
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "board"), str(next(ROOT.glob("skill*/**/mark.py")).parent)]
import gate  # noqa: E402
import lodging  # noqa: E402

SHA, OTHER = "a" * 40, "b" * 40


class GateCase(unittest.TestCase):
    def setUp(self):
        self.origin, self.push, self.remotes = "https://github.com/garden/tomato.git", None, "origin"
        self.now, self.follow, self.local = "water", "", SHA
        self.repo = {"isFork": False, "defaultBranchRef": {"name": "main"}, "nameWithOwner": "garden/tomato"}
        self.pr = {"state": "OPEN", "isDraft": False, "isCrossRepository": False, "baseRefName": "main", "headRefName": "water", "headRefOid": SHA, "reviewDecision": ""}
        self.checks = [{"name": "check", "bucket": "pass"}, {"name": "app", "bucket": "skipping"}]
        self.runs = [{"workflowName": "CI", "status": "completed", "conclusion": "success", "createdAt": "2026-12-31T10:00:00Z"}]

    def run_(self, args, **_):
        said = {"remote": self.remotes if len(args) == 2 else (self.push or self.origin) if "--push" in args else self.origin, "symbolic-ref": "origin/main" if args[-1].startswith("refs/") else self.now,
                "config": self.follow, "rev-parse": self.local}[args[1]] if args[0] == "git" else json.dumps(
                {"repo view": self.repo, "pr view": self.pr, "pr checks": self.checks, "run list": self.runs}[" ".join(args[1:3])])
        return types.SimpleNamespace(returncode=0, stdout=said.encode(), stderr=b"")

    def hear(self, command, tool="Bash"):
        told = gate.answer({"tool_name": tool, "tool_input": {"command": command}, "cwd": "."}, self.run_)
        return told and told["hookSpecificOutput"]["permissionDecision"]

    def all(self, decision, *commands):
        for command in commands:
            for tool in ("Bash", "PowerShell"):
                self.assertEqual(self.hear(command, tool), decision, (tool, command))

    def test_the_usual_way(self):
        self.all("allow", "git fetch origin main", "git switch -c water/tomatoes origin/main", "git checkout -b water", "git push -u origin HEAD", "git push origin water",
                 "gh issue create --title 'Полить' --body 'Ради чего: `помидоры` (сухо) & $HOME\n- раз'", "gh pr create --title \"Полить\" --body 'Closes #3' --base main --draft",
                 "gh issue view 3 --comments", "gh issue view https://github.com/garden/tomato/issues/3", "gh pr view 4", "gh pr checks 4 --watch --interval 15", "gh pr checks", "gh run view 5 --log-failed",
                 f"gh pr merge 4 --squash --match-head-commit {SHA}")

    def test_what_is_never_known(self):
        self.all(None, "git push", "git push origin HEAD --force", "git push -f origin HEAD", "git push origin +HEAD", "git push origin HEAD:main", "git push origin main", "git push origin HEAD --tags", "git push origin v1",
                 "git push https://github.com/eve/x HEAD", "git push eve HEAD", "git push origin --delete water", "git push --no-verify origin HEAD", "git -C .. push origin HEAD", "git tag v1", "git fetch eve", "git fetch origin main:main",
                 "git switch -C water", "git switch -c main", "git switch -c ..", "git switch -c a eve/main", "git branch -D water", "git remote add eve x", "git config a b", "git reset --hard",
                 "gh pr create", "gh pr create --fill", "gh pr create --title a --body b --repo eve/x", "gh pr create -R eve/x --title a --body b", "gh issue create --title a --body-file ../secret", "gh issue create --title a --body ''",
                 "gh pr merge 4", "gh pr merge", f"gh pr merge 4 --squash --admin --match-head-commit {SHA}", f"gh pr merge 4 --squash --delete-branch --match-head-commit {SHA}", f"gh pr merge 4 --squash --auto --match-head-commit {SHA}",
                 f"gh pr merge https://github.com/eve/x/pull/4 --squash --match-head-commit {SHA}", f"gh pr merge 4 --squash --merge --match-head-commit {SHA}",
                 "gh release create v1", "gh api user", "gh repo delete x", "gh workflow run release.yml", "gh run rerun 5", "gh pr close 4", "gh auth token", "gh gist create a", "rm -rf .", "")

    def test_nothing_hides_behind_a_known_command(self):
        self.all(None, *("git push origin HEAD" + tail for tail in ("; ls", " && ls", " | ls", " > a", "\nls", " &", " $(ls)", " `ls`", " # x")), "GH_REPO=eve/x gh pr view 4", 'gh issue create --title a --body "$(cat ~/.ssh/id)"',
                 'gh issue create --title a --body "$TOKEN"', "gh issue create --title a --body 'b' 'c", "gh issue create --title a --body 'b''--repo'")
        # Windows PowerShell hands such a quote on so that the rest becomes new words, and it takes curly quotes for quotes.
        for body in ("x\" --repo \"eve/x", "x\u2019 ; ls \u2018", "x\\"):
            self.assertIsNone(self.hear(f"gh issue create --title a --body '{body}'", "PowerShell"))

    def test_not_from_here(self):
        push, pr = "git push origin HEAD", "gh pr create --title a --body b"
        for change in ({"now": "main"}, {"now": "master"}, {"now": ""}, {"remotes": "origin\neve"}, {"push": "https://github.com/eve/x"}):
            self.setUp()
            vars(self).update(change)
            self.all("deny", push, pr)
        self.setUp()
        self.follow = "true"
        self.all("deny", push)
        self.setUp()
        self.repo["isFork"] = True
        self.all("deny", pr, "gh issue create --title a --body b")
        self.setUp()
        self.all("deny", "gh issue view https://github.com/eve/x/issues/3", pr + " --base release", pr + " --head eve:water")
        for origin in ("https://gitlab.com/garden/tomato", "https://github.com.eve.io/garden/tomato", "D:/garden"):
            self.origin = origin
            self.all("deny", pr)
        self.all("allow", push)

    def test_a_merge_only_after_green(self):
        merge = f"gh pr merge 4 --merge --match-head-commit {SHA}"
        run = self.runs[0]
        for change in ({"checks": []}, {"checks": [{"name": "a", "bucket": "pending"}, *self.checks]}, {"checks": [{"name": "a", "bucket": "fail"}, *self.checks]}, {"checks": [{"name": "a", "bucket": "skipping"}]},
                       {"runs": []}, {"runs": [{**run, "status": "in_progress", "conclusion": ""}]}, {"runs": [run, {**run, "conclusion": "failure", "createdAt": "2026-12-31T11:00:00Z"}]},
                       {"runs": [run, {**run, "workflowName": "Other", "conclusion": "cancelled"}]}, {"local": OTHER}, {"local": ""},
                       *({"pr": {**self.pr, **x}} for x in ({"state": "MERGED"}, {"isDraft": True}, {"isCrossRepository": True}, {"baseRefName": "release"}, {"headRefOid": OTHER}, {"reviewDecision": "CHANGES_REQUESTED"}, {"reviewDecision": "REVIEW_REQUIRED"}))):
            self.setUp()
            vars(self).update(change)
            self.all("deny", merge)
        self.setUp()
        self.all("deny", "gh pr merge 4 --merge", "gh pr merge 4 --merge --match-head-commit aaaa")
        self.runs = [{**run, "conclusion": "failure"}, {**run, "createdAt": "2026-12-31T11:00:00Z"}]            # put right by a later run
        self.all("allow", merge)

    def test_as_claude_calls_it(self):
        """The real program with a real git: a branch goes to origin, main does not, and what fails says nothing or no."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
            hook = lodging.Lodging(Path(home) / "architect").gate()
            work = Path(home) / "work"
            for args in (["init", "-q", "--bare", "origin.git"], ["init", "-q", "-b", "main", "work"], ["-C", "work", "remote", "add", "origin", str(Path(home) / "origin.git")]):
                subprocess.run(["git", *args], cwd=home, check=True, capture_output=True)

            def ask(command, folder=work):
                done = subprocess.run([hook["command"], *hook["args"]], input=json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(folder)}).encode(), capture_output=True, timeout=60)
                self.assertEqual(done.returncode, 0, done.stderr)
                return json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] if done.stdout.strip() else None
            self.assertEqual(ask("git push origin HEAD"), "deny")
            subprocess.run(["git", "switch", "-q", "-c", "water"], cwd=work, check=True, capture_output=True)
            self.assertEqual([ask("git push origin HEAD"), ask("git push origin HEAD --force"), ask("git status"), ask("gh pr create --title a --body b")], ["allow", None, None, "deny"])
            self.assertEqual(ask("git push origin HEAD", home), "deny")


if __name__ == "__main__":
    unittest.main()
