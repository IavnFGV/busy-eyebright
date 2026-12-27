"""A request to update this program closes itself once the program is of that version. No other program is judged: their versions are not known for sure."""
import re

import mark

OWN = re.compile(r"(?:программу )?[«\"“]?(?:очанк[ауи]|(?:busy[ -])?eyebright)[»\"”]?")
ASKED = re.compile(r"(?:обнов(?:ить|и|ите)|update|upgrade)(?: (?P<name>.+?))? (?:до|to) (?:версии |version )?#(?: кнопкой| with the button)?")
CHECK = re.compile(r"\?|провер|посмотр|видн|убед|сравн|\bли\b|check|look|\bsee\b|whether|make sure", re.I)     # there is more to do than to update


def fulfilled(items, installed):
    """Ids of the marks that ask only for what is already here. installed: (version, build) of this program, None when it is not known."""
    found = []
    if not installed or None in installed:
        return found
    for key, x in items.items():
        rest, wanted = mark.subject(x["title"])
        asked = wanted and ASKED.fullmatch(rest)
        if not asked or x["col"] not in ("hand", "later") or key.startswith("s:") or CHECK.search(f"{x.get('note') or ''} {x.get('why') or ''}"):
            continue
        # Without a name it is the program of the project.
        own = OWN.fullmatch(asked["name"]) if asked["name"] else x.get("project") == "busy-eyebright"
        if own and all(want is None or have >= want for have, want in zip(installed, wanted)):
            found.append(key)
    return found
