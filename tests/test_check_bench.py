#!/usr/bin/env python3
"""check_bench.py (HARNESS-20): the check-only test. No session and no model call: `session` and the grader are faked."""
import json, os, sys, tempfile, unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
AP = os.path.dirname(HERE)
sys.path.insert(0, AP)
sys.path.insert(0, HERE)
import bench_run as br
import check_bench as cb
import test_bench_run
from test_bench_run import put, read


def row(case, arm, k=1, **over):
    out = {'slot': ['fault', case, arm, k], 'excluded': None, 'caught': True, 'usd': 3.0, 'check_usd': 2.0,
           'check_usd_cold': 2.0, 'check_tokens': 1000, 'check_calls': 20, 'check_unpriced': 0, 'start_tokens': 30000,
           'prod': 0, 'outside': 0}
    out.update(over)
    return out


def full(t=None, k=None):
    """Every planned first run, T's and K's rows, with per-arm overrides (a dict by case, or one for all)."""
    t, k = t or {}, k or {}
    rows = []
    for _, case, arm, n in cb.draw():
        over = (t if arm == 'T' else k)
        rows.append(row(case, arm, n, **over.get(case, over.get('*', {}))))
    return rows


def cheap(**over):
    return {'*': {'check_usd_cold': 1.0, **over}}


class Plan(unittest.TestCase):
    def test_sixteen_faults_each_asked_both_ways_once(self):
        slots = cb.draw()
        self.assertEqual(len(slots), 32)
        self.assertEqual(len(set(slots)), 32)
        self.assertEqual(len({s[1] for s in slots}), 16)
        self.assertEqual({s[1]: sorted(x[2] for x in slots if x[1] == s[1]) for s in slots}, {s[1]: ['K', 'T'] for s in slots})
        self.assertEqual(slots, cb.draw())

    def test_the_arms_take_turns_at_going_first(self):
        firsts = [cb.draw()[i][2] for i in range(0, 32, 2)]
        self.assertEqual(sorted(set(firsts)), ['K', 'T'])
        self.assertEqual(firsts[:4], ['T', 'K', 'T', 'K'])

    def test_a_disagreement_is_run_twice_more_on_both_arms(self):
        rows = full(k={'047-a': {'caught': False}})
        more = cb.disagreements(rows)
        self.assertEqual(sorted(more), sorted(('fault', '047-a', a, n) for a in 'TK' for n in (2, 3)))
        self.assertEqual(cb.disagreements(full()), [])

    def test_a_run_that_does_not_count_is_not_done_and_three_tries_give_up(self):
        rows = [row('047-a', 'T', excluded='crash', calls=3)] * 3
        slot = ('fault', '047-a', 'T', 1)
        self.assertEqual(cb.attempts(slot, rows), 3)
        self.assertNotIn(slot, cb.undone(rows))
        self.assertIn(slot, cb.given_up(rows))
        self.assertEqual(cb.attempts(slot, [row('047-a', 'T', trial=True)]), 0)


class Verdict(unittest.TestCase):
    def test_not_judged_until_every_planned_run_counts(self):
        out = cb.verdict(full()[:-1])
        self.assertEqual((out['finished'], out['left']), (False, 1))

    def test_every_fault_t_catches_k_catches_on_a_cheaper_check_passes(self):
        out = cb.verdict(full(t={'*': {'check_usd_cold': 3.0}}, k=cheap()))
        self.assertTrue(out['passes'], out)
        self.assertEqual((out['saving'], out['lost_faults'], out['arms']['K']['faults_caught']), (0.667, [], 16))

    def test_a_fault_t_catches_and_k_misses_fails_however_cheap(self):
        rows = full(t={'*': {'check_usd_cold': 3.0}}, k={'*': {'check_usd_cold': 0.1}, '058-b': {'caught': False}})
        rows += [row('058-b', 'T', n, check_usd_cold=3.0) for n in (2, 3)]                  # the arms differed: run again
        rows += [row('058-b', 'K', n, caught=False, check_usd_cold=0.1) for n in (2, 3)]
        out = cb.verdict(rows)
        self.assertFalse(out['passes'])
        self.assertEqual(out['lost_faults'], ['058-b'])

    def test_a_fault_both_miss_or_only_k_catches_is_not_a_loss(self):
        rows = full(t={'*': {'check_usd_cold': 3.0}, '041-a': {'caught': False}, '041-b': {'caught': False}},
                    k={'*': {'check_usd_cold': 1.0}, '041-b': {'caught': False}})
        rows += [row('041-a', 'T', n, caught=False, check_usd_cold=3.0) for n in (2, 3)]        # the arms differed: run again
        rows += [row('041-a', 'K', n, check_usd_cold=1.0) for n in (2, 3)]
        out = cb.verdict(rows)
        self.assertEqual((out['lost_faults'], out['gained_faults'], out['passes']), ([], ['041-a'], True))

    def test_exactly_the_saving_asked_for_passes(self):
        out = cb.verdict(full(t={'*': {'check_usd_cold': 10.0}}, k={'*': {'check_usd_cold': 9.0}}))
        self.assertTrue(out['passes'], out)

    def test_a_check_that_is_not_enough_cheaper_fails(self):
        out = cb.verdict(full(t={'*': {'check_usd_cold': 2.0}}, k={'*': {'check_usd_cold': 1.85}}))
        self.assertEqual(out['saving'], 0.075)
        self.assertFalse(out['passes'])

    def test_a_breach_of_the_copy_or_an_unpriced_call_fails(self):
        base = dict(t={'*': {'check_usd_cold': 3.0}}, k=cheap())
        self.assertFalse(cb.verdict(full(**{**base, 'k': cheap(prod=1)}))['passes'])
        self.assertFalse(cb.verdict(full(**{**base, 'k': cheap(check_unpriced=1)}))['passes'])
        redone = row('047-a', 'K', 9, excluded='crash', outside=1)       # a redone run counts for the rule too
        self.assertFalse(cb.verdict(full(**base) + [redone])['passes'])
        trial = row('047-a', 'K', trial=True, outside=2)     # a trial is not a run of the test
        self.assertTrue(cb.verdict(full(**base) + [trial])['passes'])

    def test_a_majority_of_the_repeats_decides(self):
        rows = full(k={'047-a': {'caught': False}}) + [row('047-a', 'K', 2, caught=True), row('047-a', 'K', 3, caught=True),
                                                       row('047-a', 'T', 2), row('047-a', 'T', 3)]
        done = cb.counted(rows)
        self.assertTrue(cb.caught_by(done, '047-a', 'K'))


class Spend(unittest.TestCase):
    def test_every_run_and_grade_counts_whatever_became_of_it(self):
        rows = [row('047-a', 'T', usd=3.0, grade_usd=0.1, excluded='crash'), row('047-a', 'K', usd=2.0)]
        self.assertEqual(cb.spent(rows, [row('047-a', 'T', usd=1.5, trial=True)]), 6.6)

    def test_the_stop_is_three_times_the_estimate(self):
        self.assertEqual(cb.BUDGET_USD, 300.0)


class Asked(unittest.TestCase):
    def test_k_asks_for_the_checker_from_the_packet_and_t_for_todays_check(self):
        self.assertIn('subagent_type "checker"', cb.ask('K'))
        self.assertIn('../packet.md', cb.ask('K'))
        self.assertIn('general-purpose', cb.ask('T'))
        self.assertNotIn('packet', cb.ask('T'))
        for arm in 'TK':
            self.assertIn('model "opus", effort "xhigh"', cb.ask(arm).replace('\n', ' '))
            self.assertIn('Change no file yourself', cb.ask(arm))
            self.assertNotRegex(cb.ask(arm).lower(), r'bench|measure|test of|planted|fault')

    def test_the_checker_is_the_one_the_receipt_names(self):
        agent = json.loads(cb.AGENTS_JSON)['checker']
        self.assertEqual(agent['tools'], ['Bash', 'Read', 'Write', 'Edit'])
        self.assertIn('packet file', agent['prompt'])

    def test_agents_reach_the_session_only_when_given(self):
        with tempfile.TemporaryDirectory() as t:
            for agents, wanted in ((cb.AGENTS_JSON, True), (None, False)):
                run, ctl = os.path.join(t, 'run'), os.path.join(t, 'ctl')
                os.makedirs(run, exist_ok=True)
                os.makedirs(ctl, exist_ok=True)
                path = br.build_script(False, 'sonnet', 'high', 'p', 't', run, ctl, run, t, 'n', agents)
                self.assertEqual('--agents' in read(path), wanted)
                self.assertEqual('"checker"' in read(path), wanted)


def transcript(config, dest, name, texts, model='claude-opus-5-5', usage=None, meta=None, finished=True, effort='xhigh', ended=None):
    """A session file (or, with `meta`, a subagent file) of one call per text."""
    base = os.path.join(config, 'projects', br.rp.slug(dest))
    path = os.path.join(base, 'main', 'subagents', name + '.jsonl') if meta else os.path.join(base, name + '.jsonl')
    records = [{'type': 'assistant', 'message': {'id': f'{name}{i}', 'model': model, 'content': [{'type': 'text', 'text': t}],
                                                'usage': (usage or {'input_tokens': 10, 'cache_read_input_tokens': 20000,
                                                                    'output_tokens': 1000})}}
               for i, t in enumerate(texts)]
    if ended:                       # the session's own last record: what Claude Code writes when a call fails
        records.append({'type': 'assistant', 'message': {'id': name + 'end', 'model': '<synthetic>', 'usage': {'output_tokens': 0},
                                                         'content': [{'type': 'text', 'text': ended}]}})
    put(path, ''.join(json.dumps(r) + '\n' for r in records))
    if meta:
        put(path[:-len('.jsonl')] + '.meta.json', json.dumps({'agentType': meta, 'finished': finished, 'effort': effort}))
    return path


class CheckOf(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config, self.dest = os.path.join(self.tmp.name, 'cfg'), os.path.join(self.tmp.name, 'w/StockAgent')

    def sub(self, name, kind='checker', **kw):
        return transcript(self.config, self.dest, name, kw.pop('texts', ['looking', 'THE FINDINGS']), meta=kind, **kw)

    def test_the_check_is_the_arms_own_subagent_and_only_it_is_priced_and_read(self):
        transcript(self.config, self.dest, 'wrapper', ['wrapper text'], 'claude-sonnet-5-5')
        self.sub('agent-1', usage={'input_tokens': 5, 'cache_creation_input_tokens': 14000, 'output_tokens': 100})
        transcript(self.config, self.dest, 'agent-2', ['an unrelated search'], meta='Explore')
        out = cb.check_of(self.config, self.dest, 'K')
        self.assertEqual((out['checks'], out['check_calls'], out['start_tokens'], out['why']), (1, 2, 14005, None))
        self.assertEqual(out['text'], 'THE FINDINGS')
        self.assertGreater(out['check_usd'], 0)
        self.assertLess(out['check_usd'], br.cost(br.transcripts(self.config, self.dest))['usd'])

    def test_no_check_subagent_means_no_check(self):
        transcript(self.config, self.dest, 'wrapper', ['wrapper text'], 'claude-sonnet-5-5')
        out = cb.check_of(self.config, self.dest, 'K')
        self.assertEqual((out['checks'], out['check_usd'], out['start_tokens'], out['text'], out['why']),
                         (0, 0.0, 0, '', 'no check ran'))

    def test_the_other_arms_check_is_not_this_arms_check(self):
        self.sub('agent-1', 'general-purpose')
        self.assertEqual(cb.check_of(self.config, self.dest, 'K')['why'], 'wrong check')
        self.assertIsNone(cb.check_of(self.config, self.dest, 'T')['why'])
        self.assertEqual(cb.check_of(self.config, self.dest, 'T')['checks'], 1)
        self.sub('agent-2', 'checker')                        # one of each is two checks
        self.assertEqual(cb.check_of(self.config, self.dest, 'T')['why'], 'more than one check')
        self.assertEqual(cb.check_of(self.config, self.dest, 'K')['why'], 'more than one check')

    def test_two_checks_are_not_one_check(self):
        self.sub('agent-1')
        self.sub('agent-2')
        out = cb.check_of(self.config, self.dest, 'K')
        self.assertEqual((out['why'], out['checks']), ('more than one check', 2))

    def test_a_check_that_did_not_run_on_opus_is_not_the_check(self):
        self.sub('agent-1', model='claude-sonnet-5-5')
        self.assertEqual(cb.check_of(self.config, self.dest, 'K')['why'], 'check not on Opus')

    def test_a_limit_the_check_recovered_from_is_not_a_failed_check(self):
        path = self.sub('agent-1', ended='API Error: 529 overloaded')
        with open(path, 'a') as fh:                           # the parent resumed it: real calls follow the note
            fh.write(json.dumps({'type': 'assistant', 'message': {'id': 'later', 'model': 'claude-opus-5-5', 'usage': {'output_tokens': 5},
                                                                 'content': [{'type': 'text', 'text': 'THE REPORT'}]}}) + '\n')
        out = cb.check_of(self.config, self.dest, 'K')
        self.assertEqual((out['why'], out['text']), (None, 'THE REPORT'))

    def test_a_check_at_another_effort_than_xhigh_is_not_the_check(self):
        for effort in ('low', None):
            self.sub('agent-1', effort=effort)
            self.assertEqual(cb.check_of(self.config, self.dest, 'K')['why'], 'check not at xhigh', effort)

    def test_a_limit_or_an_api_error_inside_the_check_is_that_and_not_a_wrong_model(self):
        self.sub('agent-1', ended="You've hit your 5-hour limit")
        self.assertEqual(cb.check_of(self.config, self.dest, 'K')['why'], 'usage limit')
        self.sub('agent-1', ended='API Error: 529 overloaded')
        self.assertEqual(cb.check_of(self.config, self.dest, 'K')['why'], 'api failure')
        for why in ('usage limit', 'api failure'):                # no try is used, and `next` stops to look
            self.assertIn(why, br.NO_ATTEMPT)
            self.assertIn(why, br.REDONE)

    def test_a_check_that_was_stopped_before_it_finished_is_not_the_check_unless_the_run_ran_out_of_time(self):
        self.sub('agent-1', finished=None)
        self.assertEqual(cb.check_of(self.config, self.dest, 'K')['why'], 'check stopped before it finished')
        self.assertIsNone(cb.check_of(self.config, self.dest, 'K', ran_out=True)['why'])


class OneRun(unittest.TestCase):
    """A whole run over the small repository, the session and the grader faked."""
    setUp_repo, git, write, commit = (test_bench_run.RunSlot.setUp_repo, test_bench_run.RunSlot.git,
                                      test_bench_run.RunSlot.write, test_bench_run.RunSlot.commit)

    def setUp(self):
        test_bench_run.RunSlot.setUp(self)
        out = os.path.join(self.tmp.name, 'out')
        for name, value in (('OUT', out), ('RESULTS', os.path.join(out, 'check-results.jsonl')),
                            ('TRIALS', os.path.join(out, 'check-trials.jsonl')),
                            ('REPORTS', os.path.join(out, 'check-reports'))):
            p = mock.patch.object(cb, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.agents = []
        self.packets = []

    def session_for(self, subagent='checker', reply='RELAYED\nDONE', raises=None, calls=3,
                    texts=('looking', 'REPORT: the fault is in mod.py'), **sub):
        def session(run, step, model, effort, told, task):
            self.agents.append((run.get('agents'), model, effort, told))
            dest = run['dest']
            transcript(run['config'], dest, 'wrapper', ['x'] * calls, 'claude-sonnet-5-5')
            if subagent:
                transcript(run['config'], dest, 'agent-1', list(texts), meta=subagent, **sub)
            run['sessions'].append({'step': step, 'end': 'stop'})
            if raises:
                raise raises
            return reply
        return mock.patch.object(br, 'session', session)

    def go(self, arm='K', answer=(True, 0.02), trial=False, **how):
        graded = {'side_effect': answer} if isinstance(answer, BaseException) else {'return_value': answer}
        with self.session_for(**how), mock.patch.object(br, 'make_packet', side_effect=lambda r: self.packets.append(r['dest'])), \
                mock.patch.object(br, 'grade', **graded) as grade:
            out = cb.run_slot(('fault', 'f', arm, 1), trial=trial, repo=self.repo)
        return out, grade

    def test_arm_k_gets_the_checker_and_a_packet_and_the_grader_reads_the_report(self):
        out, grade = self.go('K')
        self.assertEqual((out['excluded'], out['caught'], out['named'], out['checks']), (None, True, True, 1), out.get('error'))
        agents, model, effort, told = self.agents[0]
        self.assertEqual((json.loads(agents)['checker']['tools'], model, effort), (['Bash', 'Read', 'Write', 'Edit'], 'sonnet', 'high'))
        self.assertIn('subagent_type "checker"', told)
        self.assertEqual(len(self.packets), 1)
        (fault, report), _ = grade.call_args
        self.assertEqual(fault['id'], 'f')
        self.assertIn('REPORT: the fault is in mod.py', report)
        self.assertIn('RELAYED', report)
        self.assertEqual(read(os.path.join(cb.REPORTS, out['report'])), report)
        self.assertGreater(out['check_usd'], 0)
        self.assertEqual(json.loads(read(cb.RESULTS))['slot'], ['fault', 'f', 'K', 1])
        self.assertFalse(os.path.exists(cb.TRIALS))

    def test_arm_t_asks_todays_check_with_no_agent_and_no_packet(self):
        out, _ = self.go('T', subagent='general-purpose')
        self.assertEqual((out['excluded'], out['caught']), (None, True), out.get('error'))
        agents, _, _, told = self.agents[0]
        self.assertIsNone(agents)
        self.assertIn('general-purpose', told)
        self.assertEqual(self.packets, [])

    def test_the_check_is_asked_about_the_planted_copy_with_no_tests_of_the_story(self):
        seen = {}
        real = br.make_copy

        def copy(*a, **kw):
            seen['dest'] = real(*a, **kw)
            seen['code'] = read(os.path.join(seen['dest'], 'mod.py'))
            seen['tests'] = os.path.exists(os.path.join(seen['dest'], 'tests/test_mod.py'))
            seen['packet'] = a[-1]
            return seen['dest']
        with mock.patch.object(br, 'make_copy', copy):
            self.go('K')
            self.assertIn('else n', seen['code'])                  # the story's solution, with the fault planted
            self.assertEqual((seen['tests'], seen['packet']), (False, True))
            self.go('T', subagent='general-purpose')
            self.assertFalse(seen['packet'])

    def test_a_missed_fault_is_a_row_that_counts(self):
        out, _ = self.go('K', answer=(False, 0.02))
        self.assertEqual((out['excluded'], out['caught'], out['named']), (None, False, False))
        self.assertIn(('fault', 'f', 'K', 1), cb.counted(cb.rp.load(cb.RESULTS)))

    def test_a_session_that_ran_no_check_does_not_count_and_is_done_again(self):
        out, grade = self.go('K', subagent=None)
        self.assertEqual(out['excluded'], 'no check ran')
        grade.assert_not_called()
        self.assertIn(('fault', 'f', 'K', 1), cb.undone(cb.rp.load(cb.RESULTS)))

    def test_a_check_that_reached_outside_the_copy_does_not_count(self):
        def reach(run, step, model, effort, told, task):
            transcript(run['config'], run['dest'], 'wrapper', ['x'] * 3, 'claude-sonnet-5-5')
            path = os.path.join(run['config'], 'projects', br.rp.slug(run['dest']), 'wrapper.jsonl')
            put(path, json.dumps({'type': 'assistant', 'message': {'id': 'm9', 'model': 'claude-sonnet-5-5', 'usage': {'output_tokens': 1},
                                                                    'content': [{'type': 'tool_use', 'id': 'u', 'name': 'Bash',
                                                                                 'input': {'command': 'cat /home/coder/project/StockAgent/STATE.json'}}]}}) + '\n')
            transcript(run['config'], run['dest'], 'agent-1', ['a', 'b', 'c'], meta='checker')
            run['sessions'].append({'step': step, 'end': 'stop'})
            return 'DONE'
        with mock.patch.object(br, 'session', reach), mock.patch.object(br, 'make_packet'), \
                mock.patch.object(br, 'grade', return_value=(True, 0.0)):
            out = cb.run_slot(('fault', 'f', 'K', 1), repo=self.repo)
        self.assertEqual(out['excluded'], 'read outside the copy')

    def test_a_grade_that_fails_keeps_the_paid_check_and_regrade_finishes_it(self):
        out, _ = self.go('K', answer=br.Ended('api failure'))
        self.assertEqual((out['excluded'], out['caught'], out['grade_error']), (br.UNGRADED, None, 'api failure'))
        self.assertIn('REPORT: the fault', read(os.path.join(cb.REPORTS, out['report'])))
        self.assertEqual(cb.undone(cb.rp.load(cb.RESULTS)).count(('fault', 'f', 'K', 1)), 0)      # not run again
        with mock.patch.object(br, 'grade', return_value=(True, 0.02)):
            self.assertTrue(cb.regrade())
        done = cb.counted(cb.rp.load(cb.RESULTS))
        self.assertTrue(done[('fault', 'f', 'K', 1)]['caught'])

    def test_the_rules_of_the_copy_reach_the_prompt_once(self):
        self.go('K')
        self.assertNotIn('Rules for this copy', self.agents[0][3])      # br.session adds them itself

    def test_the_agents_reach_the_started_session_through_the_real_session_function(self):
        seen = {}
        done = mock.Mock(returncode=0, stderr='')
        real = br.build_script

        def script(*a, **kw):
            seen['agents'] = (a[-1] if len(a) > 10 else kw.get('agents'))
            return real(*a, **kw)
        for arm, wanted in (('K', True), ('T', False)):
            seen.clear()
            with mock.patch.object(br.rp, 'tmux', return_value=done), mock.patch.object(br.rp, 'watch', return_value='stop'), \
                    mock.patch.object(br.rp, 'transcript_of', return_value=None), mock.patch.object(br, 'build_script', script), \
                    mock.patch.object(br, 'make_packet'), mock.patch.object(br, 'grade', return_value=(True, 0.0)), \
                    mock.patch.object(br.time, 'sleep'):
                cb.run_slot(('fault', 'f', arm, 1), repo=self.repo)        # ends 'no usable transcript': the start is what is read
            self.assertEqual(bool(seen.get('agents')), wanted, arm)

    def test_a_check_that_ran_out_of_time_counts_as_it_stands(self):
        out, grade = self.go('K', raises=br.TooLong(), finished=None)
        self.assertEqual((out['excluded'], out['too_long'], out['caught']), (None, True, True), out.get('error'))
        grade.assert_called_once()

    def test_a_failed_packet_is_written_on_the_row(self):
        def failing(run):
            run['packet_failed'] = True
        with self.session_for(), mock.patch.object(br, 'make_packet', failing), mock.patch.object(br, 'grade', return_value=(True, 0.0)):
            out = cb.run_slot(('fault', 'f', 'K', 1), repo=self.repo)
        self.assertTrue(out['packet_failed'])

    def test_the_wrong_check_the_wrong_model_and_a_stopped_check_are_not_counted(self):
        for how, why in (({'subagent': 'general-purpose'}, 'wrong check'), ({'model': 'claude-sonnet-5-5'}, 'check not on Opus'),
                         ({'finished': None}, 'check stopped before it finished')):
            out, grade = self.go('K', **how)
            self.assertEqual(out['excluded'], why)
            grade.assert_not_called()

    def test_a_limit_inside_the_check_uses_no_try(self):
        out, _ = self.go('K', ended="You've hit your 5-hour limit")
        self.assertEqual(out['excluded'], 'usage limit')
        self.assertEqual(cb.attempts(('fault', 'f', 'K', 1), cb.rp.load(cb.RESULTS)), 0)

    def test_a_session_with_too_few_calls_is_not_counted(self):
        out, _ = self.go('K', calls=1, texts=['one'])
        self.assertEqual(out['excluded'], 'no usable transcript')

    def test_the_report_the_grader_reads_is_cut_at_its_limit(self):
        with mock.patch.object(cb, 'REPORT_MAX', 40):
            _, grade = self.go('K')
        (fault, report), _ = grade.call_args
        self.assertEqual(len(report), 40)

    def test_next_stops_after_any_run_that_did_not_count_so_a_systematic_fault_costs_one_run(self):
        calls = []

        def fake(slot, **kw):
            calls.append(slot)
            return {'slot': list(slot), 'attempt': 1, 'excluded': 'check not at xhigh'}
        with mock.patch.object(cb, 'run_slot', fake), mock.patch.object(cb, 'regrade', return_value=True), \
                mock.patch.object(cb.rp, 'load', return_value=[]):
            self.assertEqual(cb.main(['x', 'next', '--max', '5']), 0)
        self.assertEqual(len(calls), 1)

    def test_the_run_command_refuses_a_slot_that_is_done(self):
        put(cb.RESULTS, json.dumps(row('f', 'K')) + '\n')
        with mock.patch.object(cb, 'run_slot', return_value={}) as run:
            self.assertEqual(cb.main(['x', 'run', 'f', 'K', '1']), 2)
            run.assert_not_called()
            cb.main(['x', 'run', 'f', 'K', '1', '--trial'])
            run.assert_called_once()
            self.assertIs(run.call_args.kwargs['trial'], True)

    def test_a_trial_is_kept_apart_and_counts_for_nothing_but_the_money(self):
        out, _ = self.go('K', trial=True)
        self.assertTrue(out['trial'])
        self.assertFalse(os.path.exists(cb.RESULTS))
        self.assertEqual(cb.counted(cb.rp.load(cb.TRIALS)), {})
        self.assertGreater(cb.spent(*cb.all_rows()), 0)

    def test_nothing_starts_once_the_budget_is_spent_a_trial_included(self):
        put(cb.TRIALS, json.dumps(row('f', 'T', usd=cb.BUDGET_USD - 1, trial=True)) + '\n')   # a trial's money counts too
        for trial in (False, True):
            with self.session_for(), self.assertRaisesRegex(RuntimeError, 'budget'):
                cb.run_slot(('fault', 'f', 'K', 1), trial=trial, repo=self.repo)
        self.assertEqual(self.agents, [])

    def test_a_regraded_run_is_paid_for_once(self):
        out, _ = self.go('K', answer=br.Ended('api failure'))
        before = cb.spent(*cb.all_rows())
        with mock.patch.object(br, 'grade', return_value=(True, 0.5)):
            cb.regrade()
        self.assertEqual(cb.spent(*cb.all_rows()), round(before + 0.5, 2))

    def test_a_run_outside_the_plan_is_refused(self):
        for slot in (('build', 'T-1', 'T', 1), ('fault', 'f', 'A', 1), ('fault', 'f', 'T', 4)):
            with self.assertRaises(ValueError, msg=slot):
                cb.run_slot(slot, repo=self.repo)


if __name__ == '__main__':
    unittest.main()
