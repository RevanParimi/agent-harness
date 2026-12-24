#!/usr/bin/env python3
"""Story sizes that a card can give before the work starts (HARNESS-8, EST2), and how well they foretell its cost.

    python3 -B est_points.py cards  --config <config.json>                 the card of each finished task as it stood before its work
    python3 -B est_points.py rate   --config <config.json> --rater one=<model> --rater two=<model>
    python3 -B est_points.py report --config <config.json>                 the figures, printed and kept

Works in the estimator's own database (config: "out"; est_data.py fills its est_* tables first) and writes the est2_* tables.
Reads git only; harness.db is not opened. Config beside est_data.py's: "cards", the path of a card in the repository, with {card}.
`rate` is the only part that calls a model: one call for one card, with no tools and nothing but the rule and the card."""
import argparse
import hashlib
import json
import math
import os
import random
import re
import sqlite3
import statistics as st
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from est_data import WEIGHTS

SIZES = (1, 2, 3, 5, 8)
FACTS = ("places", "unknowns", "risk", "tests", "screens", "services")
BOUNDS = (3, 6, 9, 12)              # the largest sum of the grades for sizes 1, 2, 3 and 5; more is 8

RULE = """You size a story card before its work starts. Judge only what the card says. The work is done by an AI coding agent
that also plans, tests, documents and has its work checked; do not count those everyday steps.

Grade six facts from 0 to 3. When a card falls between two grades, take the higher one.

places: the separate parts that must be changed, or read closely and written about (a module, a screen, a script, a chapter).
  0 one small spot; 1 one part; 2 two to four parts; 3 five or more, or "every ..." across the product.
unknowns: what must be found out or decided on the way.
  0 the cause and the change are both named; 1 one thing to find out, and the card says where to look;
  2 the cause is not known, or the approach must be designed; 3 the outcome is open: research, a measurement that decides
  what is built, or several designs to choose from.
risk: what a mistake would do.
  0 only documents, records or tests change; 1 ordinary code; 2 the card calls it the decision path, or it touches money,
  sign-in, private data or stored data; 3 as 2, and hard to undo or in several such places at once.
tests: the proof the card asks for.
  0 none, or checks of documents; 1 one or two tests; 2 several cases or edge cases; 3 a new kind of proof: a process killed
  and recovered, a browser run on several screens, a replay of past data, a benchmark.
screens: what a person sees change.
  0 nothing; 1 a small change on one screen; 2 one new screen or view, or changes on two or three; 3 more than that, or a
  design made from nothing.
services: systems outside the code (an outside API, the live production system, a paid provider).
  0 none; 1 one is read; 2 one is changed or used in a new way, or limits and credits matter; 3 several, or a new one is added.

The size follows from the sum: 0 to 3 is 1, 4 to 6 is 2, 7 to 9 is 3, 10 to 12 is 5, 13 or more is 8. It is worked out for you.

Answer with one JSON object and nothing else:
{"places": n, "unknowns": n, "risk": n, "tests": n, "screens": n, "services": n, "why": "at most 25 words"}"""

TABLES = """
CREATE TABLE IF NOT EXISTS est2_cards(task TEXT PRIMARY KEY, first_at TEXT, commit_id TEXT, written_at TEXT, title TEXT, lane TEXT,
  points REAL, text TEXT, left_out TEXT);
CREATE TABLE IF NOT EXISTS est2_ratings(task TEXT, rater TEXT, model TEXT, size INTEGER, places INTEGER, unknowns INTEGER, risk INTEGER,
  tests INTEGER, screens INTEGER, services INTEGER, why TEXT, tries INTEGER, fresh_input INTEGER, cache_write_5m INTEGER,
  cache_write_1h INTEGER, cache_read INTEGER, output INTEGER, units REAL, seconds REAL, asked TEXT, rated_at TEXT, PRIMARY KEY(task, rater));
CREATE TABLE IF NOT EXISTS est2_figures(name TEXT PRIMARY KEY, value TEXT, made_at TEXT);
"""


def tables(db):
    db.executescript(TABLES)


# --- the card as it stood ---------------------------------------------------------------------------


def git(repo, *args):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, check=True).stdout.decode(errors="replace")


def seconds_of(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()


def before(repo, ref, path, when):
    """(commit, written at, text) of a file's last version committed before `when`; None when there was none, or it was gone."""
    log = git(repo, "log", "--format=%H %ct", ref, "--", path).split("\n")
    old = [line.split() for line in log if line and int(line.split()[1]) < seconds_of(when)]
    if not old:
        return None
    commit, written = old[0]
    found = subprocess.run(["git", "-C", repo, "show", f"{commit}:{path}"], capture_output=True)
    if found.returncode:                                       # that commit deleted it
        return None
    return commit, datetime.fromtimestamp(int(written), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), found.stdout.decode(errors="replace")


NUMBER = r"(\d+|one|two|three|five|eight)"
ESTIMATE = re.compile(r"\b(provisional\s+)?(estimate|size|(story\s+)?points)(\s*\(points\))?\**\s*[:=|]\s*\**\s*" + NUMBER
                      + r"\b\**(\s*(points?|pts)\b)?\**(\s*\([^)]*\))?", re.I)
POINTS = re.compile(r"(?<![\d.+\-−\w])\**\b(1|2|3|4|5|6|8|13|one|two|three|five|eight)\**[\s-]*(story[\s-]+)?(points?|pts)\b(?!\s+(to|of|at|from)\b)\**(\s*\((\d|provis)[^)]*\))?", re.I)


def clean(text):
    """The card without the size it was given. A bare "5 points" is a size only in the card's head: further down it may be a measure."""
    head, line, body = ESTIMATE.sub("", text).partition("\n## ")
    return POINTS.sub("", head) + line + body


def lane_of(state, text):
    """decision path, light or unknown: the state's lane at that time, else the one the card names first."""
    said = state.get("lane") or state.get("review_lane") or (re.search(r"\bLane:\s*\**\s*(decision|light)", text, re.I) or [""])[0]
    return "decision path" if "decision" in said.lower() else "light" if "light" in said.lower() else "unknown"


NOT_BEGUN = ("todo", "ready", "planned", "blocked", None)


def fill_cards(db, config):
    """One row for each finished task of the runner and the lanes that has a card in the repository."""
    tables(db)
    repo, ref = config["state_repo"], config.get("state_ref", "HEAD")
    states = {}
    tasks = db.execute("SELECT task, card, first_at FROM est_stories WHERE finished = 1 AND track != 'shared' AND card IS NOT NULL").fetchall()
    db.execute("DROP TABLE est2_cards")
    tables(db)
    for task, card, first_at in tasks:
        found, state, why = before(repo, ref, config["cards"].format(card=card), first_at), {}, None
        if task != card:
            why = "a step of a card, not a card of its own"
        elif found is None:
            why = "no card before the work began"
        else:
            held = before(repo, ref, config["state_file"], first_at)
            if held:
                if held[0] not in states:
                    states[held[0]] = {t["id"]: t for t in json.loads(held[2])["tasks"] if isinstance(t, dict) and "id" in t}
                state = states[held[0]].get(task, {})
            if state.get("status") not in NOT_BEGUN:
                why = f"the state said {state['status']!r} before the first session in the log"
        db.execute("INSERT INTO est2_cards VALUES (?,?,?,?,?,?,?,?,?)",
                   (task, first_at, found and found[0], found and found[1], state.get("title"), found and lane_of(state, found[2]),
                    state.get("points"), None if why else clean(found[2]), why))
    db.commit()


# --- the raters -------------------------------------------------------------------------------------


def size_of(grades):
    total = sum(grades[f] for f in FACTS)
    return SIZES[sum(total > b for b in BOUNDS)]


def grades_of(text):
    """({fact: grade}, why) from a rater's answer, or None when it does not hold the six grades."""
    for at in [m.start() for m in re.finditer(r"\{", text)]:
        try:
            found, _ = json.JSONDecoder().raw_decode(text[at:])
        except ValueError:
            continue
        if all(type(found.get(f)) is int and 0 <= found[f] <= 3 for f in FACTS):
            return {f: found[f] for f in FACTS}, str(found.get("why", ""))
    return None


def question(title, lane, text):
    return f"Title: {title}\nLane: {lane}\n\n{text}"


def mark_of(asked):
    return hashlib.sha1((RULE + "\0" + asked).encode()).hexdigest()


def ask(model, asked, tries=3):
    """One rater on one card: a row's values, or None when no try gave an answer."""
    cmd = [os.environ.get("EST_CLAUDE", "claude"), "-p", "--model", model, "--effort", "medium", "--tools", "", "--strict-mcp-config",
           "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence", "--output-format", "json",
           "--system-prompt", RULE]
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE" and not k.startswith("CLAUDE_CODE_")}
    counts, seconds = [0] * 5, 0.0
    for n in range(1, tries + 1):
        with tempfile.TemporaryDirectory() as empty:
            try:
                r = subprocess.run(cmd, input=asked, cwd=empty, env=env, capture_output=True, text=True,
                                   timeout=300)
                out = json.loads(r.stdout)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                continue
        used = out.get("usage") or {}
        made = used.get("cache_creation") or {}
        for i, value in enumerate((used.get("input_tokens"), made.get("ephemeral_5m_input_tokens"), made.get("ephemeral_1h_input_tokens"),
                                   used.get("cache_read_input_tokens"), used.get("output_tokens"))):
            counts[i] += value or 0
        seconds += (out.get("duration_ms") or 0) / 1000
        found = None if r.returncode or out.get("is_error") else grades_of(str(out.get("result") or ""))
        if found:
            units = sum(c * w for c, w in zip(counts, WEIGHTS)) / 1e6
            return (size_of(found[0]), *(found[0][f] for f in FACTS), found[1], n, *counts, units, seconds)
    return None


def rate(db, raters, jobs=3, limit=None):
    """Every card a rater has not yet sized as it now reads, by the rule as it now reads. A card that got no answer has no size that
    `report` would use (an old one's mark does not match), and the next run asks again."""
    tables(db)
    held = {(task, name, model): mark for task, name, model, mark in db.execute("SELECT task, rater, model, asked FROM est2_ratings")}
    todo = []
    for name, model in raters.items():
        for task, *card in db.execute("SELECT task, title, lane, text FROM est2_cards WHERE left_out IS NULL ORDER BY task"):
            mark = mark_of(question(*card))
            if held.get((task, name, model)) != mark:
                todo.append((task, name, model, question(*card), mark))
    todo = todo[:limit]
    missed = 0
    with ThreadPoolExecutor(jobs) as pool:
        for (task, name, model, _, mark), got in zip(todo, pool.map(lambda t: ask(*t[2:4]), todo)):
            if got is None:
                missed += 1
                continue
            db.execute(f"INSERT OR REPLACE INTO est2_ratings VALUES ({','.join('?' * 21)})",
                       (task, name, model, *got, mark, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
            db.commit()
    return len(todo) - missed, missed


# --- the figures ------------------------------------------------------------------------------------


def ranks(values):
    order = sorted(range(len(values)), key=lambda i: values[i])
    out, i = [0.0] * len(values), 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in order[i:j + 1]:
            out[k] = (i + j) / 2
        i = j + 1
    return out


def spearman(a, b):
    a, b = ranks(a), ranks(b)
    ma, mb = st.mean(a), st.mean(b)
    va, vb = sum((x - ma) ** 2 for x in a), sum((y - mb) ** 2 for y in b)
    return sum((x - ma) * (y - mb) for x, y in zip(a, b)) / math.sqrt(va * vb) if va and vb else None


def fit(xs, ys, half=None, ridge=1e-6):
    """Weighted least squares of log(y) on x, oldest first; a story's weight halves every `half` stories back."""
    n, k = len(xs), len(xs[0]) + 1
    w = [0.5 ** ((n - 1 - i) / half) if half else 1.0 for i in range(n)]
    rows = [[1.0, *x] for x in xs]
    a = [[sum(wi * r[p] * r[q] for wi, r in zip(w, rows)) + (ridge if p == q and p else 0) for q in range(k)]
         + [sum(wi * r[p] * math.log(y) for wi, r, y in zip(w, rows, ys))] for p in range(k)]
    for p in range(k):
        q = max(range(p, k), key=lambda i: abs(a[i][p]))
        a[p], a[q] = a[q], a[p]
        for i in range(k):
            if i != p:
                f = a[i][p] / a[p][p]
                a[i] = [x - f * y for x, y in zip(a[i], a[p])]
    b = [a[p][k] / a[p][p] for p in range(k)]
    return lambda x: math.exp(b[0] + sum(c * v for c, v in zip(b[1:], x)))


def split(rows):
    """(to fit on, to test on): the newest third by start; the rest that had ended before the first of them began."""
    rows = sorted(rows, key=lambda r: r["first"])
    test = rows[len(rows) - len(rows) // 3:]
    return [r for r in rows[:len(rows) - len(test)] if r["last"] < test[0]["first"]], test


def held_out(rows, half=None):
    """[(real, estimate)] for the newest third, from the older stories only."""
    train, test = split(rows)
    guess = fit([r["x"] for r in train], [r["y"] for r in train], half)
    return [(r["y"], guess(r["x"])) for r in test]


def rolling(rows, start, half=None):
    """[(real, estimate)] for each story from the start-th on, from the stories that had ended before it began."""
    rows, out = sorted(rows, key=lambda r: r["first"]), []
    for r in rows[start:]:
        old = [o for o in rows if o["last"] < r["first"]]
        out.append((r["y"], fit([o["x"] for o in old], [o["y"] for o in old], half)(r["x"])))
    return out


def typical(pairs):
    return st.median(abs(guess - real) / real for real, guess in pairs)


def steps(a, b):
    return abs(SIZES.index(a) - SIZES.index(b))


AFTERWARDS = "known only afterwards"
# The ways to foretell a story that are compared; each gives the numbers a line is fitted on.
WAYS = {
    "no size at all": lambda r: [0],
    "old points": lambda r: [math.log2(r["points"])],
    "new size": lambda r: [st.mean(SIZES.index(s) for s in r["sizes"])],
    "sum of the grades": lambda r: [sum(r["facts"].values())],
    "each grade on its own weight": lambda r: list(r["facts"].values()),
    "lane": lambda r: r["lane"],
    "length of the card": lambda r: [math.log2(r["chars"])],
    **{f"only {f}": (lambda r, f=f: [r["facts"][f]]) for f in FACTS},
    "files named": lambda r: [math.log2(1 + r["counted"]["files"])],
    "list items": lambda r: [math.log2(1 + r["counted"]["items"])],
    "headings": lambda r: [math.log2(1 + r["counted"]["headings"])],
    "cards named": lambda r: [math.log2(1 + r["counted"]["cards"])],
    "family of the card": lambda r: r["family"],
    "length and files named": lambda r: [math.log2(r["chars"]), math.log2(1 + r["counted"]["files"])],
    f"sessions used ({AFTERWARDS})": lambda r: [math.log2(r["sessions"])],
    "old points, lane and length": lambda r: [math.log2(r["points"]), *r["lane"], math.log2(r["chars"])],
}
MIXED = ("no size at all", "sum of the grades", "each grade on its own weight", "length and files named", "old points, lane and length")
HALF = 20           # a story's weight halves every 20 stories back


def counted(text):
    """What a program can count on a card."""
    files = re.findall(r"[\w./-]+\.(?:py|jsx?|mjs|md|ya?ml|json|css|html|toml|sh)\b", text)
    return {"files": len({f.rsplit("/", 1)[-1] for f in files}),           # a link names its file twice
            "items": len(re.findall(r"^\s*(?:[-*]|\d+\.)\s", text, re.M)), "headings": len(re.findall(r"^#+ ", text, re.M)),
            "cards": len(set(re.findall(r"\b[A-Z][A-Z-]+-\d+\b", text)))}


def load(db):
    out = []
    for task, first, last, units, working, sessions, points, title, lane, text in db.execute(
            "SELECT s.task, s.first_at, s.last_at, s.units, s.working_s, s.sessions, c.points, c.title, c.lane, c.text FROM est_stories s JOIN est2_cards c "
            "USING(task) WHERE c.left_out IS NULL ORDER BY s.first_at"):
        rated = db.execute(f"SELECT rater, size, {', '.join(FACTS)} FROM est2_ratings WHERE task = ? AND asked = ? ORDER BY rater",
                           (task, mark_of(question(title, lane, text)))).fetchall()
        if len(rated) >= 2 and units and working and points:
            out.append({"task": task, "first": first, "last": last, "units": units, "hours": working / 3600, "points": points,
                        "lane": [int(lane == "decision path"), int(lane == "unknown")], "chars": len(text), "sessions": sessions, "counted": counted(text), "sizes": [r[1] for r in rated],
                        "facts": {f: st.mean(r[2 + i] for r in rated) for i, f in enumerate(FACTS)}})
    kinds = [r["task"].rsplit("-", 1)[0] for r in out]
    older = kinds[:len(kinds) - len(kinds) // 3]                 # what the newest third holds must not decide it
    common = sorted(k for k in set(older) if older.count(k) >= 10)
    for r, kind in zip(out, kinds):
        r["family"] = [int(kind == k) for k in common] or [0]
    return out


def drawn(pairs, base, times=2000):
    """[low, high, beats]: the 90% range of the typical error when the stories are drawn again, and how often it is under the base's."""
    draw, mine, wins = random.Random(1), [], 0
    for _ in range(times):
        picks = [draw.randrange(len(pairs)) for _ in pairs]
        mine.append(typical([pairs[i] for i in picks]))
        wins += mine[-1] < typical([base[i] for i in picks])
    mine.sort()
    return [round(mine[int(times * 0.05)], 3), round(mine[int(times * 0.95)], 3), round(wins / times, 2)]


def spread(rows, key, measure):
    """{size: (stories, middle, lowest quarter, highest quarter)} of units or hours."""
    groups = {}
    for r in rows:
        groups.setdefault(key(r), []).append(r[measure])
    out = {}
    for size, values in sorted(groups.items()):
        quarter = st.quantiles(values, n=4, method="inclusive") if len(values) > 1 else [values[0]] * 3
        out[size] = [len(values), round(st.median(values), 2), round(quarter[0], 2), round(quarter[2], 2)]
    return out


def joint(r):
    """One size from two raters: the larger when they differ."""
    return max(r["sizes"])


def by_chance(rows):
    """How often two raters who gave the same sizes, but to cards drawn at random, would be within one step."""
    a, b = zip(*[r["sizes"][:2] for r in rows])
    return st.mean(steps(x, y) <= 1 for x in a for y in b)


def ratios(pairs):
    values = [real / guess for real, guess in pairs]
    tenth = st.quantiles(values, n=10)
    return {"real/estimate middle, 10%, 90%": [round(st.median(values), 2), round(tenth[0], 2), round(tenth[8], 2)],
            "within 2x": round(st.mean(0.5 <= x <= 2 for x in values), 2)}


def report(db, part=False, times=2000):
    rows = load(db)
    cards = db.execute("SELECT COUNT(*) FROM est2_cards WHERE left_out IS NULL").fetchone()[0]
    if len(rows) < cards and not part:
        raise SystemExit(f"{cards - len(rows)} of {cards} cards lack two ratings, a size at the start, units or hours; --part reports on the rest")
    if len(rows) < 60:
        raise SystemExit(f"{len(rows)} stories: too few to say")
    apart = [steps(*r["sizes"][:2]) for r in rows]
    train, test = split([{**r, "x": [0], "y": 1} for r in rows])
    out = {"stories": len(rows), "newest third": len(test), "fitted on": len(train), "newest third from": test[0]["first"],
           "raters same size": round(st.mean(a == 0 for a in apart), 3), "raters within one step": round(st.mean(a <= 1 for a in apart), 3),
           "the same by chance": round(by_chance(rows), 3),
           "raters rank correlation": round(spearman(*zip(*[r["sizes"][:2] for r in rows])) or 0, 3)}
    for name, key in (("old points", lambda r: r["points"]), ("new size", joint)):
        for measure in ("units", "hours"):
            for which, some in (("", rows), (", newest third", rows[-len(test):])):
                out[f"{name}: rank correlation with {measure}{which}"] = round(spearman([key(r) for r in some], [r[measure] for r in some]) or 0, 3)
            out[f"{name}: {measure} by size [stories, middle, quarter, three quarters]"] = spread(rows, key, measure)
            out[f"{name}: {measure} per point"] = round(sum(r[measure] for r in rows) / sum(key(r) for r in rows), 2)
    for measure in ("units", "hours"):
        base, ways, older_error = None, dict(WAYS), {}
        for name in (*WAYS, "the two best on the older stories together"):
            if name not in ways:
                a, b = sorted((w for w in older_error if AFTERWARDS not in w and w not in MIXED), key=older_error.get)[:2]
                name = f"the two best on the older stories together: {a} + {b}"
                ways[name] = lambda r, a=a, b=b: [*WAYS[a](r), *WAYS[b](r)]
            way = ways[name]
            mine = [{**r, "x": way(r), "y": r[measure]} for r in rows]
            older = sorted(mine, key=lambda r: r["first"])[:len(mine) - len(test)]
            pairs = held_out(mine, HALF)
            base = base or pairs
            older_error[name] = typical(rolling(older, 30, HALF))
            out[f"{measure}, {name}"] = {
                "older": round(older_error[name], 3), "newest": round(typical(pairs), 3),
                "range, beats none": drawn(pairs, base, times), "learning as it goes": round(typical(rolling(mine, len(mine) - len(test), HALF)), 3),
                **ratios(pairs)}
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    db.execute("DELETE FROM est2_figures")
    db.executemany("INSERT INTO est2_figures VALUES (?,?,?)", [(k, json.dumps(v), now) for k, v in out.items()])
    db.commit()
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("what", choices=("cards", "rate", "report"))
    parser.add_argument("--config", required=True)
    parser.add_argument("--rater", action="append", default=[], help="name=model; give two")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--part", action="store_true", help="report although some cards are not sized yet")
    parser.add_argument("--jobs", type=int, default=3)
    args = parser.parse_args(argv)
    config = json.loads(Path(args.config).read_text())
    db = sqlite3.connect(config["out"], timeout=60)
    tables(db)
    if args.what == "cards":
        fill_cards(db, config)
        for why, n in db.execute("SELECT COALESCE(left_out, 'taken'), COUNT(*) FROM est2_cards GROUP BY 1 ORDER BY 2 DESC"):
            print(n, why)
    elif args.what == "rate":
        print("sized %d, no answer %d" % rate(db, dict(r.split("=", 1) for r in args.rater), args.jobs, args.limit))
    else:
        for name, value in report(db, args.part).items():
            print(f"{name}: {json.dumps(value)}")
    db.close()


if __name__ == "__main__":
    main()
