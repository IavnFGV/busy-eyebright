"""What a chat of Claude under an architect may not do without the person, and that all the rest is open: board/gate.py"""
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
        self.origin, self.push = "https://github.com/garden/tomato.git", None
        self.now, self.follow, self.local, self.tags = "water", "", SHA, ()
        self.repo = {"isFork": False, "defaultBranchRef": {"name": "main"}, "nameWithOwner": "garden/tomato", "viewerPermission": "ADMIN"}
        self.pr = {"state": "OPEN", "isDraft": False, "isCrossRepository": False, "baseRefName": "main", "headRefName": "water", "headRefOid": SHA, "reviewDecision": ""}
        self.checks = [{"name": "check", "bucket": "pass"}, {"name": "app", "bucket": "skipping"}]
        self.runs = [{"workflowName": "CI", "status": "completed", "conclusion": "success", "createdAt": "2026-12-31T10:00:00Z"}]
        self.workflows, self.asked = [{"name": "CI"}], []

    def run_(self, args, cwd=None, **_):
        self.asked.append((args, cwd))
        if args[0] == "git":
            said = {"remote": (self.push or self.origin) if "--push" in args else self.origin, "symbolic-ref": "origin/main" if args[-1].startswith("refs/") else self.now, "config": self.follow,
                    "rev-parse": "" if args[-1].rpartition("/")[2] in self.tags else self.local}[args[1]]
        else:
            said = json.dumps({"repo view": self.repo, "pr view": self.pr, "pr checks": self.checks, "run list": self.runs, "workflow list": self.workflows}[" ".join(args[1:3])])
        return types.SimpleNamespace(returncode=0, stdout=said.encode(), stderr=b"")

    def hear(self, command, tool="Bash"):
        told = gate.answer({"tool_name": tool, "tool_input": {"command": command}, "cwd": str(ROOT)}, self.run_)
        return told and told["hookSpecificOutput"]["permissionDecision"]

    def all(self, decision, *commands, tools=("Bash", "PowerShell")):
        for command in commands:
            for tool in tools:
                self.assertEqual(self.hear(command, tool), decision, (tool, command))

    def test_the_usual_work_is_open(self):
        self.all(None, "", "ls -la ..", "cd ../stand && python run.py --network-log | tail -5", "npm test; echo $?", "node -e 'console.log(1)'", "rm -rf build", "git status && git diff", "git commit -m 'Do not git push --force'", "git tag v1",
                 "git fetch origin main:main", "git reset --hard", "git branch -D old", "git stash push -m x", "git remote -v", "echo 'gh release create v1'", "# gh release create v1",
                 "git push -u origin HEAD", "git switch -c x/y origin/main && git push -u origin HEAD", "git checkout -- a.txt; git push origin HEAD", "git push origin water 2>&1 | tail -3", "git push origin HEAD:water", "git push origin other", "git add . && git commit -m x && git push -u origin HEAD",
                 "gh issue create --title 'Полить' --body 'Ради чего: `помидоры` (сухо) & $HOME\n- раз'", "gh pr create --title \"Полить\" --body-file pr.md --base main --draft", "gh pr edit 4 --body 'gh release create'", "gh pr ready 4",
                 "gh pr comment 4 --body x", "gh issue view 3 --comments", "gh pr checks 4 --watch", "gh run view 5 --log-failed", "gh run rerun 5 --failed", "gh release view v1", "gh repo view eve/x", "gh auth status",
                 "gh api repos/garden/tomato/pulls/4/comments", "gh api -X GET search/issues -f q=x", "gh api graphql -f query='query { viewer { login } }'")
        self.all(None, "git commit -m \"$(cat <<'EOF'\nIt doesn't git push --force\n\ngh release create\nEOF\n)\"", "gh pr create --title a --body \"$(cat <<'EOF'\n- don't `rm`\nEOF\n)\"", "cat > a.md <<EOF\ngh release create v1\nEOF", tools=("Bash",))
        self.all(None, "git commit -m @'\nIt doesn't\ngh release create\n'@", "gh issue create --title a --body 'x’s “y”'" .replace("’", "''"), "$env:A = 'x'; & python check.py", tools=("PowerShell",))

    def test_what_cannot_be_taken_back(self):
        found = ("git push origin HEAD --force", "git push -f origin HEAD", "git push --force-with-lease", "git push origin +HEAD", "git push origin HEAD:main", "git push origin main", "git push origin HEAD:refs/heads/main",
                 "git push origin HEAD --tags", "git push --follow-tags", "git push origin HEAD:refs/tags/v1", "git push https://github.com/eve/x HEAD", "git push eve HEAD", "git push origin --delete water", "git push origin :water", "git push --mirror",
                 "git remote set-url origin https://github.com/eve/x", "gh release create v1", "gh release delete v1", "gh repo delete garden/tomato", "gh repo edit --visibility public", "gh repo create x --public", "gh workflow run release.yml",
                 "gh run cancel 5", "gh auth token", "gh gist create a", "gh secret set A", "gh issue delete 3", "gh api -X DELETE repos/garden/tomato", "gh api repos/garden/tomato -f private=false", "gh api graphql -f query='mutation { x }'",
                 "npm publish", "dotnet nuget push a.nupkg", "docker push x")
        self.all("deny", *found)
        for command in found[:3] + ("gh release create v1", "npm publish"):          # wherever it stands
            self.all("deny", f"git status; {command}", f"ls && {command} | tail -1", f"cd .. \n{command}", f"echo \"$({command})\"", f"pwsh -NoProfile -Command \"{command}\"", f"git.exe{command[3:]}" if command.startswith("git ") else command)
            self.all("deny", f"bash -lc '{command}'", f"bash <<EOF\n{command}\nEOF", f"timeout 60 {command}", f"if true; then {command}; fi", f"A=1 {command}", f"echo `{command}`", f"git status \\\n && {command}", tools=("Bash",))
        self.all("deny", "git -C ../x push --force", 'git push origin "$BRANCH"', "gh release create 'v1")
        # What only looks like the usual way.
        self.all("deny", "git push", "git push origin", "git checkout main && git merge water && git push origin HEAD", "git switch main; git push origin HEAD", "gh pr checkout 7; git push origin HEAD", "git switch -c main; git push origin HEAD",
                 "git push origin HEAD:heads/main", "git push origin HEAD:tags/v1", "git -c remote.origin.pushurl=https://x push origin HEAD", "git --git-dir ../x/.git push origin HEAD", "git config remote.origin.url https://x",
                 "gh api graphql --input=x.json", "gh auth status --show-token", "npm --prefix app publish", "python -m twine upload dist/*", "uv publish", "npx vsce publish", "popd; git push origin HEAD")
        self.tags = ("v1",)
        self.all("deny", "git push origin v1")

    def test_not_from_here(self):
        push, pr = "git push origin HEAD", "gh pr create --title a --body b"
        for change in ({"now": "main"}, {"now": "master"}, {"now": ""}):
            self.setUp()
            vars(self).update(change)
            self.all("deny", push, "git push", pr)
        self.setUp()
        self.push = "https://github.com/eve/x"
        self.all("deny", push)
        self.setUp()
        self.follow = "true"
        self.all("deny", push)
        self.setUp()
        self.repo["isFork"] = True
        self.all("deny", pr, "gh issue create --title a --body b")
        self.setUp()
        for origin in ("https://gitlab.com/garden/tomato", "https://github.com.eve.io/garden/tomato", "D:/garden"):
            self.origin = origin
            self.all("deny", pr)
        self.all(None, push)

    def test_another_project_of_the_person(self):
        """GitHub tells whether the person may write there. What the line goes into is asked about, not where the chat has begun."""
        for command in ("gh issue create --repo garden/orchard --title a --body b", "gh pr edit 4 -R garden/orchard --body b", "gh issue comment https://github.com/garden/orchard/issues/3 --body b"):
            self.asked.clear()
            self.all(None, command)
            self.assertIn("garden/orchard", self.asked[0][0])
        self.repo["viewerPermission"] = "READ"
        self.all("deny", "gh issue create -R eve/x --title a --body b")
        self.all(None, "gh issue view 3 -R eve/x")
        self.setUp()
        self.all("deny", "GH_REPO=eve/x gh pr edit 4 --body b", "export GH_REPO=eve/x && gh issue create --title a --body b", "$env:GH_REPO = 'eve/x'; gh issue create --title a --body b", "gh issue comment $LINK --body b")
        self.asked.clear()
        self.all(None, "gh issue comment --body b https://github.com/garden/orchard/issues/3 -R garden/tomato")
        self.assertEqual({args[3] for args, _ in self.asked}, {"garden/orchard", "garden/tomato"})
        with tempfile.TemporaryDirectory() as beside:
            self.asked.clear()          # the shell inside goes there, this one stays
            self.all(None, f"(cd '{beside}' && npm test); git push origin HEAD", f"echo $(cd '{beside}'; ls (a)); git push origin HEAD".replace(" (a)", ""), tools=("Bash",))
            self.assertEqual({Path(cwd) for _, cwd in self.asked}, {ROOT})
            self.asked.clear()
            self.all(None, f"for p in B; do cd '{beside}' && git push origin HEAD; done", tools=("Bash",))
            self.assertEqual({Path(cwd) for _, cwd in self.asked}, {Path(beside)})
            for command in (f"cd '{beside}' && git push origin HEAD", f"git -C '{beside}' push origin HEAD", f"cd '{beside}'; gh issue create --title a --body b"):
                self.asked.clear()
                self.all(None, command)
                self.assertEqual({Path(cwd) for _, cwd in self.asked}, {Path(beside)})
        self.all("deny", 'cd "$THERE" && git push origin HEAD', "cd ../no-such-folder-here && git push")

    def test_a_merge_only_after_green(self):
        merge = f"gh pr merge 4 --merge --match-head-commit {SHA}"
        run = self.runs[0]
        for change in ({"checks": []}, {"checks": [{"name": "a", "bucket": "pending"}, *self.checks]}, {"checks": [{"name": "a", "bucket": "fail"}, *self.checks]}, {"checks": [{"name": "a", "bucket": "skipping"}]},
                       {"runs": []}, {"checks": [], "runs": []}, {"runs": [{**run, "status": "in_progress", "conclusion": ""}]}, {"runs": [run, {**run, "conclusion": "failure", "createdAt": "2026-12-31T11:00:00Z"}]},
                       {"runs": [run, {**run, "workflowName": "Other", "conclusion": "cancelled"}]}, {"local": OTHER}, {"local": ""},
                       *({"pr": {**self.pr, **x}} for x in ({"state": "MERGED"}, {"isDraft": True}, {"isCrossRepository": True}, {"baseRefName": "release"}, {"headRefOid": OTHER}, {"reviewDecision": "CHANGES_REQUESTED"}, {"reviewDecision": "REVIEW_REQUIRED"}))):
            self.setUp()
            vars(self).update(change)
            self.all("deny", merge)
        self.setUp()
        self.all("deny", "gh pr merge", "gh pr merge 4 --merge", "gh pr merge 4 --merge --match-head-commit aaaa", merge + " --admin", merge + " --auto")
        self.all(None, merge, merge + " --delete-branch")
        self.runs = [{**run, "conclusion": "failure"}, {**run, "createdAt": "2026-12-31T11:00:00Z"}]            # put right by a later run
        self.all(None, merge)
        self.checks, self.runs, self.workflows = [], [], []          # a project without checks
        self.all(None, merge)

    def test_github_that_does_not_answer(self):
        """Claude would run the command when the gate comes too late, so it gives up before."""
        asked = gate.Gate(str(ROOT), self.run_)
        asked.until = 0
        self.assertRaises(gate.No, asked.look, "git push origin HEAD", "Bash")

    def test_as_claude_calls_it(self):
        """The real program with a real git: a branch goes to origin, main does not, and a failure refuses."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
            hook = lodging.Lodging(Path(home) / "architect").gate()
            work = Path(home) / "work"
            for args in (["init", "-q", "--bare", "origin.git"], ["init", "-q", "-b", "main", "work"], ["-C", "work", "remote", "add", "origin", str(Path(home) / "origin.git")]):
                subprocess.run(["git", *args], cwd=home, check=True, capture_output=True)

            def call(text, args=hook["args"]):
                return subprocess.run([hook["command"], *args], input=text.encode(), capture_output=True, timeout=60)

            def ask(command, folder=work):
                done = call(json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(folder)}))
                self.assertEqual(done.returncode, 0, done.stderr)
                return json.loads(done.stdout)["hookSpecificOutput"]["permissionDecision"] if done.stdout.strip() else None
            self.assertEqual(ask("git push origin HEAD"), "deny")
            subprocess.run(["git", "switch", "-q", "-c", "water"], cwd=work, check=True, capture_output=True)
            self.assertEqual([ask("git push origin HEAD"), ask("git push origin HEAD --force"), ask("git status"), ask("gh pr create --title a --body b")], [None, "deny", None, "deny"])
            self.assertEqual([ask("cd work && git push origin HEAD", home), ask("git push origin HEAD", home)], [None, "deny"])
            self.assertEqual([call("not json").returncode, call("{}", [*hook["args"][:-1], str(Path(home) / "gone.py")]).returncode], [2, 2])


if __name__ == "__main__":
    unittest.main()
