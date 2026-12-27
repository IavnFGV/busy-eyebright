"""Small files with what the person has set up. Unlike the caches of the board they cannot be made anew, so a failure is told. Python 3.8+, no packages."""
import json
import os

import texts


def read(file, kind):
    """What is kept, or an empty kind. A damaged file is put aside, not written over."""
    try:
        kept = json.loads(file.read_text(encoding="utf-8"))
        if isinstance(kept, kind):
            return kept
    except FileNotFoundError:
        return kind()
    except ValueError:
        pass
    os.replace(file, file.with_suffix(".damaged"))
    return kind()


def write(file, what):
    new = file.with_suffix(".tmp")
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        new.write_text(json.dumps(what, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(new, file)
    except OSError as error:
        raise texts.Refusal("board.not_saved", error=error) from None
