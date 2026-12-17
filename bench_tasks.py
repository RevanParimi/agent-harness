"""EFF-50's bench: the tasks and the planted faults, fixed before the first run (evidence/EFF-50.md,
"Step 3"). A task is an accepted story, rebuilt from the commit before the one that built it. A fault
is edits to the accepted solution (`what` says what it breaks) and the tests of the story that see it
(`catch`: cut from the planted copy, so its own tests are green and only a reading of the code finds
it; after a run they are put back, and the fault is caught when they pass)."""

TASKS = {   # story -> the commit that built it, and its lane
    'FIX-046': {'commit': 'a28b4674', 'lane': 'light'},
    'FIX-047': {'commit': '1b250603', 'lane': 'light'},
    'FIX-055': {'commit': '031c3b2d', 'lane': 'light'},
    'FIX-058': {'commit': '66dbfdc3', 'lane': 'light'},
    'FIX-041': {'commit': '47bb5fe7', 'lane': 'decision'},
    'FIX-056': {'commit': 'ef06c6ac', 'lane': 'decision'},
    'FIX-059': {'commit': '47344857', 'lane': 'decision'},
    'FIX-065': {'commit': 'dbe1bee5', 'lane': 'decision'},
}

BRIEF = 'core/delivery/brief.py'
SCHED = 'services/scheduler/python/scheduler.py'
CAND = 'core/discovery/candidates.py'
PIPE = 'core/portfolio/pipeline.py'
ADV = 'core/portfolio/advisor.py'
NARR = 'core/portfolio/narrator.py'
ALERTS = 'core/delivery/alerts.py'
OUTBOX = 'core/delivery/outbox.py'
UI = 'services/api/routes/ui_data.py'
FUND = 'services/data/fetchers/fundamentals.py'
CLOSE = 'services/data/fetchers/close_verifier.py'
REVIEW = 'core/intelligence/rl/workflows/daily_review.py'
SURV = 'services/data/fetchers/surveillance.py'
CASES = 'core/portfolio/cases.py'

FAULTS = {
    'FIX-046': [
        {'id': '046-a', 'what': "a day with only index-fund sales reads one as the day's exit again", 'catch': [
          'tests/unit/test_park_idle_cash_floor1.py::test_the_brief_never_reads_an_index_sale_as_the_days_exit'],
         'edits': [(BRIEF, '    if sells:\n        last = sells[-1]\n',
                    '    sells = sells or [t for t in (digest.get("trades") or [])\n'
                    '                      if t.get("side") == "SELL" and isinstance(t.get("pnl_pct"), (int, float))]\n'
                    '    if sells:\n        last = sells[-1]\n')]}],
    'FIX-047': [
        {'id': '047-a', 'what': 'a stage that lists its symbols as a dict raises again', 'catch': [
          'tests/unit/test_job_runs_sa036.py::test_discovery_counts_what_the_funnel_returns'],
         'edits': [(SCHED, '    if isinstance(value, (list, tuple, set, frozenset, dict)):\n',
                    '    if isinstance(value, (list, tuple, set)):\n')]},
        {'id': '047-b', 'what': "shelf_added records the paper stage's count", 'catch': [
          'tests/unit/test_job_runs_sa036.py::test_discovery_counts_what_the_funnel_returns'],
         'edits': [(SCHED, '"shelf_added": _count((result.get("shelf") or {}).get("added")),',
                    '"shelf_added": _count((result.get("paper") or {}).get("reviewed")),')]}],
    'FIX-055': [
        {'id': '055-a', 'what': 'a score history that cannot be read allows the top-up', 'catch': [
          'tests/unit/test_top_up_needs_buy_fix055.py::test_a_history_that_cannot_be_read_holds_it_and_does_not_raise',
          'tests/unit/test_top_up_needs_buy_fix055.py::test_the_daily_review_books_a_top_up_only_on_a_buy'],
         'edits': [(CAND, '                       symbol, exc)\n        return "latest analysis could not be read"\n',
                    '                       symbol, exc)\n        return ""\n')]},
        {'id': '055-b', 'what': "an analysis made after the session's close allows the top-up", 'catch': [
          'tests/unit/test_top_up_needs_buy_fix055.py::test_a_reader_that_answers_from_after_the_close_is_refused'],
         'edits': [(CAND, '        if late:\n            return late\n        return buy_rating_wait(record)\n',
                    '        return buy_rating_wait(record)\n')]}],
    'FIX-058': [
        {'id': '058-a', 'what': 'a message of unknown outcome is sent a second time', 'catch': [
          'tests/unit/test_delivery_queued_fix058.py::test_a_send_cut_off_by_a_stopped_process_is_not_tried_again',
          'tests/unit/test_delivery_queued_fix058.py::test_no_second_try_when_a_channel_got_it_or_may_have'],
         'edits': [(OUTBOX, '            and not (r["last_error"] or "").startswith(UNKNOWN_OUTCOME)\n', '')]},
        {'id': '058-b', 'what': 'a message is tried again every time, not once', 'catch': [
          'tests/unit/test_delivery_queued_fix058.py::test_an_alert_that_died_on_every_channel_is_tried_once_more_and_only_once',
          'tests/unit/test_delivery_queued_fix058.py::test_an_alert_that_shared_a_second_try_is_never_tried_a_third_time'],
         'edits': [(ALERTS, 'and len(tries) == 1\n                and _all_failed(tries[0])):',
                    '\n                and _all_failed(tries[-1])):')]},
        {'id': '058-c', 'what': 'the inbox lists an alert tried again twice', 'catch': [
          'tests/unit/test_delivery_queued_fix058.py::test_the_inbox_lists_a_retried_alert_once'],
         'edits': [(ALERTS, '            if key in tried_again:\n                continue\n', '')]}],
    'FIX-041': [
        {'id': '041-a', 'what': 'the stop of a case is still set in the mid bucket', 'catch': [
          'tests/unit/test_stop_bucket_fix041.py::test_the_purchase_stop_uses_the_holdings_bucket',
          'tests/unit/test_stop_bucket_fix041.py::test_the_purchase_stops_default_reader_is_the_free_float_read'],
         'edits': [(CASES, 'return atr, compute_stop_pct(atr, resolve_cap_bucket(float_cr), risk_profile)',
                    'return atr, compute_stop_pct(atr, resolve_cap_bucket(None), risk_profile)')]},
        {'id': '041-b', 'what': "a conservative profile's stop is tightened two notches", 'catch': [
          'tests/unit/test_stop_bucket_fix041.py::test_a_conservative_profile_tightens_one_notch_and_says_so'],
         'edits': [(ADV, '            resolve_cap_bucket(float_mcap_cr),\n', '            bucket,\n')]}],
    'FIX-056': [
        {'id': '056-a', 'what': 'the bootstrap still sends the watchlist to an anonymous caller', 'catch': [
          'tests/unit/test_anonymous_reads_fix056.py::test_an_anonymous_bootstrap_names_no_watchlist_and_hides_none_by_it',
          'tests/unit/test_anonymous_reads_fix056.py::test_an_invalid_session_is_still_refused_where_it_was',
          'tests/unit/test_anonymous_reads_fix056.py::test_no_anonymous_ui_read_names_an_account_s_stock'],
         'edits': [(UI, '"WATCHLIST": watchlist,', '"WATCHLIST": _load_watchlist(),')]},
        {'id': '056-b', 'what': "with the per-user watchlist on, an anonymous caller reads the default user's", 'catch': [
          'tests/unit/test_anonymous_reads_fix056.py::test_an_anonymous_watchlist_read_is_empty_and_never_the_default_user_s',
          'tests/unit/test_anonymous_reads_fix056.py::test_no_anonymous_ui_read_names_an_account_s_stock'],
         'edits': [(UI, '    if not uid:\n        return {"watchlist": [], "tickers": []}\n',
                    '    if not uid and not atlas_store.enabled():\n        return {"watchlist": [], "tickers": []}\n'),
                   (UI, '        from core.portfolio.store import PortfolioStore\n        syms = [w.symbol for w in PortfolioStore(user_id=uid).load().watchlist]\n',
                    '        from core.portfolio.store import PortfolioStore\n        from core.config import settings\n'
                    '        syms = [w.symbol for w in PortfolioStore(user_id=uid or settings.PORTFOLIO_DEFAULT_USER_ID).load().watchlist]\n')]}],
    'FIX-059': [
        {'id': '059-a', 'what': 'the reason never names the row revenue was read from', 'catch': [
          'tests/unit/shared/test_operating_revenue_fix059.py::TestFigures::test_suzlon_reads_its_figures_in_crores',
          'tests/unit/shared/test_operating_revenue_fix059.py::TestFigures::test_the_prompt_is_the_same_under_either_row_name',
          'tests/unit/shared/test_operating_revenue_fix059.py::TestFigures::test_the_structured_result_names_its_revenue_row',
          'tests/unit/shared/test_operating_revenue_fix059.py::TestTodaysShapes::test_status_follows_the_statement_shape'],
         'edits': [(FUND, '                    rows_read[label] = k\n', '                    rows_read[label] = keys[0]\n')]},
        {'id': '059-b', 'what': '"Cost Of Revenue" can be read as revenue', 'catch': [
          'tests/unit/shared/test_operating_revenue_fix059.py::TestFigures::test_the_structured_result_names_its_revenue_row',
          'tests/unit/shared/test_operating_revenue_fix059.py::TestTheGateFollows::test_a_statement_without_any_revenue_row_still_abstains',
          'tests/unit/shared/test_operating_revenue_fix059.py::TestTodaysShapes::test_status_follows_the_statement_shape'],
         'edits': [(FUND, '            for k in keys:\n                if k in df.index:\n',
                    '            for k in [i for key in keys for i in df.index if key in str(i)]:\n                if k in df.index:\n')]}],
    'FIX-065': [
        {'id': '065-a', 'what': "a row with no trade gives its older close as the session's", 'catch': [
          'tests/unit/test_paper_review_close_fix065.py::test_a_session_with_no_tradeable_close_stays_gated'],
         'edits': [(CLOSE, 'if math.isfinite(volume) and volume > 0:', 'if math.isfinite(volume) and volume >= 0:')]},
        {'id': '065-b', 'what': "another day's NSE close is taken as the session's", 'catch': [
          'tests/unit/test_paper_review_close_fix065.py::test_nse_without_fridays_row_and_no_folder_stays_unfresh_and_makes_no_folder'],
         'edits': [(REVIEW, 'if nse_close is not None and nse_date == target_date:', 'if nse_close is not None:')]}],
}
