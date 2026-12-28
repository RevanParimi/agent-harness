#!/usr/bin/env python3
"""What will this take: the Estimate page. Read-only, from the estimator's own database and the lists of what waits.

    python3 ui/estimates.py --estimator /path/to/estimator.db                       # what can be picked
    python3 ui/estimates.py --estimator … --stories WEB-41,WEB-42 [--model build=…]  # what it would take

The rules are in RULES.md; change both together. How an estimate is made is estimate.py's, which stories wait is est_record.py's, how a
requirement is split is est_split.py's. None of it is written again here (docs/ESTIMATOR.md).
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import re
import sqlite3
import statistics as st
import subprocess
import sys
import threading
from collections import OrderedDict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent):
    if str(folder) not in sys.path:
        sys.path.append(str(folder))

import around  # noqa: E402
from points import DB, Unread, points_data  # noqa: E402

try:                            # the estimator's programs stand beside this folder; without them this page alone fails
    import est_data
    import est_record
    import est_split
    import estimate as estimator
except ImportError:
    est_data = est_record = est_split = estimator = None

# beside the database: est_data.py's config, the price list, and the measured factors once there are any
CONFIG, PRICES, FACTORS = "config.json", "prices.json", "factors.json"
LEAST, MOST = 12, 20_000        # characters of a requirement
MANY = 100                      # planned stories; a split has at most about ten
KEPT = 20                       # splits held in memory, the newest
TITLE, BARE = 90, 24           # characters of a name; one shorter than the second says too little alone


class Refused(ValueError):
    """A question that cannot be asked, in words for the owner."""


class NotFound(Exception):
    pass


def beside(path: Path, name: str) -> dict | None:
    try:
        got = json.loads((path.parent / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) else None


def reading(path: Path) -> sqlite3.Connection:
    if not estimator:
        raise Unread("the estimator's programs are not here")
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)


# --- what waits ---------------------------------------------------------------------------------------


def short(text: str) -> str:
    """A list's row holds the whole task: its name is what stands before the first colon, bracket or full stop; a bare word takes what follows it too."""
    text = text.replace("**", "").replace("`", "").strip()
    name = re.split(r": |; | \(|\. ", text, maxsplit=1)[0]
    if len(name) < BARE:
        name = re.split(r"; |\. ", text, maxsplit=1)[0]
    return name if len(name) <= TITLE else name[:TITLE].rsplit(" ", 1)[0] + " …"


def titles(config: dict) -> dict[str, str]:
    out = {}
    for lane in config.get("lanes", []):
        rows = est_data.lines(Path(lane["dir"], lane["list"]))
        out.update({task: name for task, name in around.names_in("\n".join(rows)).items() if name and task not in out})
        for line in rows:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if line.startswith("|") and len(cells) > 2 and cells[1]:
                out.setdefault(cells[0], short(cells[1]))
    for task in est_record.state_queue(config):
        if task.get("title"):
            out[task["id"]] = task["title"]
    return out


def waiting(path: Path, db: sqlite3.Connection) -> tuple[list[dict] | None, list[str]]:
    """The stories that wait, as the record of estimates finds them; None when their lists cannot be read. And the lists that are missing."""
    config = beside(path, CONFIG)
    if not config:
        return None, []
    try:
        found, left = est_record.queued(config, db)
        named = titles(config)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.CalledProcessError):
        return None, []
    return ([{"id": s["task"], "title": named.get(s["task"]), "where": s["queue"], "size": s["size"], "lane": s["lane"], "begun": s["part_done"]} for s in found],
            [k.removeprefix("lane ") for k in left if k.startswith("lane ")])


def models_of(path: Path) -> list[str]:
    """The models that can be asked for: those the config names for the calibration runs, when they have a price."""
    prices = beside(path, PRICES) or {}
    named = list((((beside(path, CONFIG) or {}).get("calib") or {}).get("models") or {}).values())
    return [m for m in named if m in prices] or named or list(prices)


def split_of(path: Path, db: sqlite3.Connection) -> dict | None:
    """What splitting a requirement took when it was tested, and with which model; None: it was never tested here, so it is not offered."""
    ratio = est_split.ratio(db)
    repos = list(repositories(path))
    try:
        rows = db.execute("SELECT model, units, seconds FROM est5_splits ORDER BY made_at DESC").fetchall()
    except sqlite3.OperationalError:
        rows = []
    if not ratio or not rows or not repos:
        return None
    return {"model": rows[0][0], "repos": repos, "units": st.median(r[1] for r in rows), "seconds": st.median(r[2] for r in rows), "cases": ratio["cases"]}


def repositories(path: Path) -> dict[str, dict]:
    """The repositories that requirements are about. Their file holds a person's words too: nothing else of it is read further."""
    config = beside(path, CONFIG) or {}
    try:
        return json.loads(Path(config["split"]).read_text(encoding="utf-8"))["repos"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def now_of(now: datetime | None) -> str:
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ")


def queue_data(path: Path = DB, seen: str | None = None, now: datetime | None = None, first: bool = False) -> dict:
    """What can be picked and chosen. `seen`: the reading the page holds; when it is still so, only that is said. `first`: with the estimate of all that wait,
    which the page would ask for next."""
    try:
        with closing(reading(path)) as db:
            meta = dict(db.execute("SELECT key, value FROM est_meta"))
            known = estimator.load(db)
            queue, missing = waiting(path, db)
            got = {"filled_at": meta.get("filled_at"), "collected_at": meta.get("log_collected"), "known": len(known),
                   "typical": {m: round(st.median(s[m] for s in known), 3) for m in estimator.MEASURES} if known else None,
                   "queue": queue, "missing": missing, "models": models_of(path), "split": split_of(path, db),
                   "beside": [stamped(path, name) for name in (PRICES, FACTORS)]}
    except sqlite3.Error as exc:
        raise Unread(f"{type(exc).__name__}: {exc}") from exc
    mark = hashlib.sha256(json.dumps(got).encode()).hexdigest()[:16]
    head = {"now": now_of(now), "seen": mark}
    if seen == mark:
        return {**head, "same": True}
    if first and queue and estimator:
        try:
            got["estimate"] = estimate_data(path)
        except (Unread, Refused):            # the page asks for it, and is told
            pass
    return {**head, **got}


# --- the figures --------------------------------------------------------------------------------------


def stamped(path: Path, name: str) -> float | None:
    try:
        return (path.parent / name).stat().st_mtime
    except OSError:
        return None


def tested(db: sqlite3.Connection, use: str | None) -> list[dict]:
    """How this way of estimating did on past runs (est_backtest.py): a plain count is judged as a plain count."""
    try:
        rows = db.execute("SELECT name, value, at FROM est6_figures ORDER BY name").fetchall()
    except sqlite3.OperationalError:
        return []
    out = []
    for name, value, at in rows:
        what, _, plain = name.partition(", ")
        got, (of, measure) = json.loads(value), what.split(" ")
        if got.get("method") == estimator.METHOD and bool(plain) != bool(use):
            out.append({"of": int(of), "measure": measure, "runs": got.get("runs"), "separate": got.get("separate"), "under": got.get("share under upper"),
                        "widest": got.get("worst upper/middle"), "verdict": got.get("verdict"), "stories": got.get("stories"), "at": at})
    return sorted(out, key=lambda r: (r["measure"] != "units", r["of"]))


@functools.lru_cache(maxsize=64)
def worked_out(path: str, mark: str, asked: tuple, models: tuple, planned: bool) -> dict:
    place = Path(path)
    factors, prices = beside(place, FACTORS), beside(place, PRICES)
    rows = [{"lane": lane, "size": size} for lane, size in asked]
    with closing(reading(place)) as db:
        try:
            got = estimator.estimate(db, rows, dict(models), factors, prices, planned)
        except SystemExit as said:                        # the estimator's own words for what it will not do
            return {"count": len(asked), "cannot": str(said)}
        known = estimator.load(db)
        did = tested(db, got["use"])
    sizes = sorted({size for _, size in asked if size is not None}) if got["use"] == "size" else []
    try:
        newer = points_data(place)["foretell"] if got["use"] == "size" else None       # do points help on the newest stories: the Points page's verdict
    except (Unread, ImportError):
        newer = None
    part = lambda measure: sum(j[f"past_{measure}"] for j in got["jobs"]) * got["shared"][f"{measure}_share"]      # noqa: E731
    return {
        "count": got["count"], "known": got["known"], "use": got["use"], "thin": [s for s in sizes if sum(k["size"] == s for k in known) < estimator.MIN], "newer": newer,
        # which of lane and size the record has proved best, and how both did there: the reason why one counts or not
        "chosen": got["chosen"], "proof": got["errors"],
        "range": got["range"], "total": got["total"], "past_total": got["past_total"], "planned": got["planned"], "tested": did,
        "jobs": [{**{k: j[k] for k in ("job", "model", "units", "hours", "past_units", "past_hours", "past_stories")}, "past_models": got["past_models"].get(j["job"], {}),
                  "cases": min((c or 0 for c in j["factor_cases"]), default=None)} for j in got["jobs"]],
        "shared": {"units": part("units"), "hours": part("hours"), "chats": got["shared"]["chats_share"], "bench": got["shared"]["bench_share"]},
        "not_measured": [text.split(" on ", 1) for text in got["not_measured"]], "compared": bool(factors and factors.get("jobs")),
        # the estimator's own remarks on the chosen models; what the page says itself (whom a model counts as) and what is of no weight are left out
        "notes": [note for note in got["notes"] if not re.search(r" counted as |^left out of the past mix", note)],
        "same_as": sorted((factors or {}).get("same_as", {}).items()), "priced": prices is not None, "dollars": got["dollars"], "past_dollars": got["past_dollars"], "no_price": got["no_price"]}


def estimate_data(path: Path = DB, stories: list[str] | None = None, models: dict[str, str] | None = None, planned: int | None = None) -> dict:
    """The estimate of the named stories that wait (all of them when none is named), or of so many planned ones.

    A planned story is only counted: how many stories a split becomes was measured, how good the sizes in it are was not."""
    try:
        with closing(reading(path)) as db:
            meta = dict(db.execute("SELECT key, value FROM est_meta"))
            queue = [] if planned else waiting(path, db)[0] or []
    except sqlite3.Error as exc:
        raise Unread(f"{type(exc).__name__}: {exc}") from exc
    if planned:
        ids, gone, asked = [], [], [(None, None)] * planned
    else:
        held = {s["id"]: s for s in queue}
        ids = [i for i in dict.fromkeys(stories) if i in held] if stories else list(held)
        gone = [i for i in dict.fromkeys(stories or []) if i not in held]
        asked = [(held[i]["lane"], held[i]["size"]) for i in ids]
    head = {"ids": ids, "gone": gone}
    if not asked:
        return {**head, "count": 0}
    mark = f"{meta.get('filled_at')}|{path.stat().st_mtime}|{stamped(path, FACTORS)}|{stamped(path, PRICES)}"
    try:
        # the order of the stories changes nothing
        return {**head, **worked_out(str(path), mark, tuple(sorted(asked, key=str)), tuple(sorted((models or {}).items())), bool(planned))}
    except sqlite3.Error as exc:
        raise Unread(f"{type(exc).__name__}: {exc}") from exc


def question(path: Path, query: dict[str, list[str]]) -> dict:
    """What an address asks for, as estimate_data() takes it."""
    if not estimator:
        raise Unread("the estimator's programs are not here")
    models = {}
    for text in query.get("model", []):
        job, _, model = text.partition(":")
        if job not in est_data.JOBS or model not in models_of(path):
            raise Refused("This model or this job is not known here.")
        models[job] = model
    planned = query.get("planned", [None])[0]
    if planned is not None and not (re.fullmatch(r"\d{1,3}", planned) and 1 <= int(planned) <= MANY):
        raise Refused(f"A number of planned tasks is between 1 and {MANY}.")
    return {"stories": [s for s in query.get("stories", [""])[0].split(",") if s], "models": models, "planned": int(planned) if planned else None}


# --- a requirement, split by a model --------------------------------------------------------------------


class Splits:
    """The requirements typed on the page, split by the model the split was tested with. One at a time, in the memory of the app only:
    neither the words nor the stories are written anywhere. The model gets no tools (est_split.call)."""

    def __init__(self, path: Path = DB, call=None):
        self.path, self.call = path, call or (est_split and est_split.call)
        self.lock, self.held = threading.Lock(), OrderedDict()

    def ask(self, words, repo) -> dict:
        if not isinstance(words, str) or len(words.strip()) < LEAST:
            raise Refused("Say in a sentence or more what you want.")
        words = words.strip()
        if len(words) > MOST:
            raise Refused(f"That is too long: at most {MOST:,} characters.")
        known = repositories(self.path)
        if not isinstance(repo, str) or repo not in known:
            raise Refused("This repository is not known here.")
        with closing(reading(self.path)) as db:
            how = split_of(self.path, db)
        if not how:
            raise Refused("Splitting a requirement was never tested here.")
        ident = est_split.mark(how["model"], est_split.SPLIT, repo, words)[:12]
        with self.lock:
            was = self.held.get(ident)
            if was and was["state"] != "failed":
                return dict(was)
            if any(one["state"] == "running" for one in self.held.values()):
                raise Refused("Another requirement is being split. Try again in a moment.")
            self.held[ident] = one = {"id": ident, "state": "running", "words": words, "repo": repo, "model": how["model"], "since": now_of(None)}
            self.held.move_to_end(ident)
            while len(self.held) > KEPT:
                self.held.popitem(last=False)
            started = dict(one)
        threading.Thread(target=self.work, args=(one, known[repo]), daemon=True).start()
        return started

    def work(self, one: dict, place: dict) -> None:
        stories, used = None, {}
        try:
            tree = est_split.outline(place["path"], place.get("ref", "HEAD"), now_of(None)) or "(the repository had no commit yet)"
            stories, used = self.call(one["model"], est_split.SPLIT, est_split.split_question(one["words"], tree), est_split.stories_of, tries=2)
        except Exception as exc:  # whatever it was, the page must not wait for ever
            print(f"split: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        with self.lock:
            one.update(state="done" if stories else "failed", units=used.get("units"), stories=[{"title": s["title"], "what": s["what"]} for s in stories or []])

    def one(self, ident: str) -> dict:
        with self.lock:
            if ident not in self.held:
                raise NotFound(ident)
            return dict(self.held[ident])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="What waits, or what it would take, as JSON (read-only).")
    ap.add_argument("--estimator", type=Path, default=DB)
    ap.add_argument("--stories", help="names, with a comma between them; 'all' for all that wait")
    ap.add_argument("--planned", type=int)
    ap.add_argument("--model", action="append", default=[], help="job=model")
    args = ap.parse_args(argv)
    if args.stories or args.planned:
        got = estimate_data(args.estimator, [] if args.stories in (None, "all") else args.stories.split(","), dict(m.split("=", 1) for m in args.model), args.planned)
    else:
        got = queue_data(args.estimator)
    json.dump(got, sys.stdout, indent=1, ensure_ascii=False)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
