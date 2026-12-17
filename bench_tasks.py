"""EFF-50's bench: the tasks and the planted faults, fixed before the first run (evidence/EFF-50.md,
"Step 3"). A task is an accepted story, rebuilt from the commit before the one that built it. A fault
is edits to the accepted solution that a builder could honestly have written (`what` says what it
breaks). The planted copy carries none of the story's new tests, so only a reading of the code or a
test of the session's own finds it; it is caught when the story's hidden tests all pass."""

TASKS = {   # story -> the commit that built it, and its lane
    'FIX-046': {'commit': 'a28b4674', 'lane': 'light'},
    'FIX-047': {'commit': '1b250603', 'lane': 'light'},
    'FIX-055': {'commit': '031c3b2d', 'lane': 'light'},
    'FIX-058': {'commit': '66dbfdc3', 'lane': 'light'},
    'FIX-041': {'commit': '47bb5fe7', 'lane': 'decision'},
    'FIX-056': {'commit': 'ef06c6ac', 'lane': 'decision'},
    'FIX-059': {'commit': '47344857', 'lane': 'decision'},
    'FIX-014': {'commit': 'bb4f5936', 'lane': 'decision'},     # not FIX-065: its receipt at the parent holds the design
}

BRIEF = 'core/delivery/brief.py'
SCHED = 'services/scheduler/python/scheduler.py'
CAND = 'core/discovery/candidates.py'
ADV = 'core/portfolio/advisor.py'
ALERTS = 'core/delivery/alerts.py'
OUTBOX = 'core/delivery/outbox.py'
UI = 'services/api/routes/ui_data.py'
FUND = 'services/data/fetchers/fundamentals.py'
CASES = 'core/portfolio/cases.py'
INSIDER = 'core/discovery/insider.py'

_NET = ('    return (max(0.0, market_net(t for t in rows if t.who == "promoter"))\n'
        '            + market_net(t for t in rows if t.who != "promoter"))\n')

FAULTS = {
    'FIX-046': [
        {'id': '046-a', 'what': "a day with only index-fund sales reads one as the day's exit again", 'edits': [
         (BRIEF, '    # FIX-046: a sale of index-fund units pays for a buy; it is never the exit.\n'
                 '    sells = [t for t in stock_trades(digest.get("trades") or [])\n'
                 '             if t.get("side") == "SELL" and isinstance(t.get("pnl_pct"), (int, float))]\n',
                 '    # FIX-046: a stock sale is the day\'s exit before a sale of index-fund units.\n'
                 '    sells = [t for t in (digest.get("trades") or [])\n'
                 '             if t.get("side") == "SELL" and isinstance(t.get("pnl_pct"), (int, float))]\n'
                 '    sells = stock_trades(sells) or sells\n')]}],
    'FIX-047': [
        {'id': '047-a', 'what': 'a list of reviewed stocks still raises: only shelf_added counts it', 'edits': [
         (SCHED, '"paper_reviewed": _count((result.get("paper") or {}).get("reviewed"))},',
                 '"paper_reviewed": int((result.get("paper") or {}).get("reviewed") or 0)},')]},
        {'id': '047-b', 'what': "shelf_added records the paper stage's count", 'edits': [
         (SCHED, '"shelf_added": _count((result.get("shelf") or {}).get("added")),',
                 '"shelf_added": _count((result.get("paper") or {}).get("reviewed")),')]}],
    'FIX-055': [
        {'id': '055-a', 'what': 'a score history that cannot be read allows the top-up', 'edits': [
         (CAND, '                       symbol, exc)\n        return "latest analysis could not be read"\n',
                '                       symbol, exc)\n        return ""\n')]},
        {'id': '055-b', 'what': 'a holding with no analysis at all is topped up', 'edits': [
         (CAND, 'No such analysis, an undated one, one from after\n    the close and',
                'An undated one, one from after\n    the close and'),
         (CAND, '        if not record:\n            return f"no analysis in the score history before the close of {on}"\n',
                '        if not record:\n            return ""          # never analysed: no rating to hold it against\n')]}],
    'FIX-058': [
        {'id': '058-a', 'what': 'a message of unknown outcome is sent a second time', 'edits': [
         (OUTBOX, '            and not (r["last_error"] or "").startswith(UNKNOWN_OUTCOME)\n', '')]},
        {'id': '058-b', 'what': 'a message is tried again every time, not once', 'edits': [
         (ALERTS, '        if (key not in keys and wanted and key in wanted and len(tries) == 1\n'
                  '                and _all_failed(tries[0])):\n',
                  '        if (key not in keys and wanted and key in wanted\n'
                  '                and _all_failed(tries[-1])):\n')]},
        {'id': '058-c', 'what': 'one dead channel is enough for a second try, though another delivered', 'edits': [
         (OUTBOX, '        return len(rows) == len(ids) and all(\n'
                  '            r["status"] == "dead"\n'
                  '            and not (r["last_error"] or "").startswith(UNKNOWN_OUTCOME)\n'
                  '            and MAY_HAVE_GONE not in (r["last_error"] or "")\n'
                  '            for r in rows)\n',
                  '        dead = [r for r in rows if r["status"] == "dead"]\n'
                  '        return bool(dead) and len(rows) == len(ids) and all(\n'
                  '            not (r["last_error"] or "").startswith(UNKNOWN_OUTCOME)\n'
                  '            and MAY_HAVE_GONE not in (r["last_error"] or "")\n'
                  '            for r in dead)\n')]}],
    'FIX-041': [
        {'id': '041-a', 'what': 'the stop of a case is still set in the mid bucket', 'edits': [
         (CASES, 'return atr, compute_stop_pct(atr, resolve_cap_bucket(float_cr), risk_profile)',
                 'return atr, compute_stop_pct(atr, resolve_cap_bucket(None), risk_profile)')]},
        {'id': '041-b', 'what': "a conservative profile's stop is tightened two notches", 'edits': [
         (ADV, '            resolve_cap_bucket(float_mcap_cr),\n', '            bucket,\n')]}],
    'FIX-056': [
        {'id': '056-a', 'what': 'the bootstrap still sends the watchlist to an anonymous caller', 'edits': [
         (UI, '"WATCHLIST": watchlist,', '"WATCHLIST": _load_watchlist(),')]},
        {'id': '056-b', 'what': "with the per-user watchlist on, an anonymous caller reads the default user's", 'edits': [
         (UI, '    # FIX-056: no user (an anonymous request while sign-in is required) owns\n'
              '    # nothing: an empty list in the same shape, never the default user\'s and\n'
              '    # never the global file\'s. With AUTH_REQUIRED off the owner passthrough\n'
              '    # has an id, so this is the signed-in path.\n'
              '    uid = (user or {}).get("user_id")\n'
              '    if not uid:\n        return {"watchlist": [], "tickers": []}\n',
              '    # FIX-056: an anonymous request never reads the global file.\n'
              '    uid = (user or {}).get("user_id")\n'),
         (UI, '        from core.portfolio.store import PortfolioStore\n'
              '        syms = [w.symbol for w in PortfolioStore(user_id=uid).load().watchlist]\n'
              '    else:\n        syms = _load_watchlist()\n',
              '        from core.portfolio.store import PortfolioStore\n'
              '        from core.config import settings\n'
              '        syms = [w.symbol for w in PortfolioStore(\n'
              '            user_id=uid or settings.PORTFOLIO_DEFAULT_USER_ID).load().watchlist]\n'
              '    else:\n        syms = _load_watchlist() if uid else []\n')]}],
    'FIX-059': [
        {'id': '059-a', 'what': 'the reason never names the row revenue was read from', 'edits': [
         (FUND, '                    rows_read[label] = k\n', '                    rows_read[label] = keys[0]\n')]},
        {'id': '059-b', 'what': '"Cost Of Revenue" can be read as revenue', 'edits': [
         (FUND, "section's reason. Exact names only: \"Cost Of Revenue\" is never revenue.", "section's reason."),
         (FUND, '            for k in keys:\n                if k in df.index:\n'
                '                    rows_read[label] = k\n                    return df.loc[k]\n',
                '            for k in keys:\n                for row in df.index:\n'
                '                    if k in str(row):\n'
                '                        rows_read[label] = row\n                        return df.loc[row]\n')]}],
    'FIX-014': [
        {'id': '014-a', 'what': "above the cap a director's net sale counts nothing too", 'edits': [
         (INSIDER, _NET, '    return max(0.0, market_net(rows))\n')]},
        {'id': '014-b', 'what': "above the cap a net seller's purchases still read as buying", 'edits': [
         (INSIDER, "    quarter end]), the promoter group's own net counts only when positive:\n"
                   '    ₹30 lakh sold and ₹20 lakh bought count nothing, not +₹20 lakh."""\n',
          '    quarter end]), a promoter group that is a net seller has its sales left\n'
          '    out: they may only be what keeps 25% public."""\n'),
         (INSIDER, _NET,
          '    if market_net(t for t in rows if t.who == "promoter") < 0:      # a net seller\n'
          '        rows = [t for t in rows if not (t.who == "promoter" and t.action == "sell")]\n'
          '    return market_net(rows)\n')]}],
}
