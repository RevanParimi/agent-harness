"""CTX-1: the context-cost model's arithmetic, on sessions built to a known law."""
from __future__ import annotations

import math
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis" / "ctx1"))
import ctx_model as m  # noqa: E402

PRICE = {"input": 4.0, "w5m": 5.0, "w1h": 8.0, "read": 0.2, "output": 20.0}
F, R0, G, O = 46_000, 22_000, 2_500, 1_000


def session(n, model="x", start=F, jump=0):
    """n calls whose context is start, then start + jump + G*i; each call writes only what is new."""
    calls, before = [], 0
    for i in range(n):
        ctx = start + G * i + (jump if i else 0)
        read = R0 if i == 0 else before
        calls.append({"input": 0, "w5m": 0, "w1h": ctx - read, "read": read, "output": O, "model": model})
        before = ctx
    return {"id": f"s{n}", "calls": calls}


class Model(unittest.TestCase):
    def test_fit_recovers_the_law(self):
        p = m.fit([session(n) for n in (10, 40, 90)])
        for key, want in (("F", F), ("g", G), ("R0", R0), ("o", O), ("mu", 0), ("h1", 1)):
            self.assertAlmostEqual(p[key], want, places=6, msg=key)

    def test_fit_two_finds_the_early_load(self):
        p = m.fit_two([session(n, jump=30_000) for n in (20, 60, 120)])
        self.assertAlmostEqual(p["g"], G, delta=80)          # one call of n has no jump
        self.assertAlmostEqual(p["Fe"], F + 30_000, delta=2_000)

    def test_predict_matches_the_logged_tokens(self):
        sessions = [session(n) for n in (10, 40, 90)]
        p = m.fit(sessions)
        for s in sessions:
            want = m.actual(s, {"x": PRICE})
            tokens, prompt = m.predict(want["n"], p)
            self.assertAlmostEqual(prompt, want["prompt"], delta=1)
            for key in ("w1h", "read", "output"):
                self.assertAlmostEqual(tokens[key], want["tokens"][key], delta=1, msg=key)

    def test_cache_miss_counts_as_a_write(self):
        s = session(10)
        miss = s["calls"][5]
        miss["w1h"], miss["read"] = miss["w1h"] + miss["read"], 0
        p = m.fit([s])
        later = sum(m.context(c) for c in s["calls"][1:])
        self.assertAlmostEqual(p["mu"] * later, F + G * 4, delta=1)

    def test_square_root_is_the_minimum_of_the_cost(self):
        p = {"F": F, "g": G, "R0": R0, "mu": 0.002, "o": O}
        for R, q in ((10_000, 3), (80_000, 20)):
            K = m.reset_cost(p, PRICE, R, q, 3, 4_000)
            best = min(range(2, 300), key=lambda n: m.per_call(n, p, PRICE, K, R))
            self.assertLessEqual(abs(best - m.optimum(p, PRICE, K)), 1)

    def test_replay_on_even_steps_bottoms_out_where_the_formula_says(self):
        p = {"F": F, "g": G, "R0": R0, "mu": 0.0, "o": O}
        R, q = 20_000, 5
        K = m.reset_cost(p, PRICE, R, q, 3, 4_000)
        want = F + R + G * m.optimum(p, PRICE, K)
        steps = [(G, O)] * 6_000
        best = min(range(100_000, 400_001, 5_000), key=lambda b: m.replay(steps, b, p, PRICE, R, q, 3, 4_000)[0])
        self.assertLess(abs(best - want) / want, 0.08)

    def test_replay_prices_a_stream_that_never_resets(self):
        p = {"F": F, "g": G, "R0": R0, "mu": 0.0, "o": O}
        cost, resets = m.replay([(G, O)] * 3, math.inf, p, PRICE, 0, 0, 0, 0)
        self.assertEqual(resets, 0)
        self.assertAlmostEqual(cost, F + G + G * 40 + O * 100)

    def test_one_reset_added_up_by_hand(self):
        p = {"F": F, "g": G, "R0": R0, "mu": 0.0, "o": O}
        R, q, h, H = 10_000, 2, 3, 4_000
        start = F + R                                          # 56,000; the budget allows one 20,000 step
        first = start + 20_000 * 40 + 500 * 100                # read, growth written (40x), output (100x)
        reset = (h * 76_000 + H * 100                          # handover at the full context, and its notes
                 + 40 * (F - R0 + R) + R0                      # the new start and R written, R0 read
                 + q * (F + R / 2) + q * O * 100)              # re-gathering
        cost, resets = m.replay([(20_000, 500)] * 2, start + 30_000, p, PRICE, R, q, h, H)
        self.assertEqual(resets, 1)
        self.assertAlmostEqual(cost, (first + reset + first) / 2)

    def test_reset_cost_added_up_by_hand(self):
        p = {"F": F, "g": G, "R0": R0, "mu": 0.0, "o": O}
        K = m.reset_cost(p, PRICE, 10_000, 2, 3, 4_000)
        self.assertAlmostEqual(K, 40 * 34_000 + 22_000 + 2 * 51_000 + 3 * 56_000 + 100 * (2 * 1_000 + 4_000))

    def test_linear_rule_is_priced_at_each_sessions_own_model(self):
        cheap = {k: v / 2 for k, v in PRICE.items()}
        train = [session(20, "dear") for _ in range(2)]
        test = [session(20, "cheap")]
        _, errs, n = m.evaluate(train, test, {"dear": PRICE, "cheap": cheap})
        self.assertEqual(n, 1)
        self.assertAlmostEqual(errs["cost, linear in calls"][2], 0, places=6)
        self.assertAlmostEqual(errs["cost, linear in calls, one price for all"][2], 100, places=6)

    def test_regather_stops_at_the_first_change_of_the_story(self):
        db = sqlite3.connect(":memory:")
        db.execute("create table phases(session_id, handed_over, status, started, ended)")
        db.execute("create table tools(session_id, call_n, name, target)")
        db.executemany("insert into phases values(?,?,?,?,?)",
                       [("old", 1, "DONE", "1", "1"), ("new", 0, "DONE", "2", "2")])
        db.executemany("insert into tools values('new',?,?,?)", [
            (2, "Write", "/tmp/scratchpad/x.py"), (3, "Bash", "python - <<'E' s=open('a.py').read()"),
            (5, "Bash", "python - <<'E' open('a.py','w')"), (7, "Edit", "/repo/b.py")])
        sessions = {"new": session(10)}
        self.assertEqual(m.regather(db, sessions), [(G * 2, 2)])                 # call 3, index 2
        self.assertEqual(m.regather(db, sessions, strict=True), [(G * 4, 4)])    # call 5
        self.assertEqual(m.regather(db, sessions, until="2"), [])                # "new" had not ended
        self.assertFalse(m.changes("Bash", "cat > /tmp/scratchpad/x", strict=True))
        self.assertTrue(m.changes("Bash", "cat > /tmp/scratchpad/x", strict=False))

    def test_errors_median_ninetieth_and_bias(self):
        pairs = [(100 + i, 100) for i in range(1, 11)]          # errors 1% to 10%
        median, p90, bias = m.errors(pairs)
        self.assertAlmostEqual(median, 5.5)
        self.assertAlmostEqual(p90, 9)
        self.assertAlmostEqual(bias, 5.5)

    def test_calls_after_the_end_date_are_left_out(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "log.db"
            db = sqlite3.connect(path)
            db.execute("create table prices(model, input, cache_write_5m, cache_write_1h, cache_read, output)")
            db.execute("create table sessions(session_id, kind, model, started)")
            db.execute("create table calls(session_id, n, ts, input, cache_write_5m, cache_write_1h, cache_read, "
                       "output, model)")
            db.execute("insert into sessions values('s','phase','x','2026-12-01')")
            db.executemany("insert into calls values('s',?,?,0,0,1,0,1,'x')", [(1, "2026-12-01"), (2, "2026-12-03")])
            db.commit()
            db.close()
            c, _, sessions = m.load(path, "2026-12-02")
            c.close()
        self.assertEqual(len(sessions["s"]["calls"]), 1)

    def test_shares_split_the_dollars(self):
        p = {"F": F}
        parts, total = m.shares([session(3, "x")], {"x": PRICE}, p)
        read = [R0, F, F + G]
        written = [F - R0, G, G]
        self.assertAlmostEqual(total, (sum(read) * 0.2 + sum(written) * 8 + 3 * O * 20) / 1e6)
        self.assertAlmostEqual(parts["cache writes"], 100 * sum(written) * 8 / 1e6 / total)
        self.assertAlmostEqual(parts["grown context re-read"], 100 * G * 0.2 / 1e6 / total)


if __name__ == "__main__":
    unittest.main()
