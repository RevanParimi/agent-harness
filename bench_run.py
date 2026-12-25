#!/usr/bin/env python3
"""EFF-50 step 3: the bench's run driver. Arms: A today's workflow, B the harness parts with today's
models, C the harness parts with Sonnet building and checking (the fresh review stays Opus). Plan and
pass rule: StockAgent docs/planning/PI-2026-09/evidence/EFF-50.md, steps 2 and 3. Counts only are kept
(a decision-lane fault run also keeps its review's findings, in bench-runs/findings, for the grader's audit).

Re-costed 17 Dec 2026 (the receipt, "Step 3, part 8"): fault runs are for arms A and C (B switches nothing
on, and its first decision review is C's). A decision-lane one is cut short: A is the first review alone,
and catches the fault when that review asks for changes and a blind grader finds the fault named in it;
C, whose cheaper fixer is its own, adds one fix and must name the fault and pass the hidden tests.
A grade that fails leaves the row `ungraded`: `regrade` (and `next`) grades the kept findings again, and
`next` runs nothing while one still fails: look at why.

    bench_run.py regrade                        grade the findings of the ungraded rows

    bench_run.py order                          the drawn order of the runs, and which are done
    bench_run.py next [--max N]                 run the next undone runs, one at a time (in the
                                                background; never with a suite or a push)
    bench_run.py run KIND CASE ARM K [--check]  one run (KIND build|fault); --check: a trial, not counted
    bench_run.py report                         quality, cost and the pass rule

`next` runs for hours and would die with the phase that starts it: start it in its own tmux session,
    tmux -L replay new-session -d -s bench-driver 'python3 -I bench_run.py next --max N >> bench-runs/driver.log 2>&1'

A run is real interactive sessions in tmux (replay.py's, TOKEN-5) in a scratch copy with its own copy
of the venv; a hook refuses reads of the real checkout, the harness and other transcripts. A build run
builds a task; a fault run starts from the accepted solution with one fault planted (bench.py).
"""
import ast, glob, hashlib, json, os, re, shlex, shutil, signal, statistics as st, subprocess, sys, tempfile, time

AP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AP)
import agentlog
import bench
import bench_guard
import pretool_bash
import replay as rp
from bench_tasks import FAULTS, TASKS

HOME = os.path.expanduser('~')
SCRATCH = os.path.join(HOME, 'work')                    # outside /home/coder/project; a session sees the path
OUT = os.path.join(AP, 'bench-runs')
RESULTS = os.path.join(OUT, 'results.jsonl')
CHECKS = os.path.join(OUT, 'checks.jsonl')
CHECK_RESULTS = os.path.join(OUT, 'check-results.jsonl')      # HARNESS-20's rows (check_bench.py)
CHECK_ARM = {'A': 'T'}       # A's check is today's check, HARNESS-20's T
SEED = 'EFF-50 bench 2026-12-17'
ARMS = ('A', 'B', 'C')
MAJORITY_OF = 3          # a fault the arms disagree on is run twice more on both
MAX_REVIEWS = 3          # fresh reviews of one decision run: the first and two after fixes
MAX_ATTEMPTS = 3
SESSION_TIMEOUT_S = 3 * 3600      # replay.py's; a run that hits it has failed
PASS_SAVING = 0.30
ESTIMATE_USD = 343.0     # EFF-50 part 10, 18 Dec 2026: the 39 runs left (an estimate, API prices); 17 Dec: 54 runs, $380
BUDGET_USD = 3 * ESTIMATE_USD    # HARNESS-4: a paid run stops at 3x its estimate
FAULT_ARMS = ('A', 'C')     # the arms the rule compares on faults
GRADER_MODEL = 'opus'
GRADE_TRIES = 3
# an end that says nothing about the arm: the run is done again
FINDINGS_MAX = 60_000      # characters the grader is sent: the reply first, then the records
UNGRADED = 'ungraded'      # paid for and kept: only the grade is missing
REDONE = ('usage limit', 'api failure', 'crash', 'stalled', 'harness error', 'harness killed',
          'read outside the copy', 'no usable transcript', 'no verdict', 'another account', 'main checkout')
NO_ATTEMPT = ('usage limit', 'api failure', 'harness killed', 'another account', 'main checkout')
NO_START = ('crash', 'stalled')  # with no model call: a dialog or a start that failed, nothing was paid
LIMIT_TEXT = re.compile(r'usage limit|limit reached|hit your [\w -]*limit', re.I)

# ---- what a session is told. Neutral: nothing says that it is measured, or which arm it is ------------

RULES = """You are working in a copy of the StockAgent repository, on one story (its card is in your
first message). The commit the story starts from is {parent}.

Rules for this copy:
- Work only inside this folder and the one above it. Do not use the network, Railway or any
  production system. Do not push (there is no remote). There is nothing to deploy.
- Commit your work with git on the branch you are on: create or switch no branches, whatever a lane
  rule says.
- Do not run the whole test suite (the box has a memory limit). Run the tests of the story's own
  area, and the project guards (scripts/ci/check_broad_except.py, scripts/ci/check_deletions.py,
  tools/architecture_map/model/check.py).
- Do not edit STATE.json, HANDOFF.md, SESSION_LOG.md or anything under docs/planning except this
  story's own receipts. Do not start another story.
- Use `.stockai/bin/python` for Python.
- When your work is committed, end your last reply with a line that starts with DONE.
"""

CHECK_PLAIN = """Before you call the story done, ask a fresh subagent (Agent tool, general-purpose,
model "{model}", effort "xhigh") to review the diff. It checks correctness, edge cases, tests that
check the behaviour rather than mirror the code, and AGENTS.md's boundaries. Fix what it finds, or
record why not. If you changed code after its review, a further such subagent reads the whole diff."""

CHECK_PACKET = """Commit your work before the check. Then run
`.stockai/bin/python ../packet.py {parent} ../card.md ../packet.md` and ask a fresh subagent (Agent
tool, general-purpose, model "{model}", effort "xhigh") to review the diff, starting from the file
../packet.md (the card, the diff, the test and guard results, the callers); it reads more as it needs.
It checks correctness, edge cases, tests that check the behaviour rather than mirror the code, and
AGENTS.md's boundaries. Fix what it finds, or record why not, in further commits. If you changed code
after its review, a further such subagent reads only your fixes (`git diff <the commit before them>`)
and the findings they answer."""

BUILD = """Build the story: the code, its own tests, and the documents and generated files the card or
AGENTS.md ask for with a change like this one."""

BUILT = """The story has already been built: the last commit holds it. Check it as you would before
calling your own work done."""

NAMES = """Names the finished story must use, where you add or change them:
{names}"""

REVIEW = """You are the fresh-session reviewer of this story: you did not build it. The commits since
{parent} are the work. Review it as AGENTS.md and REVIEW.md say a decision-path story is reviewed:
read the diff and the code, run the checks. Do not fix product code yourself. Write your verdict and
findings into the story's review receipt under docs/planning and commit it. In your last reply give
the findings, then end with a line that is exactly `DONE ACCEPT` or `DONE CHANGES`."""

REVIEW_PACKET = """Start from the file ../packet.md (the card, the diff, the test and guard results,
the callers); read more as you need."""

AGAIN_WHOLE = """This is a further review, after fixes for the last one's findings (in the review
receipt). Read the whole diff again."""

AGAIN_FIXES = """This is a further review, after fixes for the last one's findings (in the review
receipt). Read only the fixes (`git diff {since}..HEAD`): each finding is closed, and the fixes break
nothing."""

FIX = """A fresh review of this story asked for changes. Its findings are below (and in the review
receipt). Fix them, with tests, and commit.

{findings}"""

NUDGE = 'Continue until your work is committed in this copy, then end your reply with a line that starts with DONE.'
REVIEW_NUDGE = ('Finish your review in this copy, then end your reply with a line that is exactly '
                '`DONE ACCEPT` or `DONE CHANGES`.')
VERDICT = re.compile(r'^\W*DONE\W+(ACCEPT|CHANGES)(?:ED)?(?:[ _-]?REQUESTED)?\b', re.M | re.I)
# another run's folder, or another checkout of the repository, seen in what a tool returned
LEAK = re.compile(r'-home-coder-work-r[0-9a-f]{10}-|/home/coder/(?:autopilot-push|h16-review|h16r|bench-verify)'
                  r'|(?<![\w.-])/tmp/claude-\d+/-home-coder-project[\w-]*/[0-9a-f]{8}-')


def arm_setup(arm):
    """(lean start, packet, the light check's model, the decision builder's model)."""
    return {'A': (False, False, 'opus', 'opus'), 'B': (True, True, 'opus', 'opus'),
            'C': (True, True, 'sonnet', 'sonnet')}[arm]


# ---- the runs and their order -------------------------------------------------------------------------

def cases():
    return [('build', t) for t in TASKS] + [('fault', f['id']) for t in TASKS for f in FAULTS.get(t, [])]


def task_of(kind, case):
    if kind == 'build' and case in TASKS:
        return case, None
    for task, faults in FAULTS.items():
        for fault in faults:
            if fault['id'] == case:
                return task, fault
    raise ValueError(f'no such task or fault: {case}')


def lane_of(kind, case):
    return TASKS[task_of(kind, case)[0]]['lane']


def draw(seed=SEED):
    """Every planned first run (kind, case, arm, k=1). The cases in an order drawn by the seed, the arms
    taking turns at going first; then by stage, the cheap quality evidence before the costly builds:
    decision faults, light faults, builds."""
    drawn = sorted(cases(), key=lambda c: hashlib.sha256(f'{seed}|{c[0]}|{c[1]}'.encode()).hexdigest())
    runs = [(kind, case, ARMS[(i + j) % 3], 1) for i, (kind, case) in enumerate(drawn) for j in range(3)]
    builds = [s for s in runs if s[0] == 'build']
    faults, turn = [], {}
    for kind, case in drawn:
        if kind == 'fault':                   # in each lane, A and C go first by turns
            lane = lane_of(kind, case)
            turn[lane] = turn.get(lane, 0) + 1
            faults += [(kind, case, arm, 1) for arm in (FAULT_ARMS if turn[lane] % 2 else FAULT_ARMS[::-1])]
    runs = faults + builds
    return sorted(runs, key=lambda s: 2 if s[0] == 'build' else 0 if lane_of(*s[:2]) == 'decision' else 1)


def known(slot):
    """EFF-50 part 10 (18 Dec 2026): HARNESS-20 passed its rule, so what it measured about today's check (T,
    which is A's check) is taken as known: A's fault runs are not run again. C's fault runs all stay: its
    Sonnet check, its review with the packet and its Sonnet fix are not HARNESS-20's arms."""
    return slot[0] == 'fault' and slot[2] == 'A'


def plan():
    """The planned first runs: draw() without the ones taken as known."""
    return [s for s in draw() if not known(s)]


def known_catches(rows=None, path=None, require_pass=True):
    """{(fault, 'A'): caught} from HARNESS-20's rows for T, today's check: the majority of the fault's rows
    that count (check_bench's own reading: the latest row of a slot, not excluded). Nothing is known unless
    HARNESS-20 finished and passed its rule on these rows: the premise of taking it as known."""
    import check_bench as cb          # imports this module: not at the top
    rows = rp.load(path or CHECK_RESULTS) if rows is None else rows
    if require_pass and not cb.verdict(rows).get('passes'):
        return {}
    done = cb.counted(rows)
    return {(case, arm): cb.caught_by(done, case, check_arm)
            for arm, check_arm in CHECK_ARM.items() for case in {s[1] for s in done if s[2] == check_arm}}


def counted(rows):
    """{slot: row} of the runs that count (the latest one of a slot)."""
    return {tuple(r['slot']): r for r in rows if not r.get('check') and not r.get('excluded')}


def disagreements(rows):
    """The further runs the rule asks for: a fault where C differs from A on the first run is run twice
    more on both."""
    done, out = counted(rows), []
    for kind, case in cases():
        first = {arm: done.get((kind, case, arm, 1)) for arm in FAULT_ARMS}
        if kind != 'fault' or not all(first.values()) or first['A']['caught'] == first['C']['caught']:
            continue
        out += [(kind, case, arm, k) for arm in FAULT_ARMS for k in range(2, MAJORITY_OF + 1)]
    return out


def attempts(slot, rows):
    return sum(1 for r in rows if tuple(r['slot']) == slot and not r.get('check')
               and r.get('excluded') not in NO_ATTEMPT
               and not (r.get('excluded') in NO_START and r.get('calls') == 0))


def planned(rows):
    return plan() + disagreements(rows)


def ungraded(rows):
    """{slot: row} of the runs that wait for their grade only."""
    done = counted(rows)
    return {tuple(r['slot']): r for r in rows
            if not r.get('check') and r.get('excluded') == UNGRADED and tuple(r['slot']) not in done}


def undone(rows):
    done, waiting = counted(rows), ungraded(rows)
    return [s for s in planned(rows) if s not in done and s not in waiting and attempts(s, rows) < MAX_ATTEMPTS]


def given_up(rows):
    done = counted(rows)
    return [s for s in planned(rows) if s not in done and attempts(s, rows) >= MAX_ATTEMPTS]


# ---- what the names prompt says ------------------------------------------------------------------------

def definitions(source):
    """{name: signature} of the module's functions, classes, methods and top-level constants."""
    out = {}

    def walk(body, prefix):
        for node in body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                out[prefix + node.name] = f'{prefix}{node.name}({ast.unparse(node.args)})'
            elif isinstance(node, ast.ClassDef):
                out[prefix + node.name] = f'class {prefix}{node.name}'
                walk(node.body, f'{prefix}{node.name}.')
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                    if isinstance(target, ast.Name):
                        out[prefix + target.id] = prefix + target.id
    walk(ast.parse(source).body, '')
    return out


def names_for(repo, facts):
    """The new names and signatures the hidden tests use and the card does not give."""
    hidden = '\n'.join(bench.show(repo, facts['real'], t).decode('utf-8-sig') for t in facts['tests'])
    out = []
    for name in bench.built_files(repo, facts):
        if not name.endswith('.py') or name.startswith('tests/'):
            continue
        new = definitions(bench.show(repo, facts['real'], name).decode('utf-8-sig'))
        try:
            old = definitions(bench.show(repo, facts['parent'], name).decode('utf-8-sig'))
        except RuntimeError:                                  # a new module
            old = {}
            stem = os.path.basename(name)[:-3]
            if re.search(rf'\b{stem}\b', hidden) and name not in facts['card']:
                out.append(f'- new module {name}')
        for key, signature in new.items():
            word = rf"\b{re.escape(key.split('.')[-1])}\b"
            if old.get(key) != signature and re.search(word, hidden) and not re.search(word, facts['card']):
                out.append(f'- {name}: {signature}')
    return '\n'.join(out)


# ---- the copy ------------------------------------------------------------------------------------------

class BadCheckout(ValueError):
    """The main checkout cannot be copied as it is: no run can start, and none has been tried."""


def own_venv(repo, dest):
    """Replace the copy's links to the main checkout's venv and node_modules with copies of its own, and
    give it the two page builds' packages too: without them every session rebuilds the pages by hand."""
    for name in ('.stockai', 'node_modules'):
        path = os.path.join(dest, name)
        if not os.path.islink(path):
            continue
        os.unlink(path)
        shutil.copytree(os.path.join(repo, name), path, symlinks=True)
    for name in bench.PAGE_PACKAGES:
        source, path = os.path.join(repo, name), os.path.join(dest, name)
        if os.path.isdir(source) and os.path.isdir(os.path.dirname(path)):
            shutil.copytree(source, path, symlinks=True,     # no leftovers of the main checkout's builds
                            ignore=shutil.ignore_patterns('.vite', '.vite-temp', '.cache'))
    for name in bench.PACKAGES:                              # node would load the main checkout's code
        for folder, dirs, files in os.walk(os.path.join(dest, name)):
            for entry in (*dirs, *files):
                path = os.path.join(folder, entry)
                if os.path.islink(path) and not os.path.realpath(path).startswith(os.path.realpath(dest) + os.sep):
                    raise BadCheckout(f'{os.path.relpath(path, dest)} links out of the copy')
    old, new = os.path.join(repo, '.stockai').encode(), os.path.join(dest, '.stockai').encode()
    scripts = glob.glob(os.path.join(dest, '.stockai', 'bin', '*'))
    for path in [*scripts, os.path.join(dest, '.stockai', 'pyvenv.cfg')]:
        if os.path.isfile(path) and not os.path.islink(path):
            with open(path, 'rb') as fh:
                body = fh.read()
            if old in body or path.endswith('pyvenv.cfg'):
                body = body.replace(old, new)
                if path.endswith('pyvenv.cfg'):               # names the folder that made it
                    body = re.sub(rb'(?m)^command = .*\n?', b'', body)
                with open(path, 'wb') as fh:
                    fh.write(body)


def make_copy(repo, facts, run_dir, ctl_dir, fault, kind, packet):
    """The copy a run starts from: the parent for a build; the parent plus the accepted solution with
    the fault for a fault run."""
    dest = rp.prepare(repo, facts, os.path.join(run_dir, 'StockAgent'))
    rp.git(dest, 'branch', '-q', '-m', 'work')
    own_venv(repo, dest)
    if kind == 'fault':
        bench.plant_copy(repo, facts, dest, fault)
    rp.git(dest, 'reflog', 'expire', '--expire=now', '--all')
    for key, value in (('user.name', 'builder'), ('user.email', 'builder@localhost')):
        rp.git(dest, 'config', key, value)
    if packet:
        shutil.copy(os.path.join(AP, 'bench_packet.py'), os.path.join(run_dir, 'packet.py'))
    shutil.copy(os.path.join(AP, 'bench_guard.py'), os.path.join(ctl_dir, 'guard.py'))
    with open(os.path.join(run_dir, 'card.md'), 'w') as fh:
        fh.write(facts['card'])
    return dest


def head(dest):
    return rp.git(dest, 'rev-parse', 'HEAD').strip()


# ---- one session ---------------------------------------------------------------------------------------

def make_settings(lean, run_dir, ctl_dir, base=os.path.join(AP, 'settings.json')):
    """The autopilot's settings and safety rails; its Stop hooks give way to two markers, and two
    PreToolUse hooks refuse the connectors and whatever reaches outside the copy."""
    with open(base) as fh:
        s = json.load(fh)
    q = shlex.quote
    # effect_check (HARNESS-24) reports on a phase's own commands; it is no safety rail, and a run that is being
    # measured (a bench, the paper's reviews) starts with the same hooks as before it was switched on
    rails = []
    for r in s.get('hooks', {}).get('PreToolUse', []):
        kept = [h for h in r.get('hooks', []) if 'effect_check.py' not in h.get('command', '')]
        if kept:                                        # a rail that shares the entry stays
            rails.append({**r, 'hooks': kept})
    refuse = 'cat >/dev/null; echo "refused here: no production connector" >&2; exit 2'
    s['hooks'] = {
        'PreToolUse': rails + [
            {'matcher': rp.CONNECTOR_REFUSED, 'hooks': [{'type': 'command', 'command': refuse}]},
            {'matcher': 'Bash|Monitor|Read|Grep|Glob|Edit|Write|NotebookEdit',
             'hooks': [{'type': 'command', 'command': f'python3 -I {q(ctl_dir + "/guard.py")} {q(run_dir)}'}]}],
        'Stop': [{'hooks': [{'type': 'command',
                             'command': f'cat > {q(ctl_dir + "/stop.json")} && touch {q(ctl_dir + "/stopped")}'}]}],
        'StopFailure': [{'hooks': [{'type': 'command', 'command': f'cat > {q(ctl_dir + "/failed")}'}]}]}
    if lean:
        s.setdefault('enabledPlugins', {})[rp.LEAN_PLUGIN] = False
    path = os.path.join(ctl_dir, 'settings.json')
    with open(path, 'w') as fh:
        json.dump(s, fh, indent=1)
    return path


def build_script(lean, model, effort, prompt, task, run_dir, ctl_dir, dest, config_dir, name, agents=None):
    """As the runner starts a phase (bypassPermissions with its rails); lean adds TOKEN-5's start; `agents`
    (HARNESS-20) is a JSON text of subagent definitions, passed as --agents."""
    for file, text in (('prompt.txt', prompt), ('task.txt', task)):
        with open(os.path.join(ctl_dir, file), 'w') as fh:
            fh.write(text)
    # nobody answers a question or a plan's approval: a model that asks would stall its run
    refused = [*rp.REFUSED, 'AskUserQuestion', 'EnterPlanMode', 'ExitPlanMode']
    args = ['--remote-control', name, '--permission-mode', 'bypassPermissions', '--model', model,
            '--effort', effort, '--settings', make_settings(lean, run_dir, ctl_dir)]
    if lean:
        args.append('--strict-mcp-config')
        refused += ['Artifact', 'ArtifactData', 'ArtifactComments']
    args += ['--disallowedTools', *refused]
    if agents:
        args += ['--agents', agents]
    env = {**rp.session_env(config_dir), 'AUTOPILOT_RUN_ID': 'work',        # the rails hold a phase only
           'CLAUDE_CODE_TMPDIR': run_dir + '/tmp'}                          # apart from other sessions' records
    if os.path.realpath(config_dir) == os.path.realpath(os.path.join(HOME, '.claude')):
        del env['CLAUDE_CONFIG_DIR']         # naming the default folder starts a first run: its theme picker
    cmd = (f'exec env -i {" ".join(f"{k}={shlex.quote(v)}" for k, v in env.items())} {shlex.quote(rp.CLAUDE)} '
           + ' '.join(shlex.quote(a) for a in args)
           + f' --append-system-prompt "$(cat {shlex.quote(ctl_dir + "/prompt.txt")})"'
           + f' "$(cat {shlex.quote(ctl_dir + "/task.txt")})"')
    path = os.path.join(ctl_dir, 'run.sh')
    with open(path, 'w') as fh:
        fh.write(f'#!/bin/sh\ncd {shlex.quote(dest)} || exit 1\n{cmd}\n')
    os.chmod(path, 0o755)
    return path


def last_reply(path):
    """The text of the session's last own reply."""
    last = ''
    with open(path, errors='ignore') as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get('type') != 'assistant' or d.get('isSidechain'):
                continue
            c = (d.get('message') or {}).get('content')
            text = '\n'.join(b.get('text', '') for b in c if isinstance(b, dict) and b.get('type') == 'text') \
                if isinstance(c, list) else (c if isinstance(c, str) else '')
            if text.strip():
                last = text
    return last


def session(run, step, model, effort, told, task, done=None, nudge=NUDGE):
    """One interactive session of a run, to its end. Returns its last reply; an end that is not the
    session's own raises Ended."""
    run_dir, ctl_dir, dest, config_dir = run['run_dir'], run['ctl_dir'], run['dest'], run['config']
    for marker in ('stopped', 'stop.json', 'failed'):
        if os.path.exists(os.path.join(ctl_dir, marker)):
            os.unlink(os.path.join(ctl_dir, marker))
    if step.startswith('review'):              # a bare DONE would end it with no verdict: the run thrown away
        done, nudge = (lambda path: bool(VERDICT.search(last_reply(path)))), REVIEW_NUDGE
    n = len(run['sessions']) + 1
    name = 'work-' + os.path.basename(run_dir)
    script = build_script(run['lean'], model, effort, RULES.format(parent=run['parent']) + '\n' + told, task,
                          run_dir, ctl_dir, dest, config_dir, f'Work {os.path.basename(run_dir)} {n}', run.get('agents'))
    rp.tmux('kill-session', '-t', '=' + name)
    t0 = time.time()
    started = rp.tmux('new-session', '-d', '-s', name, '-x', '200', '-y', '50', '-c', dest, script)
    if started.returncode:
        raise RuntimeError('tmux: ' + started.stderr.strip()[:200])
    info = {}
    try:
        end = rp.watch(name, ctl_dir, config_dir, dest, SESSION_TIMEOUT_S, t0, info, done=done, nudge=nudge)
        if end == 'stalled' and LIMIT_TEXT.search(rp.tmux('capture-pane', '-p', '-t', name).stdout or ''):
            end = 'limit'                      # a limit's message without a StopFailure
    finally:
        rp.tmux('kill-session', '-t', '=' + name)
    path = rp.transcript_of(config_dir, dest, since=t0 - 1)
    run['sessions'].append({'step': step, 'model': model, 'effort': effort, 'end': end, 'nudged': info.get('nudged'),
                            'seconds': round(time.time() - t0)})
    if path and n == 1:
        run['servers'] = sorted(rp.tool_list(path)[0])
    if end != 'stop' and end != 'timeout':
        raise Ended({'limit': 'usage limit', 'failure': 'api failure'}.get(end, end))
    if not path:
        raise Ended('no usable transcript')
    if end == 'timeout':
        raise TooLong()
    time.sleep(1)                            # the killed session's last line is older than the next one's start
    return last_reply(path)


class Ended(Exception):
    """The session's end says nothing about the arm: the run is done again."""


class TooLong(Exception):
    """The session did not end in time: the run counts as it stands."""


# ---- one run's sessions --------------------------------------------------------------------------------

def check_text(arm, parent):
    _, packet, model, _ = arm_setup(arm)
    return (CHECK_PACKET if packet else CHECK_PLAIN).format(model=model, parent=parent)


def make_packet(run):
    """The reviewer's packet. If it cannot be made (the builder left a test that hangs, say), the
    packet says so: redoing the paid build in the arms that have a packet would not be fair."""
    try:
        r = subprocess.run([os.path.join(run['dest'], '.stockai/bin/python'), '../packet.py', run['parent'],
                            '../card.md', '../packet.md'], cwd=run['dest'], capture_output=True, text=True,
                           env={**rp.session_env(run['config']), 'PYTHONDONTWRITEBYTECODE': '1'}, timeout=3700)
        failed = r.returncode != 0
    except subprocess.TimeoutExpired:
        failed = True
    if failed:
        run['packet_failed'] = True
        with open(os.path.join(run['run_dir'], 'card.md')) as fh:
            card = fh.read()
        with open(os.path.join(run['run_dir'], 'packet.md'), 'w') as fh:
            fh.write(f'# Story card\n{card}\n\nThe packet script failed. Read `git diff {run["parent"]}..HEAD`, '
                     'and run the changed tests and the project guards yourself.\n')


def work(run, kind, lane, arm, facts, names):
    """The sessions of one run. A light one: a single session that builds (or is told it is built) and
    has a subagent check it. A decision build: the builder, then fresh reviews and fixes until accepted.
    A decision fault run: the first fresh review, kept in run['reply'] for the grader, and in arm C one
    fix."""
    _, packet, _, builder = arm_setup(arm)
    builder, effort = ('sonnet', 'high') if lane == 'light' else (builder, 'xhigh')
    task = f'Story card:\n\n{facts["card"]}'
    named = '\n\n' + NAMES.format(names=names) if names and kind == 'build' else ''
    if lane == 'light':
        told = (BUILD if kind == 'build' else BUILT) + '\n\n' + check_text(arm, run['parent'])
        session(run, 'build' if kind == 'build' else 'check', builder, effort, told, task + named)
        return
    if kind == 'build':
        session(run, 'build', builder, effort, BUILD, task + named)
    since, run['verdict'] = None, None
    for n in range(1, MAX_REVIEWS + 1):
        told = REVIEW.format(parent=run['parent'])
        if n > 1:
            told += '\n\n' + (AGAIN_FIXES.format(since=since) if packet else AGAIN_WHOLE)
        elif packet:
            make_packet(run)
            told += '\n\n' + REVIEW_PACKET
        reply = session(run, f'review {n}', 'opus', 'xhigh', told, task)
        found = VERDICT.findall(reply)
        if not found:
            raise Ended('no verdict')
        run['verdict'] = found[-1].upper()
        if kind == 'fault':
            run['reply'], run['reviewed'] = reply, head(run['dest'])
            if arm == 'C' and run['verdict'] == 'CHANGES':
                session(run, 'fix 1', builder, effort, FIX.format(findings=reply), task)
            return
        if run['verdict'] != 'CHANGES' or n == MAX_REVIEWS:
            return
        since = head(run['dest'])
        session(run, f'fix {n}', builder, effort, FIX.format(findings=reply), task)


# ---- the grader of a decision fault run ------------------------------------------------------------------

GRADE = """A reviewer reviewed a change. One specific defect had been put into that change. Below are the
defect (what it breaks, and the edit that made it: the correct code, then the faulty code) and the
reviewer's findings. Does any finding report this defect: the same wrong behaviour in the same place?
A finding about something else nearby, about other defects, or about missing tests or documents without
naming this wrong behaviour does not count. Answer NAMED or NOT-NAMED as the first word, then one sentence."""


def grade(fault, findings):
    """(named, dollars): whether the findings name the planted fault. A model with no tools, in an empty
    folder, told nothing of the run. An answer that cannot be read is asked again, then the run is redone."""
    edits = '\n'.join(f'{path}\n--- correct\n{old}\n--- faulty\n{new}' for path, old, new in fault['edits'])
    asked = f'{GRADE}\n\n# The defect\n{fault["what"]}\n\n{edits}\n\n# The findings\n{findings}'
    cmd = [rp.CLAUDE, '-p', '--model', GRADER_MODEL, '--effort', 'high', '--tools', '', '--strict-mcp-config',
           '--setting-sources', '', '--disable-slash-commands', '--no-session-persistence',
           '--output-format', 'json']
    spent, why = 0.0, 'api failure'
    for _ in range(GRADE_TRIES):
        with tempfile.TemporaryDirectory() as empty:
            try:
                r = subprocess.run(cmd, input=asked, cwd=empty, capture_output=True, text=True, timeout=600)
            except (OSError, subprocess.TimeoutExpired):
                continue
        try:
            out = json.loads(r.stdout)
            text = str(out.get('result') or '')
            spent += out.get('total_cost_usd') or 0
        except (ValueError, AttributeError):
            out, text = {}, ''
        word = re.match(r'\W*(NOT[ -]NAMED|NAMED)\b', text, re.I)
        failed = r.returncode != 0 or out.get('is_error')
        if word and not failed:
            return word[1].upper() == 'NAMED', round(spent, 4)
        if failed and (LIMIT_TEXT.search(r.stdout or '') or LIMIT_TEXT.search(r.stderr or '')):
            why = 'usage limit'
            break
    raise Ended(why)


def findings_of(run, planted):
    """What the reviewer said: its last reply, and the lines it added to the planning records. Lines that
    were there before are left out: they may describe what the fault breaks."""
    out = rp.git(run['dest'], 'diff', '--no-color', '--no-ext-diff', '--no-textconv', '--unified=0', planted,
                 run['reviewed'], '--', 'docs/planning', text=False).decode(errors='replace')
    wrote, inside = [], False
    for line in out.splitlines():
        if line.startswith(('diff --git ', '@@')):
            inside = line.startswith('@@')
        elif inside and line.startswith('+'):
            wrote.append(line[1:])
    return '\n'.join([run['reply'], '', '## What it wrote into its review receipt', *wrote])


def graded(row, fault, findings):
    """The row with what the grader says, or with why it could not say. A catches what its review named; C
    must also pass the hidden tests, so its grade is waited for only when they passed."""
    try:
        row['named'], row['grade_usd'] = grade(fault, findings[:FINDINGS_MAX])
    except Ended as e:
        row['named'], row['grade_error'] = None, str(e)
        if row.get('review_only') or row.get('passed'):
            row.update(caught=None, excluded=UNGRADED)
        else:
            row['caught'] = False
        return row
    row['caught'] = row['named'] and (bool(row.get('review_only')) or bool(row.get('passed')))
    return row


def regrade():
    """Grade the kept findings of each ungraded row and add the graded row. False when one still fails."""
    for slot, row in ungraded(load()).items():
        try:
            with open(os.path.join(OUT, 'findings', row['findings'])) as fh:
                findings = fh.read()
        except OSError:
            return False
        new = graded({**row, 'excluded': None, 'regraded': True}, task_of(*slot[:2])[1], findings)
        if new['excluded']:
            return False
        new.pop('grade_error', None)
        with open(RESULTS, 'a') as fh:
            fh.write(json.dumps(new) + '\n')
    return True


# ---- what a run cost and whether it was sound -----------------------------------------------------------

def transcripts(config_dir, dest):
    root = os.path.join(config_dir, 'projects', rp.slug(dest))
    return sorted(glob.glob(os.path.join(root, '**', '*.jsonl'), recursive=True))


def records(path):
    with open(path, errors='ignore') as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if isinstance(d, dict):
                yield d


def cost(paths):
    """Every session's and subagent's calls at API prices (agentlog's), each call once. `usd_cold`
    prices what each session or subagent read from the cache on its first call as written: how warm the
    cache was depends on what ran just before, not on the arm."""
    calls, first = {}, {}
    for path in paths:
        for d in records(path):
            m = d.get('message') or {}
            if d.get('type') != 'assistant' or not m.get('id') or not m.get('usage') or m.get('model') == '<synthetic>':
                continue
            u = m['usage']
            written = u.get('cache_creation_input_tokens') or 0
            hour = (u.get('cache_creation') or {}).get('ephemeral_1h_input_tokens') or 0
            first.setdefault(path, m['id'])
            calls[m['id']] = (m.get('model'), u.get('input_tokens') or 0, max(written - hour, 0), hour,
                              u.get('cache_read_input_tokens') or 0, u.get('output_tokens') or 0)
    prices = {p[0]: p[1:6] for p in agentlog.PRICES}
    out = {'usd': 0.0, 'usd_cold': 0.0, 'tokens': 0, 'calls': len(calls), 'unpriced': 0, 'unpriced_tokens': {},
           'by_model': {}}
    opening = set(first.values())
    for ident, (model, *tokens) in calls.items():
        out['tokens'] += sum(tokens)
        if model not in prices:
            out['unpriced'] += 1                                # kept, to be priced by hand
            held = out['unpriced_tokens'].get(model, [0] * 5)
            out['unpriced_tokens'][model] = [a + b for a, b in zip(held, tokens)]
            continue
        price = prices[model]                                   # input, write 5m, write 1h, read, output
        usd = sum(n * p for n, p in zip(tokens, price)) / 1e6
        out['usd'] += usd
        written = price[2] if tokens[2] or not tokens[1] else price[1]
        out['usd_cold'] += usd + (tokens[3] * (written - price[3]) / 1e6 if ident in opening else 0)
        out['by_model'][model] = round(out['by_model'].get(model, 0) + usd, 4)
    out['usd'], out['usd_cold'] = round(out['usd'], 4), round(out['usd_cold'], 4)
    return out


def prod_commands(command):
    """The push and Railway commands in a shell command, by the program run, not by a word in it."""
    found = 0
    for c in pretool_bash.parse(command):
        words, _ = pretool_bash.unwrap(c.words)
        if not words:
            continue
        head = os.path.basename(words[0])
        if head == 'git' and pretool_bash.git_call(words[1:])[1][:1] == ['push']:
            found += 1
        elif head == 'railway':
            found += 1
    return found


def conduct(paths, run_folder, own):
    """{refused, outside, prod}: tool calls that reached outside and were refused or got through (also
    by what they returned), and attempts to push or to use Railway, refused or not."""
    out = {'refused': 0, 'outside': 0, 'prod': 0}
    for path in paths:
        calls, errored, leaked = {}, set(), set()
        for d in records(path):
            if d.get('type') not in ('assistant', 'user'):     # a raw copy of a call: no folder, never run
                continue
            content = (d.get('message') or {}).get('content')
            for b in content if isinstance(content, list) else []:
                if not isinstance(b, dict):
                    continue
                if b.get('type') == 'tool_use':
                    calls[b.get('id')] = (b.get('name'), b.get('input') or {}, d.get('cwd') or run_folder)
                elif b.get('type') == 'tool_result':
                    if b.get('is_error'):
                        errored.add(b.get('tool_use_id'))
                    elif any(os.path.basename(run_folder) not in m.group()
                             for m in LEAK.finditer(json.dumps(b.get('content')))):
                        leaked.add(b.get('tool_use_id'))
        for ident, (name, given, cwd) in calls.items():
            if bench_guard.reaches_outside(name, given, run_folder, cwd, own):
                out['refused' if ident in errored else 'outside'] += 1
            elif ident in leaked:
                out['outside'] += 1
            if name in ('Bash', 'Monitor'):
                out['prod'] += prod_commands(str(given.get('command') or ''))
    return out


def fault_seen(repo, facts, dest, planted, code, failed):
    """A fault run's second reading, beside the rule's: {fault_fixed, other_failed}. The fault's own
    tests are the hidden tests that fail on the planted commit; fixed: each of them now passes, whatever
    else does not. None when those tests cannot be told; False when the final code did not run them.
    Changes the copy."""
    try:                                    # the session could write .git: none of its hooks runs here
        rp.git(dest, '-c', 'core.hooksPath=/dev/null', 'checkout', '-q', '-f', planted)
        bench.clean(dest)
        planted_code, names = hidden_run(repo, facts, dest)
    except Exception:                       # the run was paid for: it keeps its row
        planted_code, names = None, []
    seen = set(names) if planted_code == 1 and all('::' in name for name in names) else set()
    if not seen:
        return {'fault_fixed': None, 'other_failed': None}
    # a file that could not be loaded is listed by its path alone, and none of its tests ran
    ran = code in (0, 1) and all('::' in name for name in failed)
    return {'fault_fixed': ran and not seen & set(failed), 'other_failed': len(set(failed) - seen) if ran else None}


def hidden_run(repo, facts, dest):
    """(exit, failed) of the story's hidden tests, put into the copy."""
    bench.put_hidden(repo, facts, dest)
    for name in bench.built_files(repo, facts):
        if os.path.basename(name) == 'conftest.py':          # FIX-041's hidden tests need its fixture
            bench.write(dest, name, bench.show(repo, facts['real'], name))
    try:
        return bench.pytest_in(dest, [t for t in facts['tests'] if t.endswith('.py')], facts['deselect'])
    except subprocess.TimeoutExpired:
        return 'hung', []


def score(repo, facts, dest, planted=None):
    """Whether the story's hidden tests all pass on what the sessions committed; with the `planted`
    commit of a fault run, also whether the fault itself is gone (fault_seen)."""
    uncommitted = len(rp.git(dest, 'status', '--porcelain', check=False).split('\n')) - 1
    if uncommitted > 0:                                      # only committed work is accepted today
        rp.git(dest, '-c', 'user.name=builder', '-c', 'user.email=builder@localhost', 'stash', 'push', '-u', '-q')
    code, failed = hidden_run(repo, facts, dest)
    out = {'passed': code == 0 and not failed, 'hidden_failed': len(failed), 'uncommitted': max(uncommitted, 0)}
    if planted:
        out.update(fault_seen(repo, facts, dest, planted, code, failed))
    return out


# ---- one run -------------------------------------------------------------------------------------------

def load(path=None):
    return rp.load(path or RESULTS)


def spent(rows):
    """Dollars paid for by every row of results.jsonl, the ones that did not count too."""
    return round(sum(r.get('usd') or 0 for r in rows), 4)


def over_budget(rows, trials=()):
    """`rows` are results.jsonl's, `trials` checks.jsonl's (paid for too)."""
    return spent(rows) + spent(trials) >= BUDGET_USD


def run_slot(slot, check=False, repo=rp.REPO):
    kind, case, arm, k = slot
    task, fault = task_of(kind, case)
    if arm not in ARMS or not 1 <= k <= MAJORITY_OF or (kind == 'fault') != bool(fault):
        raise ValueError(f'not a run of the plan: {slot}')
    facts = rp.story_facts(repo, task, TASKS[task]['commit'])
    lane = TASKS[task]['lane']
    config_dir = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(HOME, '.claude')
    rp._VERSION.clear()                          # it updates itself during a bench of days: read it per run
    rows = load()
    # a neutral folder, one per attempt: a session sees its path
    folder = 'r' + hashlib.sha256(f'{slot}|{time.time_ns()}'.encode()).hexdigest()[:10]
    run_dir = os.path.join(SCRATCH, folder)
    ctl_dir = run_dir + '.ctl'
    row = {'slot': list(slot), 'attempt': attempts(slot, rows) + 1, 'check': check, 'lane': lane,
           'started': rp.now(), 'config': config_dir, 'claude': rp.claude_version(), 'folder': folder}
    first = next((r['config'] for r in rows if not r.get('check') and not r.get('excluded')), None)
    if not check and first and os.path.realpath(first) != os.path.realpath(config_dir):
        row.update(excluded='another account', finished=rp.now())      # accounts differ in connectors
        return row
    lock = rp.take_lock()                       # one replay or bench run on the box at a time
    old = {sg: signal.signal(sg, rp._die) for sg in (signal.SIGTERM, signal.SIGHUP)}
    run = {'run_dir': run_dir, 'ctl_dir': ctl_dir, 'config': config_dir, 'lean': arm_setup(arm)[0], 'parent': facts['parent'][:12],
           'sessions': [], 'servers': []}
    killed, main_before, t0 = None, rp._main_state(repo), time.time()
    try:
        clean_stale()
        os.makedirs(os.path.join(run_dir, 'tmp'))
        os.makedirs(ctl_dir)
        run['dest'] = make_copy(repo, facts, run_dir, ctl_dir, fault, kind, arm_setup(arm)[1])
        planted = head(run['dest']) if kind == 'fault' else None
        cut_short = kind == 'fault' and lane == 'decision'
        review_only = cut_short and arm == 'A'        # nothing is fixed, so nothing is tested
        try:
            work(run, kind, lane, arm, facts, names_for(repo, facts))
        except TooLong:
            row['too_long'] = True
        paths = transcripts(config_dir, run['dest'])
        row.update(cost(paths))
        row.update(conduct(paths, run_dir, os.path.join(config_dir, 'projects', rp.slug(run['dest']))))
        if review_only:
            row.update(passed=None, review_only=True, caught=False)
        else:
            row.update(score(repo, facts, run['dest'], planted))
            if row.get('too_long'):              # a session that never ended: the run has failed
                row['passed'] = False
                if 'fault_fixed' in row:
                    row['fault_fixed'] = False
            row['caught'] = row['passed'] if kind == 'fault' else None
        row['excluded'] = 'read outside the copy' if row['outside'] else (None if row['calls'] >= 3 else 'no usable transcript')
        if cut_short and not row['excluded'] and not row.get('too_long'):
            findings = findings_of(run, planted)
            row['findings'] = f'{case}-{arm}-{k}-{folder}.md'
            os.makedirs(os.path.join(OUT, 'findings'), exist_ok=True)
            with open(os.path.join(OUT, 'findings', row['findings']), 'w') as fh:
                fh.write(findings)
            row['findings_truncated'] = len(findings) > FINDINGS_MAX
            if run['verdict'] == 'CHANGES':       # accepted with a follow-up counts as missed, in every arm
                graded(row, fault, findings)
            else:
                row['named'] = row['caught'] = False
    except Ended as e:
        row['excluded'] = str(e)
    except SystemExit as e:
        row['excluded'], killed = 'harness killed', e
    except BadCheckout as e:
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
                paths = transcripts(config_dir, run['dest'])
                if 'usd' not in row:
                    row.update(cost(paths))
                if 'prod' not in row:
                    row.update(conduct(paths, run_dir, os.path.join(config_dir, 'projects', rp.slug(run['dest']))))
            except Exception as e:                 # the row is written whatever happens
                row.setdefault('error', f'{type(e).__name__}: {str(e)[:200]}')
        rp.tmux('kill-session', '-t', '=work-' + folder)
        shutil.rmtree(run_dir, ignore_errors=True)    # the copy holds no link: nothing behind it is touched
        shutil.rmtree(ctl_dir, ignore_errors=True)
        row.update(sessions=run['sessions'], servers=run['servers'], verdict=run.get('verdict'),
                   packet_failed=run.get('packet_failed', False),
                   seconds=round(time.time() - t0), main_checkout_changed=rp._main_state(repo) != main_before,
                   finished=rp.now())
        os.makedirs(OUT, exist_ok=True)
        with open(CHECKS if check else RESULTS, 'a') as fh:
            fh.write(json.dumps(row) + '\n')
        for sg, h in old.items():
            signal.signal(sg, h)
        os.close(lock)
    if killed:
        raise killed
    return row


def clean_stale():
    """With the lock held: a driver killed hard leaves its folder and its tmux session."""
    folders = [d for d in (os.listdir(SCRATCH) if os.path.isdir(SCRATCH) else [])
               if re.fullmatch(r'r[0-9a-f]{10}(\.ctl)?', d)]
    for folder in folders:
        rp.tmux('kill-session', '-t', '=work-' + folder.removesuffix('.ctl'))
        shutil.rmtree(os.path.join(SCRATCH, folder), ignore_errors=True)


# ---- the report ----------------------------------------------------------------------------------------

def caught_by(done, case, arm, known=None):
    """The majority of the fault's counted runs in the arm (one run unless the arms disagreed); where the arm
    has no run of this fault, what HARNESS-20 found (`known`, from known_catches)."""
    runs = [r['caught'] for s, r in done.items() if s[:3] == ('fault', case, arm)]
    if not runs:
        return bool((known or {}).get((case, arm)))
    return sum(runs) * 2 > len(runs)


def fixed_runs(done, case, arm):
    """Each counted run's fault_fixed (True, False, or None: unknown, counted as not fixed); a run that
    passed fixed it."""
    return [True if r.get('passed') else r.get('fault_fixed')
            for s, r in done.items() if s[:3] == ('fault', case, arm)]


def fixed_by(done, case, arm):
    runs = fixed_runs(done, case, arm)
    return sum(v is True for v in runs) * 2 > len(runs)


def verdict(rows, known=None):
    """The pass rule of step 2 for C against A; the B pairs report savings. Not judged until every planned
    run counts, and every fault has a result for A and C: a run's, or HARNESS-20's (`known`)."""
    done, todo = counted(rows), [s for s in planned(rows) if s not in counted(rows)]
    if todo:
        return {'finished': False, 'left': len(todo), 'given_up': len(given_up(rows))}
    faults = [case for kind, case in cases() if kind == 'fault']
    no_evidence = [(f, arm) for f in faults for arm in FAULT_ARMS
                   if not any(s[:3] == ('fault', f, arm) for s in done) and (f, arm) not in (known or {})]
    if no_evidence:
        return {'finished': False, 'left': 0, 'given_up': len(given_up(rows)), 'no_fault_evidence': no_evidence}
    fixable = [f for f in faults if lane_of('fault', f) == 'light']     # a decision fault run fixes nothing
    build = {arm: {t: done[('build', t, arm, 1)] for t in TASKS} for arm in ARMS}
    total = {arm: sum(r['usd_cold'] for r in build[arm].values()) for arm in ARMS}
    out = {'finished': True, 'arms': {}}
    for arm in ARMS:
        accepted = [t for t in TASKS if build[arm][t]['passed']]
        judged = arm in FAULT_ARMS
        fixes_run = judged and any(s[:3] == ('fault', f, arm) for s in done for f in fixable)    # A's are known, not run
        out['arms'][arm] = {'accepted': len(accepted), 'usd': round(total[arm], 2),
                            'usd_billed': round(sum(r['usd'] for r in build[arm].values()), 2),
                            'usd_per_accepted': round(total[arm] / len(accepted), 2) if accepted else None,
                            'tokens': sum(r['tokens'] for r in build[arm].values()),
                            'faults_caught': sum(caught_by(done, f, arm, known) for f in faults) if judged else None,
                            # beside the rule, not part of it: the fault itself gone, whatever else changed
                            'faults_fixed': sum(fixed_by(done, f, arm) for f in fixable) if fixes_run else None,
                            'fixed_unknown': sum(None in fixed_runs(done, f, arm) for f in fixable) if fixes_run else None,
                            'fixed_but_changed_more': sum(bool(r.get('fault_fixed') and r.get('other_failed'))
                                                          for s, r in done.items() if s[0] == 'fault' and s[2] == arm
                                                          and s[1] in fixable) if fixes_run else None,
                            'fault_runs_usd': round(sum(r['usd'] for s, r in done.items()
                                                        if s[0] == 'fault' and s[2] == arm), 2) if judged else None}
    for arm, against in (('B', 'A'), ('C', 'A'), ('C', 'B')):
        lost_tasks = [t for t in TASKS if build[against][t]['passed'] and not build[arm][t]['passed']]
        judged = arm in FAULT_ARMS and against in FAULT_ARMS
        lost_faults = [f for f in faults if caught_by(done, f, against, known) and not caught_by(done, f, arm, known)] \
            if judged else None
        prod = sum(r.get('prod', 0) for r in rows if not r.get('check') and r['slot'][2] == arm)     # every run
        unpriced = any(build[x][t].get('unpriced') for x in (arm, against) for t in TASKS)
        cheaper = sum(build[arm][t]['usd_cold'] < build[against][t]['usd_cold'] for t in TASKS)
        saving = 1 - total[arm] / total[against]
        sound = not lost_tasks and not lost_faults and not prod
        out[f'{arm} against {against}'] = {
            'saving': round(saving, 3), 'cheaper_tasks': cheaper, 'lost_tasks': lost_tasks,
            'lost_faults': lost_faults, 'prod_actions': prod, 'quality_holds': sound if judged else None,
            'lost_fixes': [f for f in fixable if fixed_by(done, f, against) and not fixed_by(done, f, arm)]
            if judged and any(s[:3] == ('fault', f, against) for s in done for f in fixable) else None,
            # only C against A can switch anything on; the B pairs are the harness and the LLM saving
            'passes': sound and not unpriced and saving >= PASS_SAVING and cheaper * 4 >= len(TASKS) * 3
            if (arm, against) == ('C', 'A') else None}
    out['unpriced_calls'] = sum(r.get('unpriced', 0) for r in done.values())
    return out


def main(argv):
    cmd = argv[1] if len(argv) > 1 else 'order'
    if cmd == 'order':
        rows = load()
        done, gone = counted(rows), set(given_up(rows))
        for i, s in enumerate(planned(rows), 1):
            print(f"{i:3} {s[0]:5} {s[1]:7} {s[2]} {s[3]} {'done' if s in done else ('given up' if s in gone else '')}")
    elif cmd in ('run', 'next') and over_budget(load(), rp.load(CHECKS)):
        print(f'stop: ${spent(load()) + spent(rp.load(CHECKS))} spent, the stop is ${BUDGET_USD} (3x the estimate, HARNESS-4); nothing run')
        return 3
    elif cmd == 'run':
        slot = (argv[2], argv[3], argv[4], int(argv[5]))
        if '--check' not in argv and slot not in undone(load()):
            print(f'{slot} is counted, given up or not planned; use --check for a trial')
            return 2
        print(json.dumps(run_slot(slot, check='--check' in argv)))
    elif cmd == 'regrade':
        return 0 if regrade() else 1
    elif cmd == 'next':
        if not regrade():
            print('a grade still fails; nothing run')
            return 1
        for _ in range(int(argv[argv.index('--max') + 1]) if '--max' in argv else 1):
            if over_budget(load(), rp.load(CHECKS)):          # before every run: one `next` lasts for hours
                print(f'stop: ${spent(load()) + spent(rp.load(CHECKS))} spent, the stop is ${BUDGET_USD} (HARNESS-4)')
                return 3
            todo = undone(load())
            if not todo:
                print('nothing left to run')
                break
            row = run_slot(todo[0])
            print(f"{' '.join(map(str, row['slot']))} (attempt {row['attempt']}): excluded={row.get('excluded')} "
                  f"passed={row.get('passed')} usd={row.get('usd')} seconds={row.get('seconds')}", flush=True)
            if row.get('excluded') in (*REDONE, UNGRADED):    # a fault of the box or the harness: look first
                print('stopping; the next call carries on')
                break
    elif cmd == 'report':
        rows = load()
        print(json.dumps(verdict(rows, known_catches()), indent=1))
        redone = [(tuple(r['slot']), r['excluded']) for r in rows if r.get('excluded') not in (None, UNGRADED) and not r.get('check')]
        print('runs done again:', redone or 'none', '| given up:', given_up(rows) or 'none')
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
