#!/usr/bin/env bash
# Установка в Linux и WSL: команда busy-eyebright и её второе имя claude-board (только в Linux), навык board. В Linux доска запускается вместе с Claude Code.
# В WSL запускать из копии в Windows, тогда доска одна на весь компьютер: /mnt/d/projects/busy-eyebright/install.sh
set -euo pipefail
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
link() {
  mkdir -p "$(dirname "$2")"
  if [ -e "$2" ] && [ ! -L "$2" ]; then echo "занято, не трогаю: $2"; return; fi
  ln -sfn "$1" "$2"; echo "ссылка $2"
}
chmod +x "$repo/bin/claude-board" "$repo/bin/busy-eyebright" 2>/dev/null || true
# Из копии в Windows доску запускает сам Windows, вторая в WSL не нужна.
case "$repo" in /mnt/*) ;; *)
  for name in busy-eyebright claude-board; do link "$repo/bin/$name" "$HOME/.local/bin/$name"; done ;;
esac
link "$repo/skills/board" "$HOME/.claude/skills/board"
link "$repo/skills/board" "$HOME/.codex/skills/board"
# В WSL это только убирает прежний хук: доску запускает Windows.
python3 "$repo/bin/claude-board" --autostart
