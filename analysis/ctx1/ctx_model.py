"""CTX-1: the context-cost model fitted to the harness log, and the reset rule tested on paper.

Read-only on logs/harness.db. Run: python3 analysis/ctx1/ctx_model.py [--db PATH] [--split 2026-12-15]

Model, for a session of n calls: the context at call i (from 0) is C_i = F + g*i; each call re-reads
the context before it and writes what is new. Cost = prices x (input, cache write, cache read, output).
"""
from __future__ import annotations

import argparse
import math
import re
import sqlite3
import statistics as st
from pathlib import Path

DB = Path(__file__).resolve().parents[2] / "logs" / "harness.db"
FIELDS = ("input", "w5m", "w1h", "read", "output")


def load(db, until="9999"):
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    prices = {r[0]: dict(zip(FIELDS, r[1:])) for r in c.execute(
        "select model,input,cache_write_5m,cache_write_1h,cache_read,output from prices")}
    meta = {r[0]: r for r in c.execute("select session_id,kind,model,started from sessions")}
    sessions = {}
    for sid, *row in c.execute("select session_id,input,cache_write_5m,cache_write_1h,cache_read,output,model "
                               "from calls where ts < ? order by session_id,n", (until,)):
        if sid not in meta:
            continue
        s = sessions.setdefault(sid, {"id": sid, "kind": meta[sid][1], "started": meta[sid][3], "calls": []})
        s["calls"].append(dict(zip(FIELDS, row[:5]), model=row[5]))
    return c, prices, sessions


def context(call):
    return call["input"] + call["w5m"] + call["w1h"] + call["read"]


def usd(tokens, price):
    return sum(tokens[k] * price[k] for k in FIELDS) / 1e6


def actual(session, prices):
    """Tokens and dollars of a session as logged (calls on an unpriced model are left out of both)."""
    calls = [c for c in session["calls"] if c["model"] in prices]
    tokens = {k: sum(c[k] for c in calls) for k in FIELDS}
    return {"n": len(calls), "tokens": tokens, "prompt": sum(context(c) for c in calls),
            "usd": sum(usd(c, prices[c["model"]]) for c in calls),
            "model": calls[0]["model"] if calls else None}


def fit(sessions):
    """F, g, miss share, output per call, first-call cache read and the 1-hour share of writes."""
    first = [s["calls"][0] for s in sessions]
    F = st.mean(context(c) for c in first)
    R0 = st.mean(c["read"] for c in first)
    num = den = excess = later = out = calls = w1 = w = 0
    for s in sessions:
        C = [context(c) for c in s["calls"]]
        n = len(C)
        x = n * (n - 1) / 2
        num += x * (sum(C) - n * F)
        den += x * x
        for i in range(1, n):
            written = s["calls"][i]["w5m"] + s["calls"][i]["w1h"]
            excess += max(written - max(C[i] - C[i - 1], 0), 0)
            later += C[i]
        out += sum(c["output"] for c in s["calls"])
        calls += n
        w1 += sum(c["w1h"] for c in s["calls"])
        w += sum(c["w1h"] + c["w5m"] for c in s["calls"])
    return {"F": F, "g": num / den, "R0": R0, "mu": excess / later, "o": out / calls, "h1": w1 / w if w else 1.0}


def fit_two(sessions):
    """The fitted model: prompt tokens = n x Fe + g x n(n-1)/2, both fitted (least squares). Fe is above the
    measured start F because a session loads its brief and first files in its first calls."""
    p = fit(sessions)
    aa = ab = bb = ay = by = 0
    for s in sessions:
        n = len(s["calls"])
        y = sum(context(c) for c in s["calls"])
        x = n * (n - 1) / 2
        aa, ab, bb, ay, by = aa + n * n, ab + n * x, bb + x * x, ay + n * y, by + x * y
    det = aa * bb - ab * ab
    return dict(p, Fe=(ay * bb - by * ab) / det, g=(by * aa - ay * ab) / det)


def predict(n, p):
    """Predicted tokens of an n-call session, from its call count alone."""
    start = p.get("Fe", p["F"])
    prompt = n * start + p["g"] * n * (n - 1) / 2
    later = prompt - p["F"]                      # calls 2..n
    miss = p["mu"] * later
    write = (p["F"] - p["R0"]) + (start - p["F"] if n > 1 else 0) + p["g"] * (n - 1) + miss
    read = prompt - write
    return {"input": 0, "w5m": write * (1 - p["h1"]), "w1h": write * p["h1"], "read": read,
            "output": p["o"] * n}, prompt


def errors(pairs):
    """pairs of (predicted, actual): median and 90th percentile absolute % error, and total bias %."""
    ape = sorted(abs(a - b) / b for a, b in pairs)
    return (100 * st.median(ape), 100 * ape[int(0.9 * (len(ape) - 1))],
            100 * (sum(a for a, _ in pairs) / sum(b for _, b in pairs) - 1))


def evaluate(train, test, prices, fitter=fit):
    p = fitter(train)
    A = [actual(s, prices) for s in test]
    A = [a for a in A if a["n"]]
    T = [actual(s, prices) for s in train]
    calls = sum(a["n"] for a in T)
    per_call = sum(a["usd"] for a in T) / calls
    typed = {k: sum(a["tokens"][k] for a in T) / calls for k in FIELDS}
    prompt_per_call = sum(a["prompt"] for a in T) / sum(a["n"] for a in T)
    pred = [predict(a["n"], p) for a in A]
    return p, {
        "prompt tokens, quadratic": errors([(q[1], a["prompt"]) for q, a in zip(pred, A)]),
        "prompt tokens, linear in calls": errors([(prompt_per_call * a["n"], a["prompt"]) for a in A]),
        "cost, quadratic": errors([(usd(q[0], prices[a["model"]]), a["usd"]) for q, a in zip(pred, A)]),
        "cost, linear in calls": errors([(usd(typed, prices[a["model"]]) * a["n"], a["usd"]) for a in A]),
        "cost, linear in calls, one price for all": errors([(per_call * a["n"], a["usd"]) for a in A]),
    }, len(A)


def reset_cost(p, price, R, q, h, H):
    """What one reset costs beyond the work itself, in cache-read-token equivalents, less the part that
    depends on where the reset happens (h x g x m of the handover's reads: it does not move the optimum).

    W0+R written anew; q re-gathering calls (reads and output); h handover calls that read the start and R; H output tokens of handover notes; R0 read at the new session's first call."""
    k = price["w1h"] / price["read"]
    W0 = p["F"] - p["R0"]
    return (k * (W0 + R) + p["R0"] + q * (p["F"] + R / 2) + h * (p["F"] + R)
            + price["output"] / price["read"] * (q * p["o"] + H))


def per_call(m, p, price, K, R):
    """Cost of one useful call, in read equivalents, resetting every m useful calls. R re-gathered
    tokens stay in the context after a reset."""
    k = price["w1h"] / price["read"]
    mu = p["mu"]
    context_mean = p["F"] + R + p["g"] * m / 2
    return (context_mean * (1 - mu + k * mu) + k * p["g"] + price["output"] / price["read"] * p["o"] + K / m)


def optimum(p, price, K):
    """The square-root law: m* = sqrt(2 K / (g x effective read weight))."""
    k = price["w1h"] / price["read"]
    return math.sqrt(2 * K / (p["g"] * (1 - p["mu"] + k * p["mu"])))


def stream(sessions):
    """Every session's later calls, one after another, as (context growth, output): real, lumpy steps."""
    out = []
    for s in sessions:
        C = [context(c) for c in s["calls"]]
        out += [(max(C[i] - C[i - 1], 0), s["calls"][i]["output"]) for i in range(1, len(C))]
    return out


def replay(steps, budget, p, price, R, q, h, H):
    """Cost per useful call, in read equivalents, resetting when the context would pass the budget."""
    k = price["w1h"] / price["read"]
    out_w = price["output"] / price["read"]
    mu = p["mu"]
    ctx, total, resets = p["F"] + R, 0.0, 0
    for delta, output in steps:
        if ctx + delta > budget and ctx > p["F"] + R:
            resets += 1
            total += h * ctx + H * out_w                                   # handover, at the full context
            total += k * (p["F"] - p["R0"] + R) + p["R0"]                  # the new session's writes
            total += q * (p["F"] + R / 2) + q * p["o"] * out_w             # re-gathering
            ctx = p["F"] + R
        total += ctx * (1 - mu) + ctx * mu * k + delta * k + output * out_w
        ctx += delta
    return total / len(steps), resets


# a command whose text shows a write (as far as its first 300 characters show; not every way of writing)
WRITES = re.compile(r"write\(|open\([^)]*['\"][wa]b?['\"]|sed -i|git apply|cat >")
# the wider guess: also any inline script that opens a file, which may only read it
MAYBE = re.compile(WRITES.pattern + r"|<<.*open\(")


def changes(name, target, strict):
    """Does this tool call change a file of the story (not a scratch or memory file)?"""
    if "scratchpad" in target and (strict or name != "Bash") or "/memory/" in target:
        return False
    if name in ("Edit", "Write"):
        return True
    return name == "Bash" and bool((WRITES if strict else MAYBE).search(target))


def finished(c, until):
    """The phases that had ended by `until`, oldest first, so the log's later rows do not move the figures."""
    return list(c.execute("select session_id,handed_over,status from phases where ended is not null and ended < ? "
                          "order by started", (until,)))


def regather(c, sessions, strict=False, until="9999"):
    """Proxy for the re-gathering cost: in the phase after a handed-over one, the context added and the
    calls made before the first file change. Neither an upper nor a lower bound: it holds new work's own
    reading, and it stops at a change that may not be the story's."""
    phases = finished(c, until)
    rows = []
    for (_, handed, _), (sid, _, status) in zip(phases, phases[1:]):
        if not handed or sid not in sessions or status == "NEEDS_OPUS":
            continue
        for call_n, name, target in c.execute("select call_n,name,target from tools where session_id=? order by call_n",
                                              (sid,)):
            if changes(name, target or "", strict):
                calls = sessions[sid]["calls"]
                i = min(max(call_n - 1, 0), len(calls) - 1)
                rows.append((context(calls[i]) - context(calls[0]), i))
                break
    return rows


def linearity(sessions):
    """Median R squared of a straight line through each session's context, sessions of 10 calls or more."""
    out = []
    for s in sessions:
        C = [context(c) for c in s["calls"]]
        if len(C) >= 10:
            out.append(st.correlation(range(len(C)), C) ** 2)
    return st.median(out)


def langwatch():
    """The window that LangWatch's own cycle formula and inputs (2 Aug 2026) make cheapest."""
    S, D, P, summary = 65_588, 1_470, 28, 4_382

    def per_step(T):
        n = (T - S) / D
        return (n * (S + T) / 2 + (T + summary) + P * S) / (n - P)

    return min(range(S + D * (P + 1), 900_001, 1_000), key=per_step)


def by_context(sessions, width=50_000):
    """Mean context growth per call, by the context it grew from."""
    out = {}
    for s in sessions:
        C = [context(c) for c in s["calls"]]
        for a, b in zip(C, C[1:]):
            if b >= a:
                out.setdefault(int(a // width) * width, []).append(b - a)
    return {k: (round(st.mean(v)), len(v)) for k, v in sorted(out.items())}


def shares(sessions, prices, p):
    """Where the logged dollars went."""
    parts = dict.fromkeys(("fixed start re-read", "grown context re-read", "cache writes", "output", "input"), 0.0)
    for s in sessions:
        for i, c in enumerate(s["calls"]):
            price = prices.get(c["model"])
            if not price:
                continue
            fixed = min(c["read"], p["F"]) if i else c["read"]
            parts["fixed start re-read"] += fixed * price["read"]
            parts["grown context re-read"] += (c["read"] - fixed) * price["read"]
            parts["cache writes"] += c["w5m"] * price["w5m"] + c["w1h"] * price["w1h"]
            parts["output"] += c["output"] * price["output"]
            parts["input"] += c["input"] * price["input"]
    total = sum(parts.values())
    return {k: 100 * v / total for k, v in parts.items()}, total / 1e6


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--db", default=DB)
    ap.add_argument("--split", default="2026-12-15")
    ap.add_argument("--until", default="2026-12-23T02:48:49", help="calls before this UTC time (the receipt's run)")
    a = ap.parse_args(argv)
    c, prices, sessions = load(a.db, a.until)
    kinds = {k: [s for s in sessions.values() if s["kind"] == k and len(s["calls"]) > 1 and s["calls"][0]["model"] in prices]
             for k in ("phase", "subagent", "manual", "bench")}

    print("== fit on sessions before", a.split, "tested on those from it")
    for kind, ss in kinds.items():
        train = [s for s in ss if s["started"] < a.split]
        test = [s for s in ss if s["started"] >= a.split]
        if len(train) < 10 or len(test) < 10:
            print(kind, f"too few (train {len(train)}, test {len(test)})")
            continue
        for label, fitter in (("start measured", fit), ("start fitted", fit_two)):
            p, errs, n = evaluate(train, test, prices, fitter)
            print(f"{kind}, {label}: train {len(train)}, test {n}; F={p['F']:.0f} Fe={p.get('Fe', p['F']):.0f} "
                  f"g={p['g']:.0f} R0={p['R0']:.0f} mu={p['mu']:.4f} o={p['o']:.0f}")
            for name, (med, p90, bias) in errs.items():
                if label == "start measured" or "quadratic" in name:
                    print(f"    {name}: median error {med:.1f}%, p90 {p90:.1f}%, total bias {bias:+.1f}%")

    phases = kinds["phase"]
    p = fit(phases)
    print("\n== phases, all: ", {k: round(v, 4) for k, v in p.items()})
    print("growth per call by context:", by_context(phases))
    parts, total = shares(phases, prices, p)
    print(f"phase dollars {total:.0f}:", {k: f"{v:.1f}%" for k, v in parts.items()})

    print(f"median R squared of context against call: {linearity(phases):.3f}; "
          f"LangWatch's formula is cheapest at {langwatch()}")
    quart = lambda v: [v[len(v) // 4], v[len(v) // 2], v[3 * len(v) // 4]]
    for label, strict in (("wide rule", False), ("certain changes only", True)):
        rows = regather(c, sessions, strict, a.until)
        print(f"after a handover, before the first file change, {label} ({len(rows)} phases): context added quartiles "
              f"{quart(sorted(r for r, _ in rows))}, calls quartiles {quart(sorted(q for _, q in rows))}")
    handed = [sid for sid, over, _ in finished(c, a.until) if over]
    peaks = [max(map(context, sessions[i]["calls"])) for i in handed if i in sessions]
    recent = [s for s in phases if s["started"] >= "2026-12-07"]
    hit = sum(actual(s, prices)["usd"] for s in recent if s["id"] in handed)
    print(f"handed-over phases: {len(peaks)}, median peak {st.median(peaks):.0f}; all phases median peak "
          f"{st.median(max(map(context, s['calls'])) for s in phases):.0f}; since 7 Dec handed-over phases are "
          f"{sum(s['id'] in handed for s in recent)} of {len(recent)} and "
          f"{100 * hit / sum(actual(s, prices)['usd'] for s in recent):.0f}% of phase cost")

    steps = stream(phases)
    print(f"\n== reset rule, {len(steps)} real steps (Opus and Sonnet price ratios are the same)")
    budgets = [100_000, 125_000, 150_000, 175_000, 200_000, 225_000, 250_000, 300_000, 400_000, 500_000]
    cases = [("low: R 10K, 3 calls", 10_000, 3), ("mid: R 40K, 10 calls", 40_000, 10),
             ("proxy, wide: R 62K, 9 calls", 62_000, 9), ("high: R 80K, 20 calls", 80_000, 20),
             ("proxy, certain: R 93K, 14 calls", 93_000, 14)]
    price = prices["claude-opus-5-6"]
    for label, R, q in cases:
        h, H = 3, 4000
        K = reset_cost(p, price, R, q, h, H)
        m = optimum(p, price, K)
        # a budget with under 25K of room above the re-gathered start resets on nearly every call
        costs = {b: replay(steps, b, p, price, R, q, h, H)[0] for b in budgets if b >= p["F"] + R + 25_000}
        best = min(costs, key=costs.get)
        fine = min(range(max(150_000, int(p["F"] + R + 25_000)), 500_001, 5_000),
                   key=lambda b: replay(steps, b, p, price, R, q, h, H)[0])
        simple = math.sqrt(2 * price["w1h"] / price["read"] * (p["F"] + R) / p["g"])
        print(f"{label}: K={K / 1e6:.2f}M read equivalents; formula m*={m:.0f} calls, context at reset "
              f"{p['F'] + R + p['g'] * m:.0f}; first-written law sqrt(2k(F+R)/g)={simple:.0f} calls "
              f"({p['F'] + R + p['g'] * simple:.0f}); replay best {fine} on a 5K grid")
        print("    cost over the best, by budget: "
              + ", ".join(f"{b // 1000}K +{100 * (v / costs[best] - 1):.1f}%" for b, v in costs.items()))


if __name__ == "__main__":
    main()
