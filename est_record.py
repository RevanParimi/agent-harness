#!/usr/bin/env python3
"""Every estimate is kept before the work starts and closed with what was used (HARNESS-8, EST8).

    python3 -B est_record.py --config <config.json>             # fill the tables from the log, close, keep
    python3 -B est_record.py --config <config.json> --report    # what is kept; writes nothing
    python3 -B est_record.py --config <config.json> --show ID    # the runner's line for one story; writes nothing

Reads the log and the state file, writes the estimator's database, calls no model and touches no runner.
docs/ESTIMATOR.md, "The record", says what is kept and what is judged."""
import argparse
import json
import math
import sqlite3
import statistics as st
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import est_data
import estimate as M

QUEUED = ("todo", "blocked")                                    # of the state file
NOT_QUEUED = ("paused", "removed", "stretch")                   # scopes that wait for the owner to bring them back
STARTED = ("in_progress", "review_required", "changes_requested")
CASES = 10                                                      # fewer cases are too few to say
TEN = 10                                                        # the pass line is judged on closed stories in tens
UNDER, WIDTH = 0.9, 1.5                                         # the pass line of docs/ESTIMATOR.md
MEASURES, BOUNDS = M.MEASURES, M.BOUNDS
FIGURES = tuple(f"{measure}_{bound}" for measure in MEASURES for bound in BOUNDS)
TABLES = f"""
CREATE TABLE IF NOT EXISTS est8_record(task TEXT, n INTEGER, queue TEXT, lane TEXT, size REAL, method TEXT, made_at TEXT,
    log_collected TEXT, known INTEGER, {', '.join(f'{name} REAL' for name in FIGURES)}, detail TEXT, PRIMARY KEY(task, n));
CREATE TRIGGER IF NOT EXISTS est8_record_no_replace BEFORE INSERT ON est8_record
    WHEN EXISTS (SELECT 1 FROM est8_record WHERE task = NEW.task AND n = NEW.n)
    BEGIN SELECT RAISE(ABORT, 'an estimate is never changed'); END;
CREATE TRIGGER IF NOT EXISTS est8_record_no_change BEFORE UPDATE ON est8_record
    BEGIN SELECT RAISE(ABORT, 'an estimate is never changed'); END;
CREATE TRIGGER IF NOT EXISTS est8_record_no_delete BEFORE DELETE ON est8_record
    BEGIN SELECT RAISE(ABORT, 'an estimate is never removed'); END;
CREATE TABLE IF NOT EXISTS est8_used(task TEXT PRIMARY KEY, units REAL, hours REAL, first_at TEXT, last_at TEXT,
    closed_at TEXT, changed_at TEXT, log_collected TEXT);
"""


def state_queue(config):
    """The tasks of the state file; while another session is half way through writing it, those of its branch."""
    try:
        return json.loads(Path(config["state_repo"], config["state_file"]).read_text())["tasks"]
    except (OSError, ValueError, KeyError):
        committed = est_data.git(config["state_repo"], "show", f"{config.get('state_ref', 'HEAD')}:{config['state_file']}")
        return json.loads(committed)["tasks"]


def lane_of(task):
    text = str(task.get("lane") or task.get("review_lane") or "").lower()
    return next((lane for lane in M.LANES if text.startswith(lane)), None)


def queued(config, db):
    """([{task, queue, lane, size, part_done}] of the stories that wait and have no work in the log, {task: why it is left
    out}). A task in the state file and in a lane's list takes its lane and size from the state file; under way or done in
    either one, it has no estimate made. A step the config names and a list does not hold counts as open, and while any list
    cannot be read nothing of the state file is estimated: what a lane has begun is not known then."""
    worked = {task for task, in db.execute("SELECT task FROM est_sessions UNION SELECT task FROM est_stories")}
    before = est_data.sizes_before(config.get("sizes", ""))
    found, left, rows, by_steps, steps_open, in_lanes, unread = {}, {}, [], set(), set(), {}, False

    def under_way(name, statuses):
        if any(status.startswith("doing") for status in statuses):
            in_lanes[name] = "started"
        elif any(status.startswith("done") for status in statuses):
            in_lanes.setdefault(name, "done in a lane's list")

    for lane in config.get("lanes", []):
        listed = est_data.list_rows(Path(lane["dir"], lane["list"]))
        if not listed:
            left[f"lane {lane['name']}"] = "its list is missing or holds no task"
            unread = True
        for step, card in lane.get("cards", {}).items():
            by_steps.add(card)
            if not listed.get(step, "").startswith("done"):
                steps_open.add(card)
        if lane.get("task"):                            # its list holds the steps of one story, not stories
            under_way(lane["task"], listed.values())
        else:
            rows += [(name, status, lane["name"]) for name, status in listed.items()]
    for name, status, _ in rows:
        under_way(name, [status])

    def offer(task, queue, lane, size):
        size = before[task][0] if task in before else size
        if task in worked:
            left[task] = "work already in the log"
        elif task in in_lanes:
            left[task] = in_lanes[task]
        elif size is not None and (isinstance(size, bool) or not isinstance(size, (int, float)) or not math.isfinite(size)):
            left[task] = "its size is not a number"
        else:
            found[task] = {"task": task, "queue": queue, "lane": lane, "size": size, "part_done": task in by_steps}

    tasks = state_queue(config)
    for task in tasks:
        name, status = task["id"], task.get("status")
        if task.get("scope") in NOT_QUEUED or status not in QUEUED + STARTED:
            continue
        if unread:
            left[name] = "a lane's list cannot be read"
        elif name in steps_open:
            left[name] = "estimated as the steps of its lane"
        elif status == "blocked" and name in by_steps:
            left[name] = "its lane's steps are done, not back in the queue"
        elif status in STARTED:
            left[name] = "started"
        else:
            offer(name, "state", lane_of(task), task.get("points"))
    known = {task["id"] for task in tasks}
    for name, status, lane in rows:
        if name in known:
            continue
        if status.startswith(("todo", "waits")):
            offer(name, lane, None, None)
        elif status.startswith("doing"):
            left[name] = "started"
    return list(found.values()), left


def collected(db):
    try:
        row = db.execute("SELECT value FROM est_meta WHERE key = 'log_collected'").fetchone()
    except sqlite3.OperationalError:
        return None
    return row and row[0]


def part_done(detail):
    """Whether part of the card had been done by a lane's steps when this estimate was made."""
    return bool(json.loads(detail or "{}").get("part_done"))


def of_ten(stories, history, story, use):
    """{measure: [middle, upper]}: this story's part of a run of ten, from the past runs of ten; a ten of closed stories is set
    against the sum of its ten parts. {} when there are too few past runs for a range."""
    out = {}
    for measure in MEASURES:
        got = M.spread(stories, TEN, measure, use, history=history)
        if "up" in got:
            alone = M.base(stories, [story], use, measure)
            out[measure] = [alone * got["mid"], alone * got["up"]]
    return out


def keep(db, stories, now):
    """One new row for each story that has none with this method, lane and size. Returns (kept, already held, why not)."""
    kept, held, made = [], 0, {}
    finished = M.load(db)
    history = M.History(finished)
    for story in stories:
        last = db.execute("SELECT n, method, lane, size, detail FROM est8_record WHERE task = ? ORDER BY n DESC LIMIT 1",
                          (story["task"],)).fetchone()
        if last and (*last[1:4], part_done(last[4])) == (M.METHOD, story["lane"], story["size"], story["part_done"]):
            held += 1
            continue
        same = (story["lane"], story["size"])
        if same not in made:                            # the estimate depends on nothing else of the story
            try:
                alone = {"lane": story["lane"], "size": story["size"]}
                got = M.estimate(db, [alone])
                made[same] = got, of_ten(finished, history, alone, got["use"])
            except SystemExit as said:
                return kept, held, str(said)
        got, ten = made[same]
        figures = [got["stories"][measure][bound] for measure in MEASURES for bound in BOUNDS]
        detail = {"use": got["use"], "jobs": {j["job"]: {m: j[f"past_{m}"] for m in MEASURES} for j in got["jobs"]},
                  "past_models": got["past_models"], "shared": got["shared"], "runs": got["range"], "tested": got["tested"],
                  "ten": ten}
        if story["part_done"]:                          # the size is the whole card's, what is left of it is not
            detail["part_done"] = True
        row = [story["task"], (last[0] if last else 0) + 1, story["queue"], story["lane"], story["size"], got["method"], now,
               collected(db), got["known"], *figures, json.dumps(detail, sort_keys=True)]
        db.execute(f"INSERT INTO est8_record VALUES ({','.join('?' * len(row))})", row)
        kept.append(story["task"])
    return kept, held, None


def close(db, now):
    """What each estimated story used, once it is finished. The log is collected behind the work, so a later run may raise
    the figures; when it was first closed stays. Returns the tasks closed now."""
    closed = []
    for task, units, working, first, last in db.execute(
            "SELECT task, units, working_s, first_at, last_at FROM est_stories WHERE finished = 1 AND units > 0 "
            "AND task IN (SELECT task FROM est8_record) ORDER BY task").fetchall():
        used = (units, (working or 0) / 3600, first, last)
        held = db.execute("SELECT units, hours, first_at, last_at FROM est8_used WHERE task = ?", (task,)).fetchone()
        if not held:
            db.execute("INSERT INTO est8_used VALUES (?,?,?,?,?,?,?,?)", (task, *used, now, now, collected(db)))
            closed.append(task)
        elif tuple(held) != used:
            db.execute("UPDATE est8_used SET units = ?, hours = ?, first_at = ?, last_at = ?, changed_at = ?, "
                       "log_collected = ? WHERE task = ?", (*used, now, collected(db), task))
    return closed


def judged(db):
    """For each closed story the last estimate made before its first work, with what it used. A story opened again is not
    judged until it is finished again; one estimated after a lane had done part of it is never judged (partly())."""
    cursor = db.execute(
        "SELECT r.task, r.n, r.lane, r.size, r.method, r.made_at, " + ", ".join(f"r.{name}" for name in FIGURES) +
        f", u.units AS used_units, u.hours AS used_hours, u.first_at, u.closed_at, r.detail {M.CLOSED} ORDER BY r.task")
    names = [c[0] for c in cursor.description]
    return [row for row in (dict(zip(names, values)) for values in cursor) if not part_done(row["detail"])]


def partly(db):
    """Closed stories whose estimate was made at the whole card's size after part of it was done: kept, never judged."""
    return [task for task, detail in db.execute(
        "SELECT r.task, r.detail FROM est8_used u JOIN est8_record r ON r.task = u.task AND r.n = "
        "(SELECT MAX(n) FROM est8_record WHERE task = u.task AND made_at <= u.first_at) ORDER BY r.task")
        if part_done(detail)]


def late(db):
    """Closed stories whose every estimate was made after the work had begun: kept, never judged."""
    return [task for task, in db.execute(
        "SELECT task FROM est8_used u WHERE NOT EXISTS (SELECT 1 FROM est8_record r WHERE r.task = u.task "
        "AND r.made_at <= u.first_at) ORDER BY task")]


def tens(rows, measure):
    """[(used, middle, upper)] of the closed stories in whole tens, in the order they began. A ten with a story whose estimate
    kept no part of a run of ten has no range and is left out."""
    order = sorted(rows, key=lambda r: (r["first_at"], r["task"]))
    found = []
    for i in range(0, len(order) - TEN + 1, TEN):
        ten = order[i:i + TEN]
        parts = [json.loads(r["detail"] or "{}").get("ten", {}).get(measure) for r in ten]
        if all(parts):
            found.append((sum(r[f"used_{measure}"] for r in ten), sum(p[0] for p in parts), sum(p[1] for p in parts)))
    return found


def summary(rows, measure):
    """How far off the judged estimates were. One story's range is far too wide for the pass line of docs/ESTIMATOR.md, so
    single stories are only counted and the line is judged on tens (tens())."""
    ranged = [r for r in rows if r[f"{measure}_up"] is not None and r[f"{measure}_mid"]]
    found = [t for t in tens(rows, measure) if t[1] > 0]
    got = {"cases": len(ranged), "under": sum(1 for r in ranged if r[f"used_{measure}"] <= r[f"{measure}_up"]),
           "tens": len(found), "tens_under": sum(1 for used, _, up in found if used <= up * (1 + 1e-9))}
    if len(found) >= CASES:
        got["real_over_middle"] = st.median(used / mid for used, mid, _ in found)
        got["widest"] = max(up / mid for _, mid, up in found)
        got["holds"] = got["tens_under"] >= UNDER * len(found) - 1e-9
        got["narrow"] = got["widest"] <= WIDTH + 1e-9
        got["passed"] = got["holds"] and got["narrow"]
    return got


def shown(db, task):
    """The runner's line for one story: the estimate kept last. None is made once the log shows work on a story has begun,
    but a log that lags can let one be made after the start (docs/ESTIMATOR.md, "What is judged"). A card that a lane has
    done part of is estimated whole, and says so."""
    row = None
    if db and db.execute("SELECT 1 FROM sqlite_master WHERE name = 'est8_record'").fetchone():
        row = db.execute("SELECT task, units_mid, units_up, hours_mid, hours_up, detail FROM est8_record "
                         "WHERE task = ? COLLATE NOCASE ORDER BY n DESC LIMIT 1", (task,)).fetchone()
    if not row:
        return f"estimate {task.upper()}: none was kept before its start"
    name, units, units_up, hours, hours_up, detail = row
    whole = "whole card, part already done" if part_done(detail) else "whole story"
    said = lambda middle, up, unit: f"{middle:.1f} {unit}" + ("" if up is None else f", up to {up:.1f}")    # noqa: E731
    return f"estimate {name} ({whole}, not proven): {said(units, units_up, 'units')}; {said(hours, hours_up, 'h at work')}"


def record(db, config, now=None):
    """Close what has finished, then keep an estimate for what waits. One transaction: all or nothing."""
    now = now or est_data.stamp(datetime.now(timezone.utc).timestamp())
    db.executescript(TABLES)
    with db:
        closed = close(db, now)
        stories, left = queued(config, db)
        kept, held, why = keep(db, stories, now)
    return {"closed": closed, "kept": kept, "held": held, "left_out": left, "not_estimated": why}


def say(db, got=None):
    """The record in words and figures: what this run did (when it ran), then how past estimates did, worst first."""
    lines = []
    if got:
        lines.append(f"Kept {len(got['kept'])} new estimates, {got['held']} already held; closed {len(got['closed'])}.")
        if got["not_estimated"]:
            lines.append(f"Not estimated: {got['not_estimated']}")
        for why, count in sorted(Counter(got["left_out"].values()).items()):
            names = ", ".join(sorted(t for t, w in got["left_out"].items() if w == why))
            lines.append(f"  left out, {why} ({count}): {names}")
    total, stories = db.execute("SELECT COUNT(*), COUNT(DISTINCT task) FROM est8_record").fetchone()
    rows = judged(db)
    lines.append(f"Record: {total} estimates of {stories} stories; {len(rows)} judged"
                 + (": too few to say." if len(rows) < CASES else "."))
    if late(db):
        lines.append(f"  closed and not judged, the estimate came after the work had begun: {', '.join(late(db))}")
    if partly(db):
        lines.append(f"  closed and not judged, part of the card was done before the estimate: {', '.join(partly(db))}")
    if rows:
        rows.sort(key=lambda r: -(r["used_units"] / r["units_mid"] if r["units_mid"] else 0))
        lines.append(f"  {'story':14}{'units: middle':>15}{'up to':>8}{'used':>8}{'hours: middle':>16}{'up to':>8}{'used':>8}")
        for r in rows:
            cell = lambda name, width: f"{'-' if r[name] is None else format(r[name], '.1f'):>{width}}"      # noqa: E731
            lines.append(f"  {r['task']:14}" + cell("units_mid", 15) + cell("units_up", 8) + cell("used_units", 8)
                         + cell("hours_mid", 16) + cell("hours_up", 8) + cell("used_hours", 8))
    for measure in MEASURES if len(rows) >= CASES else ():
        held = summary(rows, measure)
        lines.append(f"  {measure}: {held['under']} of {held['cases']} stories under their own upper end.")
        if "passed" in held:
            lines.append(f"    Pass line, on stories in tens: {'passed' if held['passed'] else 'failed'}. Under the upper end "
                         f"{held['tens_under']} of {held['tens']} ({'holds' if held['holds'] else 'does not hold'}); upper at most "
                         f"{held['widest']:.2f} times the middle ({'narrow enough' if held['narrow'] else 'too wide'}); "
                         f"real/middle {held['real_over_middle']:.2f}.")
        else:
            lines.append(f"    Stories in tens, in the order they began: {held['tens']} with a range, too few to say.")
        for used, middle, up in tens(rows, measure):
            lines.append(f"    a ten: middle {middle:.1f}, up to {up:.1f}, used {used:.1f}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", required=True, help="est_data.py's config")
    ap.add_argument("--report", action="store_true", help="only say what is kept")
    ap.add_argument("--show", metavar="STORY", help="only say the estimate kept for one story, in one line")
    ap.add_argument("--no-fill", action="store_true", help="do not fill the est_* tables from the log first")
    args = ap.parse_args(argv)
    config = json.loads(Path(args.config).read_text())
    if args.show:
        db = (sqlite3.connect(f"file:{config['out']}?mode=ro", uri=True, timeout=10)
              if Path(config["out"]).exists() else None)
        try:
            print(shown(db, args.show))
        finally:
            if db:
                db.close()
        return
    if not (args.report or args.no_fill):
        est_data.fill(config, config["log"], config["out"])
    needed = "est8_record" if args.report else "est_stories"
    missing = ("nothing is kept here yet: run without --report" if args.report
               else "the est_* tables are not filled here: run without --no-fill")
    if not Path(config["out"]).exists():
        raise SystemExit(missing)
    db = (sqlite3.connect(f"file:{config['out']}?mode=ro", uri=True, timeout=60) if args.report
          else sqlite3.connect(config["out"], timeout=60))
    try:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (needed,)).fetchone():
            raise SystemExit(missing)
        print(say(db, None if args.report else record(db, config)))
    finally:
        db.close()


if __name__ == "__main__":
    main()
