#!/usr/bin/env python3
"""What will these stories cost (HARNESS-8, EST6)? Units and working hours for each job, shared work, a range, then dollars.

    python3 -B estimate.py --config <config.json> --stories 10
    python3 -B estimate.py --db estimator.db --list stories.json [--model build=<model id>] [--factors factors.json]
                           [--prices prices.json] [--planned] [--as-of 2030-01-31T00:00:00Z] [--json]

Reads the est_* tables that est_data.py fills, and writes nothing. docs/ESTIMATOR.md, "The estimate", says how each figure is
worked out. Calls no model."""
import argparse
import json
import sqlite3
import statistics as st
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from est_data import COUNTS, JOBS, seconds_of, stamp, units as units_of
from est_split import ratio as split_ratio

METHOD = "est6-2"
HALF = 20               # a story's weight halves every 20 stories back
MIN = 10                # fewer cases than this are too few to say
SHARED_OVER = 40        # shared work is measured over the time of this many of the newest stories
SMALL = 0.05            # a model with less than this share of a job's past units is left out of the job's mix
SHARED = ("shared:triage", "shared:watch or several", "shared:no story")
CHATS = "shared:manual chat"
BENCH = "shared:bench"
LANES = ("light", "decision")
MEASURES = ("units", "hours")
BOUNDS = ("low", "mid", "up")
GROUPS = ("lane", "size")
# the record's finished stories, each with the estimate judged: the last one made before its first work
CLOSED = ("FROM est8_used u JOIN est8_record r ON r.task = u.task AND r.n = (SELECT MAX(n) FROM est8_record "
          "WHERE task = u.task AND made_at <= u.first_at) "
          "WHERE NOT EXISTS (SELECT 1 FROM est_stories e WHERE e.task = u.task AND e.finished = 0)")
PRICE_KEYS = ("input", "cache_write_5m", "cache_write_1h", "cache_read", "output")      # in the order of est_data.COUNTS


def load(db):
    """The finished stories, oldest start first, each with its jobs and the models that did them."""
    jobs, models = defaultdict(dict), defaultdict(dict)
    for task, job, units, working in db.execute("SELECT task, job, units, working_s FROM est_jobs"):
        jobs[task][job] = {"units": units or 0, "hours": (working or 0) / 3600}
    for task, job, model, *counts, units in db.execute(
            f"SELECT task, job, model, {', '.join(COUNTS)}, units FROM est_job_models"):
        held = models[task].setdefault((job, model), [0.0] * 6)          # one row for each effort: added up
        for i, value in enumerate([*counts, units]):
            held[i] += value or 0
    return [{"task": task, "units": units, "hours": (working or 0) / 3600, "lane": lane, "size": size, "first": first,
             "last": last, "jobs": jobs[task], "models": models[task]}
            for task, units, working, lane, size, first, last in db.execute(
                "SELECT task, units, working_s, risk, points, first_at, last_at FROM est_stories "
                "WHERE finished = 1 AND task NOT LIKE 'shared:%' AND units > 0 ORDER BY first_at, task")]


def known_at(stories, at):
    """The stories that had ended before `at` (all of them when `at` is None)."""
    return [s for s in stories if at is None or s["last"] < at]


def weighted(known):
    """[(story, weight)], the story that ended last with weight 1."""
    order = sorted(known, key=lambda s: (s["last"], s["task"]))
    return [(s, 0.5 ** ((len(order) - 1 - i) / HALF)) for i, s in enumerate(order)]


def base(known, asked, use, measure="units"):
    """What the asked stories would cost by the newest-weighted mean of the known ones. `use` is 'lane' or 'size' to take the
    mean of the known stories of the same group, when at least MIN are known, else of all. A size with fewer is held between the
    means of the nearest smaller and larger sizes that have enough, so that it is not priced out of its place."""
    pairs, held = weighted(known), {}
    groups = defaultdict(list)
    for s, w in pairs:
        if use and s[use] is not None:
            groups[s[use]].append((s, w))

    def average(group):
        return sum(s[measure] * w for s, w in group) / sum(w for _, w in group)

    def mean(value):
        if value not in held:
            group = groups.get(value, ())
            out = average(group if len(group) >= MIN else pairs)
            if use == "size" and value is not None and len(group) < MIN:
                enough = sorted(size for size, found in groups.items() if len(found) >= MIN)
                below, above = [v for v in enough if v < value], [v for v in enough if v > value]
                if below:
                    out = max(out, average(groups[below[-1]]))
                if above:
                    out = min(out, average(groups[above[0]]))
            held[value] = out
        return held[value]

    return sum(mean(story.get(use) if use else None) for story in asked)


class History:
    """The past as each day saw it. An estimate of a past run is made from what had ended before its first story began, so it
    never changes and is worked out once."""

    def __init__(self, stories):
        self.stories, self.held, self.known = stories, {}, {}

    def seen(self, i):
        """What was known when the i-th story began."""
        if i not in self.known:
            self.known[i] = known_at(self.stories, self.stories[i]["first"])
        return self.known[i]

    def run(self, i, n, measure, use):
        """(real, estimate) of the n stories from the i-th on, or None when fewer than MIN were known."""
        key = (i, n, measure, use)
        if key not in self.held:
            mine = self.stories[i:i + n]
            self.held[key] = ((sum(s[measure] for s in mine), base(self.seen(i), mine, use, measure))
                              if len(self.seen(i)) >= MIN else None)
        return self.held[key]

    def runs(self, n, measure, use, at=None):
        """[(i, real / estimate)] of every run of n stories that had all ended before `at`."""
        out = []
        for i in range(len(self.stories) - n + 1):
            if at is not None and any(s["last"] >= at for s in self.stories[i:i + n]):
                continue
            got = self.run(i, n, measure, use)
            if got and got[1] > 0:
                out.append((i, got[0] / got[1]))
        return out


def separate(starts, n):
    """How many of the runs that start here do not overlap one another."""
    count, free = 0, 0
    for i in sorted(starts):
        if i >= free:
            count, free = count + 1, i + n
    return count


def quantiles(ratios):
    """(lower, middle, upper): the 10%, 50% and 90% points; with k ratios the upper is the ceil(0.9 (k+1))-th."""
    order = sorted(ratios)
    k = len(order)
    return (order[max(1, (k + 1) // 10) - 1], st.median(order), order[min(k, (9 * (k + 1) + 9) // 10) - 1])


def spread(stories, n, measure, use, at=None, history=None):
    """{low, mid, up: what the estimate is multiplied by, runs, separate}; only the two counts when there are too few runs."""
    found = (history or History(stories)).runs(n, measure, use, at)
    got = {"runs": len(found), "separate": separate([i for i, _ in found], n)}
    if len(found) >= MIN:
        got.update(zip(BOUNDS, quantiles([r for _, r in found])))
    return got


def proven(db):
    """[{task, lane, size}] of the record's closed stories (est_record.py), lane and size as the card showed them before the
    first work. A story estimated after part of it was done is not one of them. [] where nothing is kept."""
    try:
        found = db.execute(f"SELECT r.task, r.lane, r.size, r.detail {CLOSED} ORDER BY r.task").fetchall()
    except sqlite3.OperationalError:
        return []
    return [{"task": task, "lane": lane, "size": size} for task, lane, size, detail in found
            if not json.loads(detail or "{}").get("part_done")]


def ordered(known):
    """Whether no larger size gets a lower middle than a smaller one, in units or in hours. Sizes with enough stories are
    compared; base() holds every other size between its neighbours."""
    counted = Counter(s["size"] for s in known if s["size"] is not None)
    sizes = sorted(size for size, count in counted.items() if count >= MIN)
    for measure in MEASURES:
        middles = [base(known, [{"size": size}], "size", measure) for size in sizes]
        if any(a > b + 1e-9 for a, b in zip(middles, middles[1:])):
            return False
    return True


def choose(stories, cases=(), at=None):
    """{passed: [groups], use: the best of them or None, errors}. The plain count is used unless the record has proved better:
    a group passes only when at least MIN closed stories (`cases`) carry it and, each estimated from what had ended before it
    began, its typical error of one story in units is below the plain count's on the same stories. A size must also never
    price a larger size below a smaller one (ordered())."""
    known = known_at(stories, at)
    by_task = {s["task"]: s for s in known}
    passed, errors = [], {}
    for group in GROUPS:
        found = []
        for case in cases:
            story = by_task.get(case["task"])
            if story is None or case[group] is None:
                continue
            seen = known_at(stories, story["first"])
            if len(seen) >= MIN:
                found.append([abs(base(seen, [case], use) - story["units"]) / story["units"] for use in (group, None)])
        got = errors[group] = {"cases": len(found)}
        if len(found) < MIN:
            continue
        got["with"], got["plain"] = (st.median(column) for column in zip(*found))
        if group == "size":
            got["ordered"] = ordered(known)
        if got["with"] < got["plain"] - 1e-9 and got.get("ordered", True):
            passed.append(group)
    passed.sort(key=lambda g: errors[g]["with"] / errors[g]["plain"])
    return {"passed": passed, "use": passed[0] if passed else None, "errors": errors}


def job_shares(known, measure):
    """{job: its share of the newest-weighted total}."""
    total = defaultdict(float)
    for story, w in weighted(known):
        for job, row in story["jobs"].items():
            total[job] += w * row[measure]
    whole = sum(total.values())
    return {job: total[job] / whole for job in JOBS if total[job] > 0} if whole else {}


def job_mix(known):
    """({job: {model: [the five weighted counts, weighted units]}}, {job: [models too small to keep]})."""
    found = defaultdict(lambda: defaultdict(lambda: [0.0] * 6))
    for story, w in weighted(known):
        for (job, model), row in story["models"].items():
            for i, value in enumerate(row):
                found[job][model][i] += w * value
    mix, small = {}, {}
    for job, held in found.items():
        whole = sum(row[5] for row in held.values())
        if whole <= 0:
            continue
        mix[job] = {m: row for m, row in held.items() if row[5] / whole >= SMALL}
        small[job] = sorted(str(m) for m, row in held.items() if row[5] > 0 and m not in mix[job])
    return mix, small


def shared_work(db, known, at=None):
    """Work that no finished story holds, as a share of the finished stories of the same days. With `at`, only sessions that had
    ended by then, and a story that was still open then counts as one, whatever became of it."""
    newest = sorted(known, key=lambda s: (s["last"], s["task"]))[-SHARED_OVER:]
    start = min(s["first"] for s in newest)
    stories = {"units": sum(s["units"] for s in known if s["first"] >= start),
               "hours": sum(s["hours"] for s in known if s["first"] >= start)}
    done = {s["task"] for s in known}
    open_tasks = {t for t, in db.execute("SELECT task FROM est_stories WHERE task NOT LIKE 'shared:%'")} - done
    total = defaultdict(lambda: {"units": 0.0, "hours": 0.0})
    for task, units, working, first, last in db.execute("SELECT task, units, working_s, first_at, last_at FROM est_sessions"):
        kind = ("unfinished" if task in open_tasks else "shared" if task in SHARED else
                "chats" if task == CHATS else "bench" if task == BENCH else None)
        if kind and first >= start and (at is None or last < at):
            total[kind]["units"] += units or 0
            total[kind]["hours"] += (working or 0) / 3600
    part = lambda measure, *kinds: (sum(total[k][measure] for k in kinds) / stories[measure]      # noqa: E731
                                    if stories[measure] else 0)
    return {f"{measure}_share": part(measure, "shared", "unfinished") for measure in MEASURES} | {
        "chats_share": part("units", "chats"), "bench_share": part("units", "bench"), "since": start}


def check_factors(factors):
    """A factors file that would turn an unknown into 1, or divide by nothing, is refused."""
    if not factors:
        return
    if not factors.get("base"):
        raise SystemExit("factors: no 'base' model is named, so no factor can be read")
    for job, models in factors.get("jobs", {}).items():
        for model, entry in models.items():
            for measure in MEASURES:
                value = entry.get(measure)
                values = value if isinstance(value, list) else [value]
                if value is not None and not ((len(values) == 3 or not isinstance(value, list)) and
                                              all(isinstance(v, (int, float)) and v > 0 for v in values) and
                                              values == sorted(values)):
                    raise SystemExit(f"factors: {measure} of {model} on {job} is neither a number above 0 nor three of them, low first")


def factor_of(factors, job, model, measure):
    """[low, middle, high] of one model against the base for a job, or None when not measured."""
    if model is not None and model == factors.get("base"):
        return [1.0, 1.0, 1.0]
    value = factors.get("jobs", {}).get(job, {}).get(model, {}).get(measure)
    if value is None:
        return None
    return [float(value)] * 3 if isinstance(value, (int, float)) else [float(v) for v in value]


def convert(job, mix, asked, factors, measure):
    """({low, mid, up: what the past's figure of this job is multiplied by}, [], cases) for the asked model, or
    (None, [what is missing], []). The range is the widest the two factors allow: low is the asked model's low over the past
    model's high. `cases` lists the case count of every factor used (None where the file gives none). Hours are weighted by the
    models' shares of units, the only split there is."""
    same = factors.get("same_as", {})
    held = mix.get(job)
    asked = same.get(asked, asked)
    if not held:
        return None, [f"no past model for {job}"], []
    whole = sum(row[5] for row in held.values())
    out, missing, cases = [0.0, 0.0, 0.0], [], []
    for model, row in held.items():
        past, share = same.get(model, model), row[5] / whole
        if past == asked:
            out = [v + share for v in out]
            continue
        to, was = factor_of(factors, job, asked, measure), factor_of(factors, job, past, measure)
        missing += [f"{job} on {m}" for m, f in ((asked, to), (past, was)) if f is None]
        if to and was:
            out = [v + share * to[i] / was[2 - i] for i, v in enumerate(out)]
            cases += [factors["jobs"][job][m].get("cases") for m in (asked, past) if m != factors["base"]]
    if missing:
        return None, sorted(set(missing)), []
    return dict(zip(BOUNDS, out)), [], cases


def price_per_unit(held, prices, model=None):
    """(dollars for one unit of this work, []) from the four counts, or (None, [models with no price]). With `model` every count
    is priced at that model's price; else each at the price of the model that used it."""
    cost, units, missing = 0.0, 0.0, []
    for past, row in held.items():
        price = prices.get(model or past)
        if not price:
            missing.append(str(model or past))
            continue
        lacking = [key for key in PRICE_KEYS if not isinstance(price.get(key), (int, float))]
        if lacking:
            raise SystemExit(f"prices: {model or past} has no number for {', '.join(lacking)}")
        cost += sum(n * price[key] for n, key in zip(row[:5], PRICE_KEYS)) / 1e6
        units += units_of(row[:5])
    return (cost / units, []) if units and not missing else (None, sorted(set(missing)))


def models_of(given):
    """{job: model} of the command's --model values: 'job=model', or one model for every job."""
    out = {}
    for text in given or []:
        job, sep, model = text.partition("=")
        if not sep:
            out.update({j: text for j in JOBS})
        elif job in JOBS and model:
            out[job] = model
        else:
            raise SystemExit(f"--model {text}: the jobs are {', '.join(JOBS)}")
    return out


def tested(db):
    """({"<runs of> <measure>": verdict}, {stories, on}) of the last backtest of this method here (est_backtest.py): the number
    of finished stories it had and its day. ({}, None) when never run."""
    try:
        found = [(name, json.loads(value), at) for name, value, at in
                 db.execute("SELECT name, value, at FROM est6_figures ORDER BY name")]
    except sqlite3.OperationalError:
        return {}, None
    mine = [(name, got, at) for name, got, at in found if got.get("method") == METHOD]
    return ({name: got["verdict"] for name, got, _ in mine},
            {"stories": mine[0][1].get("stories"), "on": str(mine[0][2])[:10]} if mine else None)


def time_of(text):
    """'2030-01-31', with or without a time and a zone (UTC when none), in the form the tables use."""
    if text is None:
        return None
    try:
        when = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        raise SystemExit(f"--as-of {text}: not a time such as 2030-01-31T09:00:00Z") from None
    return stamp(seconds_of((when if when.tzinfo else when.replace(tzinfo=timezone.utc)).isoformat()))


def check_asked(asked):
    for story in asked:
        size = story.get("size")
        if size is not None and (isinstance(size, bool) or not isinstance(size, (int, float))):
            raise SystemExit(f"size {size!r}: a size is a number of points")
        if story.get("lane") not in (None, *LANES):
            raise SystemExit(f"lane {story['lane']!r} is neither 'light' nor 'decision'")


def usable(asked, chosen):
    """(the group to use, what to say about it): the best group that passed and that every asked story gives, so that the range is
    that of the same kind of estimate. A plain count gets the range of plain counts."""
    passed = chosen["passed"]
    given = {group: sum(1 for story in asked if story.get(group) is not None) for group in GROUPS}
    use = next((group for group in passed if given[group] == len(asked)), None)
    notes = []
    for group in GROUPS:
        if not given[group]:
            continue
        got = chosen["errors"][group]
        figures = (f"({got['with']:.0%} against {got['plain']:.0%} typical error of one story)" if "with" in got else "")
        if group == use:
            notes.append(f"The {group} is used: on the {got['cases']} closed stories of the record it beat the plain count {figures}.")
        elif group in passed:
            notes.append(f"The {group} is not used: " + ("it was not given for every story." if given[group] < len(asked)
                                                          else f"the {use} did better."))
        elif got["cases"] < MIN:
            notes.append(f"The {group} you gave is not used: the record holds {got['cases']} closed stories with one that can be "
                         f"judged, and {MIN} are needed.")
        elif got["with"] >= got["plain"] - 1e-9:
            notes.append(f"The {group} you gave is not used: on the {got['cases']} closed stories of the record it did not beat "
                         f"the plain count {figures}.")
        else:
            notes.append(f"The {group} you gave is not used: it would price a larger size below a smaller one.")
    return use, notes


def estimate(db, asked, models=None, factors=None, prices=None, planned=False, at=None):
    """The estimate of the asked stories ([{lane, size}], an empty dict for one that is only counted)."""
    models, factors, at = models or {}, factors or {}, time_of(at)
    check_factors(factors)
    stories = load(db)
    known = known_at(stories, at)
    if len(known) < MIN:
        raise SystemExit(f"{len(known)} finished stories: too few to say (at least {MIN} are needed)")
    if not asked:
        raise SystemExit("no story to estimate")
    history, n = History(stories), len(asked)
    check_asked(asked)
    chosen = choose(stories, proven(db), at)
    use, said = usable(asked, chosen)
    for value in sorted({story[use] for story in asked} if use else ()):
        if sum(1 for s in known if s[use] == value) < MIN:
            said.append(f"size {value:g}: fewer than {MIN} past stories, so taken as any story, held between the sizes around it "
                        "that have enough." if use == "size" else
                        f"{use} {value}: fewer than {MIN} past stories, so taken as any story.")
    split = None
    if not use and any(story.get("size") is not None for story in asked):
        for value in sorted({story["size"] for story in asked if story.get("size") is not None}):
            if sum(1 for s in known if s["size"] == value) < MIN:
                said.append(f"size {value:g}: fewer than {MIN} past stories of it.")
    if planned:
        split = split_ratio(db)
        if not split:
            raise SystemExit("--planned: how many stories a requirement becomes was never measured here (est_split.py)")
    ranges, figures = {}, {}
    for measure in MEASURES:
        got = spread(stories, n, measure, use, at, history)
        ranges[measure] = {"runs": got["runs"], "separate": got["separate"]}
        middle = base(known, asked, use, measure) * got.get("mid", 1.0)
        mid_ratio = got.get("mid")
        figures[measure] = {"mid": middle,
                            "low": middle * got["low"] / mid_ratio if mid_ratio else None,
                            "up": middle * got["up"] / mid_ratio if mid_ratio else None}
        if split:
            for bound, key in zip(BOUNDS, ("low", "middle", "high")):
                if figures[measure][bound] is not None:
                    figures[measure][bound] *= split[key]

    shares = {measure: job_shares(known, measure) for measure in MEASURES}
    mix, small = job_mix(known)
    shared = shared_work(db, known, at)
    jobs, missing, multipliers = [], [], {}
    said += [f"There is no past work of the job {job}, so the model asked for it changes nothing."
             for job in JOBS if job in models and job not in shares["units"]]
    for job in [j for j in JOBS if j in shares["units"]]:
        row = {"job": job, "model": models.get(job), "factor_cases": [],
               "past_stories": sum(1 for s in known if job in s["jobs"])}
        for measure in MEASURES:
            past = figures[measure]["mid"] * shares[measure].get(job, 0)
            times = {b: 1.0 for b in BOUNDS}
            if job in models:
                times, lacking, cases = convert(job, mix, models[job], factors, measure)
                missing += lacking
                row["factor_cases"] += cases
            multipliers[job, measure] = times
            row[f"past_{measure}"] = past
            row[measure] = past * times["mid"] if times else None
        jobs.append(row)

    def totals(converted):
        out = {}
        for measure in MEASURES:
            out[measure] = {}
            for bound in BOUNDS:
                value = figures[measure][bound]
                parts = [(shares[measure].get(j["job"], 0), multipliers[j["job"], measure]) for j in jobs]
                if value is None or (converted and any(t is None for s, t in parts if s)):
                    out[measure][bound] = None
                    continue
                whole = sum(s * (t[bound] if converted and t else 1.0) for s, t in parts)
                out[measure][bound] = value * (whole + shared[f"{measure}_share"])      # shared work: the past's models
        return out

    past_total = totals(False)
    total = totals(True)
    if any(j["units"] is None for j in jobs):
        total = None

    dollars, past_dollars, unpriced = None, None, []
    if prices is not None:
        overall = defaultdict(lambda: [0.0] * 6)
        for held in mix.values():
            for model, row in held.items():
                overall[model] = [a + b for a, b in zip(overall[model], row)]
        rates = {}
        for job in [j["job"] for j in jobs]:
            for key, model in (("past", None), ("asked", models.get(job))):
                rates[job, key], lacking = price_per_unit(mix.get(job, {}), prices, model)
                unpriced += lacking
        extra, lacking = price_per_unit(overall, prices)            # shared work: at the past's models
        unpriced += lacking

        def priced(key, converted, figures_total):
            if figures_total is None or extra is None or any(rates.get((j["job"], key)) is None for j in jobs):
                return None
            out = {}
            for bound in BOUNDS:
                value = figures["units"][bound]
                if value is None:
                    out[bound] = None
                    continue
                story = sum(value * shares["units"][j["job"]]
                            * (multipliers[j["job"], "units"][bound] if converted else 1.0) * rates[j["job"], key]
                            for j in jobs)
                out[bound] = story + value * shared["units_share"] * extra
            return out

        dollars = priced("asked", True, total)
        past_dollars = priced("past", False, past_total)

    same = factors.get("same_as", {})
    notes = [f"{m} counted as {same[m]}, as the factors file says"
             for m in sorted(({str(m) for held in mix.values() for m in held} | set(models.values())) & set(same))]
    for job in sorted({j["job"] for j in jobs if j["factor_cases"]}):               # a factor was used for these
        tasks = factors.get("grades_corrected", {}).get(job)
        if tasks:
            notes.append(f"the factors of {job} rest on grades corrected by hand ("
                         + ", ".join(f"{t}: {n} run{'s' * (n != 1)}" for t, n in tasks.items()) + ")")
        for m in sorted({same.get(m, m) for m in (*mix[job], models[job])}, key=str):
            share = factors["jobs"].get(job, {}).get(m, {}).get("no_pass") or 0
            if share > 0.05:
                notes.append(f"{share:.0%} of the draws behind the factor of {job} on {m} had no passed result: its range is too narrow")
    if prices is not None:
        notes += [f"{m} costs more above {prices[m]['over']['prompt']:,} prompt tokens: its dollars here are at the lower price, too low "
                  "for work with longer prompts" for m in sorted({models.get(j["job"]) for j in jobs} | {m for held in mix.values() for m in held} - {None}, key=str)
                  if prices.get(m, {}).get("over")]
    if planned and at:
        notes.append("the ratio of planned to real stories is measured on all past requirements, also later ones")
    notes += [f"left out of the past mix of {job}, under {SMALL:.0%} of it: {', '.join(names)}"
              for job, names in small.items() if names]
    past_models = {job: {str(m): round(row[5] / sum(r[5] for r in held.values()), 2) for m, row in held.items()}
                   for job, held in mix.items()}
    verdicts, when = tested(db)
    return {"tested": verdicts, "tested_on": when, "method": METHOD, "count": n, "known": len(known), "use": use, "chosen": chosen["use"],
            "said": said, "priced": prices is not None, "errors": chosen["errors"], "planned": split,
            "range": ranges, "stories": figures, "jobs": jobs, "shared": shared, "total": total, "past_total": past_total,
            "asked_models": models, "past_models": past_models, "not_measured": sorted(set(missing)),
            "dollars": dollars, "past_dollars": past_dollars, "no_price": sorted(set(unpriced)), "notes": notes}


def number(value, digits=1):
    return "-" if value is None else f"{value:.{digits}f}"


def said_range(total, digits=1):
    if total["mid"] is None:
        return "not measured (a model factor is missing)"
    if total["up"] is None:
        return f"middle {number(total['mid'], digits)}, no range (fewer than {MIN} past runs)"
    return f"middle {number(total['mid'], digits)} ({number(total['low'], digits)} to {number(total['up'], digits)})"


def say(got):
    """The estimate in words and figures, dollars last."""
    lines = [f"Estimate, not proven: {got['count']} stories{' as planned' if got['planned'] else ''}, from "
             f"{got['known']} finished ones (method {got['method']}).",
             "Units = the price weight of a million fresh input tokens. Hours = a model or its tools at work.", ""]
    lines += got["said"]
    lines.append(f"{'job':22}{'model':28}{'units':>10}{'hours':>10}")
    for row in got["jobs"]:
        if row["model"] and row["units"] is None:
            lines.append(f"{row['job']:22}{row['model']:28}{'not measured':>20}   "
                         f"(past's models: {number(row['past_units'])} units, {number(row['past_hours'], 2)} h)")
            continue
        hours = "not measured" if row["hours"] is None else number(row["hours"], 2)
        marks = []
        if row["factor_cases"]:
            known = [c for c in row["factor_cases"] if c is not None]
            fewest = min(known) if len(known) == len(row["factor_cases"]) else None
            if fewest is None or fewest < MIN:
                marks.append(f"factor on {'cases not given' if fewest is None else f'{fewest} cases'}: too few to say")
        if row["past_stories"] < MIN:
            marks.append(f"{row['past_stories']} past stories had it: too few to say")
        lines.append(f"{row['job']:22}{row['model'] or 'as in the past':28}{number(row['units']):>10}{hours:>12}"
                     + (f"   ({'; '.join(marks)})" if marks else ""))
    shown = got["total"] or got["past_total"]
    units = sum(row["past_units"] for row in got["jobs"]) * got["shared"]["units_share"]
    hours = sum(row["past_hours"] for row in got["jobs"]) * got["shared"]["hours_share"]
    label = f"shared work (+{got['shared']['units_share']:.0%} units, +{got['shared']['hours_share']:.0%} hours)"
    lines.append(f"{label:50}{number(units):>10}{number(hours, 2):>12}"
                 + ("   at the past's models" if got["asked_models"] else ""))
    lines.append("")
    if got["total"] is None:
        lines.append(f"Total for the models asked: not measured (no factor for {', '.join(got['not_measured'])}).")
        lines.append("Total at the past's models, NOT the ones asked:")
    else:
        lines.append("Total:")
    for measure, digits in (("units", 1), ("hours", 1)):
        lines.append(f"  {measure}: {said_range(shown[measure], digits)}")
    for measure in MEASURES:
        held = got["range"][measure]
        if held["separate"] < MIN:
            lines.append(f"  range of {measure}: rests on {held['runs']} past runs of which {held['separate']} are separate: "
                         "too few to say.")
    if got["planned"]:
        p = got["planned"]
        lines.append(f"  planned stories taken {p['middle']:.2f} times ({p['low']:.2f} to {p['high']:.2f}, {p['cases']} past "
                     f"requirements{'' if p.get('passed') else ', not proven'}); what a search for faults finds is not in it.")
    held = ", ".join(f"{name.removesuffix(', plain count')}: {verdict}" for name, verdict in got["tested"].items()
                     if name.endswith(", plain count"))
    if got["use"]:
        lines.append(f"  the {got['use']} rests on the closed stories of the record, not on past runs (est_backtest.py).")
    elif held:
        when = got["tested_on"]
        lines.append(f"  on past runs (est_backtest.py, runs of 10 and 20; {when['stories']} finished stories, {when['on']}): {held}.")
    else:
        lines.append("  this method was never tested on past runs here (est_backtest.py).")
    lines.append(f"  chats that belong to no story were {got['shared']['chats_share']:.0%} more, benchmark runs "
                 f"{got['shared']['bench_share']:.0%}; neither is in the total.")
    lines += [f"  {note}." for note in got["notes"]]
    if got["no_price"]:
        lines.append(f"dollars: not priced, no price for {', '.join(got['no_price'])}.")
    money = got["dollars"] if got["total"] else got["past_dollars"]
    if money:
        lines.append(f"dollars{'' if got['total'] else ' at the past models'}: {said_range(money, 0)}")
    elif not got["priced"]:
        lines.append("dollars: no price list given.")
    return "\n".join(lines)


def asked_of(args):
    if args.list is None:
        return [{} for _ in range(args.stories)]
    listed = json.loads(Path(args.list).read_text())
    if not isinstance(listed, list) or not all(isinstance(row, dict) for row in listed):
        raise SystemExit("--list: a JSON list of objects, each with an optional lane ('light' or 'decision') and size (points)")
    return [{"lane": row.get("lane"), "size": row.get("size")} for row in listed]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    where = ap.add_mutually_exclusive_group(required=True)
    where.add_argument("--db", help="estimator.db")
    where.add_argument("--config", help="est_data.py's config; its 'out' is the database")
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--stories", type=int, help="a plain number of stories")
    what.add_argument("--list", help="a JSON list of stories with lane and size")
    ap.add_argument("--model", action="append", help="job=model, or one model for every job")
    ap.add_argument("--factors", help="the measured model factors (docs/ESTIMATOR.md)")
    ap.add_argument("--prices", help="dollars a million tokens, for each model")
    ap.add_argument("--planned", action="store_true", help="the stories are a split of a requirement, not yet filed")
    ap.add_argument("--as-of", help="estimate as of this time, from what had ended before it")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    path = args.db or json.loads(Path(args.config).read_text())["out"]
    read = lambda name: json.loads(Path(name).read_text()) if name else None          # noqa: E731
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=60)
    try:
        got = estimate(db, asked_of(args), models_of(args.model), read(args.factors), read(args.prices), args.planned,
                       args.as_of)
    finally:
        db.close()
    print(json.dumps(got, indent=1) if args.json else say(got))


if __name__ == "__main__":
    main()
