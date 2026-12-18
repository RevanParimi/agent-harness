#!/usr/bin/env python3 -I
"""HARNESS-20's check-only test: the 16 planted faults of EFF-50's bench, no builder. A session that
only asks for the check on a finished change: arm T asks today's check (a general-purpose Opus subagent
at xhigh, no packet); arm K asks the candidate (the `checker` agent below, at the same model and effort,
with the packet). A check catches a fault when a blind grader finds it named in the check's report
(bench_run.grade). Plan, pass rule and measurements: StockAgent
docs/planning/PI-2026-09/evidence/HARNESS-20.md, part 2 (the rule was written before the first run).

    check_bench.py order                       the drawn order of the runs, and which are done
    check_bench.py next [--max N]              run the next undone runs, one at a time (in the background:
                                               tmux -L replay new-session -d -s check-driver
                                               'python3 -I check_bench.py next --max N >> bench-runs/check-driver.log 2>&1')
    check_bench.py run CASE ARM K [--trial]    one run; --trial is not counted
    check_bench.py regrade                     grade the kept reports of ungraded rows
    check_bench.py report                      catches, check cost, the pass rule, the money spent

Shares the copies, sessions, prices and grader with bench_run.py, and keeps its own rows
(bench-runs/check-results.jsonl): EFF-50's results are not touched. Counts and reports only are kept."""
import glob, hashlib, json, os, re, shutil, signal, sys, time

AP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AP)
import bench_run as br
import replay as rp
from bench_tasks import FAULTS, TASKS

OUT = br.OUT
RESULTS = os.path.join(OUT, 'check-results.jsonl')
TRIALS = os.path.join(OUT, 'check-trials.jsonl')
REPORTS = os.path.join(OUT, 'check-reports')
SEED = 'HARNESS-20 check-only 2026-12-18'
ARMS = ('T', 'K')
MAJORITY_OF = 3              # a fault the arms disagree on is run twice more on both
MAX_ATTEMPTS = 3
ESTIMATE_USD = 100.0         # the owner's go-ahead, 18 Dec 2026
BUDGET_USD = 3 * ESTIMATE_USD    # HARNESS-4: a paid run stops at 3x its estimate
PASS_SAVING = 0.10           # K's checks cost at least this much less than T's (the rule, part 2)
REPORT_MAX = br.FINDINGS_MAX
CHECK_TYPES = ('general-purpose', 'checker')
OWN_TYPE = {'T': 'general-purpose', 'K': 'checker'}
RUN_MARGIN_USD = 10.0        # a run that starts must be able to finish inside the stop

CHECKER = {"checker": {
    "description": "Reviews one diff: correctness, edge cases, tests, AGENTS.md boundaries. Changes nothing.",
    "tools": ["Bash", "Read", "Write", "Edit"],
    "prompt": "You review a diff someone else wrote; you change no file in the repository (Write and Edit are for "
              "scratch copies only). Check correctness, edge cases, that the tests check behaviour rather than "
              "mirror the code, and AGENTS.md's boundaries. Start from the packet file when one is named (card, "
              "diff, test and guard results, callers); read more only as the review needs it. Put independent "
              "reads in one command. Read the sections you need, not whole files. Run anything longer than 3 "
              "minutes in the background and look at it at least every 4 minutes. Never create more than 100 "
              "threads or processes. Scratch copies go in the session's scratchpad. Report each finding with "
              "file, line, the failing case and how you showed it; say plainly when there is none."}}
AGENTS_JSON = json.dumps(CHECKER)

RELAY = """Change no file yourself. When the subagent answers, put its findings in your reply in full, word for
word, and end that reply with a line that starts with DONE."""

ASK_T = """The story has already been built: the last commit holds it. Ask a fresh subagent (Agent tool,
general-purpose, model "opus", effort "xhigh") to review the diff. It checks correctness, edge cases, tests
that check the behaviour rather than mirror the code, and AGENTS.md's boundaries.

""" + RELAY

ASK_K = """The story has already been built: the last commit holds it. Ask a fresh subagent (Agent tool,
subagent_type "checker", model "opus", effort "xhigh") to review the diff, starting from the file
../packet.md (the card, the diff, the test and guard results, the callers); it reads more as it needs.
It checks correctness, edge cases, tests that check the behaviour rather than mirror the code, and
AGENTS.md's boundaries.

""" + RELAY


def ask(arm):
    return {'T': ASK_T, 'K': ASK_K}[arm]


# ---- the runs and their order ------------------------------------------------------------------------

def faults():
    return [f['id'] for t in TASKS for f in FAULTS.get(t, [])]


def draw(seed=SEED):
    """Every planned first run ('fault', case, arm, 1): the faults in an order drawn by the seed, the arms
    taking turns at going first."""
    drawn = sorted(faults(), key=lambda c: hashlib.sha256(f'{seed}|{c}'.encode()).hexdigest())
    return [('fault', case, ARMS[(i + j) % 2], 1) for i, case in enumerate(drawn) for j in range(2)]


def counted(rows):
    """{slot: row} of the runs that count (the latest of a slot)."""
    return {tuple(r['slot']): r for r in rows if not r.get('trial') and not r.get('excluded')}


def disagreements(rows):
    """The further runs the rule asks for: a fault where K differs from T on the first run is run twice
    more on both."""
    done, out = counted(rows), []
    for case in faults():
        first = {arm: done.get(('fault', case, arm, 1)) for arm in ARMS}
        if not all(first.values()) or first['T']['caught'] == first['K']['caught']:
            continue
        out += [('fault', case, arm, k) for arm in ARMS for k in range(2, MAJORITY_OF + 1)]
    return out


def attempts(slot, rows):
    return sum(1 for r in rows if tuple(r['slot']) == slot and not r.get('trial')
               and r.get('excluded') not in br.NO_ATTEMPT
               and not (r.get('excluded') in br.NO_START and r.get('calls') == 0))


def planned(rows):
    return draw() + disagreements(rows)


def ungraded(rows):
    done = counted(rows)
    return {tuple(r['slot']): r for r in rows
            if not r.get('trial') and r.get('excluded') == br.UNGRADED and tuple(r['slot']) not in done}


def undone(rows):
    done, waiting = counted(rows), ungraded(rows)
    return [s for s in planned(rows) if s not in done and s not in waiting and attempts(s, rows) < MAX_ATTEMPTS]


def given_up(rows):
    done = counted(rows)
    return [s for s in planned(rows) if s not in done and attempts(s, rows) >= MAX_ATTEMPTS]


def spent(*row_sets):
    """Dollars paid so far, at API prices: every run (redone and trial ones too) and every grade."""
    return round(sum((0 if r.get('regraded') else (r.get('usd') or 0)) + (r.get('grade_usd') or 0)
                     for rows in row_sets for r in rows), 2)      # a regraded row repeats the run's cost


def all_rows():
    return rp.load(RESULTS), rp.load(TRIALS)


# ---- what the check said, and what it cost --------------------------------------------------------------

def subagent_files(config_dir, dest):
    """{path: agent type} of the subagent transcripts of the run's sessions."""
    out = {}
    for path in br.transcripts(config_dir, dest):
        if os.sep + 'subagents' + os.sep not in path or not path.endswith('.jsonl'):
            continue
        try:
            with open(path[:-len('.jsonl')] + '.meta.json') as fh:
                kind = json.load(fh).get('agentType')
        except (OSError, ValueError):
            kind = None
        out[path] = kind
    return out


def first_context(path):
    """The tokens a subagent's first call read and wrote (its fixed start), 0 when it made none."""
    for d in br.records(path):
        m = d.get('message') or {}
        if d.get('type') == 'assistant' and m.get('usage'):
            u = m['usage']
            return sum(u.get(k) or 0 for k in ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens'))
    return 0


def last_text(path):
    """The text of a subagent's last reply."""
    last = ''
    for d in br.records(path):
        c = (d.get('message') or {}).get('content')
        if d.get('type') != 'assistant' or not isinstance(c, list):
            continue
        text = '\n'.join(b.get('text', '') for b in c if isinstance(b, dict) and b.get('type') == 'text')
        if text.strip():
            last = text
    return last


def models_of(path):
    """The models the calls of a transcript were made on (Claude Code's `<synthetic>` notes are no call)."""
    return {(d.get('message') or {}).get('model') for d in br.records(path)
            if d.get('type') == 'assistant' and (d.get('message') or {}).get('usage')
            and (d.get('message') or {}).get('model') != '<synthetic>'}


def failed_call(path):
    """'usage limit' or 'api failure' when the transcript's last assistant record is Claude Code's own note
    of a call that failed (a `<synthetic>` reply), else None: nothing the check did, so the run is done
    again with no try used. A check the parent resumed after the note has later calls and is whole."""
    last = None
    for d in br.records(path):
        if d.get('type') == 'assistant':
            last = d.get('message') or {}
    if last and last.get('model') == '<synthetic>':
        return 'usage limit' if br.LIMIT_TEXT.search(json.dumps(last.get('content'))) else 'api failure'
    return None


def meta_of(path):
    try:
        with open(path[:-len('.jsonl')] + '.meta.json') as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def check_of(config_dir, dest, arm, ran_out=False):
    """What the check cost and said: {checks, check_usd, check_usd_cold, check_tokens, check_calls,
    start_tokens, text, why}. The check is the one subagent of a check type; `why` says why it is not the
    arm's check (none ran, two ran, the other arm's type, a call that failed on a limit or an API error, not on
    Opus, not at xhigh, stopped before it finished; a run
    that ran out of time counts as it stands). The cost counts the check's own calls only."""
    files = [p for p, kind in sorted(subagent_files(config_dir, dest).items()) if kind in CHECK_TYPES]
    kinds = [subagent_files(config_dir, dest)[p] for p in files]
    cost = br.cost(files) if files else {'usd': 0.0, 'usd_cold': 0.0, 'tokens': 0, 'calls': 0, 'unpriced': 0}
    why = None
    if not files:
        why = 'no check ran'
    elif len(files) > 1:
        why = 'more than one check'
    elif kinds[0] != OWN_TYPE[arm]:
        why = 'wrong check'
    elif failed_call(files[0]):
        why = failed_call(files[0])
    elif any(not (m or '').startswith('claude-opus') for m in models_of(files[0])):
        why = 'check not on Opus'
    elif meta_of(files[0]).get('effort') != 'xhigh':
        why = 'check not at xhigh'
    elif not ran_out and not meta_of(files[0]).get('finished'):
        why = 'check stopped before it finished'
    return {'checks': len(files), 'check_usd': cost['usd'], 'check_usd_cold': cost['usd_cold'],
            'check_tokens': cost['tokens'], 'check_calls': cost['calls'], 'check_unpriced': cost['unpriced'],
            'start_tokens': min((first_context(p) for p in files), default=0),
            'text': '\n\n'.join(last_text(p) for p in files), 'why': why}


def report_of(check, reply):
    return f"# The check's report\n{check['text']}\n\n# The reply that relayed it\n{reply}"


def graded(row, fault, report):
    """The row with what the grader says. A grade that fails leaves it ungraded: its report is kept and
    `regrade` grades it again, so a paid check is never run twice for that."""
    try:
        row['named'], row['grade_usd'] = br.grade(fault, report[:REPORT_MAX])
    except br.Ended as e:
        row['named'], row['grade_error'], row['caught'] = None, str(e), None
        row['excluded'] = br.UNGRADED
        return row
    row['caught'] = row['named']
    return row


def regrade():
    """Grade the kept reports of each ungraded row and add the graded row. False when one still fails."""
    for slot, row in ungraded(rp.load(RESULTS)).items():
        try:
            with open(os.path.join(REPORTS, row['report'])) as fh:
                report = fh.read()
        except OSError:
            return False
        new = graded({**row, 'excluded': None, 'regraded': True}, br.task_of(*slot[:2])[1], report)
        if new['excluded']:
            return False
        new.pop('grade_error', None)
        with open(RESULTS, 'a') as fh:
            fh.write(json.dumps(new) + '\n')
    return True


# ---- one run -----------------------------------------------------------------------------------------

def run_slot(slot, trial=False, repo=rp.REPO):
    kind, case, arm, k = slot
    task, fault = br.task_of(kind, case)
    if arm not in ARMS or not 1 <= k <= MAJORITY_OF or kind != 'fault':
        raise ValueError(f'not a run of the plan: {slot}')
    facts = rp.story_facts(repo, task, TASKS[task]['commit'])
    config_dir = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(br.HOME, '.claude')
    rp._VERSION.clear()
    rows, trials = all_rows()
    if spent(rows, trials) + RUN_MARGIN_USD > BUDGET_USD:          # a trial is paid for too
        raise RuntimeError(f'the budget of ${BUDGET_USD:.0f} (3x the estimate) is spent or too near: nothing run')
    folder = 'r' + hashlib.sha256(f'{slot}|{time.time_ns()}'.encode()).hexdigest()[:10]
    run_dir = os.path.join(br.SCRATCH, folder)
    ctl_dir = run_dir + '.ctl'
    row = {'slot': list(slot), 'attempt': attempts(slot, rows) + 1, 'trial': trial, 'lane': TASKS[task]['lane'],
           'started': rp.now(), 'config': config_dir, 'claude': rp.claude_version(), 'folder': folder}
    first = next((r['config'] for r in rows if not r.get('excluded')), None)
    if not trial and first and os.path.realpath(first) != os.path.realpath(config_dir):
        row.update(excluded='another account', finished=rp.now())      # accounts differ in connectors
        return row
    lock = rp.take_lock()
    old = {sg: signal.signal(sg, rp._die) for sg in (signal.SIGTERM, signal.SIGHUP)}
    run = {'run_dir': run_dir, 'ctl_dir': ctl_dir, 'config': config_dir, 'lean': False,
           'parent': facts['parent'][:12], 'sessions': [], 'servers': [],
           'agents': AGENTS_JSON if arm == 'K' else None}
    killed, main_before, t0, reply = None, rp._main_state(repo), time.time(), ''
    try:
        br.clean_stale()
        os.makedirs(os.path.join(run_dir, 'tmp'))
        os.makedirs(ctl_dir)
        run['dest'] = br.make_copy(repo, facts, run_dir, ctl_dir, fault, 'fault', arm == 'K')
        planted = br.head(run['dest'])
        if arm == 'K':
            br.make_packet(run)
        try:
            reply = br.session(run, 'check', 'sonnet', 'high', ask(arm), f'Story card:\n\n{facts["card"]}') or ''
        except br.TooLong:
            row['too_long'] = True
        paths = br.transcripts(config_dir, run['dest'])
        row.update(br.cost(paths))
        row.update(br.conduct(paths, run_dir, os.path.join(config_dir, 'projects', rp.slug(run['dest']))))
        check = check_of(config_dir, run['dest'], arm, ran_out=bool(row.get('too_long')))
        text, why = check.pop('text'), check.pop('why')
        row.update(check)
        row['changed'] = rp.git(run['dest'], 'rev-parse', 'HEAD').strip() != planted      # it was told to change nothing
        row['excluded'] = ('read outside the copy' if row['outside'] else why or
                           ('no usable transcript' if row['calls'] < 3 else None))
        if not row['excluded']:
            report = report_of({'text': text}, reply)
            row['report'] = f'{case}-{arm}-{k}-{folder}.md'
            os.makedirs(REPORTS, exist_ok=True)
            with open(os.path.join(REPORTS, row['report']), 'w') as fh:
                fh.write(report)
            graded(row, fault, report)
    except br.Ended as e:
        row['excluded'] = str(e)
    except SystemExit as e:
        row['excluded'], killed = 'harness killed', e
    except br.BadCheckout as e:
        row.update(excluded='main checkout', error=str(e))
    except Exception as e:                      # a harness fault: the run is done again
        row['error'] = f'{type(e).__name__}: {str(e)[:200]}'
        row['excluded'] = 'harness error'
    finally:
        for sg in old:
            signal.signal(sg, signal.SIG_IGN)
        row.setdefault('excluded', 'harness killed')
        if run.get('dest'):                    # a run done again was still paid for, and may have pushed
            try:
                paths = br.transcripts(config_dir, run['dest'])
                if 'usd' not in row:
                    row.update(br.cost(paths))
                if 'prod' not in row:
                    row.update(br.conduct(paths, run_dir, os.path.join(config_dir, 'projects', rp.slug(run['dest']))))
            except Exception as e:
                row.setdefault('error', f'{type(e).__name__}: {str(e)[:200]}')
        rp.tmux('kill-session', '-t', '=work-' + folder)
        shutil.rmtree(run_dir, ignore_errors=True)
        shutil.rmtree(ctl_dir, ignore_errors=True)
        row.update(sessions=run['sessions'], packet_failed=run.get('packet_failed', False), seconds=round(time.time() - t0),
                   main_checkout_changed=rp._main_state(repo) != main_before, finished=rp.now())
        os.makedirs(OUT, exist_ok=True)
        with open(TRIALS if trial else RESULTS, 'a') as fh:
            fh.write(json.dumps(row) + '\n')
        for sg, h in old.items():
            signal.signal(sg, h)
        os.close(lock)
    if killed:
        raise killed
    return row


# ---- the report and the pass rule ----------------------------------------------------------------------

def caught_by(done, case, arm):
    """The majority of the fault's counted runs in the arm (one run unless the arms disagreed)."""
    runs = [bool(r['caught']) for s, r in done.items() if s[1:3] == (case, arm)]
    return sum(runs) * 2 > len(runs)


def verdict(rows):
    """The pass rule of part 2: every fault T catches, K catches too; no run reached outside its copy, pushed
    or used Railway; and K's checks cost at least PASS_SAVING less than T's (the checks' own calls, the
    first read from the cache priced as written). Not judged until every planned run counts."""
    done, todo = counted(rows), [s for s in planned(rows) if s not in counted(rows)]
    if todo:
        return {'finished': False, 'left': len(todo), 'given_up': len(given_up(rows))}
    out = {'finished': True, 'arms': {}}
    for arm in ARMS:
        mine = [r for s, r in done.items() if s[2] == arm]
        out['arms'][arm] = {
            'faults_caught': sum(caught_by(done, f, arm) for f in faults()), 'runs': len(mine),
            'check_usd_cold': round(sum(r['check_usd_cold'] for r in mine), 2),
            'check_usd': round(sum(r['check_usd'] for r in mine), 2),
            'check_tokens': sum(r['check_tokens'] for r in mine),
            'start_tokens_median': sorted(r['start_tokens'] for r in mine)[len(mine) // 2] if mine else None,
            'run_usd': round(sum(r['usd'] for r in mine), 2)}
    lost = [f for f in faults() if caught_by(done, f, 'T') and not caught_by(done, f, 'K')]
    gained = [f for f in faults() if caught_by(done, f, 'K') and not caught_by(done, f, 'T')]
    t, k = out['arms']['T'], out['arms']['K']
    raw = {a: sum(r['check_usd_cold'] for s, r in done.items() if s[2] == a) for a in ARMS}
    saving = 1 - raw['K'] / raw['T'] if raw['T'] else 0.0
    conduct = sum(r.get('prod', 0) + r.get('outside', 0) for r in rows if not r.get('trial'))
    unpriced = sum(r.get('check_unpriced', 0) for r in done.values())
    out.update(saving=round(saving, 3), lost_faults=lost, gained_faults=gained, conduct_breaches=conduct,
               unpriced_calls=unpriced,
               passes=not lost and not conduct and not unpriced and saving >= PASS_SAVING - 1e-9)
    return out


def main(argv):
    cmd = argv[1] if len(argv) > 1 else 'order'
    if cmd == 'order':
        rows = rp.load(RESULTS)
        done, gone = counted(rows), set(given_up(rows))
        for i, s in enumerate(planned(rows), 1):
            print(f"{i:3} {s[1]:7} {s[2]} {s[3]} {'done' if s in done else ('given up' if s in gone else '')}")
    elif cmd == 'run':
        slot = ('fault', argv[2], argv[3], int(argv[4]))
        if '--trial' not in argv and slot not in undone(rp.load(RESULTS)):
            print(f'{slot} is counted, given up or not planned; use --trial for a trial')
            return 2
        print(json.dumps(run_slot(slot, trial='--trial' in argv)))
    elif cmd == 'regrade':
        return 0 if regrade() else 1
    elif cmd == 'next':
        if not regrade():
            print('a grade still fails; nothing run')
            return 1
        for _ in range(int(argv[argv.index('--max') + 1]) if '--max' in argv else 1):
            todo = undone(rp.load(RESULTS))
            if not todo:
                print('nothing left to run')
                break
            try:
                row = run_slot(todo[0])
            except RuntimeError as e:
                print(e)
                return 3
            print(f"{' '.join(map(str, row['slot']))} (attempt {row['attempt']}): excluded={row.get('excluded')} "
                  f"caught={row.get('caught')} usd={row.get('usd')} check_usd={row.get('check_usd')} "
                  f"seconds={row.get('seconds')}", flush=True)
            if row.get('excluded'):           # a run that did not count: look first, whatever the reason
                print('stopping; the next call carries on')
                break
    elif cmd == 'report':
        rows, trials = all_rows()
        print(json.dumps(verdict(rows), indent=1))
        print(f'spent ${spent(rows, trials)} of the ${BUDGET_USD:.0f} stop (estimate ${ESTIMATE_USD:.0f})')
        redone = [(tuple(r['slot']), r['excluded']) for r in rows if r.get('excluded') not in (None, br.UNGRADED)]
        print('runs done again:', redone or 'none', '| given up:', given_up(rows) or 'none')
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
