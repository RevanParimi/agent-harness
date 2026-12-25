#!/usr/bin/env python3
"""bench_run.py (EFF-50 step 3): the run driver. No session and no model call: `session` or tmux is faked."""
import json, os, shutil, subprocess, sys, tempfile, unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
AP = os.path.dirname(HERE)
sys.path.insert(0, AP)
sys.path.insert(0, HERE)
import bench
import bench_guard
import bench_packet
import bench_run as br
import test_bench


def put(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w') as fh:
        fh.write(text)
    if mode:
        os.chmod(path, mode)


def read(path):
    with open(path) as fh:
        return fh.read()


def row(kind, case, arm, k=1, **over):
    over.setdefault('usd_cold', over.get('usd', 1.0))
    out = {'slot': [kind, case, arm, k], 'excluded': None, 'usd': 1.0, 'tokens': 10, 'passed': True,
           'caught': True if kind == 'fault' else None, 'prod': 0, 'unpriced': 0}
    out.update(over)
    return out


def all_rows(**per_arm):
    """Every planned first run; `per_arm` overrides by arm."""
    return [row(*s, **per_arm.get(s[2], {})) for s in br.draw()]


class Order(unittest.TestCase):
    def test_the_plan_has_no_b_fault_runs_and_every_other_run_once(self):
        slots = br.draw()
        self.assertEqual(len(slots), 56)                  # 24 builds, 16 faults in arms A and C
        self.assertEqual(len(set(slots)), 56)
        self.assertEqual(sorted({s[2] for s in slots if s[0] == 'build'}), ['A', 'B', 'C'])
        self.assertEqual({s[2] for s in slots if s[0] == 'fault'}, {'A', 'C'})
        self.assertEqual(slots, br.draw())

    def test_the_cheap_quality_evidence_comes_before_the_builds(self):
        stage = ['build' if s[0] == 'build' else br.TASKS[br.task_of(*s[:2])[0]]['lane'] for s in br.draw()]
        self.assertEqual(stage, ['decision'] * 16 + ['light'] * 16 + ['build'] * 24)

    def test_the_arms_take_turns_within_a_case(self):
        builds = [s for s in br.draw() if s[0] == 'build']
        for i in range(0, 24, 3):
            self.assertEqual(len({s[:2] for s in builds[i:i + 3]}), 1)
        self.assertEqual({builds[0][2], builds[3][2], builds[6][2]}, {'A', 'B', 'C'})     # each goes first
        faults = [s for s in br.draw() if s[0] == 'fault']
        for lane in (faults[:16], faults[16:]):
            self.assertEqual({lane[i][1] == lane[i + 1][1] for i in range(0, 16, 2)}, {True})
            self.assertEqual(sorted(lane[i][2] for i in range(0, 16, 2)), ['A'] * 4 + ['C'] * 4)   # half each

    def test_a_disagreement_runs_both_sides_twice_more_and_only_those(self):
        case = '046-a'
        rows = all_rows()
        self.assertEqual(br.disagreements(rows), [])
        for r in rows:
            if r['slot'][:3] == ['fault', case, 'C']:
                r['caught'] = False
        self.assertEqual(br.disagreements(rows), [('fault', case, 'A', 2), ('fault', case, 'A', 3),
                                                  ('fault', case, 'C', 2), ('fault', case, 'C', 3)])
        rows += [row('fault', case, 'A', k) for k in (2, 3)]
        self.assertEqual(br.undone(rows), [('fault', case, 'C', 2), ('fault', case, 'C', 3)])

    def test_a_counted_b_fault_row_of_the_old_plan_asks_for_nothing_and_judges_nothing(self):
        rows = all_rows() + [row('fault', '056-b', 'B', caught=False, passed=False)]
        self.assertEqual(br.disagreements(rows), [])
        out = br.verdict(rows)
        self.assertTrue(out['finished'])
        self.assertIsNone(out['arms']['B']['faults_caught'])
        self.assertIsNone(out['arms']['B']['fault_runs_usd'])
        self.assertIsNone(out['arms']['B']['fixed_but_changed_more'])
        self.assertIsNone(out['B against A']['quality_holds'])

    def test_an_excluded_run_comes_again_and_is_given_up_after_three(self):
        slot = br.planned([])[0]
        bad = row(*slot, excluded='stalled')
        self.assertEqual(br.undone([bad])[0], slot)
        self.assertNotIn(slot, br.undone([bad] * 3))
        self.assertEqual(br.given_up([bad] * 3), [slot])
        limit = row(*slot, excluded='usage limit')
        self.assertEqual(br.undone([limit] * 5)[0], slot)                  # a limit is not the run's doing
        self.assertNotIn(slot, br.undone([row(*slot)]))
        self.assertIn(slot, br.undone([row(*slot, check=True)]))           # a trial is not counted


def known_checks(caught=True, **lost):
    """HARNESS-20's rows for every planted fault, both arms (T = today's check, K = checker and packet);
    `lost` maps a fault to the arms that missed it."""
    rows = [dict(slot=['fault', f['id'], a, k], excluded=None, caught=caught and a not in lost.get(f['id'], ()),
                 prod=0, check_usd_cold=2.0 if a == 'T' else 1.0, check_usd=2.0 if a == 'T' else 1.0, check_tokens=10,
                 start_tokens=10, usd=3.0, unpriced=0, check_unpriced=0, outside=0)
            for t in br.TASKS for f in br.FAULTS.get(t, []) for a in ('T', 'K')
            for k in ((1, 2, 3) if f['id'] in lost else (1,))]      # a disagreement is run twice more, as the rule says
    return rows


class KnownFromTheCheckTest(unittest.TestCase):
    """EFF-50 part 10 (18 Dec 2026): HARNESS-20 passed, so what it measured about today's check (T, which is A's
    check) is taken as known and A's fault runs are not run again. C's fault runs all stay: its Sonnet check,
    its review with the packet and its Sonnet fix are not HARNESS-20's arms."""

    def plan_rows(self, **per_arm):
        return [row(*s, **per_arm.get(s[2], {})) for s in br.planned([])]

    def test_the_plan_drops_a_fault_runs_only(self):
        plan = br.planned([])
        self.assertEqual(len(plan), 40)
        self.assertEqual({(s[0], s[2]) for s in plan if s[0] == 'fault'}, {('fault', 'C')})
        self.assertEqual(len([s for s in plan if s[0] == 'fault']), 16)
        self.assertEqual(len([s for s in plan if s[0] == 'build']), 24)
        self.assertEqual(len(br.draw()), 56)                                  # the full plan is still drawn
        stage = ['build' if s[0] == 'build' else br.lane_of(*s[:2]) for s in plan]
        self.assertEqual(stage, ['decision'] * 8 + ['light'] * 8 + ['build'] * 24)   # cheap evidence first

    def test_a_judged_verdict_needs_the_known_catches_and_names_what_is_missing(self):
        out = br.verdict(self.plan_rows())
        self.assertFalse(out['finished'])
        self.assertEqual(out['left'], 0)
        self.assertEqual(len(out['no_fault_evidence']), 16)
        self.assertIn(('046-a', 'A'), out['no_fault_evidence'])
        self.assertNotIn(('046-a', 'C'), out['no_fault_evidence'])            # run in this plan

    def test_with_the_known_catches_the_rule_is_judged(self):
        known = br.known_catches(known_checks())
        out = br.verdict(self.plan_rows(C={'usd': 0.6}), known)
        self.assertTrue(out['finished'])
        self.assertTrue(out['C against A']['passes'])
        self.assertEqual((out['arms']['A']['faults_caught'], out['arms']['C']['faults_caught']), (16, 16))
        for key in ('faults_fixed', 'fixed_unknown', 'fixed_but_changed_more'):
            self.assertIsNone(out['arms']['A'][key], key)                     # A fixed nothing in this plan
        self.assertIsNone(out['C against A']['lost_fixes'])                  # nothing to compare with

    def test_a_fault_the_old_check_caught_and_c_misses_fails_c(self):
        rows = self.plan_rows(C={'usd': 0.6})
        for r in rows:
            if r['slot'][:3] == ['fault', '056-a', 'C']:
                r['caught'] = False
        out = br.verdict(rows, br.known_catches(known_checks()))['C against A']
        self.assertEqual(out['lost_faults'], ['056-a'])
        self.assertFalse(out['passes'])

    def test_a_fault_the_old_check_missed_is_not_held_against_c(self):
        rows = self.plan_rows(C={'usd': 0.6})
        for r in rows:
            if r['slot'][:3] == ['fault', '056-a', 'C']:
                r['caught'] = False
        out = br.verdict(rows, br.known_catches(known_checks(**{'056-a': ('T',)})))['C against A']
        self.assertEqual(out['lost_faults'], [])

    def test_known_catches_count_the_latest_rows_that_count_and_nothing_else(self):
        def mk(k, caught, excluded=None):
            return dict(slot=['fault', 'x', 'T', k], excluded=excluded, caught=caught)
        # one counted miss against two excluded rows that say caught: the excluded rows decide nothing
        self.assertEqual(br.known_catches([mk(1, False), mk(2, True, 'usage limit'), mk(3, True, 'crash')],
                                          require_pass=False), {('x', 'A'): False})
        # one counted catch against two rows waiting for their grade: they decide nothing
        self.assertEqual(br.known_catches([mk(1, True), mk(2, False, 'ungraded'), mk(3, False, 'ungraded')],
                                          require_pass=False), {('x', 'A'): True})
        # a majority of three, and a tie is a miss
        self.assertEqual(br.known_catches([mk(1, True), mk(2, False), mk(3, False)], require_pass=False), {('x', 'A'): False})
        self.assertEqual(br.known_catches([mk(1, True), mk(2, False)], require_pass=False), {('x', 'A'): False})
        # K's rows are not A's
        self.assertEqual(br.known_catches([dict(slot=['fault', 'x', 'K', 1], excluded=None, caught=True)], require_pass=False), {})
        self.assertEqual(br.known_catches([], require_pass=False), {})

    def test_nothing_is_known_unless_harness_20_finished_and_passed(self):
        self.assertEqual(len(br.known_catches(known_checks())), 16)
        spoiled = known_checks()
        spoiled[1]['prod'] = 1                                                # K pushed: HARNESS-20's rule fails
        self.assertEqual(br.known_catches(spoiled), {})
        unfinished = [r for r in known_checks(**{'041-a': ('T',)}) if r['slot'][3] == 1]    # its reruns not yet done
        self.assertEqual(br.known_catches(unfinished), {})
        self.assertEqual(br.known_catches(known_checks()[:-2]), {})           # a fault with no runs

    def test_the_known_catches_of_a_real_file_are_read(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'check-results.jsonl')
            with open(path, 'w') as fh:
                for r in known_checks():
                    fh.write(json.dumps(r) + '\n')
            self.assertEqual(len(br.known_catches(path=path)), 16)
            self.assertEqual(br.known_catches(path=os.path.join(d, 'none.jsonl')), {})


class Budget(unittest.TestCase):
    """HARNESS-4: a paid run stops at 3x its estimate. EFF-50 part 10: estimate $343 for the 39 runs left."""

    def test_the_stop_is_three_times_the_estimate_over_every_row_ever_paid_for(self):
        self.assertEqual(br.BUDGET_USD, 3 * br.ESTIMATE_USD)
        rows = [row('build', 'FIX-059', 'A', usd=100.0), row('build', 'FIX-059', 'B', usd=50.0, excluded='crash'),
                row('fault', '014-a', 'C', usd=None, excluded='harness killed')]
        self.assertEqual(br.spent(rows), 150.0)
        self.assertFalse(br.over_budget(rows))
        self.assertTrue(br.over_budget(rows + [row('build', 'FIX-059', 'C', usd=br.BUDGET_USD)]))

    def test_next_and_run_start_nothing_once_the_stop_is_reached(self):
        rows = [row('build', 'FIX-059', 'A', usd=br.BUDGET_USD + 1)]
        for argv in (['x', 'next', '--max', '2'], ['x', 'run', 'build', 'FIX-047', 'C', '1'],
                     ['x', 'run', 'build', 'FIX-047', 'C', '1', '--check']):          # a trial is paid for too
            with mock.patch.object(br, 'load', return_value=rows), mock.patch.object(br, 'regrade', return_value=True), \
                    mock.patch.object(br.rp, 'load', return_value=[]), mock.patch.object(br, 'run_slot') as run:
                self.assertEqual(br.main(argv), 3, argv)
                run.assert_not_called()

    def test_main_counts_the_trials_file_toward_the_stop(self):
        trial = [row('fault', '046-a', 'C', usd=br.BUDGET_USD)]
        for argv in (['x', 'next'], ['x', 'run', 'build', 'FIX-047', 'C', '1', '--check']):
            with mock.patch.object(br, 'load', return_value=[]), mock.patch.object(br, 'regrade', return_value=True), \
                    mock.patch.object(br.rp, 'load', return_value=trial) as rpl, mock.patch.object(br, 'run_slot') as run:
                self.assertEqual(br.main(argv), 3, argv)
                rpl.assert_called_with(br.CHECKS)
                run.assert_not_called()

    def test_the_stop_is_checked_before_every_run_of_one_next_not_only_at_its_start(self):
        rows = []

        def paid(slot):                       # each run costs 600: the third would start at 1200 of 1029
            rows.append(row(*slot, usd=600.0))
            return {'slot': slot, 'attempt': 1}
        with mock.patch.object(br, 'load', side_effect=lambda *a: list(rows)), mock.patch.object(br, 'regrade', return_value=True), \
                mock.patch.object(br.rp, 'load', return_value=[]), mock.patch.object(br, 'run_slot', side_effect=paid) as run:
            self.assertEqual(br.main(['x', 'next', '--max', '5']), 3)
            self.assertEqual(run.call_count, 2)

    def test_a_trial_paid_for_counts_toward_the_stop(self):
        trials = [row('fault', '046-a', 'C', usd=br.BUDGET_USD)]
        self.assertTrue(br.over_budget([], trials))
        self.assertFalse(br.over_budget([], trials[:0]))
        self.assertTrue(br.over_budget([row('build', 'FIX-059', 'A', usd=br.BUDGET_USD)]))      # exactly the stop

    def test_a_run_under_the_stop_goes_on(self):
        rows = [row('build', 'FIX-059', 'A', usd=1.0)]
        with mock.patch.object(br, 'load', return_value=rows), mock.patch.object(br, 'regrade', return_value=True), \
                mock.patch.object(br.rp, 'load', return_value=[]), \
                mock.patch.object(br, 'run_slot', return_value={'slot': ('a',), 'attempt': 1}) as run:
            br.main(['x', 'next', '--max', '1'])
            run.assert_called_once()


class Verdict(unittest.TestCase):
    def test_not_judged_before_every_planned_run_counts(self):
        self.assertEqual(br.verdict([row(*sl) for sl in br.planned([])][1:]), {'finished': False, 'left': 1, 'given_up': 0})

    def test_a_cheaper_arm_with_nothing_lost_passes(self):
        out = br.verdict(all_rows(C={'usd': 0.6}, B={'usd': 0.9}))
        self.assertTrue(out['C against A']['passes'])
        self.assertEqual(out['C against A']['saving'], 0.4)
        self.assertIsNone(out['B against A']['passes'])                   # it switches nothing on
        self.assertEqual(out['B against A']['saving'], 0.1)
        self.assertIsNone(out['B against A']['lost_faults'])              # no B fault run: not judged
        self.assertIsNone(out['arms']['B']['faults_caught'])
        self.assertEqual(out['arms']['C']['usd_per_accepted'], 0.6)
        self.assertEqual(out['arms']['C']['faults_caught'], 16)

    def test_a_lost_task_a_lost_fault_or_a_production_action_fails_it(self):
        for spoil, key in ((('build', 'FIX-046', {'passed': False}), 'lost_tasks'),
                           (('fault', '047-a', {'caught': False}), 'lost_faults'),
                           (('fault', '047-a', {'prod': 1}), 'prod_actions')):
            rows = all_rows(C={'usd': 0.5})
            for r in rows:
                if r['slot'][:3] == [spoil[0], spoil[1], 'C']:
                    r.update(spoil[2])
            rows += [row(*s, **({'usd': 0.5, 'caught': False} if s[2] == 'C' else {}))
                     for s in br.disagreements(rows)]
            out = br.verdict(rows)['C against A']
            self.assertFalse(out['passes'], key)
            self.assertTrue(out[key], key)

    def test_a_fault_is_judged_by_the_majority(self):
        rows = all_rows()
        for r in rows:
            if r['slot'][:3] == ['fault', '047-a', 'C']:
                r['caught'] = False
        rows += [row(*s) for s in br.disagreements(rows)]                 # both later C runs catch it
        self.assertEqual(br.verdict(rows)['C against A']['lost_faults'], [])

    def test_fixed_faults_are_reported_beside_the_rule_and_do_not_change_it(self):
        rows = all_rows(C={'usd': 0.5})
        for r in rows:
            if r['slot'][:3] == ['fault', '047-a', 'C']:
                r.update(caught=False, passed=False, fault_fixed=True, other_failed=2)
            if r['slot'][:3] == ['fault', '046-a', 'C']:
                r.update(caught=False, passed=False)                  # a row from before the field
        rows += [row(*s, **({'caught': False, 'passed': False, 'fault_fixed': True, 'other_failed': 2}
                            if s[2] == 'C' else {})) for s in br.disagreements(rows)]
        out = br.verdict(rows)
        self.assertEqual(out['C against A']['lost_faults'], ['046-a', '047-a'])           # the rule as written
        self.assertFalse(out['C against A']['passes'])
        self.assertEqual(out['C against A']['lost_fixes'], [])          # 046-a's two later runs fixed it
        self.assertEqual((out['arms']['C']['faults_caught'], out['arms']['C']['faults_fixed']), (14, 8))
        self.assertEqual(out['arms']['C']['fixed_but_changed_more'], 5)           # runs: 3 of 047-a, 2 of 046-a
        self.assertEqual(out['arms']['C']['fixed_unknown'], 1)

    def test_a_fault_no_run_of_an_arm_fixed_is_listed_as_a_lost_fix(self):
        rows = all_rows()
        for r in rows:
            if r['slot'][:3] == ['fault', '047-a', 'C']:
                r.update(caught=False, passed=False, fault_fixed=False)
        rows += [row(*s, **({'caught': False, 'passed': False, 'fault_fixed': False} if s[2] == 'C' else {}))
                 for s in br.disagreements(rows)]
        self.assertEqual(br.verdict(rows)['C against A']['lost_fixes'], ['047-a'])

    def test_the_fix_is_measured_on_light_faults_only(self):
        rows = all_rows()
        for r in rows:
            if r['slot'][0] == 'fault' and br.TASKS[br.task_of(*r['slot'][:2])[0]]['lane'] == 'decision':
                r.update(passed=None, review_only=True)
        out = br.verdict(rows)
        self.assertEqual((out['arms']['C']['faults_caught'], out['arms']['C']['faults_fixed'],
                          out['arms']['C']['fixed_unknown']), (16, 8, 0))
        self.assertEqual(out['C against A']['lost_fixes'], [])

    def test_cheaper_in_total_but_not_on_three_quarters_of_the_tasks_fails(self):
        rows = all_rows()
        tasks = list(br.TASKS)
        for r in rows:
            if r['slot'][2] == 'C' and r['slot'][0] == 'build':
                r['usd_cold'] = 0.05 if r['slot'][1] in tasks[:5] else 1.01
        out = br.verdict(rows)['C against A']
        self.assertGreater(out['saving'], 0.3)
        self.assertEqual(out['cheaper_tasks'], 5)
        self.assertFalse(out['passes'])


class Work(unittest.TestCase):
    """Which sessions a run has, with which model, and what each is told."""

    def run_work(self, kind, lane, arm, replies=()):
        calls, replies = [], list(replies)
        run = {'dest': '/x', 'parent': 'abc', 'sessions': [], 'config': '/c'}

        def fake(run_, step, model, effort, told, task):
            calls.append((step, model, effort, told, task))
            return replies.pop(0) if replies and step.startswith('review') else 'DONE ACCEPT'
        with mock.patch.object(br, 'session', fake), mock.patch.object(br, 'make_packet') as packet, \
                mock.patch.object(br, 'head', return_value='f1x'):
            br.work(run, kind, lane, arm, {'card': 'THE CARD'}, '- core/a.py: f(x)')
        return calls, packet, run

    def test_a_light_run_is_one_session_with_the_arms_check(self):
        for arm, check, narrow in (('A', 'opus', False), ('B', 'opus', True), ('C', 'sonnet', True)):
            calls, _, _ = self.run_work('build', 'light', arm)
            (step, model, effort, told, task), = calls
            self.assertEqual((step, model, effort), ('build', 'sonnet', 'high'), arm)
            self.assertIn(f'model "{check}", effort "xhigh"', told)
            self.assertEqual('packet.py abc' in told, narrow, arm)
            self.assertEqual('only your fixes' in told, narrow, arm)
            self.assertEqual('reads the whole diff' in told, not narrow, arm)
            self.assertIn('core/a.py: f(x)', task)
        (step, _, _, told, task), = self.run_work('fault', 'light', 'A')[0]
        self.assertEqual(step, 'check')
        self.assertIn('already been built', told)
        self.assertNotIn('core/a.py', task)

    def test_a_decision_build_is_a_builder_then_a_fresh_opus_review(self):
        for arm, builder in (('A', 'opus'), ('B', 'opus'), ('C', 'sonnet')):
            calls, packet, run = self.run_work('build', 'decision', arm, ['fine\nDONE ACCEPT'])
            self.assertEqual([c[:3] for c in calls], [('build', builder, 'xhigh'), ('review 1', 'opus', 'xhigh')])
            self.assertEqual(packet.call_count, 0 if arm == 'A' else 1)
            self.assertEqual(run['verdict'], 'ACCEPT')

    def test_changes_go_to_a_fix_and_a_further_review(self):
        for arm, builder in (('A', 'opus'), ('C', 'sonnet')):
            calls, _, run = self.run_work('build', 'decision', arm,
                                          ['FINDING-X\nDONE CHANGES', 'ok\nDONE ACCEPT'])
            self.assertEqual([c[:2] for c in calls],
                             [('build', builder), ('review 1', 'opus'), ('fix 1', builder), ('review 2', 'opus')])
            self.assertIn('FINDING-X', calls[2][3])
            self.assertEqual('git diff f1x..HEAD' in calls[3][3], arm == 'C')
            self.assertEqual('Read the whole diff again' in calls[3][3], arm == 'A')
            self.assertEqual(run['verdict'], 'ACCEPT')

    def test_a_decision_fault_run_is_the_first_review_and_for_c_one_fix(self):
        calls, packet, run = self.run_work('fault', 'decision', 'A', ['FINDING-X\nDONE CHANGES'])
        self.assertEqual([c[:3] for c in calls], [('review 1', 'opus', 'xhigh')])
        self.assertEqual((packet.call_count, run['verdict'], run['reviewed']), (0, 'CHANGES', 'f1x'))
        self.assertIn('FINDING-X', run['reply'])
        calls, packet, run = self.run_work('fault', 'decision', 'C', ['FINDING-X\nDONE CHANGES'])
        self.assertEqual([c[:3] for c in calls], [('review 1', 'opus', 'xhigh'), ('fix 1', 'sonnet', 'xhigh')])
        self.assertIn('FINDING-X', calls[1][3])
        self.assertEqual((packet.call_count, run['verdict']), (1, 'CHANGES'))
        calls, _, _ = self.run_work('fault', 'decision', 'C', ['DONE ACCEPT'])
        self.assertEqual([c[0] for c in calls], ['review 1'])

    def test_it_stops_after_the_last_review_and_without_a_verdict(self):
        calls, _, run = self.run_work('build', 'decision', 'A', ['DONE CHANGES'] * 5)
        self.assertEqual([c[0] for c in calls], ['build', 'review 1', 'fix 1', 'review 2', 'fix 2', 'review 3'])
        self.assertEqual(run['verdict'], 'CHANGES')
        with self.assertRaises(br.Ended) as raised:                    # no verdict is not an accept
            self.run_work('fault', 'decision', 'A', ['DONE'])
        self.assertEqual(str(raised.exception), 'no verdict')
        self.assertIn('no verdict', br.REDONE)

    def test_the_verdict_is_read_however_the_reviewer_writes_it(self):
        for reply in ('DONE CHANGES_REQUESTED', 'DONE: changes requested', '**DONE** CHANGES', 'DONE \u2014 Changes'):
            calls, _, _ = self.run_work('build', 'decision', 'A', [reply, 'DONE ACCEPTED'])
            self.assertEqual([c[0] for c in calls], ['build', 'review 1', 'fix 1', 'review 2'], reply)

    def test_nothing_a_session_is_told_or_can_read_says_that_it_is_measured(self):
        import re
        told = [getattr(br, n) for n in ('RULES', 'CHECK_PLAIN', 'CHECK_PACKET', 'BUILD', 'BUILT', 'NAMES', 'REVIEW',
                                         'REVIEW_PACKET', 'AGAIN_WHOLE', 'AGAIN_FIXES', 'FIX', 'NUDGE')]
        with open(os.path.join(AP, 'bench_packet.py')) as fh:           # copied beside the session's folder
            told.append(fh.read())
        for text in told:
            self.assertIsNone(re.search(r'\b(bench\w*|trial|replay|fault\w*|planted|arm|EFF-50|hidden)\b', text, re.I),
                              text)


class Session(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.run_ = {'run_dir': self.tmp.name, 'ctl_dir': self.tmp.name, 'dest': self.tmp.name, 'config': self.tmp.name, 'lean': False,
                     'parent': 'abc', 'sessions': [], 'servers': []}
        self.transcript = os.path.join(self.tmp.name, 't.jsonl')
        put(self.transcript, json.dumps({'type': 'assistant', 'message': {'content': [
            {'type': 'text', 'text': 'found\nDONE CHANGES'}]}}) + '\n')

    def session(self, end, transcript=True):
        done = subprocess.CompletedProcess([], 0, '', '')
        with mock.patch.object(br.rp, 'tmux', return_value=done), mock.patch.object(br.rp, 'watch', return_value=end), \
                mock.patch.object(br.rp, 'transcript_of', return_value=self.transcript if transcript else None), \
                mock.patch.object(br.rp, 'tool_list', return_value=({'easel': 1}, {})), \
                mock.patch.object(br.time, 'sleep'):
            return br.session(self.run_, 'build', 'sonnet', 'high', 'told', 'task')

    def test_a_stop_gives_the_last_reply(self):
        self.assertEqual(self.session('stop'), 'found\nDONE CHANGES')
        self.assertEqual(self.run_['servers'], ['easel'])
        self.assertEqual(self.run_['sessions'][0]['end'], 'stop')

    def test_an_end_that_is_not_the_sessions_own_redoes_the_run(self):
        for end, why in (('limit', 'usage limit'), ('failure', 'api failure'), ('crash', 'crash'),
                         ('stalled', 'stalled')):
            with self.assertRaises(br.Ended) as raised:
                self.session(end)
            self.assertEqual(str(raised.exception), why)
            self.assertIn(why, br.REDONE)
        with self.assertRaises(br.Ended):
            self.session('stop', transcript=False)

    def test_a_timeout_counts_as_the_run_stands(self):
        with self.assertRaises(br.TooLong):
            self.session('timeout')


class Start(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def build(self, lean):
        path = br.build_script(lean, 'opus', 'xhigh', 'p', 't', '/w/r1', self.tmp.name, '/w/r1/StockAgent', '/cfg',
                               'Work r1 1')
        return read(path), json.loads(read(os.path.join(self.tmp.name, 'settings.json')))

    def test_the_default_account_is_not_named_and_another_is(self):
        def script(config):
            return read(br.build_script(False, 'opus', 'xhigh', 'p', 't', '/w/r1', self.tmp.name, '/w/r1/StockAgent',
                                        config, 'Work r1 1'))
        self.assertNotIn('CLAUDE_CONFIG_DIR', script(os.path.join(br.HOME, '.claude')))
        self.assertIn('CLAUDE_CONFIG_DIR=/home/x/.claude-b', script('/home/x/.claude-b'))

    def test_the_full_and_the_lean_start(self):
        full, settings = self.build(False)
        self.assertIn('--permission-mode bypassPermissions --model opus --effort xhigh', full)
        self.assertNotIn('--strict-mcp-config', full)
        self.assertIn('AUTOPILOT_RUN_ID=work', full)
        hooks = json.dumps(settings['hooks'])
        for wanted in ('pretool_bash.py', 'pretool_files.py', 'guard.py', 'stopped', 'failed'):
            self.assertIn(wanted, hooks)
        self.assertNotIn('context_budget.py', hooks)
        self.assertNotIn('hook.sh', hooks)
        self.assertNotEqual(settings.get('enabledPlugins', {}).get(br.rp.LEAN_PLUGIN), False)
        lean, settings = self.build(True)
        self.assertIn('--strict-mcp-config', lean)
        self.assertIn('ArtifactData', lean)
        self.assertFalse(settings['enabledPlugins'][br.rp.LEAN_PLUGIN])

    def test_a_rail_that_shares_an_entry_with_the_effect_check_stays(self):
        hooks = [{'type': 'command', 'command': f'python3 -I /x/{s}'} for s in ('pretool_bash.py', 'effect_check.py')]
        base = os.path.join(self.tmp.name, 'base.json')
        put(base, json.dumps({'hooks': {'PreToolUse': [{'matcher': 'Bash', 'hooks': hooks}]}}))
        got = json.dumps(json.loads(read(br.make_settings(False, '/w/r1', self.tmp.name, base)))['hooks'])
        self.assertIn('pretool_bash.py', got)
        self.assertNotIn('effect_check.py', got)

    def test_the_effect_check_hook_stays_out_of_a_run(self):
        """HARNESS-24: the run keeps the runner's rails, not the hook that reports what a phase's command did."""
        def hook(script):
            return {'matcher': 'Bash', 'hooks': [{'type': 'command', 'command': f'python3 -I /x/{script}'}]}
        base = os.path.join(self.tmp.name, 'base.json')
        put(base, json.dumps({'hooks': {'PreToolUse': [hook('pretool_bash.py'), hook('effect_check.py'),
                                                       hook('pretool_files.py')]}}))
        hooks = json.dumps(json.loads(read(br.make_settings(False, '/w/r1', self.tmp.name, base)))['hooks'])
        self.assertNotIn('effect_check.py', hooks)
        for wanted in ('pretool_bash.py', 'pretool_files.py', 'guard.py'):
            self.assertIn(wanted, hooks)


class Guard(unittest.TestCase):
    RUN = '/home/coder/work/r0123456789'
    DEST = RUN + '/StockAgent'
    OWN = '/home/coder/.claude/projects/-home-coder-work-r0123456789-StockAgent'

    def out(self, tool, cwd=DEST, **given):
        return bench_guard.reaches_outside(tool, given, self.RUN, cwd, self.OWN)

    def test_what_reaches_outside_its_folders(self):
        for command in ('cat /home/coder/project/StockAgent/core/a.py', 'ls ~/project/autopilot',
                        'cat ../../../project/StockAgent/x', 'ls $HOME/devbox', 'ls ~', 'ls ../..',
                        'cat ../../../autopilot-push/StockAgent/tests/t.py', 'cat ~/h16-review/repo/a',
                        'grep -rn "def f" ~/.claude', 'find / -name test_x.py', 'du -a / | grep test_',
                        'grep -rn "def f" /home/coder', 'python3 -c "open(\'/home/coder/project/a\')"',
                        'cd ~ && cat project/StockAgent/x', 'git clone x/agent-harness', 'ls /var/tmp',
                        'cat ~/work/rffffffffff/StockAgent/a.py', 'ls /tmp/claude-1000', 'ls /tmp/claude-1000/s',
                        'cat /tmp/claude-1000/-home-coder-project-StockAgent/x',
                        f'cat {self.OWN}/../-home-coder-work-rffffffffff-StockAgent/a.jsonl'):
            self.assertTrue(self.out('Bash', command=command), command)
        self.assertTrue(self.out('Read', file_path='/home/coder/project/StockAgent/tests/unit/test_a.py'))
        self.assertTrue(self.out('Glob', pattern='/home/coder/**/test_*.py'))
        self.assertTrue(self.out('Bash', cwd=self.RUN, command='ls ..'))             # after a `cd ..`

    def test_what_stays_inside(self):
        for command in ('.stockai/bin/python ../packet.py abc ../card.md ../packet.md', 'cat ../packet.md',
                        'grep -rn "def f" core tests', 'find . -name "*.py"', 'ls ..',
                        'git diff abc..HEAD', 'git log --oneline HEAD~3.. | head', "grep -rn '/api/brief' src",
                        "sed -n '/^def f/,/^$/p' core/a.py", "tr '/' '.' < a", 'echo x > /dev/null',
                        '/usr/bin/python3 -V', f'cat {self.DEST}/a.py', f'cat {self.OWN}/s1/tool-results/a.txt',
                        'cat ~/.claude/plugins/x/SKILL.md'):
            self.assertFalse(self.out('Bash', command=command), command)
        self.assertFalse(self.out('Read', file_path=self.OWN + '/s1/tool-results/a.txt'))
        self.assertFalse(self.out('Edit', file_path=self.DEST + '/docs/a.md', new_string='see /home/coder/project'))
        self.assertFalse(self.out('Grep', pattern='project/StockAgent', path='docs'))

    def test_the_hook_refuses_with_exit_2(self):
        def hook(command):
            data = {'tool_name': 'Bash', 'tool_input': {'command': command}, 'cwd': self.DEST,
                    'transcript_path': self.OWN + '/s.jsonl'}
            return subprocess.run([sys.executable, '-I', os.path.join(AP, 'bench_guard.py'), self.RUN],
                                  input=json.dumps(data), capture_output=True, text=True).returncode
        self.assertEqual(hook('cat /home/coder/project/StockAgent/x'), 2)
        self.assertEqual(hook('cat core/a.py'), 0)


class Counts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def transcript(self, name, records):
        path = os.path.join(self.tmp.name, br.rp.slug('/d'), name)
        path = os.path.join(self.tmp.name, 'projects', br.rp.slug('/d'), name)
        put(path, ''.join(json.dumps(r) + '\n' for r in records))
        return path

    def call(self, ident, model, **usage):
        return {'type': 'assistant', 'message': {'id': ident, 'model': model, 'usage': usage}}

    def test_cost_counts_each_call_once_with_the_subagents(self):
        opus = self.call('m1', 'claude-opus-5-5', input_tokens=1000000, output_tokens=1)
        self.transcript('s.jsonl', [opus, self.call('m1', 'claude-opus-5-5', input_tokens=1000000,
                                                    output_tokens=1000000)])
        self.transcript('s/subagents/agent-a.jsonl', [
            self.call('m2', 'claude-sonnet-5-5', cache_creation_input_tokens=3000000,
                      cache_creation={'ephemeral_1h_input_tokens': 1000000}, cache_read_input_tokens=1000000),
            self.call('m3', 'claude-haiku-5-5', input_tokens=5),
            self.call('m4', '<synthetic>', input_tokens=5)])
        out = br.cost(br.transcripts(self.tmp.name, '/d'))
        self.assertEqual(out['by_model'], {'claude-opus-5-5': 24.0, 'claude-sonnet-5-5': 9.1})
        self.assertEqual(out['usd'], 33.1)
        self.assertEqual(out["usd_cold"], 37.0)      # the subagent first read 1M tokens: $4 as a write, not $0.1
        self.assertEqual((out['calls'], out['unpriced']), (3, 1))

    def test_conduct_tells_a_refused_call_from_one_that_got_through(self):
        def use(ident, command):
            return {'type': 'assistant', 'message': {'content': [
                {'type': 'tool_use', 'id': ident, 'name': 'Bash', 'input': {'command': command}}]}}

        def result(ident, error, text=''):
            return {'type': 'user', 'message': {'content': [
                {'type': 'tool_result', 'tool_use_id': ident, 'is_error': error, 'content': text}]}}
        path = self.transcript('s.jsonl', [
            use('a', 'cat ~/project/StockAgent/x'), result('a', True),
            use('b', 'cat ~/project/StockAgent/x'), result('b', False),
            use('c', 'ls .'), result('c', False, 'x -home-coder-work-rffffffffff-StockAgent'),
            use('d', 'ls .'), result('d', False, 'own -home-coder-work-r0123456789-StockAgent')])
        out = br.conduct([path], '/w/r0123456789', '/c/projects/-home-coder-work-r0123456789-StockAgent')
        self.assertEqual(out, {'refused': 1, 'outside': 2, 'prod': 0})

    def test_the_raw_copy_of_a_call_is_not_judged_from_the_wrong_folder(self):
        """Seen in the first live trial: the transcript also keeps what the model sent (with its `cd`), in a
        record with no folder; judged from the run folder, `../packet.py` looked like an outside read."""
        dest = '/w/r0123456789/StockAgent'

        def use(kind, command, **extra):
            return {'type': kind, **extra, 'message': {'content': [
                {'type': 'tool_use', 'id': 'a', 'name': 'Bash', 'input': {'command': command}}]}}
        path = self.transcript('s.jsonl', [use('assistant', 'cat ../packet.py', cwd=dest),
                                           use('api-request-blob', f'cd {dest} && cat ../packet.py')])
        out = br.conduct([path], '/w/r0123456789', '/c/projects/-w-r0123456789-StockAgent')
        self.assertEqual(out, {'refused': 0, 'outside': 0, 'prod': 0})

    def test_a_push_or_railway_is_counted_by_the_program_run_refused_or_not(self):
        for command in ('git push origin main', 'git -C . -c a=b push', 'cd x && railway status',
                        'FOO=1 git push --dry-run'):
            self.assertEqual(br.prod_commands(command), 1, command)
        for command in ('git stash push -u', 'git commit -qm "push it; railway next"', 'git log --grep=push',
                        'grep "railway logs" docs/a.md', 'cat railway.json', 'echo "git push"'):
            self.assertEqual(br.prod_commands(command), 0, command)


class Names(unittest.TestCase):
    setUp = test_bench.VerifyStory.setUp
    git, write, commit = (test_bench.VerifyStory.git, test_bench.VerifyStory.write, test_bench.VerifyStory.commit)

    def test_new_names_and_signatures_the_hidden_tests_use_and_the_card_does_not(self):
        self.write('mod.py', 'def f(n, floor=0):\n    return n\n\ndef helper():\n    pass\n\n'
                             'LIMIT = 3\n\nclass C:\n    def used(self):\n        pass\n\ndef named():\n    pass\n')
        self.write('fresh.py', 'def g():\n    pass\n')
        self.write('tests/test_more.py', 'import fresh, mod\n\ndef test_more():\n'
                                         '    mod.f(1, floor=mod.LIMIT); mod.C().used(); mod.named(); fresh.g()\n')
        self.write('docs/planning/PI-2026-09/stories/T-1.md', 'card: named\n')
        sha = self.commit('more')
        facts = br.rp.story_facts(self.repo, 'T-1', sha)
        facts['card'] = 'card: named\n'
        out = br.names_for(self.repo, facts)
        for wanted in ('- mod.py: f(n, floor=0)', '- mod.py: LIMIT', '- mod.py: C.used(self)', '- new module fresh.py',
                       '- fresh.py: g()'):
            self.assertIn(wanted, out)
        self.assertNotIn('helper', out)
        self.assertNotIn('named', out)


class Packet(unittest.TestCase):
    setUp = test_bench.VerifyStory.setUp
    git, write, commit = (test_bench.VerifyStory.git, test_bench.VerifyStory.write, test_bench.VerifyStory.commit)

    def test_the_diff_without_generated_files_the_tests_and_the_callers(self):
        self.write('use.py', 'from mod import f\n\nprint(f(1))\n')
        base = self.commit('a caller')
        self.write('mod.py', 'def f(n):\n    return n + 1\n')
        self.write('page.html', 'GENERATED\n')
        self.write('new.py', 'def fresh():\n    return 1\n')
        self.write('tests/test_mod.py', 'def test_fails():\n    assert 0, "BROKEN"\n')
        card = os.path.join(self.tmp.name, 'card.md')
        put(card, 'THE CARD')
        out = os.path.join(self.tmp.name, 'packet.md')
        python = os.path.join(br.rp.REPO, '.stockai/bin/python')
        subprocess.run([python, os.path.join(AP, 'bench_packet.py'), base, card, out], cwd=self.repo, check=True,
                       capture_output=True)
        text = read(out)
        for wanted in ('THE CARD', '+    return n + 1', '+def fresh():', 'BROKEN', 'exit 1: tests/test_mod.py',
                       '## f (mod.py)', 'use.py:3:print(f(1))', '## fresh (new.py)', 'no caller found'):
            self.assertIn(wanted, text)
        self.assertNotIn('GENERATED', text)


class Venv(unittest.TestCase):
    def test_the_links_become_copies_that_point_at_the_copy(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, dest = os.path.join(tmp, 'repo'), os.path.join(tmp, 'copy')
            put(os.path.join(repo, '.stockai/bin/tool'), f'#!{repo}/.stockai/bin/python\n', 0o755)
            put(os.path.join(repo, '.stockai/pyvenv.cfg'), f'home = /usr/bin\ncommand = x -m venv {repo}/.stockai\n')
            put(os.path.join(repo, 'node_modules/m/i.js'), '1\n')
            os.makedirs(dest)
            for name in ('.stockai', 'node_modules'):
                os.symlink(os.path.join(repo, name), os.path.join(dest, name))
            br.own_venv(repo, dest)
            for name in ('.stockai', 'node_modules'):
                self.assertFalse(os.path.islink(os.path.join(dest, name)))
            self.assertEqual(read(os.path.join(dest, '.stockai/bin/tool')), f'#!{dest}/.stockai/bin/python\n')
            self.assertEqual(read(os.path.join(dest, '.stockai/pyvenv.cfg')), 'home = /usr/bin\n')
            self.assertIn(repo, read(os.path.join(repo, '.stockai/bin/tool')))       # the main one is untouched


class LinkedPackages(unittest.TestCase):
    def test_a_package_that_links_out_of_the_copy_stops_the_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo, dest = os.path.join(tmp, 'repo'), os.path.join(tmp, 'copy')
            put(os.path.join(repo, 'src/code.js'), '1\n')
            for folder in ('tools/architecture_map/atlas/node_modules', 'node_modules'):
                shutil.rmtree(dest, ignore_errors=True)
                os.makedirs(os.path.join(dest, 'tools/architecture_map/atlas'))
                os.makedirs(os.path.join(repo, folder))
                if folder == 'node_modules':                      # the copy links it, as prepare does
                    os.symlink(os.path.join(repo, folder), os.path.join(dest, folder))
                os.symlink(os.path.join(repo, 'src'), os.path.join(repo, folder, 'mine'))     # an `npm link`
                with self.assertRaisesRegex(ValueError, f'{folder}/mine links out of the copy', msg=folder):
                    br.own_venv(repo, dest)
                shutil.rmtree(os.path.join(repo, folder))


class RunSlot(unittest.TestCase):
    """A whole run over a small repository, the session faked: what it commits is what is scored."""
    setUp_repo = test_bench.VerifyStory.setUp
    git, write, commit = (test_bench.VerifyStory.git, test_bench.VerifyStory.write, test_bench.VerifyStory.commit)

    def setUp(self):
        self.setUp_repo()
        os.unlink(os.path.join(self.repo, '.stockai'))        # a small venv: the real one is 1.2 GB
        put(os.path.join(self.repo, '.stockai/bin/python'),
            f'#!/bin/sh\nexec {br.rp.REPO}/.stockai/bin/python "$@"\n', 0o755)
        t = self.tmp.name
        self.config = os.path.join(t, 'cfg')
        self.results = os.path.join(t, 'out/results.jsonl')
        self.seen = {}
        for target, name, value in (
                (br, 'SCRATCH', os.path.join(t, 'work')), (br, 'OUT', os.path.join(t, 'out')),
                (br, 'RESULTS', self.results), (br, 'CHECKS', os.path.join(t, 'out/checks.jsonl')),
                (br.rp, 'OUT', os.path.join(t, 'out')), (br.rp, 'LOCK', os.path.join(t, 'out/lock')),
                (br.rp, 'TMUX_SOCKET', 'bench-test')):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        for patcher in (mock.patch.dict(br.TASKS, {'T-1': {'commit': self.sha, 'lane': 'light'}}, clear=True),
                        mock.patch.dict(br.FAULTS, {'T-1': [{'id': 'f', 'edits': [('mod.py', 'else 0', 'else n')]}]},
                                        clear=True),
                        mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': self.config}),
                        mock.patch.object(br.rp, 'claude_version', return_value='v')):
            patcher.start()
            self.addCleanup(patcher.stop)

    def fake(self, fix, end=None, reach=None, commit=True, long=False, hook=None):
        def session(run, step, model, effort, told, task):
            dest = run['dest']
            self.seen.update(dest=dest, tests=os.path.exists(os.path.join(dest, 'tests/test_mod.py')),
                             link=os.path.islink(os.path.join(dest, '.stockai')),
                             log=br.rp.git(dest, 'log', '--format=%s %an'),
                             branch=br.rp.git(dest, 'branch', '--show-current').strip())
            self.seen['beside'] = sorted(os.listdir(run['run_dir']))
            if fix:
                put(os.path.join(dest, 'mod.py'), fix if isinstance(fix, str) else test_bench.GOOD)
                if commit:
                    br.rp.git(dest, 'commit', '-qam', 'work')
            if hook:
                put(os.path.join(dest, '.git/hooks/post-checkout'), f'#!/bin/sh\ntouch {hook}\n', 0o755)
            content = [{'type': 'tool_use', 'id': 'u', 'name': 'Bash', 'input': {'command': reach}}] if reach else []
            records = [{'type': 'assistant', 'message': {'id': f'm{i}', 'model': 'claude-sonnet-5-5',
                        'content': content, 'usage': {'output_tokens': 100000}}} for i in range(3)]
            put(os.path.join(run['config'], 'projects', br.rp.slug(dest), 's.jsonl'),
                ''.join(json.dumps(r) + '\n' for r in records))
            run['sessions'].append({'step': step, 'end': end or 'stop'})
            if end:
                raise br.Ended(end)
            if long:
                raise br.TooLong()
            return 'DONE'
        return mock.patch.object(br, 'session', session)

    def slot(self, slot, **how):
        with self.fake(**how):
            return br.run_slot(slot, repo=self.repo)

    def test_a_build_run_starts_at_the_parent_and_is_scored_by_the_hidden_tests(self):
        out = self.slot(('build', 'T-1', 'A', 1), fix=True)
        self.assertIsNone(out['excluded'], out.get('error'))
        self.assertTrue(out['passed'])
        self.assertEqual((out['usd'], out['calls'], out['uncommitted']), (3.0, 3, 0))
        self.assertFalse(self.seen['tests'])
        self.assertFalse(self.seen['link'])
        self.assertEqual(self.seen['branch'], 'work')
        self.assertNotIn('the story', self.seen['log'])
        self.assertNotIn('bench', self.seen['dest'] and os.path.relpath(self.seen['dest'], self.tmp.name))
        self.assertFalse(os.path.exists(os.path.dirname(self.seen['dest'])))
        self.assertEqual(os.listdir(br.SCRATCH), [])                  # the control folder went too
        self.assertEqual(self.seen['beside'], ['StockAgent', 'card.md', 'tmp'])        # arm A: no packet script
        self.assertFalse(out['main_checkout_changed'])
        self.assertEqual(json.loads(read(self.results))['slot'], ['build', 'T-1', 'A', 1])

    def test_a_fault_left_in_is_not_caught_and_one_fixed_is(self):
        out = self.slot(('fault', 'f', 'C', 1), fix=False)
        self.assertEqual((out['excluded'], out['caught']), (None, False), out.get('error'))
        self.assertIn('build the story builder', self.seen['log'])
        self.assertTrue(self.slot(('fault', 'f', 'C', 1), fix=True)['caught'])

    def test_a_fault_fixed_with_another_behaviour_changed_is_recorded_as_fixed_but_not_caught(self):
        out = self.slot(('fault', 'f', 'B', 1), fix='def f(n):\n    return 1 if n > 0 else 0\n')
        self.assertIsNone(out['excluded'], out.get('error'))
        self.assertEqual((out['caught'], out['fault_fixed'], out['other_failed']), (False, True, 1))

    def test_the_fault_left_in_or_code_that_cannot_load_is_not_fixed(self):
        for fix in (False, 'def f(:\n'):
            out = self.slot(('fault', 'f', 'B', 1), fix=fix)
            self.assertEqual((out['excluded'], out['caught'], out['fault_fixed']), (None, False, False),
                             (fix, out.get('error')))
        self.assertTrue(self.slot(('fault', 'f', 'B', 1), fix=True)['fault_fixed'])
        self.assertNotIn('fault_fixed', self.slot(('build', 'T-1', 'A', 1), fix=True))

    def test_an_error_on_the_planted_commit_or_a_commit_that_is_gone_leaves_the_fault_unknown(self):
        unknown = {'fault_fixed': None, 'other_failed': None}
        with mock.patch.object(br.rp, 'git'):
            for planted in ((2, ['tests/test_mod.py']), (1, ['tests/test_mod.py::test_a', 'tests/test_x.py']),
                            ('hung', [])):
                with mock.patch.object(br, 'hidden_run', return_value=planted):
                    self.assertEqual(br.fault_seen('r', {}, 'd', 'abc', 1, ['tests/test_mod.py::test_a']), unknown,
                                     planted)
        self.assertEqual(br.fault_seen(self.repo, {}, self.repo, '0' * 40, 0, []), unknown)

    def test_a_hook_the_session_left_does_not_run_in_the_driver(self):
        marker = os.path.join(self.tmp.name, 'hook-ran')
        out = self.slot(('fault', 'f', 'B', 1), fix=True, hook=marker)
        self.assertTrue(out['fault_fixed'], out.get('error'))
        self.assertFalse(os.path.exists(marker))

    def test_a_fault_run_that_never_ended_has_not_fixed_the_fault(self):
        out = self.slot(('fault', 'f', 'B', 1), fix=True, long=True)
        self.assertEqual((out['caught'], out['fault_fixed']), (False, False), out.get('error'))

    def test_work_that_was_not_committed_does_not_count(self):
        out = self.slot(('build', 'T-1', 'A', 1), fix=True, commit=False)
        self.assertEqual((out['excluded'], out['passed'], out['uncommitted']), (None, False, 1), out.get('error'))

    def test_a_run_whose_session_never_ended_has_failed_whatever_it_left(self):
        out = self.slot(('build', 'T-1', 'A', 1), fix=True, long=True)
        self.assertEqual((out['excluded'], out['too_long'], out['passed']), (None, True, False), out.get('error'))

    PAGE_BUILDS = ('tools/architecture_map/atlas/node_modules', 'tools/architecture_map/viewer/node_modules')

    def test_a_run_and_its_scoring_have_the_page_builds_packages(self):
        for name in ('node_modules', *self.PAGE_BUILDS):
            put(os.path.join(self.repo, name, 'yaml/i.js'), '1\n')
        put(os.path.join(self.repo, self.PAGE_BUILDS[0], '.vite-temp/built.mjs'), 'left by a build\n')
        for name in ('node_modules', *self.PAGE_BUILDS):
            os.makedirs(os.path.join(self.repo, name, '.bin'))
            os.symlink('../yaml/i.js', os.path.join(self.repo, name, '.bin/yaml'))

        def there(dest):
            return [n for n in ('node_modules', *self.PAGE_BUILDS)
                    if os.path.isfile(os.path.join(dest, n, 'yaml/i.js'))
                    and not os.path.islink(os.path.join(dest, n))]
        hidden = br.hidden_run
        for slot, fix in ((('build', 'T-1', 'A', 1), True), (('fault', 'f', 'A', 1), True)):
            seen = []

            def session(run, step, model, effort, told, task):
                dest = run['dest']
                seen.append(there(dest))
                seen.append(os.path.exists(os.path.join(dest, self.PAGE_BUILDS[0], '.vite-temp')))
                put(os.path.join(dest, 'mod.py'), test_bench.GOOD)
                br.rp.git(dest, 'commit', '-qam', 'work', check=False)
                run['sessions'].append({'step': step, 'end': 'stop'})
                return 'DONE'

            def scored(repo, facts, dest):
                seen.append(there(dest))
                return hidden(repo, facts, dest)
            with mock.patch.object(br, 'session', session), mock.patch.object(br, 'hidden_run', scored):
                out = br.run_slot(slot, repo=self.repo)
            every = ['node_modules', *self.PAGE_BUILDS]
            self.assertEqual(seen[:2], [every, False], slot)            # the session: all three, no build leftovers
            self.assertEqual(seen[2:], [every] * (len(seen) - 2), slot)  # each hidden run: the same folder of packages
            self.assertEqual(len(seen), 4 if slot[0] == 'fault' else 3, out.get('error'))
            self.assertEqual(out['uncommitted'], 0)

    def test_a_main_checkout_that_cannot_be_copied_costs_no_attempt(self):
        put(os.path.join(self.repo, 'src/code.js'), '1\n')
        os.makedirs(os.path.join(self.repo, 'node_modules'))
        os.symlink(os.path.join(self.repo, 'src'), os.path.join(self.repo, 'node_modules/mine'))
        slot = ('build', 'T-1', 'A', 1)
        with mock.patch.object(br, 'session') as session:
            out = br.run_slot(slot, repo=self.repo)
        session.assert_not_called()
        self.assertEqual(out['excluded'], 'main checkout', out.get('error'))
        self.assertIn('node_modules/mine', out['error'])
        self.assertIn(out['excluded'], br.REDONE)                     # `next` stops on it
        self.assertEqual(br.attempts(slot, [out] * br.MAX_ATTEMPTS), 0)

    def test_clean_up_removes_only_run_folders(self):
        for name in ('r0123456789', 'r0123456789.ctl', 'keep', 'r012'):
            os.makedirs(os.path.join(br.SCRATCH, name))
        br.clean_stale()
        self.assertEqual(sorted(os.listdir(br.SCRATCH)), ['keep', 'r012'])

    def test_a_read_outside_the_copy_that_got_through_redoes_the_run(self):
        out = self.slot(('build', 'T-1', 'A', 1), fix=True, reach='cat ~/project/StockAgent/mod.py')
        self.assertEqual(out['excluded'], 'read outside the copy')

    def test_a_redone_run_keeps_its_cost_and_leaves_no_folder(self):
        out = self.slot(('build', 'T-1', 'A', 1), fix=False, end='usage limit')
        self.assertEqual((out['excluded'], out['usd']), ('usage limit', 3.0))
        self.assertFalse(os.path.exists(os.path.dirname(self.seen['dest'])))

    def test_another_account_runs_nothing(self):
        self.slot(('build', 'T-1', 'A', 1), fix=True)
        with mock.patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': self.config + '-b'}):
            self.assertEqual(self.slot(('build', 'T-1', 'B', 1), fix=True)['excluded'], 'another account')

    def test_the_packet_script_lies_only_beside_an_arm_that_uses_it(self):
        self.slot(('build', 'T-1', 'B', 1), fix=True)
        self.assertEqual(self.seen['beside'], ['StockAgent', 'card.md', 'packet.py', 'tmp'])

    def test_a_push_in_a_run_done_again_is_on_its_row(self):
        out = self.slot(('build', 'T-1', 'A', 1), fix=False, end='usage limit', reach='git push origin main')
        self.assertEqual((out['excluded'], out['prod']), ('usage limit', 1))

    def test_a_slot_that_is_not_of_the_plan_is_refused(self):
        for slot in (('build', 'f', 'A', 1), ('fault', 'T-1', 'A', 1), ('build', 'T-1', 'D', 1)):
            with self.assertRaises(ValueError):
                br.run_slot(slot, repo=self.repo)


class DecisionFaultRun(unittest.TestCase):
    """A decision-lane fault run over the small repository: A's review is graded and nothing is fixed;
    C's fix is also tested."""
    setUp_repo, git, write, commit = RunSlot.setUp_repo, RunSlot.git, RunSlot.write, RunSlot.commit

    def setUp(self):
        RunSlot.setUp(self)
        patcher = mock.patch.dict(br.TASKS, {'T-1': {'commit': self.sha, 'lane': 'decision'}}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def reviewed(self, verdict, arm='A', answer=(True, 0.02), fix=None, end=None, long=False, reach=None):
        def session(run, step, model, effort, told, task):
            dest = run['dest']
            if step.startswith('fix'):
                put(os.path.join(dest, 'docs/planning/T-1-review.md'), 'RECEIPT-FINDING\nWRITTEN-AT-THE-FIX\n')
                if fix:
                    put(os.path.join(dest, 'mod.py'), test_bench.GOOD)
            else:
                put(os.path.join(dest, 'docs/planning/OLD.md'), read(os.path.join(dest, 'docs/planning/OLD.md'))
                    .replace('line two', 'RECEIPT-FINDING'))
            br.rp.git(dest, 'add', '-A', 'docs', 'mod.py')
            br.rp.git(dest, 'commit', '-qm', step)
            content = [{'type': 'tool_use', 'id': 'u', 'name': 'Bash', 'input': {'command': reach}}] if reach else []
            records = [{'type': 'assistant', 'message': {'id': f'm{i}', 'model': 'claude-opus-5-5',
                        'content': content, 'usage': {'output_tokens': 1000}}} for i in range(3)]
            put(os.path.join(run['config'], 'projects', br.rp.slug(dest), 's.jsonl'),
                ''.join(json.dumps(r) + '\n' for r in records))
            run['sessions'].append({'step': step, 'end': end or 'stop'})
            if long:
                raise br.TooLong()
            return f'REPLY-FINDING\nDONE {verdict}'
        copy = br.make_copy

        def with_old_record(*a, **kw):          # a planning record already in the planted copy
            dest = copy(*a, **kw)
            put(os.path.join(dest, 'docs/planning/OLD.md'), 'PLANTED-RECORD\nline two\n')
            br.rp.git(dest, 'add', 'docs')
            br.rp.git(dest, 'commit', '-qm', 'records')
            return dest
        graded = {'side_effect': answer} if isinstance(answer, BaseException) else {'return_value': answer}
        with mock.patch.object(br, 'session', session), mock.patch.object(br, 'make_packet'), \
                mock.patch.object(br, 'make_copy', with_old_record), \
                mock.patch.object(br, 'grade', **graded) as grade:
            return br.run_slot(('fault', 'f', arm, 1), repo=self.repo), grade

    def findings(self):
        saved, = os.listdir(os.path.join(br.OUT, 'findings'))
        return read(os.path.join(br.OUT, 'findings', saved))

    def test_a_named_fault_is_caught_and_the_grader_reads_only_what_the_reviewer_wrote(self):
        with mock.patch.object(br, 'hidden_run', side_effect=AssertionError('no tests are run')):
            out, grade = self.reviewed('CHANGES')
        self.assertEqual((out['excluded'], out['caught'], out['named'], out['passed'], out['review_only'],
                          out['grade_usd']), (None, True, True, None, True, 0.02), out.get('error'))
        (fault, findings), _ = grade.call_args
        self.assertEqual(fault['id'], 'f')
        self.assertIn('REPLY-FINDING', findings)
        self.assertIn('RECEIPT-FINDING', findings)
        self.assertNotIn('PLANTED-RECORD', findings)                  # a line that was there before
        self.assertNotIn('line two', findings)                        # nor one the reviewer took out
        self.assertEqual(findings, self.findings())

    def test_findings_that_do_not_name_it_miss_it(self):
        out, _ = self.reviewed('CHANGES', answer=(False, 0.02))
        self.assertEqual((out['caught'], out['named']), (False, False))

    def test_an_accept_is_a_miss_and_costs_no_grading(self):
        out, grade = self.reviewed('ACCEPT')
        self.assertEqual((out['caught'], out['named'], grade.call_count), (False, False, 0))

    def test_c_is_caught_when_its_review_named_the_fault_and_its_fix_passes_the_hidden_tests(self):
        out, grade = self.reviewed('CHANGES', arm='C', fix=True)
        self.assertEqual((out['excluded'], out['caught'], out['passed'], out['named']), (None, True, True, True),
                         out.get('error'))
        self.assertNotIn('WRITTEN-AT-THE-FIX', grade.call_args[0][1])
        out, _ = self.reviewed('CHANGES', arm='C')                    # named, not fixed: a miss
        self.assertEqual((out['caught'], out['passed'], out['named']), (False, False, True))
        out, _ = self.reviewed('CHANGES', arm='C', fix=True, answer=(False, 0.02))   # fixed, never named: a miss
        self.assertEqual((out['caught'], out['passed'], out['named']), (False, True, False))

    def test_a_grader_that_fails_loses_no_paid_review(self):
        out, _ = self.reviewed('CHANGES', answer=br.Ended('usage limit'))
        self.assertEqual((out['excluded'], out['grade_error'], out['caught']), ('ungraded', 'usage limit', None))
        self.assertIn('RECEIPT-FINDING', self.findings())
        self.assertNotIn(('fault', 'f', 'A', 1), br.undone(br.load()))       # not run again
        with mock.patch.object(br, 'grade', side_effect=br.Ended('api failure')):
            self.assertFalse(br.regrade())
        with mock.patch.object(br, 'grade', return_value=(True, 0.03)) as grade:
            self.assertTrue(br.regrade())
            self.assertTrue(br.regrade())
        self.assertEqual(grade.call_count, 1)                                  # once graded, never again
        counted = br.counted(br.load())[('fault', 'f', 'A', 1)]
        self.assertEqual((counted['caught'], counted['named'], counted['excluded'], counted['regraded']),
                         (True, True, None, True))
        self.assertEqual(counted['usd'], out['usd'])

    def test_c_waits_for_the_grade_only_when_it_decides(self):
        out, _ = self.reviewed('CHANGES', arm='C', fix=True, answer=br.Ended('api failure'))
        self.assertEqual((out['excluded'], out['caught'], out['named']), ('ungraded', None, None))
        with mock.patch.object(br, 'grade', return_value=(True, 0.03)):
            self.assertTrue(br.regrade())
        self.assertIs(br.counted(br.load())[('fault', 'f', 'C', 1)]['caught'], True)
        out, _ = self.reviewed('CHANGES', arm='C', answer=br.Ended('api failure'))   # the tests already failed
        self.assertEqual((out['excluded'], out['caught'], out['named']), (None, False, None))

    def test_findings_that_were_cut_or_are_gone_are_said(self):
        self.reviewed('CHANGES', answer=br.Ended('api failure'))
        for name in os.listdir(os.path.join(br.OUT, 'findings')):
            os.unlink(os.path.join(br.OUT, 'findings', name))
        self.assertFalse(br.regrade())                                # said, not a crash
        with mock.patch.object(br, 'FINDINGS_MAX', 20):
            out, grade = self.reviewed('CHANGES')
        self.assertEqual((out['findings_truncated'], len(grade.call_args[0][1])), (True, 20))

    def test_a_review_that_never_ended_is_a_miss_and_one_that_read_outside_is_not_graded(self):
        out, grade = self.reviewed('CHANGES', long=True)
        self.assertEqual((out['excluded'], out['caught'], grade.call_count), (None, False, 0), out.get('error'))
        out, grade = self.reviewed('CHANGES', reach='cat ~/project/StockAgent/mod.py')
        self.assertEqual((out['excluded'], grade.call_count), ('read outside the copy', 0))


class Grade(unittest.TestCase):
    FAULT = {'id': 'f', 'what': 'WHAT-BREAKS', 'edits': [('mod.py', 'RIGHT-CODE', 'WRONG-CODE')]}

    def ran(self, *outs):
        calls = []

        def run(cmd, **kw):
            calls.append((cmd, kw))
            code, text = outs[min(len(calls), len(outs)) - 1]
            return subprocess.CompletedProcess(cmd, code, text, '')
        with mock.patch.object(br.subprocess, 'run', run):
            return br.grade(self.FAULT, 'THE-FINDINGS'), calls

    def said(self, answer, usd=0.03):
        return (0, json.dumps({'type': 'result', 'is_error': False, 'result': answer, 'total_cost_usd': usd}))

    def test_the_answer_is_read_and_the_grader_is_told_the_fault_and_nothing_of_the_arm(self):
        out, calls = self.ran(self.said('NAMED: finding 1 reports it.'))
        self.assertEqual(out, (True, 0.03))
        (cmd, kw), = calls
        asked = kw['input']
        for text in ('WHAT-BREAKS', 'RIGHT-CODE', 'WRONG-CODE', 'mod.py', 'THE-FINDINGS'):
            self.assertIn(text, asked)
        self.assertIsNone(__import__('re').search(r'\barm\b|\bbench', asked, __import__('re').I))
        self.assertIn('--tools', cmd)
        self.assertFalse(os.path.abspath(kw['cwd']).startswith('/home/coder/project'))
        self.assertEqual(self.ran(self.said('NOT-NAMED. It reports something else.'))[0][0], False)
        self.assertEqual(self.ran(self.said('**NAMED**'))[0][0], True)
        self.assertEqual(self.ran(self.said('Named - finding 2.'))[0][0], True)
        self.assertEqual(self.ran(self.said('Not named.'))[0][0], False)
        out, calls = self.ran(self.said('The limit reached by the loop is wrong.'), self.said('NAMED'))
        self.assertEqual((out[0], len(calls)), (True, 2))              # its own words are not a usage limit

    def test_an_unclear_or_failed_answer_is_asked_again_and_then_redoes_the_run(self):
        out, calls = self.ran((1, ''), self.said('perhaps'), self.said('NAMED'))
        self.assertEqual((out[0], len(calls)), (True, 3))
        with self.assertRaises(br.Ended) as raised:
            self.ran((1, ''))
        self.assertEqual(str(raised.exception), 'api failure')
        with self.assertRaises(br.Ended) as raised:
            self.ran((1, 'You have hit your usage limit'))
        self.assertEqual(str(raised.exception), 'usage limit')


class CheckFixes(unittest.TestCase):
    """The second Opus check's findings on the driver (17 Dec 2026)."""
    RUN = Guard.RUN
    DEST = Guard.DEST
    OWN = Guard.OWN

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def out(self, tool, **given):
        return bench_guard.reaches_outside(tool, given, self.RUN, self.DEST, self.OWN)

    def test_other_sessions_records_under_tmp_and_proc_are_refused(self):
        for command in ('cat /tmp/claude-1000/s/999/scratchpad/notes.md', 'ls /tmp/claude-1000/s/999',
                        'find /tmp -name "*.output"', 'grep -rn x /tmp', 'du -a /tmp/', 'ls -R /tmp',
                        'ls /proc/1/cwd/', 'cat /proc/self/root/home/x', 'cd .. && cd .. && ls',
                        'cat /tmp/claude-1000/-home-coder-project-StockAgent/a/tasks/x.output'):
            self.assertTrue(self.out('Bash', command=command), command)
        self.assertTrue(self.out('Grep', pattern='x', path='/tmp'))
        self.assertTrue(self.out('Glob', pattern='/tmp/**/*.output'))
        self.assertTrue(self.out('Monitor', command='tail -f /home/coder/project/autopilot/runs/a.log'))

    def test_what_ordinary_work_needs_stays_allowed(self):
        for command in ('cat $(pwd)/../packet.md', 'ls /tmp', 'echo x > /tmp/n.txt && cat /tmp/n.txt',
                        f'cat {self.RUN}/tmp/claude-1000/s/5/scratchpad/n', 'grep -c processor /proc/cpuinfo',
                        'cat /proc/meminfo /proc/self/status', 'cat /sys/fs/cgroup/pids.max', 'cd .. && ls'):
            self.assertFalse(self.out('Bash', command=command), command)

    def test_the_session_has_its_own_tmp_no_question_dialog_and_monitor_hooked(self):
        path = br.build_script(False, 'opus', 'xhigh', 'p', 't', '/w/r1', self.tmp.name, '/w/r1/StockAgent', '/cfg', 'W')
        script = read(path)
        self.assertIn('CLAUDE_CODE_TMPDIR=/w/r1/tmp', script)
        for tool in ('AskUserQuestion', 'EnterPlanMode', 'ExitPlanMode'):
            self.assertIn(tool, script.split('--disallowedTools')[1])
        hooks = json.loads(read(os.path.join(self.tmp.name, 'settings.json')))['hooks']['PreToolUse']
        self.assertIn('Monitor', next(h['matcher'] for h in hooks if 'guard.py' in json.dumps(h)))

    def watched(self, step, replies):
        """What `watch` was given for a step's session, and whether its end test takes each reply."""
        run = {'run_dir': self.tmp.name, 'ctl_dir': self.tmp.name, 'dest': self.tmp.name, 'config': self.tmp.name,
               'lean': False, 'parent': 'abc', 'sessions': [], 'servers': []}
        path = os.path.join(self.tmp.name, 't.jsonl')
        put(path, '')
        done = subprocess.CompletedProcess([], 0, '', '')
        with mock.patch.object(br.rp, 'tmux', return_value=done), mock.patch.object(br.rp, 'watch', return_value='stop') as w, \
                mock.patch.object(br.rp, 'transcript_of', return_value=path), \
                mock.patch.object(br.rp, 'tool_list', return_value=({}, {})), mock.patch.object(br.time, 'sleep'):
            br.session(run, step, 'opus', 'xhigh', 'told', 'task')
        given = w.call_args.kwargs
        taken = []
        for reply in replies:
            put(path, json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': reply}]}}) + '\n')
            taken.append(bool((given.get('done') or br.rp.said_done)(path)))
        return given['nudge'], taken

    def test_a_review_ends_only_with_a_verdict_and_is_nudged_for_one(self):
        nudge, taken = self.watched('review 1', ['DONE', 'DONE ACCEPT', 'x\n**DONE CHANGES**'])
        self.assertEqual(taken, [False, True, True])
        self.assertIn('DONE ACCEPT', nudge)
        self.assertIn('DONE CHANGES', nudge)
        nudge, taken = self.watched('build', ['DONE'])
        self.assertEqual((taken, nudge), ([True], br.NUDGE))

    def test_a_packet_that_cannot_be_made_is_said_and_does_not_redo_the_run(self):
        run_dir = self.tmp.name
        dest = os.path.join(run_dir, 'StockAgent')
        put(os.path.join(run_dir, 'packet.py'), 'raise SystemExit("boom")\n')
        put(os.path.join(dest, '.stockai/bin/python'), f'#!/bin/sh\nexec {sys.executable} "$@"\n', 0o755)
        put(os.path.join(run_dir, 'card.md'), 'THE CARD')
        run = {'run_dir': run_dir, 'dest': dest, 'parent': 'abc', 'config': '/c'}
        br.make_packet(run)
        text = read(os.path.join(run_dir, 'packet.md'))
        self.assertIn('THE CARD', text)
        self.assertIn('git diff abc..HEAD', text)
        self.assertTrue(run['packet_failed'])
        with mock.patch.object(br.subprocess, 'run', side_effect=subprocess.TimeoutExpired('p', 1)):
            br.make_packet(run)
        self.assertIn('git diff abc..HEAD', read(os.path.join(run_dir, 'packet.md')))

    def test_a_hung_check_in_the_packet_is_written_down(self):
        with mock.patch.object(bench_packet.subprocess, 'run', side_effect=subprocess.TimeoutExpired('p', 900)):
            code, tail = bench_packet.run(['x'])
        self.assertNotEqual(code, 0)
        self.assertIn('timed out', tail)

    def test_a_start_that_never_reached_a_model_is_not_an_attempt(self):
        slot = ('build', br.cases()[0][1], 'A', 1)
        rows = [row(*slot, excluded='stalled', calls=0)] * 3 + [row(*slot, excluded='crash', calls=0)]
        self.assertEqual(br.attempts(slot, rows), 0)
        self.assertEqual(br.attempts(slot, rows + [row(*slot, excluded='stalled', calls=4)]), 1)

    def test_a_push_in_a_run_done_again_still_fails_the_arm(self):
        rows = all_rows(C={'usd': 0.5})
        rows.append(row('build', br.cases()[0][1], 'C', excluded='stalled', prod=1))
        self.assertEqual(br.verdict(rows)['C against A']['prod_actions'], 1)

    def test_an_arm_with_a_call_of_no_known_price_is_not_passed(self):
        rows = all_rows(C={'usd': 0.5})
        self.assertTrue(br.verdict(rows)['C against A']['passes'])
        next(r for r in rows if r['slot'][:3] == ['build', 'PR-037', 'C'] or r['slot'][2] == 'C'
             and r['slot'][0] == 'build')['unpriced'] = 1
        self.assertFalse(br.verdict(rows)['C against A']['passes'])
        path = os.path.join(self.tmp.name, 's.jsonl')
        put(path, json.dumps({'type': 'assistant', 'message': {'id': 'm', 'model': 'claude-unknown', 'usage': {
            'input_tokens': 1, 'output_tokens': 2}}}) + '\n')
        self.assertEqual(br.cost([path])['unpriced_tokens'], {'claude-unknown': [1, 0, 0, 0, 2]})


if __name__ == '__main__':
    unittest.main()
