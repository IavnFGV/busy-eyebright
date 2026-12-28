"""What Claude Code, Codex and Antigravity spend, counted by the prices of the API: the prices with their history, and a small database of requests.

Only counters, times, names of models and titles of chats are kept, so the sums stay when Claude Code deletes its old logs.
The prices come with the kit; changes are found once a day on the official pages. Python 3.8+, no packages.
"""
import hashlib
import html
import json
import os
import re
import sqlite3
import threading
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

import journal
from texts import say

PAGES = {"Claude": "https://platform.claude.com/docs/en/about-claude/pricing.md", "OpenAI": "https://developers.openai.com/api/docs/pricing.md",
         "Google": "https://ai.google.dev/gemini-api/docs/pricing.md.txt"}
SHIPPED = Path(__file__).resolve().parent / "prices.json"
ALWAYS = "0001-01-01"           # the price was there before the first check
FEWEST, WILDEST = 3, 10         # a page that has become something else must not spoil the sums
TRY_AGAIN = 3600
RATES = ("Input", "Write", "WriteHour", "Read", "Output")
SERIES = 6                      # of a chart, the others are put together


def today():
    return datetime.now().strftime("%Y-%m-%d")


def parse(page, day=None):
    """The table of the page: | Claude Haiku 5.5 (for prompts up to 100,000 tokens) | $0.10 / MTok | ... |"""
    found, inside = {}, False
    for line in page.split("\n"):
        line = line.strip()
        if len(line) < 3 or line[0] != "|" or line[-1] != "|":
            if inside:
                break
            continue
        cells = [c.strip() for c in line[1:-1].split("|")]
        if cells[0] == "Model":
            inside = len(cells) == 6 and cells[1].startswith("Base input")
            continue
        if not inside or len(cells) != 6 or not cells[0].startswith("Claude "):
            continue
        numbers = [re.search(r"\$(\d+(?:\.\d+)?)", c) for c in cells[1:]]
        if not all(numbers):
            continue
        rates = dict(zip(RATES, (float(n[1]) for n in numbers)))
        model = cells[0].split("(")[0].strip().lower().replace(" ", "-").replace(".", "-")
        over = re.search(r"prompts over ([\d,]+) tokens", cells[0])
        if over and model in found:
            found[model].update(Limit=int(over[1].replace(",", "")), Long=rates)
        elif model not in found:
            found[model] = {"Model": model, "From": ALWAYS, "Usual": rates, "Limit": 0, "Long": None}
    return list(found.values())


def parse_openai(page, day=None):
    """The tables "Standard" and "Fast": | gpt-6.2-sol | $2.00 | $10.00 | ... |, and the row of the category Codex. A dash is no price."""
    found, names, section = {}, [], ""
    for line in page.split("\n"):
        line = line.strip()
        if line.startswith("### "):
            section = line[4:].split()[0]
        if len(line) < 3 or line[0] != "|" or line[-1] != "|":
            names = []
            continue
        cells = [c.strip() for c in line[1:-1].split("|")]
        if "Model" in cells:
            names = [c.lower() for c in cells]
            continue
        row = dict(zip(names, cells))
        codex = row.get("category") == "Codex"
        if not row.get("model") or not (codex or section in ("Standard", "Fast") and "category" not in row):
            continue

        def rates(kind):
            numbers = [re.search(r"\$(\d+(?:\.\d+)?)", row.get(kind + c, "")) for c in ("input", "30m write", "12h write", "cached input", "output")]
            return {k: n and float(n[1]) for k, n in zip(RATES, numbers)}
        model = row["model"].split("(")[0].strip()
        usual, long = (rates("short context "), rates("long context ")) if "short context input" in row else (rates(""), {"Input": None})
        if any(usual[k] is None for k in ("Input", "Read", "Output")):
            continue
        if model in found:
            times = usual["Input"] / found[model]["Usual"]["Input"]
            if round(times, 2) != 2 and (codex or section == "Fast"):
                found[model]["Fast"] = round(times, 2)
        elif codex or section == "Standard":
            found[model] = {"Model": model, "From": ALWAYS, "Usual": usual, "Limit": 272000 if long["Input"] else 0, "Long": long if long["Input"] else None}
    return list(found.values())


def parse_google(page, day=None):
    """A chapter for every model, its first table is the usual price: rows of HTML, the last cell is for those who pay. Writing into the cache is not named."""
    def rates(cell):
        """The price for text: [up to the limit, over it]. A price with a last day is right until that day."""
        turn = re.search(r"\$(\d+(?:\.\d+)?)[^$]*? through \w+ \d+, \d+[^$]*\$(\d+(?:\.\d+)?)[^$]*? starting (\w+ \d+, \d+)", cell)
        if turn:
            new = datetime.strptime(turn[3], "%B %d, %Y").strftime("%Y-%m-%d") <= (day or today())
            return [float(turn[2 if new else 1]), None]
        numbers = re.findall(r"\$(\d+(?:\.\d+)?), prompts (?:<=|>) ?\d+k", cell) or re.findall(r"\$(\d+(?:\.\d+)?)", cell)[:1]
        return [float(n) for n in (*numbers, *[0] * 2)[:2]] if len(numbers) > 1 else [float(numbers[0]), None] if numbers else None
    found = {}
    for chapter in re.split(r"(?m)^## ", page)[1:]:
        head, _, table = chapter.partition("<table>")
        rows = {}
        for row in re.findall(r"<tr>(.*?)</tr>", table.partition("</table>")[0], re.S):
            cells = [" ".join(html.unescape(re.sub(r"</?[a-zA-Z][^>]*>", " ", c)).split()) for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S)]
            for key, begins in (("Input", "Input price"), ("Output", "Output price"), ("Read", "Context caching price")):
                if len(cells) > 1 and cells[0].startswith(begins):
                    rows[key] = rates(cells[-1]), cells[-1]
        if len(rows) < 3 or not all(price for price, _ in rows.values()):
            continue
        usual, long = ({"Input": rows["Input"][0][i], "Write": None, "WriteHour": None, "Read": rows["Read"][0][i], "Output": rows["Output"][0][i]} for i in (0, 1))
        limit = re.search(r"prompts > ?(\d+)k", rows["Input"][1])
        whole = limit and all(long[k] for k in ("Input", "Read", "Output"))
        for model in re.findall(r"\[`([\w.-]+)`\]\(/docs/models/", head):
            found[model] = {"Model": model, "From": ALWAYS, "Usual": usual, "Limit": int(limit[1]) * 1000 if whole else 0, "Long": long if whole else None}
    return list(found.values())


READ = {"Claude": parse, "OpenAI": parse_openai, "Google": parse_google}


class Prices:
    """Dollars for a million tokens. What was spent before a change stays counted by the old price."""

    def __init__(self, own, shipped=SHIPPED):
        self.path, self.own, self.tried = Path(own), [], {}
        first = json.loads(Path(shipped).read_text(encoding="utf-8"))
        self.first, self.checked = first["Prices"], dict(first["Checked"])
        try:
            kept = json.loads(self.path.read_text(encoding="utf-8"))
            self.own, self.checked = kept["Prices"], {who: max(day, kept["Checked"].get(who, "")) for who, day in self.checked.items()}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass                # the next check finds them again
        self.index()

    def index(self):
        self.models = {}
        for price in [*self.first, *self.own]:
            self.models.setdefault(price["Model"], {})[price["From"]] = price
        self.version = hashlib.sha256(json.dumps([self.models[m] for m in sorted(self.models)], sort_keys=True).encode()).hexdigest()

    def of(self, model):
        """The prices of a model by their days. Logs add the day of the model to its name, any other ending is another model."""
        return self.models.get(model) or self.models.get(re.sub(r"(-(none|minimal|low|medium|high|xhigh|max|thinking|\d{8}|\d{4}-\d\d-\d\d))+$", "", model))

    def cost(self, at, model, given, write, hour, read, out, fast):
        """None when the model has no price."""
        known = self.of(model)
        if not known:
            return None
        day = datetime.fromtimestamp(at).strftime("%Y-%m-%d")
        price = known[max((d for d in known if d <= day), default=min(known))]
        rates = price["Long"] if price["Long"] and given + write + hour + read > price["Limit"] else price["Usual"]
        used = [(n, rates[k]) for n, k in zip((given, write, hour, read, out), RATES) if n]
        if any(rate is None for _, rate in used):
            return None
        # The fast mode costs twice as much, the cache too; a few models have their own number.
        return sum(n * rate for n, rate in used) / 1e6 * (price.get("Fast", 2) if fast else 1)

    def learn(self, page, day, who="Claude"):
        """Take in a page. The list of new prices, None when the page could not be understood."""
        found = READ[who](page, day)
        if len(found) < FEWEST:
            return None
        news = []
        for price in found:
            known = self.models.get(price["Model"])
            last = known and known[max(known)]
            if last and {**last, "From": ""} == {**price, "From": ""}:
                continue
            if last and any(last["Usual"][k] and price["Usual"][k] and not last["Usual"][k] / WILDEST <= price["Usual"][k] <= last["Usual"][k] * WILDEST for k in RATES):
                continue
            news.append({**price, "From": day if last else ALWAYS})
        fresh = {(p["Model"], p["From"]) for p in news}
        self.own = [p for p in self.own if (p["Model"], p["From"]) not in fresh] + news
        self.checked = {**self.checked, who: day}
        self.index()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix(".tmp")
        new.write_text(json.dumps({"Checked": self.checked, "Prices": self.own}, indent=1), encoding="utf-8")
        os.replace(new, self.path)
        return news

    def due(self):
        return [who for who, day in self.checked.items() if day < today() and time.time() - self.tried.get(who, 0) > TRY_AGAIN]

    def check(self):
        news = []
        for who in self.due():
            self.tried[who] = time.time()
            try:
                request = urllib.request.Request(PAGES[who], headers={"User-Agent": "claude-board"})
                with journal.asked("prices", who=who), urllib.request.urlopen(request, timeout=20) as answer:
                    news += self.learn(answer.read(3_000_000).decode("utf-8", "replace"), today(), who) or []
            except (OSError, ValueError):
                continue
        return news

    def table(self, used):
        """The prices of today of the models in use, and every change that has been found."""
        rows = {}
        for model in used:
            known = self.of(model)
            if known:
                price = known[max(known)]
                rows[price["Model"]] = price
        changes = []
        for model, known in self.models.items():
            days = sorted(known)
            changes += [{"model": model, "day": b, "before": known[a]["Usual"], "after": known[b]["Usual"]} for a, b in zip(days, days[1:])]
        return {"checked": min(self.checked.values()), "rows": list(rows.values()), "changes": sorted(changes, key=lambda c: c["day"], reverse=True)}


class Ledger:
    """Requests in a database. The key of a request keeps it from being counted twice, however often its log is read."""

    def __init__(self, path, prices):
        self.lock, self.prices, self.sums = threading.RLock(), prices, {}      # sums: of_chats, by chats; the board asks for them every few seconds
        self.said = None                            # what know() has written last
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS spent(key INTEGER PRIMARY KEY, at REAL, model TEXT, input INTEGER, write INTEGER, hour INTEGER, read INTEGER,
                output INTEGER, fast INTEGER, account TEXT, session TEXT, helper INTEGER, dollars REAL);
            CREATE INDEX IF NOT EXISTS spent_at ON spent(at);
            CREATE INDEX IF NOT EXISTS spent_chat ON spent(session,dollars,input,write,hour,read,output);
            DROP INDEX IF EXISTS spent_session;
            CREATE TABLE IF NOT EXISTS chat(session TEXT PRIMARY KEY, project TEXT, title TEXT);
            CREATE TABLE IF NOT EXISTS source(session TEXT PRIMARY KEY, agent TEXT);
            CREATE TABLE IF NOT EXISTS account(id TEXT PRIMARY KEY, email TEXT);
            CREATE TABLE IF NOT EXISTS meta(name TEXT PRIMARY KEY, value TEXT);""")
        self.new = self.meta("made") is None        # the logs have to be read from their beginning
        self.meta("made", today())
        self.reprice()

    def close(self):
        self.db.close()

    def meta(self, name, value=None):
        with self.lock, self.db:
            if value is not None:
                self.db.execute("INSERT OR IGNORE INTO meta VALUES(?,?)", (name, value))
            row = self.db.execute("SELECT value FROM meta WHERE name=?", (name,)).fetchone()
            return row and row[0]

    def reprice(self):
        """Count the money anew when the prices have changed."""
        with self.lock, self.db:
            if self.meta("prices") == self.prices.version:
                return
            rows = self.db.execute("SELECT key,at,model,input,write,hour,read,output,fast FROM spent").fetchall()
            self.db.executemany("UPDATE spent SET dollars=? WHERE key=?", ((self.prices.cost(*r[1:]), r[0]) for r in rows))
            self.db.execute("INSERT OR REPLACE INTO meta VALUES('prices',?)", (self.prices.version,))
            self.sums = {}

    def add(self, rows):
        """rows: (request, session, is it a helper, [at, model, input, write, hour, read, output, fast, account])."""
        key = lambda name: int.from_bytes(hashlib.sha256(name.encode()).digest()[:8], "big", signed=True)
        with self.lock, self.db:
            self.db.executemany("""INSERT INTO spent VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET at=excluded.at, input=excluded.input,
                write=excluded.write, hour=excluded.hour, read=excluded.read, output=excluded.output, dollars=excluded.dollars WHERE excluded.output>output""",
                                ((key(name), *row, session, helper, self.prices.cost(*row[:8]))
                                 for name, session, helper, row in rows))
            if len(rows) > 500:
                self.sums = {}
            elif rows:          # a branched chat may have changed a request that belongs to the first one
                for session, in self.db.execute(f"SELECT DISTINCT session FROM spent WHERE key IN ({','.join('?' * len(rows))})", [key(row[0]) for row in rows]).fetchall():
                    self.sums.pop(session, None)

    def know(self, chats, accounts):
        """chats: (session, project, title, agent). The agents have a table of their own, so an older board can still open the file."""
        said = [c[:4] for c in chats], dict(accounts)
        if said == self.said:       # the board says it every few seconds
            return
        with self.lock, self.db:
            self.db.executemany("""INSERT INTO chat VALUES(?,?,?) ON CONFLICT(session) DO UPDATE SET project=excluded.project, title=COALESCE(excluded.title,title)
                WHERE project IS NOT excluded.project OR (excluded.title IS NOT NULL AND title IS NOT excluded.title)""", [c[:3] for c in chats])
            self.db.executemany("INSERT OR IGNORE INTO source VALUES(?,?)", [(c[0], c[3]) for c in chats if c[3] != "claude"])
            self.db.executemany("INSERT OR REPLACE INTO account VALUES(?,?)", accounts.items())
        self.said = said

    def of_chats(self, sessions):
        """[dollars, tokens] of every chat, with its helpers."""
        with self.lock:
            new = [s for s in sessions if s not in self.sums]
            if new:
                self.sums.update(dict.fromkeys(new))
                self.sums.update((s, [d or 0, t]) for s, d, t in self.db.execute(
                    f"SELECT session,SUM(dollars),SUM(input+write+hour+read+output) FROM spent WHERE session IN ({','.join('?' * len(new))}) GROUP BY session", new))
            return {s: self.sums[s] for s in sessions if self.sums[s]}

    def owner(self, session):
        """The agent of a chat and the e-mail of its last account, None for what is not known."""
        with self.lock:
            row = self.db.execute("""SELECT COALESCE(source.agent,'claude'),account.email FROM spent LEFT JOIN source USING(session) LEFT JOIN account ON account.id=spent.account
                WHERE session=? ORDER BY account.email IS NULL, spent.at DESC LIMIT 1""", (session,)).fetchone()
        return row or (None, None)

    def been(self, same=None):
        """[[project, agent, e-mail, chats]] of all the time; same: second names of projects."""
        with self.lock:
            rows = self.db.execute("""SELECT COALESCE(chat.project,''),COALESCE(source.agent,'claude'),COALESCE(account.email,''),COUNT(DISTINCT spent.session)
                FROM spent LEFT JOIN chat USING(session) LEFT JOIN source USING(session) LEFT JOIN account ON account.id=spent.account GROUP BY 1,2,3""").fetchall()
        found = {}
        for project, *who, chats in rows:
            key = ((same or {}).get(project, project), *who)
            found[key] = found.get(key, 0) + chats
        return [[*key, chats] for key, chats in found.items()]

    def report(self, days, by="project", account=None, project=None, label=lambda folder: folder, now=None, agent=None, same=None):
        """Everything the page shows for a period. days: 1 is the last 24 hours, 0 is all the time; same: second names of projects."""
        now = now or time.time()
        midnight = datetime.fromtimestamp(now).replace(hour=0, minute=0, second=0, microsecond=0)
        with self.lock:
            first = self.db.execute("SELECT MIN(at) FROM spent").fetchone()[0] or now
            since = now - 86400 if days == 1 else (midnight - timedelta(days=days - 1)).timestamp() if days else first
            unit = "hour" if days == 1 else "day" if now - max(since, first if not days else 0) < 125 * 86400 else "month"
            quoted = lambda name: "'" + name.replace("'", "''") + "'"
            named = "COALESCE(chat.project,'')"
            if same:
                named = f"CASE {named} {' '.join(f'WHEN {quoted(a)} THEN {quoted(b)}' for a, b in same.items())} ELSE {named} END"
            columns = {"project": named, "account": "COALESCE(account.email,'')", "model": "spent.model", "agent": "COALESCE(source.agent,'claude')"}
            tables = " FROM spent LEFT JOIN chat USING(session) LEFT JOIN source USING(session) LEFT JOIN account ON account.id=spent.account"
            source = tables + " WHERE at>=? AND at<?"
            chosen = []
            for name, value in (("account", account), ("project", project), ("agent", agent)):
                if value is not None:
                    source += f" AND {columns[name]}=?"
                    chosen.append(value)
            tokens = "SUM(input+write+hour+read+output)"

            def ask(what, tail="", start=since, end=now + 60):
                return self.db.execute(f"SELECT {what}{source}{tail}", (start, end, *chosen)).fetchall()

            name = {"project": label, "account": lambda e: e.split("@")[0] or say("board.unknown"), "model": lambda m: m, "agent": lambda a: a.capitalize()}
            dollars, count, cached, helpers = (x or 0 for x in ask(f"SUM(dollars),{tokens},SUM(read),SUM(CASE WHEN helper THEN dollars END)")[0])
            result = {"days": days, "unit": unit, "first": first, "now": now, "dollars": dollars, "tokens": count, "cached": cached, "helpers": helpers, "before": None}
            if days and since - (now - since) >= first:
                result["before"] = ask("SUM(dollars)", start=since - (now - since), end=since)[0][0] or 0
            for part, column in columns.items():
                result[part] = [[key, name[part](key), d or 0, t] for key, d, t in ask(f"{column},SUM(dollars),{tokens}", f" GROUP BY {column} ORDER BY 2 DESC,3 DESC")]
            result["chat"] = [[s, title or say("board.untitled"), d or 0, t, label(folder or "")] for s, title, folder, d, t in
                              ask(f"spent.session,chat.title,{named},SUM(dollars),{tokens}", " GROUP BY spent.session ORDER BY 4 DESC LIMIT 15")]
            result["unpriced"] = [m for m, in ask("DISTINCT spent.model", " AND dollars IS NULL")]
            # The colour belongs to the name: its place among all the time, whatever is chosen now.
            order = [k for k, in self.db.execute(f"SELECT {columns[by]}{tables} GROUP BY 1 ORDER BY SUM(dollars) DESC")]
            form = {"hour": "%Y-%m-%dT%H", "day": "%Y-%m-%d", "month": "%Y-%m"}[unit]
            points, step = [], datetime.fromtimestamp(since)
            while step.timestamp() <= now:
                if not points or points[-1] != step.strftime(form):
                    points.append(step.strftime(form))
                step += timedelta(hours=1) if unit == "hour" else timedelta(days=1)
            if points[-1] != datetime.fromtimestamp(now).strftime(form):
                points.append(datetime.fromtimestamp(now).strftime(form))
            place, series = {p: i for i, p in enumerate(points)}, {}
            for point, key, d in ask(f"strftime('{form}',at,'unixepoch','localtime'),{columns[by]},SUM(dollars)", " GROUP BY 1,2"):
                color = order.index(key) if order.index(key) < SERIES else SERIES
                line = series.setdefault(color, {"color": color, "name": name[by](key) if color < SERIES else say("board.others"), "values": [0] * len(points)})
                if point in place:
                    line["values"][place[point]] += d or 0
            result["points"], result["series"] = points, [series[c] for c in sorted(series)]
            result["accounts"] = [[e, name["account"](e)] for e, in self.db.execute("SELECT DISTINCT COALESCE(account.email,'') FROM spent LEFT JOIN account ON account.id=spent.account ORDER BY 1")]
            result["agents"] = [[a, a.capitalize()] for a, in self.db.execute(f"SELECT DISTINCT {columns['agent']}{tables} ORDER BY 1")]
            result["projects"] = sorted(([p, label(p)] for p, in self.db.execute(f"SELECT DISTINCT {named} FROM spent LEFT JOIN chat USING(session)")), key=lambda x: x[1].lower())
            result["prices"] = self.prices.table([m for m, in self.db.execute("SELECT DISTINCT model FROM spent ORDER BY model")])
            return result
