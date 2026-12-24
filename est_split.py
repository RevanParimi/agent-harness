#!/usr/bin/env python3
"""How many stories a requirement becomes (HARNESS-8, EST5): past requirements, split again by a model that does not know what
happened, against the stories that were really built.

    python3 -B est_split.py load   --config <config.json>                  the words, the repository's outline of that day, the real stories
    python3 -B est_split.py split  --config <config.json> --model <model>  every requirement split into sized stories, twice
    python3 -B est_split.py match  --config <config.json> --model <model>  which planned stories asked for each real one
    python3 -B est_split.py report --config <config.json>                  the figures, printed and kept

Works in the estimator's own database (config: "out"; est_data.py fills its est_* tables first) and writes the est5_* tables.
harness.db is read only. The requirements are a file of their own (config: "split"; docs/ESTIMATOR.md has its form).
`split` and `match` call a model: one call each, no tools, nothing but the text given."""
import argparse
import hashlib
import json
import math
import os
import re
import sqlite3
import statistics as st
import subprocess
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from est_data import WEIGHTS
from est_points import FACTS, RULE, git, size_of, spearman

GRADES = RULE[RULE.index("places:"):RULE.index("The size follows")].strip()

SPLIT = f"""You split a requirement into stories before any work starts. The words are a person's chat messages to an AI coding agent,
in order; pictures are lost. Beside them stands the outline of the repository on that day.

A story is one piece of work that is built, tested and accepted on its own. One AI coding agent does it in one or two sessions of a
few hours, one story after another. Planning, tests, documents, the check and the deploy of a story belong to it: they are no
stories of their own. Make as many stories as the requirement needs and no more. Plan for all that must be done until the person has
what they ask for, also what they do not say. A question that only needs an answer in the chat is no story.

Grade each story on six facts from 0 to 3. When it falls between two grades, take the higher one.

{GRADES}

Answer with one JSON object and nothing else:
{{"stories": [{{"title": "at most 12 words", "what": "at most 40 words", "places": n, "unknowns": n, "risk": n, "tests": n, "screens": n, "services": n}}]}}"""

MATCH = """A requirement was split into planned stories. Later, stories were really built for it. For each real story, name the planned
stories that ask for the same work, or for a large part of it. A planned story may cover several real ones, and a real one may be
covered by several planned ones. A planned story that only touches the same screen, module or topic does not cover it: the result
asked for must be the same, or contain it. If none does, give an empty list.

Answer with one JSON object and nothing else, with every real story's id in it:
{"covers": {"<real id>": [numbers of planned stories], ...}}"""

TABLES = """
CREATE TABLE IF NOT EXISTS est5_requirements(id TEXT PRIMARY KEY, name TEXT, asked_at TEXT, words TEXT, outline TEXT);
CREATE TABLE IF NOT EXISTS est5_stories(task TEXT PRIMARY KEY, id TEXT, part TEXT, title TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS est5_splits(id TEXT, try INTEGER, model TEXT, planned INTEGER, points INTEGER, stories TEXT, tries INTEGER,
  output INTEGER, units REAL, seconds REAL, asked TEXT, made_at TEXT, PRIMARY KEY(id, try));
CREATE TABLE IF NOT EXISTS est5_matches(id TEXT, try INTEGER, model TEXT, covers TEXT, units REAL, asked TEXT, made_at TEXT, PRIMARY KEY(id, try));
CREATE TABLE IF NOT EXISTS est5_figures(name TEXT PRIMARY KEY, value TEXT, made_at TEXT);
"""
PARTS = ("stories", "repairs", "found")     # filed for the requirement; mends what one of them broke; an old fault met on the way
CODE = (".py", ".js", ".jsx", ".mjs", ".ts", ".tsx", ".sh", ".css", ".html", ".sql", ".go", ".java", ".cs", ".cpp", ".rs")
CARD = 6000                                # characters of a real story's card that the judge reads
TRIES = 2
FEW = 10


def tables(db):
    db.executescript(TABLES)


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# --- what the splitter sees -------------------------------------------------------------------------


def words_of(log, requirement):
    """(time of the first message, the messages in order), word for word from the log, or the file's own quote."""
    if "text" in requirement:
        return requirement["asked_at"], requirement["text"]
    first, texts = None, []
    for word in requirement["words"]:
        rows = log.execute("SELECT asked_at, question FROM qa WHERE substr(session_id, 1, ?) = ? AND n = ? AND asked_by = 'owner'",
                           (len(word["session"]), word["session"], word["n"])).fetchall()
        if len(rows) != 1:
            raise SystemExit(f"message {word['n']} of session {word['session']}: {len(rows)} found, one needed")
        at, text = rows[0]
        if "parts" in word:
            kept = []
            for part in word["parts"]:
                start = text.find(part["from"])
                end = text.find(part["to"], start)
                if start < 0 or end < 0:
                    raise SystemExit(f"message {word['n']} of session {word['session']}: a part of it is not there")
                kept.append(text[start:end + len(part["to"])])
            text = " [...] ".join(kept)
        first = min(first or at, at)
        texts.append(text.strip())
    return first, "\n\n".join(f"[{i}] {t}" for i, t in enumerate(texts, 1))


def outline(repo, ref, when, depth=4):
    """The folders of the last commit before `when`, with the names of the code files. None when there was no commit yet.
    Documents, tests and data are counted and not named: a title there may tell what was planned next."""
    commit = git(repo, "rev-list", "-1", f"--before={when}", ref).strip()
    if not commit:
        return None
    folders = defaultdict(lambda: [0, 0, []])
    for line in git(repo, "ls-tree", "-r", "-l", "-z", commit).split("\0"):
        if not line:
            continue
        head, path = line.split("\t", 1)
        size = head.split()[3]
        *parents, name = path.split("/")
        folder = folders["/".join(parents[:depth]) or "."]
        folder[0] += 1
        folder[1] += int(size) if size.isdigit() else 0
        if name.endswith(CODE) and not re.search(r"(^|/)(docs?|tests?|planning)(/|$)|(^|/)test_|\.test\.", path):
            folder[2].append(name)
    return "\n".join(f"{path}: {n} file{'s' * (n > 1)}, {size} bytes" + (": " + ", ".join(sorted(names)) if names else "")
                     for path, (n, size, names) in sorted(folders.items()))


def cards(spec, config):
    """A function: task -> (title, text), from the planning state and its cards, then from the lists of the other tracks."""
    repo, ref = config["state_repo"], config.get("state_ref", "HEAD")
    tasks = {t["id"]: t for t in json.loads(git(repo, "show", f"{ref}:{config['state_file']}"))["tasks"]}
    rows = {}
    for path in spec.get("lists", ()):
        for line in Path(path).read_text().splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) > 2 and re.fullmatch(r"[A-Z][\w-]*\d", cells[0]):
                rows.setdefault(cells[0], (cells[1], cells[2]))

    def card(task):
        if task in tasks:                                         # two tasks may share a card: the state says which one is theirs
            path = tasks[task].get("story") or config["cards"].format(card=task)
            found = subprocess.run(["git", "-C", repo, "show", f"{ref}:{path}"], capture_output=True)
            if found.returncode:
                raise SystemExit(f"{task}: no card at {path}")
            return tasks[task].get("title", ""), found.stdout.decode(errors="replace")[:CARD]
        if task in rows:
            return rows[task]
        raise SystemExit(f"{task}: in no list")
    return card


def fill(db, log, spec, card, outline_of):
    """The requirements and their real stories, afresh. Splits and matches stay: they are asked again only when their question changed."""
    seen, asked, real = set(), [], []
    for r in spec["requirements"]:
        if not r["stories"]:
            raise SystemExit(f"{r['id']}: no story")
        at, words = words_of(log, r)
        asked.append((r["id"], r["name"], at, words, outline_of(r["repo"], at) or "(the repository had no commit yet)"))
        for part in PARTS:
            for task in r.get(part, ()):
                if task in seen:
                    raise SystemExit(f"{task}: named twice")
                seen.add(task)
                real.append((task, r["id"], part, *card(task)))
    with db:
        db.execute("DELETE FROM est5_requirements")
        db.execute("DELETE FROM est5_stories")
        db.executemany("INSERT INTO est5_requirements VALUES (?,?,?,?,?)", asked)
        db.executemany("INSERT INTO est5_stories VALUES (?,?,?,?,?)", real)
    return len(asked), len(real)


# --- the model's part -------------------------------------------------------------------------------


def objects(text):
    for at in [m.start() for m in re.finditer(r"\{", text)]:
        try:
            yield json.JSONDecoder().raw_decode(text[at:])[0]
        except ValueError:
            continue


def stories_of(text):
    """The planned stories of an answer, each with its size; None when it holds none, or one without its six grades."""
    for found in objects(text):
        stories = found.get("stories")
        if not isinstance(stories, list) or not stories:
            continue
        if all(isinstance(s, dict) and s.get("title") and all(type(s.get(f)) is int and 0 <= s[f] <= 3 for f in FACTS) for s in stories):
            return [{"title": str(s["title"]), "what": str(s.get("what", "")), "size": size_of(s), **{f: s[f] for f in FACTS}} for s in stories]
    return None


def covers_of(text, real, planned):
    """{real story: [planned ones]} when every real story is there and every number is a planned story's; else None."""
    for found in objects(text):
        covers = found.get("covers")
        if isinstance(covers, dict) and set(covers) == set(real) and all(
                isinstance(v, list) and all(type(n) is int and 1 <= n <= planned for n in v) for v in covers.values()):
            return {task: sorted(set(covers[task])) for task in real}
    return None


def call(model, system, asked, read, tries=3):
    """(what `read` makes of the answer, or None when no try gave one; what all tries used)."""
    cmd = [os.environ.get("EST_CLAUDE", "claude"), "-p", "--model", model, "--effort", "high", "--tools", "", "--strict-mcp-config",
           "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence", "--output-format", "json",
           "--system-prompt", system]
    env = {k: v for k, v in os.environ.items() if k != "CLAUDECODE" and not k.startswith("CLAUDE_CODE_")}
    counts, seconds, got, n = [0] * 5, 0.0, None, 0
    while got is None and n < tries:
        n += 1
        with tempfile.TemporaryDirectory() as empty:
            try:
                r = subprocess.run(cmd, input=asked, cwd=empty, env=env, capture_output=True, text=True, timeout=900)
                out = json.loads(r.stdout)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                continue
        used = out.get("usage") or {}
        made = used.get("cache_creation") or {}
        for i, value in enumerate((used.get("input_tokens"), made.get("ephemeral_5m_input_tokens"), made.get("ephemeral_1h_input_tokens"),
                                   used.get("cache_read_input_tokens"), used.get("output_tokens"))):
            counts[i] += value or 0
        seconds += (out.get("duration_ms") or 0) / 1000
        if not r.returncode and not out.get("is_error"):
            got = read(str(out.get("result") or ""))
    return got, {"tries": n, "seconds": seconds, "units": sum(c * w for c, w in zip(counts, WEIGHTS)) / 1e6, "output": counts[4]}


def mark(*texts):
    return hashlib.sha1("\0".join(texts).encode()).hexdigest()


def split_question(words, tree):
    return f"The words:\n\n{words}\n\nThe repository on that day (folder: files, size: names of its code files):\n\n{tree}"


def match_question(planned, real):
    return ("Planned stories:\n\n" + "\n".join(f"{i}. {s['title']}: {s['what']}" for i, s in enumerate(planned, 1))
            + "\n\nReal stories:\n\n" + "\n\n".join(f"<{task}> {title}\n{text}" for task, title, text in real))


def real_of(db, rid):
    """The real stories the judge is shown: repairs too, old faults not."""
    return db.execute("SELECT task, title, text FROM est5_stories WHERE id = ? AND part != 'found' ORDER BY rowid", (rid,)).fetchall()


def split(db, model, tries=TRIES, only=None):
    """Each requirement split `tries` times, one call after another. One already split from the same question by the same model stays."""
    done = missed = 0
    for rid, words, tree in db.execute("SELECT id, words, outline FROM est5_requirements ORDER BY id").fetchall():
        if only not in (None, rid):
            continue
        asked = split_question(words, tree)
        key = mark(model, SPLIT, asked)
        for n in range(1, tries + 1):
            if db.execute("SELECT 1 FROM est5_splits WHERE id = ? AND try = ? AND asked = ?", (rid, n, key)).fetchone():
                continue
            stories, used = call(model, SPLIT, asked, stories_of)
            if stories is None:
                print(f"{rid}, try {n}: no answer after {used['units']:.3f} units")
                missed += 1
                continue
            with db:
                db.execute("INSERT OR REPLACE INTO est5_splits VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                           (rid, n, model, len(stories), sum(s["size"] for s in stories), json.dumps(stories), used["tries"], used["output"],
                            used["units"], used["seconds"], key, now()))
            done += 1
    return done, missed


def match(db, model, only=None):
    """For each split, which planned stories asked for each real one (repairs too; old faults found are left out)."""
    done = missed = 0
    for rid, n, stories in db.execute("SELECT id, try, stories FROM est5_splits ORDER BY id, try").fetchall():
        if only not in (None, n):
            continue
        planned = json.loads(stories)
        real = real_of(db, rid)
        asked = match_question(planned, real)
        key = mark(model, MATCH, asked)
        if db.execute("SELECT 1 FROM est5_matches WHERE id = ? AND try = ? AND asked = ?", (rid, n, key)).fetchone():
            continue
        covers, used = call(model, MATCH, asked, lambda text: covers_of(text, [r[0] for r in real], len(planned)))
        if covers is None:
            print(f"{rid}, try {n}: no match after {used['units']:.3f} units")
            missed += 1
            continue
        with db:
            db.execute("INSERT OR REPLACE INTO est5_matches VALUES (?,?,?,?,?,?,?)", (rid, n, model, json.dumps(covers), used["units"], key, now()))
        done += 1
    return done, missed


# --- the figures ------------------------------------------------------------------------------------


def bound(values, share=0.9):
    """The value that a new case of the same kind stays under with probability `share`; the largest when there are too few to say."""
    ordered = sorted(values)
    return ordered[min(len(ordered), math.ceil(share * (len(ordered) + 1))) - 1]


def low_bound(values, share=0.9):
    return -bound([-v for v in values], share)


def cases(db):
    out = []
    for rid, name, at, words, tree in db.execute("SELECT id, name, asked_at, words, outline FROM est5_requirements ORDER BY id").fetchall():
        splits = db.execute("SELECT planned, points, stories, model, asked FROM est5_splits WHERE id = ? ORDER BY try", (rid,)).fetchall()
        current = [s for s in splits if s[4] == mark(s[3], SPLIT, split_question(words, tree))]
        if len(current) != TRIES or len(splits) != TRIES or len({s[3] for s in splits}) > 1:
            raise SystemExit(f"{rid}: {len(splits)} splits by {sorted({s[3] for s in splits})}, {len(current)} of them of the question as it "
                             f"is now; {TRIES} are needed, by one model")
        tries = [s[:2] for s in splits]
        parts = dict(db.execute("SELECT part, COUNT(*) FROM est5_stories WHERE id = ? GROUP BY part", (rid,)))
        planned = st.mean(p for p, _ in tries)
        real = parts.get("stories", 0) + parts.get("repairs", 0)
        units, known = db.execute("SELECT SUM(e.units), SUM(e.finished = 1 AND e.units IS NOT NULL) FROM est5_stories s JOIN est_stories e ON e.task = s.task "
                                  "WHERE s.id = ? AND s.part != 'found'", (rid,)).fetchone()
        before = [u for u, in db.execute("SELECT units FROM est_stories WHERE finished = 1 AND track != 'shared' AND last_at < ?", (at,))]
        row = {"id": rid, "name": name, "tries": [p for p, _ in tries], "planned_points": [p for _, p in tries], "planned": planned, "real": real,
               "repairs": parts.get("repairs", 0), "found": parts.get("found", 0), "ratio": real / planned,
               "with_found": (real + parts.get("found", 0)) / planned, "units": units if known == real else None,
               "units_ratio": units / (planned * st.median(before)) if known == real and len(before) >= FEW else None}
        held = db.execute("SELECT covers, model, asked FROM est5_matches WHERE id = ? ORDER BY try", (rid,)).fetchall()
        matches = [json.loads(covers) for (covers, model, asked), s in zip(held, splits)
                   if asked == mark(model, MATCH, match_question(json.loads(s[2]), real_of(db, rid)))]
        if len(matches) == TRIES and len({model for _, model, _ in held}) == 1:
            row["foreseen"] = [sum(bool(v) for v in m.values()) for m in matches]
            row["never_built"] = [p - len({n for v in m.values() for n in v}) for p, m in zip(row["tries"], matches)]
            row["missed_by_both"] = sorted(t for t in matches[0] if not any(m[t] for m in matches))
        out.append(row)
    return out


def spread(values):
    return {"low": low_bound(values), "middle": st.median(values), "high": bound(values), "cases": len(values)}


def report(db):
    rows = cases(db)
    judged = rows if len(rows) > 2 else []
    for row in judged:
        others = [r["ratio"] for r in rows if r is not row]
        row["middle"], row["upper"] = st.median(others), bound(others)
    got = {"cases": rows, "real": sum(r["real"] for r in rows), "planned": sum(r["planned"] for r in rows), "ratio": spread([r["ratio"] for r in rows]),
           "ratio_with_found": spread([r["with_found"] for r in rows]),
           "tries_agree": sum(abs(a - b) <= max(1, 0.25 * max(a, b)) for a, b in (r["tries"][:2] for r in rows)) / len(rows)}
    units = [r["units_ratio"] for r in rows if r["units_ratio"] is not None]
    got["units_ratio"] = spread(units) if units else None
    got["unmatched"] = [r["id"] for r in rows if "missed_by_both" not in r]
    got["missed_by_both"] = None if got["unmatched"] else sorted(t for r in rows for t in r["missed_by_both"])
    if judged:
        got["held"] = sum(r["ratio"] <= r["upper"] for r in rows) / len(rows)
        got["width"] = max(r["upper"] / r["middle"] for r in rows)
        got["error"] = st.median(abs(r["planned"] * r["middle"] - r["real"]) / r["real"] for r in rows)
        got["error_without_ratio"] = st.median(abs(r["planned"] - r["real"]) / r["real"] for r in rows)
        got["error_same_count"] = st.median(abs(st.median(o["real"] for o in rows if o is not r) - r["real"]) / r["real"] for r in rows)
        got["rank_correlation"] = spearman([r["planned"] for r in rows], [r["real"] for r in rows])
        got["pass"] = {"tries": got["tries_agree"] >= 0.8, "held": got["held"] >= 0.9, "width": got["width"] <= 1.5}
    with db:
        db.execute("DELETE FROM est5_figures")
        db.executemany("INSERT INTO est5_figures VALUES (?,?,?)", [(k, json.dumps(v), now()) for k, v in got.items()])
    return got


def ratio(db):
    """What an estimate multiplies the number of planned stories by: {low, middle, high, cases, passed}; `passed` is whether the pass
    line held, so that a range that failed it is never shown as proven. None when it was never measured."""
    try:
        rows = {k: json.loads(v) for k, v in db.execute("SELECT name, value FROM est5_figures WHERE name IN ('ratio', 'pass')")}
    except sqlite3.OperationalError:
        return None
    return {**rows["ratio"], "passed": all(rows["pass"].values()) if "pass" in rows else False} if "ratio" in rows else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=("load", "split", "match", "report"))
    parser.add_argument("--config", required=True)
    parser.add_argument("--model")
    args = parser.parse_args(argv)
    if args.what in ("split", "match") and not args.model:
        parser.error(f"{args.what} needs --model")
    config = json.loads(Path(args.config).read_text())
    db = sqlite3.connect(config["out"], timeout=60)
    tables(db)
    if args.what == "load":
        spec = json.loads(Path(config["split"]).read_text())
        log = sqlite3.connect(f"file:{config['log']}?mode=ro", uri=True)
        print("%d requirements, %d real stories" % fill(
            db, log, spec, cards(spec, config), lambda name, at: outline(spec["repos"][name]["path"], spec["repos"][name].get("ref", "HEAD"), at)))
        log.close()
    elif args.what == "report":
        for name, value in report(db).items():
            for line in (map(json.dumps, value) if name == "cases" else [json.dumps(value)]):
                print(f"{name}: {line}")
    else:
        print("done %d, no answer %d" % (split if args.what == "split" else match)(db, args.model))
    db.close()


if __name__ == "__main__":
    main()
