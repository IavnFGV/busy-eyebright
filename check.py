"""Before a commit: the skill is whole, and nothing personal is in the files."""
import re
import subprocess
import sys
from pathlib import Path

root, bad = Path(__file__).resolve().parent, []
head = (root / "skills/board/SKILL.md").read_text(encoding="utf-8").split("---")[1]
if "name: board" not in head or "description: " not in head:
    bad.append("skills/board/SKILL.md: name and description")
secret = re.compile(r"sk-ant-|gh[pousr]_[A-Za-z0-9]{20}|github_pat_|-----BEGIN|[\w.+-]+@(?!example\.com|anthropic\.com)[\w-]+\.(com|ru|net|org)|C:[\\/]+Users[\\/]+\w\w|/home/(?!a/)[a-z]\w+/")
for name in subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True).stdout.splitlines():
    file = root / name
    if file.suffix in (".ttf", ".png", ".ico") or name in ("check.py", "board/OFL.txt") or not file.is_file():
        continue
    for n, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
        if secret.search(line):
            bad.append(f"{name}:{n}: a key or something personal")
print("\n".join(bad) or "ok")
sys.exit(bool(bad))
