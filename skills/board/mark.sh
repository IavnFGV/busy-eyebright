#!/bin/sh
# mark.py for Linux, WSL and Git Bash. In Windows it takes Python of the installed program, then the one from PATH (3.8+).
here="$(dirname "$0")"
case "$(uname -s)" in
MINGW* | MSYS* | CYGWIN*)
  file="$(cygpath -w "$here/mark.py")"
  export MSYS2_ARG_CONV_EXCL='*' # a note may begin with a slash
  own="$(cygpath -u "${LOCALAPPDATA:-/}")/busy-eyebright/python/python.exe"
  if [ -x "$own" ]; then exec "$own" "$file" "$@"; fi
  if command -v py >/dev/null 2>&1; then exec py -3 "$file" "$@"; fi
  exec python "$file" "$@"
  ;;
esac
exec python3 "$here/mark.py" "$@"
