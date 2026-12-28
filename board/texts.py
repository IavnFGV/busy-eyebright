"""Every text the page and the app show, in Russian and in English: texts.json. Python 3.8+, no packages.

The board itself works with the Russian texts, as in its saved files. Another language is put in when an answer is sent.
"""
import json
from pathlib import Path

FILE = Path(__file__).resolve().parent / "texts.json"
WORDS = json.loads(FILE.read_text(encoding="utf-8"))
OWN = {text: key for key, text in WORDS["ru"].items() if key.startswith("board.") and "{" not in text}


def say(key, lang="ru", **given):
    return WORDS[lang][key].format(**given)


def translate(data, lang):
    """The texts of the board itself in another language, wherever they are; the words of people and agents stay."""
    if lang == "ru":
        return data
    if isinstance(data, str):
        return WORDS[lang][OWN[data]] if data in OWN else data
    if isinstance(data, dict):
        return {translate(k, lang): translate(v, lang) for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [translate(x, lang) for x in data]
    return data


class Refusal(ValueError):
    """An error with words for the person."""

    def __init__(self, key, **given):
        super().__init__(say(key, **given))
        self.key, self.given = key, given
        self.facts = {}         # for the journal: short words named in the code, never of a chat or a folder

    def say(self, lang):
        return say(self.key, lang, **self.given)
