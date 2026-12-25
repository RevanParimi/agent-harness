#!/usr/bin/env python3
"""The model factors (HARNESS-8, EST7): what one passed result costs each model against a base model, in units and in working
time, from the calibration runs (est_calib.py). docs/ESTIMATOR.md, "The model factors", says how to read them. Calls no model.

    python3 -B est_factors.py --config C [--base opus] [--grades regrades.json] [--prices prices.json]        prints
    python3 -B est_factors.py ... --out factors.json [--same-as OLD=NEW ...]     and writes estimate.py's factors file and est7_*

--grades: grades corrected by hand, {"runs": {folder: {"passed": 0 or 1, "why": "..."}}, "kept": {folder: why it was looked at and
stays}}. The rows in est3_runs stay as they are; the figures as graded are always shown first. The prices are for the last line only; a model with a second price above some
prompt length has it under "over": {"prompt": tokens, and the five prices}."""
import argparse
import contextlib
import itertools
import json
import math
import random
import sqlite3
import statistics as st
import time
from pathlib import Path

import est_calib as C
from est_data import JOBS, stamp

Z = 1.645                       # the middle 90%
SURE = 1.25                     # a factor is sure when its range stays within this many times either way
STEPS = (1, 1.5, 2, 3, 4, 6, 8, 12, 16, 24, 32)         # times the tasks or tries there are, in the search for how many it takes
TIMES = 2000                    # drawings a step of that search
FEW = 10                        # fewer tasks than this are too few to say
DIFFERS = 0.05
MEASURES = {"units": "units_cold", "hours": "working_s"}
PRICE_KEYS = ("input", "cache_write_5m", "cache_write_1h", "cache_read", "output")
GRADED, CORRECTED, EVERY = "as graded", "corrected", "every run"
TABLES = {"est7_factors": "job, model, base, measure, basis, factor, low, high, tasks, runs, undrawn, why, made_at",
          "est7_sizes": "job, size, task, model, base, measure, runs, passed_as_graded, passed_corrected, each, factor_every_run",
          "est7_spread": "job, model, base, measure, between_tasks, between_tries, chance, tasks, tries, width_now, tasks_needed, tries_needed, tasks_passes_too, tries_passes_too",
          "est7_grades": "folder, task, model, try, was, passed, why",
          "est7_dollars": "job, model, basis, passed, dollars_a_passed_result"}


# --- the grades -------------------------------------------------------------------------------------


def corrected(rows, grades):
    """The rows with the corrected grades, as copies. A correction names a counted run, a grade and a reason."""
    if grades and "runs" not in grades:
        raise SystemExit("grades: no 'runs' in the file")
    entries = grades.get("runs", {})
    counted = {r["folder"]: r["passed"] for r in rows if r["excluded"] is None}
    for folder, entry in entries.items():
        if folder not in counted:
            raise SystemExit(f"grades: {folder} is no counted run")
        if entry.get("passed") not in (0, 1) or not entry.get("why"):
            raise SystemExit(f"grades: {folder} needs 'passed' (0 or 1) and a 'why'")
        if entry["passed"] == counted[folder]:
            raise SystemExit(f"grades: {folder} has that grade already")
    for folder in grades.get("kept", {}):
        if folder not in counted:
            raise SystemExit(f"grades: {folder} is no counted run")
    return [{**r, "passed": int(entries[r["folder"]]["passed"])} if r["folder"] in entries else dict(r) for r in rows]


def ungraded(rows):
    """Every counted run as a result, whatever its grade: what a run uses, not what a passed result costs."""
    return [{**r, "passed": 1} if r["excluded"] is None else dict(r) for r in rows]


def pass_range(passed, runs, level=0.05):
    """(lowest, highest) true share of passes that would still give this count in 5% of cases (each side)."""
    def at_least(k, p):
        return sum(math.comb(runs, i) * p ** i * (1 - p) ** (runs - i) for i in range(k, runs + 1))

    def solve(k, goal):                         # at_least grows with p
        low, high = 0.0, 1.0
        for _ in range(50):
            mid = (low + high) / 2
            low, high = (mid, high) if at_least(k, mid) < goal else (low, mid)
        return (low + high) / 2

    return (solve(passed, level) if passed else 0, solve(passed + 1, 1 - level) if passed < runs else 1)


# --- from task to task ------------------------------------------------------------------------------


def chance(f, free_top, free_bottom, times=20000):
    """How often noise alone gives an F as large as this one (drawn, always from the same start)."""
    if f <= 0:
        return 1
    draw = random.Random("EST7 F")
    chi = lambda free: draw.gammavariate(free / 2, 2) / free                             # noqa: E731
    return sum(chi(free_top) >= f * chi(free_bottom) for _ in range(times)) / times


def cells_of(rows, job, model, base, measure):
    """{task: {model: [(use, passed) of each counted run]}} of the tasks that have enough tries on both models."""
    cells = {}
    for r in rows:
        if r["excluded"] is None and r["job"] == job and r["model"] in (model, base):
            cells.setdefault(r["task"], {}).setdefault(r["model"], []).append((r[measure], r["passed"]))
    return {t: c for t, c in sorted(cells.items()) if len(c) == 2 and min(map(len, c.values())) >= C.MIN_TRIES}


def between(rows, job, model, base, measure="units_cold"):
    """Does the factor differ from task to task by more than the tries of one task differ? Per run, passed or not, so that every
    task stays in. {"tasks": {task: factor}, "between", "tries" (spreads of the log), "p", "n" (tries)}, or None."""
    held = cells_of(rows, job, model, base, measure)
    if len(held) < 2:
        return None
    cells = {(t, m): [math.log(use) for use, _ in runs] for t, c in held.items() for m, runs in c.items()}
    names = list(held)
    logs = {t: st.mean(cells[t, model]) - st.mean(cells[t, base]) for t in names}
    mine = [cells[t, m] for t in names for m in (model, base)]
    free = sum(len(c) - 1 for c in mine)
    tries = sum(st.variance(c) * (len(c) - 1) for c in mine) / free
    noise = st.mean(tries * (1 / len(cells[t, model]) + 1 / len(cells[t, base])) for t in names)
    seen = st.variance(logs.values())
    if noise > 1e-18:
        p = chance(seen / noise, len(names) - 1, free)
    else:
        p = 1 if seen < 1e-18 else 0
    return {"tasks": {t: math.exp(v) for t, v in logs.items()}, "between": math.sqrt(max(0.0, seen - noise)), "tries": math.sqrt(tries),
            "p": p, "n": min(len(c) for c in mine)}


def width(between_tasks, tries, n, tasks):
    """How far the 90% range of a factor reaches either way, as a multiple, with n tries of each task on both models."""
    return math.exp(Z * math.sqrt((between_tasks ** 2 + 2 * tries ** 2 / n) / tasks))


def tasks_needed(between_tasks, tries, n):
    per = (math.log(SURE) / Z) ** 2
    return max(1, math.ceil((between_tasks ** 2 + 2 * tries ** 2 / n) / per - 1e-9))


def tries_needed(between_tasks, tries, tasks):
    """Tries of each task that make a factor sure without another task; None when no number does."""
    room = tasks * (math.log(SURE) / Z) ** 2 - between_tasks ** 2
    return max(1, math.ceil(2 * tries ** 2 / room - 1e-9)) if room > 0 else None


def drawn(cells, model, base, tasks, tries, times, seed):
    """The factor per passed result in each of `times` drawings of so many tasks and tries from the runs there are, sorted. Without a
    pass of the model it has no end (infinite), without one of the base it is 0. tries None: as if each task's tries had no end."""
    draw, seen = random.Random(f"EST7 {seed}"), []
    blocks = {}                                 # (task, model): [the equally likely sums of so many tries drawn from the runs]
    for t, c in cells.items():
        for m, runs in c.items():
            if tries is None:
                blocks[t, m] = [[(st.mean(use for use, _ in runs), st.mean(passed for _, passed in runs))]]
                continue
            most = max(1, int(math.log(1000, len(runs)) + 1e-9))        # as many tries as can be listed in full: the same odds, fewer drawings
            sums = {k: [(sum(use for use, _ in x), sum(passed for _, passed in x)) for x in itertools.product(runs, repeat=k)]
                    for k in {min(most, tries), tries % most} - {0}}
            blocks[t, m] = [sums[min(most, tries)]] * (tries // most) + ([sums[tries % most]] if tries % most else [])
    names = list(cells)
    for _ in range(times):
        picked = draw.choices(names, k=tasks)
        ends = []
        for m in (model, base):
            use = passed = 0
            for t in picked:
                for block in blocks[t, m]:
                    x = block[int(draw.random() * len(block))]
                    use += x[0]
                    passed += x[1]
            ends.append((use, passed))
        (a, a_passed), (b, b_passed) = ends
        seen.append(math.inf if not a_passed else 0 if not b_passed else a / a_passed / (b / b_passed))
    return sorted(seen)


def enough(rows, job, model, base, measure):
    """((tasks that are not enough, tasks that are), (the same for tries of the tasks there are)): when the range of a factor per passed
    result stays within SURE, passes and fails as they came. 0 as the first figure: what there is will do. None: not reached."""
    cells = cells_of(rows, job, model, base, measure)
    n = min(len(runs) for c in cells.values() for runs in c.values())

    def sure(tasks, tries, times=TIMES):
        seen = drawn(cells, model, base, tasks, tries, times, f"{job}|{model}|{measure}|{tasks}|{tries}")
        low, mid, high = seen[int(0.05 * times)], st.median(seen), seen[int(0.95 * (times - 1))]
        return low > 0 and high <= SURE * mid < math.inf and mid <= SURE * low

    def first(start, check, confirm):
        steps = [math.ceil(start * k) for k in STEPS]
        good = {}
        for i, step in enumerate(steps[:-1]):
            for at in (step, steps[i + 1]):         # the next step has to hold too: one lucky drawing is no answer
                if at not in good:
                    good[at] = check(at)
                if not good[at]:
                    break
            else:
                if confirm(step):               # with more drawings, for a step on the edge
                    return (steps[i - 1] if i else 0), step
                good[step] = False
        return None

    return (first(len(cells), lambda tasks: sure(tasks, n), lambda tasks: sure(tasks, n, 5 * TIMES)),
            first(n, lambda tries: sure(len(cells), tries), lambda tries: sure(len(cells), tries, 5 * TIMES)) if sure(len(cells), None) else None)


# --- the file and the dollars -----------------------------------------------------------------------


def models_of(rows, base):
    """{name: model id} of the counted runs, the base first. A name that stood for two ids would mix two models."""
    ids = {}
    for r in rows:
        if r["excluded"] is None and ids.setdefault(r["model"], r["model_id"]) != r["model_id"]:
            raise SystemExit(f"{r['model']} stands for {ids[r['model']]} and for {r['model_id']}")
    if base not in ids:
        raise SystemExit(f"no counted run on {base}")
    return {m: ids[m] for m in sorted(ids, key=lambda m: (m != base, m))}


def factors_file(rows, base, same_as):
    """estimate.py's factors file: only what est_calib.factor() states; `cases` is the number of tasks, `no_pass` the share of the draws
    behind the range that had no passed result (left out of it, so it is then too narrow). Every job without a factor is named."""
    ids = models_of(rows, base)
    out = {"base": ids[base], "same_as": same_as, "jobs": {}, "not_measured": {}}
    for job in JOBS:
        for name, model in ids.items():
            if name == base:
                continue
            found = {m: C.factor(rows, job, name, base, column) for m, column in MEASURES.items()}
            why = [f["why"] for f in found.values() if "why" in f]
            if why:
                out["not_measured"].setdefault(job, {})[model] = why[0]
                continue
            out["jobs"].setdefault(job, {})[model] = {
                **{m: [round(f[k], 3) for k in ("low", "factor", "high")] for m, f in found.items()},
                "cases": len(found["units"]["tasks"]), "runs": found["units"]["runs"],
                "no_pass": round(max(f["undrawn"] / f["times"] for f in found.values()), 4)}
    return out


def corrections(rows, grades):
    """{job: {task: runs whose grade was corrected}}, for the factors file: every estimate that rests on them says so."""
    out = {}
    for r in rows:
        if r["folder"] in grades.get("runs", {}):
            tasks = out.setdefault(r["job"], {})
            tasks[r["task"]] = tasks.get(r["task"], 0) + 1
    return out


def dollars_of(log, session, prices):
    """One session's dollars, call by call: each at the price of its prompt length, the first with nothing in the cache yet."""
    total = 0.0
    calls = log.execute("SELECT model, input, cache_write_5m, cache_write_1h, cache_read, output FROM calls WHERE session_id = ? "
                        "ORDER BY n", (session,)).fetchall()
    for i, (model, *counts) in enumerate(calls):
        price = prices.get(model)
        if not price:
            return None
        if price.get("over") and sum(counts[:4]) > price["over"]["prompt"]:
            price = price["over"]
        if i == 0:                              # what it read was written by the run before it
            written = 1 if counts[1] and not counts[2] else 2
            counts[written], counts[3] = counts[written] + counts[3], 0
        total += sum(n * price[k] for n, k in zip(counts, PRICE_KEYS)) / 1e6
    return total if calls else None


# --- all of it --------------------------------------------------------------------------------------


def figures(rows, base, grades, log=None, prices=None):
    """Every figure as rows for the est7_ tables."""
    now, made = stamp(time.time()), corrected(rows, grades)
    bases = {GRADED: rows, **({CORRECTED: made} if grades.get("runs") else {}), EVERY: ungraded(rows)}
    names = list(models_of(rows, base))
    graded = {r["folder"]: r["passed"] for r in rows}
    out = {t: [] for t in TABLES}
    for r in made:
        entry = grades.get("runs", {}).get(r["folder"])
        if entry:
            out["est7_grades"].append((r["folder"], r["task"], r["model"], r["try"], graded[r["folder"]], r["passed"], entry["why"]))
    for job in C.JOBS:
        for name in names:
            mine = [r for r in made if r["excluded"] is None and r["job"] == job and r["model"] == name]
            if not mine:
                continue
            spent = [dollars_of(log, r["session_id"], prices) for r in mine] if log and prices else []
            for basis, held in ((b, h) for b, h in bases.items() if spent and b != EVERY):
                passed = sum(r["passed"] for r in held if r["excluded"] is None and r["job"] == job and r["model"] == name)
                out["est7_dollars"].append((job, name, basis, passed, sum(spent) / passed if passed and None not in spent else None))
            for measure, column in MEASURES.items():
                stated = name != base and len(cells_of(rows, job, name, base, column)) >= C.MIN_TASKS
                spread = between(rows, job, name, base, column) if stated else None
                for task in sorted({r["task"] for r in mine}):
                    runs = [r for r in mine if r["task"] == task]
                    each = st.mean(r[column] for r in runs) / (3600 if measure == "hours" else 1)
                    out["est7_sizes"] += [(job, runs[0]["size"], task, name, base, measure, len(runs), sum(graded[r["folder"]] for r in runs),
                                           sum(r["passed"] for r in runs), each,
                                           1 if name == base else spread["tasks"].get(task) if spread else None)]
                if name == base:
                    continue
                for basis, held in bases.items():
                    f = C.factor(held, job, name, base, column)
                    out["est7_factors"].append((job, name, base, measure, basis, f.get("factor"), f.get("low"), f.get("high"), len(f.get("tasks", ())),
                                                f.get("runs"), f["undrawn"] / f["times"] if "undrawn" in f else None, f.get("why"), now))
                if spread:
                    b, t, n, tasks = spread["between"], spread["tries"], spread["n"], len(spread["tasks"])
                    out["est7_spread"].append((job, name, base, measure, b, t, spread["p"], tasks, n, width(b, t, n, tasks), tasks_needed(b, t, n),
                                               tries_needed(b, t, tasks), *(json.dumps(e) for e in enough(made, job, name, base, column))))
    return out


def say(found, rows, base, grades=None):
    """The figures in words, dollars last."""
    def takes(found, what, there):
        low, high = json.loads(found) or (None, None)
        return (f"no number of {what} up to {math.ceil(there * STEPS[-2])}" if high is None else f"the {high} {what} there are"
                if not low else f"{low + 1} to {high} {what}")

    counted = [r for r in rows if r["excluded"] is None]
    lines = [f"{len(counted)} counted runs of {len(rows)}. Each factor is against {base}; its range is the middle 90%.", ""]
    for job in C.JOBS:
        shares = []
        for name in models_of(rows, base):
            mine = [r for r in counted if r["job"] == job and r["model"] == name]
            if mine:
                n = sum(r["passed"] for r in mine)
                low, high = pass_range(n, len(mine))
                shares.append(f"{name} {n} of {len(mine)} (true share {low:.0%} to {high:.0%})")
        lines.append(f"{job}: passed as graded: {'; '.join(shares)}")
        for _, name, _, measure, basis, f, low, high, tasks, runs, undrawn, why, _ in (r for r in found["est7_factors"] if r[0] == job):
            lines.append(f"  {name:8}{measure:7}{basis:11}" + (why or f"{f:.2f} ({low:.2f} to {high:.2f}), {tasks} tasks, {runs} runs" + (", too few to say" if tasks < FEW else "")
                         + (f"; {undrawn:.0%} of the draws had no passed result" if undrawn else "")))
        for _, name, _, measure, b, t, p, tasks, n, now, more, tries, more_too, tries_too in (r for r in found["est7_spread"] if r[0] == job):
            singles = ", ".join(f"{r[2]} " + ("-" if r[10] is None else f"{r[10]:.2f}") for r in found["est7_sizes"] if (r[0], r[3], r[5]) == (job, name, measure))
            lines.append(f"  {name:8}{measure:7}by task, every run: {singles}: "
                         + ("differs from task to task" if p < DIFFERS else "no difference shown") + f" (p {p:.3f})")
            lines.append(f"  {'':15}use alone, by the formula: within {now:.2f} times; within {SURE} it takes {more} tasks of {n} tries, or "
                         + (f"{tries} tries of these {tasks}" if tries else f"no number of tries of these {tasks}"))
            lines.append(f"  {'':15}per passed result, by drawing: within {SURE} it takes {takes(more_too, 'tasks', tasks)} of {n} tries, or "
                         + f"{takes(tries_too, 'tries', n)} of these {tasks}")
    for folder, task, name, k, was, passed, why in found["est7_grades"]:
        lines.append(f"grade corrected: {task} on {name}, try {k} ({folder}): {was} to {passed}. {why}")
    lines += [f"grade looked at and kept: {folder}: {why}" for folder, why in (grades or {}).get("kept", {}).items()]
    for job, name, basis, passed, dollars in found["est7_dollars"]:
        lines.append(f"dollars, {job} on {name}, {basis}: " + (f"{dollars:.3f} a passed result" if dollars is not None else
                                                                       "not known (no price, or a run that the log lacks)" if passed else "no passed result"))
    return "\n".join(lines)


def write(db, found):
    with db:
        db.execute("BEGIN")                     # without it the first DROP stands by itself
        for table, columns in TABLES.items():
            db.execute(f"DROP TABLE IF EXISTS {table}")
            db.execute(f"CREATE TABLE {table}({columns})")
            db.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(columns.split(',')))})", found[table])


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True, help="est_data.py's config: 'out' is the database, 'log' the harness log")
    ap.add_argument("--base", default="opus")
    ap.add_argument("--grades", help="grades corrected by hand; without it all stands as graded")
    ap.add_argument("--prices", help="dollars a million tokens, for each model")
    ap.add_argument("--same-as", action="append", default=[], metavar="OLD=NEW", help="a past model counted as another: a choice by hand")
    ap.add_argument("--out", help="write the factors file here, and the est7_ tables")
    args = ap.parse_args(argv)
    read = lambda name: json.loads(Path(name).read_text()) if name else {}            # noqa: E731
    config, grades, prices = read(args.config), read(args.grades), read(args.prices)
    same_as = dict(text.split("=", 1) for text in args.same_as)
    with contextlib.closing(sqlite3.connect(f"file:{config['out']}?mode=ro", uri=True, timeout=60)) as db:
        db.row_factory = sqlite3.Row
        rows = [dict(r) for r in db.execute("SELECT * FROM est3_runs ORDER BY started, folder")]
    with contextlib.closing(sqlite3.connect(f"file:{config['log']}?mode=ro", uri=True, timeout=60)) as log:
        found = figures(rows, args.base, grades, log, prices)
    print(say(found, rows, args.base, grades))
    if args.out:
        got = {**factors_file(corrected(rows, grades), args.base, same_as), "grades_corrected": corrections(rows, grades),
               "made_at": stamp(time.time())}
        new = Path(args.out + ".new")
        try:
            new.write_text(json.dumps(got, indent=1) + "\n")            # first: a path that cannot be written must not leave new tables
            with contextlib.closing(sqlite3.connect(config["out"], timeout=900)) as db:
                write(db, found)
            new.replace(args.out)
        finally:
            new.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
