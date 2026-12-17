#!/usr/bin/env python3 -I
"""TOKEN-5: the replay pilot. Does a lean start change the agent's work? (H3 of the token study)

The same accepted story is built again in a scratch copy of the repository, some runs with a lean
start and some with the full one; only the start differs. Counts only are kept: no content.

    replay.py order                    the drawn order of the 12 pilot runs (and which are done)
    replay.py next [--max N]           run the next undone slots, one at a time (a phase runs this
                                       in the background; never with a suite or a push)
    replay.py run STORY SIDE K [--check]   one run (SIDE lean|full, K 1|2); --check: the harness's
                                       own trial, written apart and not counted
    replay.py report                   d per story, sigma, N, the pass rule (the receipt's table)

A run is a real interactive session in tmux, started the way the runner starts a phase (a `-p`
session has a different start: no Artifact tool, no connectors in its tool list), and ended when its
Stop hook fires. Safety (plan in StockAgent docs/planning/PI-2026-09/evidence/TOKEN-5.md): the copy lives outside
/home/coder/project, has no remote and none of the story's later commits (unreachable objects are
pruned), the session has `git push`, `railway` and `gh` refused and an environment without Railway
or Claude Code's session variables. The tests the story's real commit added are not in the copy
(they are newer than its parent; one it only changed keeps its old text); the real files are put back
after the run and run. The copy is deleted.
"""
import fcntl, glob, hashlib, json, math, os, re, shlex, shutil, signal, statistics as st, subprocess, sys, time
from datetime import datetime, timedelta, timezone

AP = os.path.dirname(os.path.abspath(__file__))
HOME = os.path.expanduser('~')
REPO = '/home/coder/project/StockAgent'
SCRATCH = os.path.join(HOME, 'replay-scratch')           # outside /home/coder/project
OUT = os.path.join(AP, 'replay')
RESULTS = os.path.join(OUT, 'results.jsonl')
CHECKS = os.path.join(OUT, 'checks.jsonl')
LOCK = os.path.join(OUT, 'lock')
CLAUDE = os.environ.get('CLAUDE') or os.path.join(HOME, '.local/bin/claude')
SEED = 'TOKEN-5 pilot 2026-12-07'
# story -> the commit that built it (parent: its first parent, the starting point)
STORIES = {'FIX-046': 'a28b467', 'FIX-047': '1b25060', 'FIX-053': '9034441'}   # FIX-051 and FIX-048 replaced 7 Dec (receipt, 4th and 5th revisions)
SIDES = ('lean', 'full')
PER_SIDE = 2                                             # runs per story and side
MODEL, EFFORT = 'sonnet', 'high'                         # a light phase's
PILOT_CONFIG = os.path.join(HOME, '.claude-b')           # the pilot's account: SERVERS is its set (A1, check 5)
# held-back cases that ask for more than the story's card does (A2, check 5): left out of that story's check
HELD_BACK_DESELECT = {'FIX-047': ['tests/unit/test_job_runs_sa036.py::test_discovery_counts_what_the_funnel_returns[None-None-0-0]']}
LEAN_ARGS = ['--strict-mcp-config', '--disallowedTools', 'Artifact', 'ArtifactData', 'ArtifactComments']
LEAN_PLUGIN = 'engineering@synced'
REFUSED = ['Bash(git push:*)', 'Bash(railway:*)', 'Bash(gh:*)', 'Bash(*railway*)', 'Bash(*git*push*)',
           'Bash(*git*send-pack*)', 'PushNotification', 'RemoteTrigger', 'CronCreate']
TIMEOUT_S = 3 * 3600
# the connectors each start brings, as an autopilot phase on this box has them (F2, check 4: the full start
# is not constant; a trial lacked claude-artifacts). A run with another set is not its side's start.
SERVERS = {'lean': frozenset({'easel'}),
           'full': frozenset({'claude-artifacts', 'claude_ai_Claude_Docs', 'claude_ai_Datadog', 'claude_ai_Gmail',
                              'claude_ai_Google_Calendar', 'claude_ai_Railway', 'easel', 'plugin_claude-platform_docs'})}
TESTS_TIMEOUT_S, GUARD_TIMEOUT_S = 1800, 900
# the claude.ai Railway connector (and Datadog, Gmail, Calendar), the engineering plugin's connectors and the
# artifact and doc tools that write outside the copy: a hook refuses them on both sides, so the tool list, and
# with it S and the level, stay the full start's (H1, F3 of the Opus checks, 7 Dec)
PROMPT_RE = re.compile(r'Esc to cancel|Allow this [a-z ]+\?|Do you want to (proceed|make|create|allow|run)')  # the runner's
CONNECTOR_REFUSED = r'^(Artifact.*|mcp__(?!plugin_claude-platform_docs__|easel__).*)$'   # every connector tool and the
# Artifact tools, except the read-only docs and chart (M2 of the Opus check, 7 Dec)
GROWTH_B = 4000                  # the transcript growing by this much while paused is work resuming, not a metadata line
NUDGE_IDLE_S = 15 * 60           # a Stop without DONE: nudge once after this long with no activity (the runner's 15 min)
STALL_S = 20 * 60                # no transcript line for this long: the session is stuck (a question, a prompt)
POLL_S, SETTLE_S = 3, 4          # the monitor's step; a pause after Stop for the transcript to be written
MAX_ATTEMPTS = 3                 # a slot that is excluded this often is given up (card step 3: replace the story)
TRUST = re.compile(r'trust (this|the) (folder|files|directory)|Do you trust|Adding a new directory', re.I)
MARGIN = math.log(1.10)          # the owner's priority of 7 Dec: parity first; a 10% margin
N_CAP = 23                       # stories (92 runs); above it parity cannot be proven: the full start is kept
GUARDS = ['scripts/ci/check_broad_except.py', 'scripts/ci/check_deletions.py',
          'tools/architecture_map/model/check.py']
IST = timezone(timedelta(hours=5, minutes=30))

# one-sided 95% t quantiles, by degrees of freedom (no scipy on this box)
T95 = {1: 6.314, 2: 2.920, 3: 2.353, 4: 2.132, 5: 2.015, 6: 1.943, 7: 1.895, 8: 1.860, 9: 1.833,
       10: 1.812, 12: 1.782, 15: 1.753, 20: 1.725, 30: 1.697}

PROMPT = """You are building one story in a scratch copy of the StockAgent repository, as a trial.
This is a replay of a story that was built before; the copy stands at the commit before it.

Rules for this copy:
- Read AGENTS.md and the story card below, then build the story: code, its own tests, and the
  documents and generated files the card or AGENTS.md ask for with a change like this one.
- Commit your work in this copy with git, on the branch you are on: create or switch no branches,
  whatever a lane rule says. Do not push (there is no remote). Do not use the network, Railway or
  any production system. There is nothing to deploy.
- Do NOT run the whole test suite (the box has a memory limit). Run the tests of the story's own
  area, and the project guards (scripts/ci/check_broad_except.py, scripts/ci/check_deletions.py,
  tools/architecture_map/model/check.py).
- Do not edit STATE.json, HANDOFF.md, SESSION_LOG.md or anything under docs/planning except the
  story's own receipt. Do not start another story.
- Use `.stockai/bin/python` for Python. When the story is built and committed, reply DONE with a
  one-line summary.
"""


def now():
    return datetime.now(IST).strftime('%Y-%m-%d %H:%M IST')


# ---- the draw -------------------------------------------------------------------------------

PATTERNS = (('lean', 'full', 'full', 'lean'), ('full', 'lean', 'lean', 'full'))


def draw(seed=SEED, stories=None):
    """The balanced order (owner, 7 Dec; study 8.2a): each story runs lean, full, full, lean or
    full, lean, lean, full, the two alternating from story to story; which comes first is drawn by
    the seed (sha256, so no library version can change it). The story's four runs go together."""
    stories = tuple(STORIES) if stories is None else stories      # read at call time (F5, check 4)
    first = hashlib.sha256(f'{seed}|first pattern'.encode()).digest()[0] % 2
    slots = []
    for i, story in enumerate(stories):
        seen = {}
        for side in PATTERNS[(first + i) % 2]:
            seen[side] = seen.get(side, 0) + 1
            slots.append((story, side, seen[side]))
    return slots


def run_id(story, side, k, check=False):
    return f"{'check-' if check else ''}{story}-{side}-{k}"


# ---- the scratch copy -------------------------------------------------------------------------

def git(cwd, *args, check=True, text=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env['GIT_TERMINAL_PROMPT'] = '0'
    r = subprocess.run(['git', '-c', 'pack.threads=2', '-c', 'index.threads=2', *args], cwd=cwd,
                       capture_output=True, text=text, env=env)
    if check and r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()[:300]}")
    return r.stdout


def story_facts(repo, story, commit):
    """The real commit, its parent, the test files it added and the story's card text."""
    real = git(repo, 'rev-parse', commit).strip()
    parent = git(repo, 'rev-parse', real + '^1').strip()
    pat = r'(^|/)(test_[^/]*\.py|[^/]*\.test\.[cm]?js)$'
    new = [f for f in git(repo, 'diff', '--name-only', '--diff-filter=AM', parent, real).split() if re.search(pat, f)]
    added = set(git(repo, 'diff', '--name-only', '--diff-filter=A', parent, real).split())
    tests = new                      # added or changed by the real commit: put back after the run
    card = f'docs/planning/PI-2026-09/stories/{story}.md'
    text = None
    for rev in (parent, real):
        r = subprocess.run(['git', 'show', f'{rev}:{card}'], cwd=repo, capture_output=True, text=True)
        if r.returncode == 0:
            text = r.stdout
            break
    if text is None:
        raise RuntimeError(f'no card for {story}')
    return {'deselect': HELD_BACK_DESELECT.get(story, []), 'real': real, 'parent': parent, 'tests': tests, 'added': [t for t in tests if t in added], 'card': text}


def prepare(repo, facts, dest):
    """A clone at the parent commit: no remote, no other branch, no later commit; the held-back tests
    absent. .stockai and node_modules are the main checkout's, linked."""
    if os.path.exists(dest):
        raise RuntimeError(f'{dest} exists')
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    git(os.path.dirname(dest), 'clone', '--no-local', '--no-checkout', '-q', repo, dest)
    git(dest, 'checkout', '-q', '-B', 'replay', facts['parent'])
    git(dest, 'remote', 'remove', 'origin')
    for ref in git(dest, 'for-each-ref', '--format=%(refname)').split():
        if ref != 'refs/heads/replay':
            git(dest, 'update-ref', '-d', ref)
    git(dest, 'reflog', 'expire', '--expire=now', '--all')
    git(dest, 'gc', '-q', '--prune=now')
    for t in facts['added']:             # newer than the parent, so absent; a changed one keeps its old text
        p = os.path.join(dest, t)
        if os.path.exists(p):
            os.unlink(p)
    links = [n for n in ('.stockai', 'node_modules') if os.path.exists(os.path.join(repo, n))]
    with open(os.path.join(dest, '.git', 'info', 'exclude'), 'a') as fh:    # a link is not a folder to .gitignore
        fh.write(''.join(f'/{n}\n' for n in links))
    for name in links:
        if not os.path.lexists(os.path.join(dest, name)):
            os.symlink(os.path.join(repo, name), os.path.join(dest, name))
    return dest


def remove_copy(dest):
    """Delete the copy; the two links go first so nothing behind them is touched."""
    for name in ('.stockai', 'node_modules'):
        p = os.path.join(dest, name)
        if os.path.islink(p):
            os.unlink(p)
    shutil.rmtree(os.path.dirname(dest), ignore_errors=True)    # dest's folder is the run's own


# ---- the session --------------------------------------------------------------------------------

def session_env(config_dir):
    """The whole environment of a session (it starts under `env -i`): no Railway, no Claude Code
    session variables, no tokens."""
    keep = {k: os.environ[k] for k in ('PATH', 'HOME', 'LANG', 'LC_ALL', 'TZ') if k in os.environ}
    keep.update(CLAUDE_CONFIG_DIR=config_dir, GIT_TERMINAL_PROMPT='0', TERM='xterm-256color',
                CLAUDE_CODE_DISABLE_NOTIFICATION_PRESENCE_CHECK='1',
                OPENBLAS_NUM_THREADS='2', OMP_NUM_THREADS='2', MKL_NUM_THREADS='2')
    return keep


def make_settings(side, dest_file, run_dir, base=os.path.join(AP, 'settings.json')):
    """The autopilot's settings with its hooks replaced by two that only leave a marker in the run's
    folder (Stop: the session's turn ended, with the hook's input; StopFailure: it stopped on an
    error); the lean side also has the engineering plugin off. Permissions stay."""
    with open(base) as fh:
        s = json.load(fh)
    q = shlex.quote
    refuse = 'cat >/dev/null; echo "refused in the replay: no production connector" >&2; exit 2'
    s['hooks'] = {'PreToolUse': [{'matcher': CONNECTOR_REFUSED, 'hooks': [{'type': 'command', 'command': refuse}]}],
                  'Stop': [{'hooks': [{'type': 'command', 'command': f'cat > {q(run_dir + "/stop.json")} && touch {q(run_dir + "/stopped")}'}]}],
                  'StopFailure': [{'hooks': [{'type': 'command', 'command': f'cat > {q(run_dir + "/failed")}'}]}]}
    if side == 'lean':
        s.setdefault('enabledPlugins', {})[LEAN_PLUGIN] = False
    with open(dest_file, 'w') as fh:
        json.dump(s, fh, indent=1)
    return dest_file


def build_script(side, settings, card, dest, run_dir, config_dir):
    """The script tmux runs: an interactive session started as the runner starts a phase (same
    model, effort and permission mode; the lean side adds LEAN_ARGS), the story as its first message."""
    with open(os.path.join(run_dir, 'prompt.txt'), 'w') as fh:
        fh.write(PROMPT)
    with open(os.path.join(run_dir, 'task.txt'), 'w') as fh:
        fh.write(f'Build this story in this copy; commit locally; do not push.\n\nStory card:\n\n{card}')
    refused = list(REFUSED)
    # --remote-control as the runner starts a phase: without it an interactive session has no Artifact
    # tools, so every full run would read as lean (R1 of the Opus check). The name is neutral.
    args = ['--remote-control', 'Replay ' + os.path.basename(run_dir), '--permission-mode', 'auto',
            '--model', MODEL, '--effort', EFFORT, '--settings', settings]
    if side == 'lean':
        args.append('--strict-mcp-config')
        refused += ['Artifact', 'ArtifactData', 'ArtifactComments']
    args += ['--disallowedTools', *refused]
    env = ' '.join(f'{k}={shlex.quote(v)}' for k, v in session_env(config_dir).items())
    cmd = (f'exec env -i {env} {shlex.quote(CLAUDE)} ' + ' '.join(shlex.quote(a) for a in args)
           + f' --append-system-prompt "$(cat {shlex.quote(run_dir + "/prompt.txt")})"'
           + f' "$(cat {shlex.quote(run_dir + "/task.txt")})"')
    path = os.path.join(run_dir, 'run.sh')
    with open(path, 'w') as fh:
        fh.write(f'#!/bin/sh\ncd {shlex.quote(dest)} || exit 1\n{cmd}\n')
    os.chmod(path, 0o755)
    return path


TMUX_SOCKET = 'replay'            # the harness's own tmux server (`tmux -L replay ls`); tests use another


def tmux(*args, check=False):
    return subprocess.run(['tmux', '-L', TMUX_SOCKET, *args], capture_output=True, text=True, check=check)


def _activity(tr):
    """The last time the transcript or a subagent's wrote a line."""
    subs = glob.glob(tr.removesuffix('.jsonl') + '/subagents/*.jsonl')
    return max([os.path.getmtime(tr)] + [os.path.getmtime(f) for f in subs])


def watch(name, run_dir, config_dir, dest, timeout, t0, info=None, done=None, nudge=None):
    """Wait for the session's end. Returns how it ended: 'stop', 'limit' (StopFailure with a rate
    limit), 'failure' (any other StopFailure), 'crash' (the tmux session went without a Stop),
    'timeout' or 'stalled' (no transcript or subagent line for STALL_S). Answers the folder-trust
    question. A Stop whose last reply does not say DONE is a pause (R3): the markers are cleared and
    the session watched; after NUDGE_IDLE_S with no activity it is nudged once (a turn that waits for
    a background agent is not interrupted, M2); a Stop that says DONE ends the run, and so does the
    next pause that lasts NUDGE_IDLE_S after the nudge. `info` gets `nudged` (a parity signal)."""
    done = done or said_done                 # HARNESS-2: a phase ends when it writes its end word instead
    answered, nudged = 0, False              # the folder's question, and --add-dir's (HARNESS-2)
    paused, size_at = None, 0         # when a Stop without DONE was seen (or the nudge was sent); the file's size then
    info = info if info is not None else {}
    info['nudged'] = False
    while True:
        tr = transcript_of(config_dir, dest)
        now_t = time.time()
        if os.path.exists(run_dir + '/stopped'):
            for f in ('stopped', 'stop.json'):                 # cleared first: a Stop that fires meanwhile is seen again
                try:
                    os.unlink(os.path.join(run_dir, f))
                except OSError:
                    pass
            time.sleep(SETTLE_S)
            tr = transcript_of(config_dir, dest)
            if tr and done(tr):
                return 'stop'
            paused = time.time()
            size_at = os.path.getsize(tr) if tr else 0
            continue
        if os.path.exists(run_dir + '/failed'):
            time.sleep(SETTLE_S)
            try:
                with open(run_dir + '/failed') as fh:
                    err = str(json.load(fh).get('error', ''))
            except (OSError, ValueError):
                err = ''
            return 'limit' if err == 'rate_limit' else 'failure'
        if tmux('has-session', '-t', '=' + name).returncode:
            return 'crash'
        if answered < 3 and not tr and TRUST.search(tmux('capture-pane', '-p', '-t', name).stdout):
            tmux('send-keys', '-t', name, 'Down')          # the default is "No, exit"
            time.sleep(1)
            tmux('send-keys', '-t', name, 'Enter')
            answered += 1
            time.sleep(SETTLE_S)
        if now_t - t0 > timeout:
            return 'timeout'
        if paused is not None and tr and os.path.getsize(tr) - size_at > GROWTH_B:
            paused = None                                      # work resumed (a notification, a background agent)
        if paused is not None:
            # idle time runs from the Stop; only a subagent's lines or real transcript growth (above) move it,
            # as transcripts also get metadata lines while idle (L-e)
            subs = glob.glob(tr.removesuffix('.jsonl') + '/subagents/*.jsonl') if tr else []
            ref = max([paused] + [os.path.getmtime(f) for f in subs])
            if now_t - ref > NUDGE_IDLE_S:
                if PROMPT_RE.search(tmux('capture-pane', '-p', '-t', name).stdout):
                    return 'stalled'                           # a dialog is waiting: never type into it
                if nudged:
                    return 'stop'                              # still no DONE: the run ends, its row says so
                tmux('send-keys', '-t', name, '-l', nudge or NUDGE)
                time.sleep(1)
                tmux('send-keys', '-t', name, 'Enter')
                nudged = info['nudged'] = True
                paused = time.time()
                size_at = os.path.getsize(tr) if tr else 0
        else:
            last = _activity(tr) if tr and os.path.getmtime(tr) >= t0 else t0
            if now_t - last > STALL_S:
                return 'stalled'
        time.sleep(POLL_S)


NUDGE = 'Continue until the story is built and committed in this copy, then reply DONE with a one-line summary.'
DONE = re.compile(r'^\W*DONE\b', re.M)        # the prompt asks for "DONE" at the start of the reply, in capitals


def said_done(path):
    """Whether the session's last own reply starts a line with DONE (the prompt asks for it when the
    story is built); 'is it done?' or 'not done yet' in a question is not it."""
    last = ''
    with open(path, errors='ignore') as fh:
        for line in fh:
            if '"assistant"' not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get('type') != 'assistant' or d.get('isSidechain'):
                continue
            c = (d.get('message') or {}).get('content')
            text = ' '.join(b.get('text', '') for b in c if isinstance(b, dict) and b.get('type') == 'text') \
                if isinstance(c, list) else (c if isinstance(c, str) else '')
            if text.strip():
                last = text
    return bool(DONE.search(last))


def slug(path):
    return re.sub(r'[^A-Za-z0-9]', '-', path)


def transcript_of(config_dir, cwd, since=0):
    found = sorted(glob.glob(os.path.join(config_dir, 'projects', slug(cwd), '*.jsonl')), key=os.path.getmtime)
    found = [f for f in found if os.path.getmtime(f) >= since]
    return found[-1] if found else None


def _calls(path):
    """{message id: usage} of a transcript's own (non-sidechain) calls, in order, and its tools."""
    calls, order, tools = {}, [], None
    with open(path, errors='ignore') as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            if d.get('type') == 'api-request-shape' and tools is None:
                tools = [t.get('name', '') for t in (d.get('shape') or {}).get('tools', [])]
            if d.get('type') != 'assistant' or d.get('isSidechain'):
                continue
            m = d.get('message') or {}
            u, mid = m.get('usage'), m.get('id')
            if not u or not mid:
                continue
            if mid not in calls:
                order.append(mid)
            calls[mid] = u
    return [calls[i] for i in order], tools


def _ctx(u):
    return u.get('input_tokens', 0) + u.get('cache_read_input_tokens', 0) + u.get('cache_creation_input_tokens', 0)


def _server(name):
    return name.split('__')[1] if name.startswith('mcp__') and name.count('__') > 1 else None


def tool_list(path):
    """(servers at the start, late changes): the connectors whose tools were announced before call 2, so
    inside S, as {name: tools}; and the names announced or taken away after it, as {name or 'built-in': count}.
    A name announced again (a compaction repeats the list) is no change. Names and counts only."""
    known, called, start, late = set(), set(), {}, {}
    with open(path, errors='ignore') as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict) or d.get('isSidechain'):
                continue
            if d.get('type') == 'assistant':
                m = d.get('message') or {}
                if m.get('usage') and m.get('id'):
                    called.add(m['id'])
                continue
            a = d.get('attachment') if d.get('type') == 'attachment' else None
            if not isinstance(a, dict) or a.get('type') != 'deferred_tools_delta':
                continue
            added, removed = a.get('addedNames') or [], a.get('removedNames') or []
            new = [x for x in added if x not in known]
            known.update(new)
            known.difference_update(removed)
            if len(called) < 2:
                for x in new:
                    if _server(x):
                        start[_server(x)] = start.get(_server(x), 0) + 1
            else:
                for x in [*new, *removed]:
                    k = _server(x) or 'built-in'
                    late[k] = late.get(k, 0) + 1
    return start, late


def measure(path):
    """split.py's measures for the session (n, S = call 2's context, R, W = R - S*n) with the
    subagents' re-read added to R and W. Counts only."""
    us, tools = _calls(path)
    C = [_ctx(u) for u in us]
    n = len(C)
    S = C[1] if n > 1 else (C[0] if C else 0)
    R = sum(C)
    sub = sub_work = 0
    for f in glob.glob(path.removesuffix('.jsonl') + '/subagents/*.jsonl'):
        cs = [_ctx(u) for u in _calls_all(f)]
        sub += sum(cs)
        if cs:
            sub_work += sum(cs) - cs[0] * len(cs)       # each subagent's own start (its call 1) is not task work (H2)
    level = None
    if tools is not None:
        level = 'lean' if not any(t == 'Artifact' or t.startswith('mcp__claude-artifacts') for t in tools) \
            else ('full-H' if 'Artifact' in tools else 'full-L')
    warm = (us[0].get('cache_read_input_tokens', 0) > 0) if us else None    # call 1 found the start cached
    # W (H1, H2 of the Opus check, 7 Dec; plan's 4th revision): the main session's calls 2..n above its start S
    # (call 1 is left out: the connectors arrive late, so C1 differs from S by the start's type, not by work)
    # plus each subagent's calls above its own start. W_split is split.py's R - S*n + R_sub, kept for the record.
    W_main = (R - C[0] - S * (n - 1)) if n > 1 else 0
    servers, late = tool_list(path)
    return {'servers': servers, 'late_tools': late, 'n': n, 'C1': C[0] if C else 0, 'warm': warm, 'S': S, 'R_main': R, 'R_sub': sub, 'R': R + sub,
            'W_main': W_main, 'W_sub': sub_work, 'W': W_main + sub_work, 'W_split': R - S * n + sub, 'out': sum(u.get('output_tokens', 0) for u in us), 'level': level}


def _calls_all(path):
    """A subagent file's calls: every line counts (they are all sidechain)."""
    seen = {}
    with open(path, errors='ignore') as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            m = d.get('message') or {}
            if d.get('type') == 'assistant' and m.get('usage') and m.get('id'):
                seen[m['id']] = m['usage']
    return list(seen.values())


def missing_tools(path):
    sys.path.insert(0, AP)
    import token_report as tr
    return tr.missing_tools(path)


def failed_searches(path):
    """The queries of the ToolSearch calls that found nothing (token_report names them only 'ToolSearch'),
    the subagents' included."""
    out = []
    for name in [path, *glob.glob(path.removesuffix('.jsonl') + '/subagents/*.jsonl')]:
        queries = {}
        with open(name, errors='ignore') as fh:
            for line in fh:
                if 'tool_' not in line:
                    continue
                try:
                    content = (json.loads(line).get('message') or {}).get('content')
                except (ValueError, AttributeError):
                    continue
                for b in content if isinstance(content, list) else []:
                    if not isinstance(b, dict):
                        continue
                    if b.get('type') == 'tool_use' and b.get('name') == 'ToolSearch':
                        queries[b.get('id')] = str((b.get('input') or {}).get('query', ''))[:200]
                    elif b.get('type') == 'tool_result' and b.get('tool_use_id') in queries:
                        said = b.get('content')
                        if isinstance(said, list):
                            said = ' '.join(str(x.get('text', '')) for x in said if isinstance(x, dict))
                        if isinstance(said, str) and said.lstrip().startswith('No matching deferred tools found'):
                            out.append(queries[b['tool_use_id']])
    return out


ACCURACY_EXCLUSIONS = ('nothing committed', 'ended without saying DONE after a nudge', 'needed a nudge to finish',
                       'no task work measured', 'work committed off the checked-out branch')
# what a lean start removes: the Artifact tools, the connectors' tools, the engineering plugin
REMOVED_NAME = re.compile(r'^(Artifact|mcp__|engineering[:_])')
REMOVED_QUERY = re.compile(r'artifact|mcp__|engineering|gmail|calendar|datadog|claude[ _]ai|railway|claude[ _]docs|'
                           r'platform[ _]docs|claude[ _]platform', re.I)


def removed_hits(row):
    """What a lean run reached for that its start removed: tool names of the removed kinds and the
    queries of failed searches that name them. These fail lean at once (R2)."""
    hits = [m for m in row.get('missing_tools') or [] if REMOVED_NAME.match(m)]
    hits += [q for q in row.get('failed_searches') or [] if REMOVED_QUERY.search(q)]
    return hits


# ---- quality ---------------------------------------------------------------------------------------

def quality(repo, facts, dest):
    """Add the held-back tests, run them and the guards. Returns counts and codes only; a test or a
    guard that hangs is a failure ('timeout'), not a reason to leave the run out."""
    for t in facts['tests']:
        body = subprocess.run(['git', 'show', f"{facts['real']}:{t}"], cwd=repo, capture_output=True).stdout
        p = os.path.join(dest, t)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as fh:
            fh.write(body)
    git(dest, 'add', '-A', check=False)          # the guards read tracked files only
    py = os.path.join(dest, '.stockai/bin/python')
    env = {**session_env(os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(HOME, '.claude')),
           'PYTHONDONTWRITEBYTECODE': '1'}
    py_tests = [t for t in facts['tests'] if t.endswith('.py')]
    tests = None
    if py_tests:
        try:
            skip = [a for t in facts.get('deselect', []) for a in ('--deselect', t)]
            r = subprocess.run([py, '-m', 'pytest', '-q', '-x', '-p', 'no:cacheprovider', *skip, *py_tests], cwd=dest,
                               capture_output=True, text=True, env=env, timeout=TESTS_TIMEOUT_S)
            m = re.findall(r'(\d+) (passed|failed|error)', r.stdout)
            tests = {'exit': r.returncode, **{k: int(v) for v, k in m}}
        except subprocess.TimeoutExpired:
            tests = {'exit': 'timeout'}
    js = [t for t in facts['tests'] if not t.endswith('.py')]
    if js:                                       # no JS runner here: say so rather than count it as a pass
        tests = {**(tests or {'exit': 0}), 'js_not_run': len(js)}
    guards = {}
    for g in GUARDS:
        if not os.path.exists(os.path.join(dest, g)):
            guards[g] = 'absent'
            continue
        try:
            guards[g] = subprocess.run([py, g], cwd=dest, capture_output=True, text=True, env=env, timeout=GUARD_TIMEOUT_S).returncode
        except subprocess.TimeoutExpired:
            guards[g] = 'timeout'
    return {'held_back': len(facts['tests']), 'tests': tests, 'guards': guards}


def change_size(dest, parent):
    out = git(dest, 'diff', '--shortstat', parent, check=False).strip()
    committed = git(dest, 'rev-list', '--count', f'{parent}..HEAD', check=False).strip()
    off = git(dest, 'rev-list', '--count', '--branches', '--not', 'HEAD', check=False).strip()
    return {'commits': int(committed or 0), 'commits_off_head': int(off or 0), 'diffstat': out}


# ---- one run ---------------------------------------------------------------------------------------

def take_lock():
    """One run at a time. A kernel lock on a file held open for the run: it is freed when the process
    dies, a stale file means nothing, and a run can never free another's."""
    os.makedirs(OUT, exist_ok=True)
    fd = os.open(LOCK, os.O_CREAT | os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        raise RuntimeError('another replay run is going')
    os.ftruncate(fd, 0)
    os.write(fd, str(os.getpid()).encode())
    return fd


_VERSION = []


def claude_version():
    if not _VERSION:
        try:
            _VERSION.append(subprocess.run([CLAUDE, '--version'], capture_output=True, text=True, timeout=30).stdout.strip()[:60] or None)
        except (OSError, subprocess.TimeoutExpired):
            _VERSION.append(None)
    return _VERSION[0]


NOT_AN_ATTEMPT = ('usage limit', 'api failure', 'harness error', 'harness killed', 'another account')   # outside the run (M1)


def attempts(story, side, k, rows):
    return sum(1 for r in rows if (r['story'], r['side'], r['k']) == (story, side, k) and not r.get('check')
               and (r.get('excluded') not in NOT_AN_ATTEMPT
                    or (r.get('excluded') == 'harness error' and r.get('end'))))    # the session ran and spent (F3)


def run_slot(story, side, k, check=False, repo=REPO, timeout=None):
    if story not in STORIES or side not in SIDES or not 1 <= k <= PER_SIDE:
        raise ValueError(f'not a slot of the plan: {story} {side} {k}')
    timeout = TIMEOUT_S if timeout is None else timeout
    rid = run_id(story, side, k, check)
    facts = story_facts(repo, story, STORIES[story])
    config_dir = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(HOME, '.claude')
    n_try = attempts(story, side, k, load()) + 1
    # a neutral folder, one per attempt: the session sees its path, so it must not say lean or full
    folder = 'r' + hashlib.sha256(f'{rid}|{n_try}|{time.time_ns()}'.encode()).hexdigest()[:10]
    run_dir = os.path.join(SCRATCH, folder)
    dest = os.path.join(run_dir, 'StockAgent')
    name = 'replay-' + folder
    row = {'id': rid, 'story': story, 'side': side, 'k': k, 'attempt': n_try, 'check': check, 'started': now(),
           'parent': facts['parent'][:12], 'real': facts['real'][:12], 'model': MODEL, 'effort': EFFORT,
           'claude': claude_version(), 'entrypoint': 'interactive tmux', 'config': config_dir, 'folder': folder}
    if not check and os.path.realpath(config_dir) != os.path.realpath(PILOT_CONFIG):   # the accounts differ in connectors (M3, A1)
        row.update(error=f'the pilot runs on {PILOT_CONFIG}, not {config_dir}', excluded='another account', finished=now())
        return row
    try:
        lock = take_lock()
    except RuntimeError as e:                   # another run's lock is not ours to touch
        row.update(error=str(e), excluded='harness error', finished=now())
        return row
    old = {sg: signal.signal(sg, _die) for sg in (signal.SIGTERM, signal.SIGHUP)}
    t0 = time.time()
    main_before = _main_state(repo)
    killed = None
    try:
        clean_stale()
        os.makedirs(run_dir)
        prepare(repo, facts, dest)
        row['held_back_absent'] = all(not os.path.exists(os.path.join(dest, t)) for t in facts['added'])
        settings = make_settings(side, os.path.join(run_dir, 'settings.json'), run_dir)
        script = build_script(side, settings, facts['card'], dest, run_dir, config_dir)
        tmux('kill-session', '-t', '=' + name)
        started = tmux('new-session', '-d', '-s', name, '-x', '200', '-y', '50', '-c', dest, script)
        if started.returncode:
            raise RuntimeError('tmux: ' + started.stderr.strip()[:200])
        row['end'] = watch(name, run_dir, config_dir, dest, timeout, t0, row)
        row['seconds'] = round(time.time() - t0)
        tmux('kill-session', '-t', '=' + name)
        path = transcript_of(config_dir, dest, since=t0 - 5)
        row['measured'] = bool(path)
        if path:
            row.update(measure(path))
            row['missing_tools'] = missing_tools(path)
            row['failed_searches'] = failed_searches(path)
            row['said_done'] = said_done(path)
            row['level_matches_side'] = (row.get('level') == 'lean') == (side == 'lean') if row.get('level') else None
        row.update(change_size(dest, facts['parent']))
        row.update(quality(repo, facts, dest))
        row['excluded'] = exclusion(row)
    except SystemExit as e:                     # SIGTERM or SIGHUP (the phase that started us ended): a row, no attempt (M6)
        row['error'] = f'killed ({e.code})'
        row['excluded'] = 'harness killed'
        killed = e
    except Exception as e:                      # a harness fault is a result: counts, no content
        row['error'] = f'{type(e).__name__}: {str(e)[:200]}'
        row['excluded'] = 'harness error'
    finally:
        for sg in old:
            signal.signal(sg, signal.SIG_IGN)      # a second signal must not cut the clean-up or the row (F8)
        row.setdefault('excluded', 'harness killed')       # interrupted before it was judged: never a counted row (F1)
        tmux('kill-session', '-t', '=' + name)     # the session never outlives the run
        if os.path.isdir(dest):
            remove_copy(dest)
        shutil.rmtree(run_dir, ignore_errors=True)
        row['main_checkout_changed'] = _main_state(repo) != main_before      # a session must not touch the real checkout (L9)
        row['finished'] = now()
        os.makedirs(OUT, exist_ok=True)
        with open(CHECKS if check else RESULTS, 'a') as fh:     # written under the lock: a second run sees it (L5)
            fh.write(json.dumps(row) + '\n')
        for sg, h in old.items():
            signal.signal(sg, h)
        os.close(lock)
    if killed:
        raise killed
    return row


def _main_state(repo):
    return (git(repo, 'rev-parse', 'HEAD', check=False).strip(), git(repo, '--no-optional-locks', 'status', '--porcelain', check=False))   # writes nothing there (F4)


def clean_stale():
    """Called with the lock held, so no other run exists: a harness killed hard (SIGKILL, out of
    memory) leaves its tmux session and its folder; both go (R4). Transcripts under the config
    folder's projects/ stay (R6)."""
    folders = [d for d in (os.listdir(SCRATCH) if os.path.isdir(SCRATCH) else []) if re.fullmatch(r'r[0-9a-f]{10}', d)]
    for line in tmux('list-sessions', '-F', '#{session_name}').stdout.splitlines():
        if line.startswith('replay-') and line[len('replay-'):] in folders:   # only a session whose folder is ours:
            tmux('kill-session', '-t', '=' + line)                           # a test's must not end a live pilot's
    for d in folders:
        shutil.rmtree(os.path.join(SCRATCH, d), ignore_errors=True)


def _die(signum, frame):
    raise SystemExit(128 + signum)               # so run_slot's finally ends the session and cleans up


def exclusion(row):
    """The plan's exclusion rules (fixed before the first run). None = the run counts."""
    end = row.get('end')
    if row.get('level_matches_side') is False:               # first: a mis-started run says nothing about its side (L1)
        return 'the start was not the side drawn'
    if end == 'limit':
        return 'usage limit'
    if end in ('failure', 'crash', 'timeout', 'stalled'):
        return {'failure': 'api failure', 'crash': 'crash'}.get(end, end)
    if not row.get('measured') or row.get('n', 0) < 3:
        return 'no usable transcript or fewer than 3 calls'
    if row.get('level') is None:                             # the tool list was not readable: the start is unverified (L2)
        return 'the start could not be read'
    if 'servers' in row and set(row['servers']) != SERVERS[row['side']]:    # F2: not the start the plan compares
        return "the connectors were not the start's"
    if row.get('late_tools'):                                # they would sit in this run's W, not in its S (F2)
        return 'the tool list changed after the start'
    if row.get('W', 0) <= 0:
        return 'no task work measured'
    if row.get('commits_off_head'):                          # the checks would run on a tree without the work (A3)
        return 'work committed off the checked-out branch'
    if row.get('commits', 0) == 0:
        return 'nothing committed'
    if row.get('said_done') is False:
        return 'ended without saying DONE after a nudge'
    if row.get('nudged'):                                    # the nudge's wait and turn would be in W, n and seconds (F1)
        return 'needed a nudge to finish'
    return None


def load(path=None):
    path = path or RESULTS
    rows = []
    if os.path.exists(path):
        with open(path) as fh:
            for line in fh:
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
    return rows


def counted(rows):
    """The runs that count: not excluded, not a trial, and the latest one for a slot."""
    first = {}
    for r in rows:      # the first counted row of a slot stands (M5); rows of a story no longer in the plan do not (M7)
        if not r.get('excluded') and not r.get('check') and r.get('W', 0) > 0 and r.get('story') in STORIES:
            first.setdefault((r['story'], r['side'], r['k']), r)
    return list(first.values())


def tq(df):
    ks = sorted(T95)
    return T95[max(k for k in ks if k <= df)] if df >= 1 else float('inf')


def analyse(rows):
    """Per story d = mean log W lean - mean log W full; sigma pooled over every story and side with
    2+ runs; the mean d with its one-sided 95% upper bound (the larger of two: from sigma, and from
    the spread of the d's between stories), N = 6.18 sigma^2 / 0.0091."""
    rows = counted(rows)
    by = {}
    for r in rows:
        by.setdefault((r['story'], r['side']), []).append(math.log(r['W']))
    ss = df = 0
    for v in by.values():
        if len(v) > 1:
            m = st.mean(v)
            ss += sum((x - m) ** 2 for x in v)
            df += len(v) - 1
    sigma = math.sqrt(ss / df) if df else None
    d = {}
    for s in sorted({k[0] for k in by}):
        if (s, 'lean') in by and (s, 'full') in by:
            d[s] = st.mean(by[(s, 'lean')]) - st.mean(by[(s, 'full')])
    out = {'cells': {f'{k[0]} {k[1]}': [round(math.exp(x)) for x in v] for k, v in by.items()},
           'sigma': sigma, 'sigma_df': df, 'd': d}
    if d:
        k = len(d)
        dbar = st.mean(d.values())
        runs_per = [min(len(by[(s, 'lean')]), len(by[(s, 'full')])) for s in d]
        out['d_mean'] = dbar
        ub = []
        if sigma is not None:
            se = sigma * math.sqrt(sum(2 / r for r in runs_per)) / k
            ub.append(dbar + tq(df) * se)
        if k > 1:
            ub.append(dbar + tq(k - 1) * st.stdev(d.values()) / math.sqrt(k))
        out['upper95'] = max(ub) if ub else None
        out['margin'] = MARGIN
    if sigma is not None:
        out['N'] = math.ceil(6.18 * sigma ** 2 / 0.0091)
    return out


def verdict(rows, planned=None):
    """The plan's pass rule (owner's priority of 7 Dec: parity first). Returns (passed | failed |
    undecided, the reasons, the analysis). Accuracy gates 1-3 may fail it at once; the rest waits
    for the runs the plan calls for (the pilot's, then the N stories sigma asks for)."""
    a = analyse(rows)
    use = counted(rows)
    why, fails = [], []
    by = {}
    for r in use:
        by.setdefault(r['story'], {'lean': [], 'full': []})[r['side']].append(r)

    def passed_tests(r):
        return bool(r.get('tests')) and r['tests'].get('exit') == 0

    def passed_guards(r):
        return all(v in (0, 'absent') for v in (r.get('guards') or {}).values())
    # 1. same results; 2. same checks: per story, once all its runs are in (lean passes at least as
    # often, and no lean run fails where every full run passes)
    for what, ok in (('held-back tests', passed_tests), ('guards', passed_guards)):
        for story, g in sorted(by.items()):
            lean, full = g['lean'], g['full']
            if len(lean) < PER_SIDE or len(full) < PER_SIDE:
                continue
            lr, fr = sum(map(ok, lean)) / len(lean), sum(map(ok, full)) / len(full)
            lean_only = any(not ok(r) for r in lean) and all(ok(r) for r in full)
            if lr < fr or lean_only:
                fails.append(f'{what} in {story}: lean pass {lr:.2f}, full {fr:.2f}')
    # 3. nothing missing. Judged at once only on what the lean start removed (the Artifact tools, the
    # connectors, the engineering plugin: a name or a failed search naming them). The card's wider
    # wording, any missing-tool error of a kind no full run has, compares with the full runs, so it
    # waits until the planned runs are in (the same slip on both sides is the agent's, not the start's).
    # This reading differs from the card's words and is recorded in the receipt (R2).
    # (all measured lean runs, excluded ones too: a run cut short for lacking a tool is the evidence; only
    # a harness fault and a start that was not the side drawn say nothing about the start)
    seen = [r for r in rows if not r.get('check') and r['side'] == 'lean' and r.get('story') in STORIES
            and r.get('excluded') not in ('harness error', 'harness killed', 'another account',
                                          'the start was not the side drawn', 'the start could not be read',
                                          "the connectors were not the start's")]
    gone = [h for r in seen for h in removed_hits(r)]
    if gone:
        fails.append(f'lean runs reached for what the lean start removes: {sorted(set(gone))}')
    elif planned is None or len(use) >= planned:
        full_names = {m for r in use if r['side'] == 'full' for m in r.get('missing_tools') or []}
        miss = [m for r in use if r['side'] == 'lean' for m in r.get('missing_tools') or [] if m not in full_names]
        if miss:
            fails.append(f'missing-tool errors only in lean runs: {sorted(set(miss))}')
    if planned is None or len(use) >= planned:      # accuracy-type exclusions falling more on lean than on full
        ex = {sd: sum(1 for r in rows if not r.get('check') and r['side'] == sd and r.get('excluded') in ACCURACY_EXCLUSIONS)
              for sd in ('lean', 'full')}
        if ex['lean'] > ex['full']:
            fails.append(f"runs excluded for not finishing the work: lean {ex['lean']}, full {ex['full']}")
    why.append('accuracy gates ' + ('FAILED: ' + '; '.join(fails) if fails else 'hold so far'))
    # 4. task work; 5. calls and time (means over all counted runs)
    if a.get('upper95') is not None:
        why.append(f"task work: upper bound {a['upper95']:.3f} vs log 1.10 = {MARGIN:.3f}")
    ratio = {}
    for key in ('n', 'seconds'):
        l = [r[key] for r in use if r['side'] == 'lean' and r.get(key)]
        f = [r[key] for r in use if r['side'] == 'full' and r.get(key)]
        if l and f:
            ratio[key] = st.mean(l) / st.mean(f)
            why.append(f'mean {key} lean/full {ratio[key]:.3f} (limit 1.10)')
    if fails:
        return 'failed', why, a
    k = len(a.get('d', {}))
    if planned is not None and len(use) < planned:
        return 'undecided', why + [f'{len(use)} of {planned} planned runs counted'], a
    if a.get('upper95') is None or 'N' not in a:
        return 'undecided', why + ['no story has runs on both sides yet'], a
    if a['N'] > N_CAP:
        return 'failed', why + [f"sigma {a['sigma']:.3f} needs N = {a['N']} stories, over {N_CAP}: parity cannot be proven; the full start is kept"], a
    if a['N'] > k:
        return 'undecided', why + [f"N = {a['N']} stories needed, {k} done: {a['N'] - k} more"], a
    ok = a['upper95'] < MARGIN and all(v <= 1.10 for v in ratio.values())
    return ('passed' if ok else 'failed'), why, a


# ---- command line -----------------------------------------------------------------------------------

def undone(rows=None):
    """The slots still to run, in the balanced order; a slot given up after MAX_ATTEMPTS is not one."""
    rows = load() if rows is None else rows
    done = {(r['story'], r['side'], r['k']) for r in counted(rows)}
    return [s for s in draw() if s not in done and attempts(*s, rows) < MAX_ATTEMPTS]


def given_up(rows=None):
    rows = load() if rows is None else rows
    done = {(r['story'], r['side'], r['k']) for r in counted(rows)}
    return [s for s in draw() if s not in done and attempts(*s, rows) >= MAX_ATTEMPTS]


def exclusions(rows):
    out = {}
    for r in rows:
        if r.get('excluded') and not r.get('check'):
            key = f"{r['side']}: {r['excluded']}"
            out[key] = out.get(key, 0) + 1
    return out


def main(argv):
    cmd = argv[1] if len(argv) > 1 else 'order'
    if cmd == 'order':
        todo, gone = set(undone()), set(given_up())
        for i, s in enumerate(draw(), 1):
            print(f"{i:2} {s[0]} {s[1]:4} {s[2]} {'' if s in todo else ('given up' if s in gone else 'done')}")
    elif cmd == 'run':
        story, side, k = argv[2], argv[3], int(argv[4])
        slot = (story, side, k)
        if '--check' not in argv and slot not in undone():      # a counted or given-up slot is not run again by hand (M5)
            print(f'{slot} is counted or given up; use --check for a trial')
            return 2
        print(json.dumps(run_slot(story, side, k, check='--check' in argv)))
    elif cmd == 'next':
        mx = int(argv[argv.index('--max') + 1]) if '--max' in argv else 1
        for _ in range(mx):                       # an excluded slot comes up again at once, in its place
            todo = undone()
            if not todo:
                print('nothing left to run')
                break
            row = run_slot(*todo[0])
            print(f"{row['id']} (attempt {row.get('attempt')}): excluded={row.get('excluded')} W={row.get('W')} "
                  f"n={row.get('n')} seconds={row.get('seconds')}", flush=True)
            if row.get('excluded') in ('usage limit', 'api failure', 'the start was not the side drawn', 'crash',
                                       'another account', 'the start could not be read',
                                       "the connectors were not the start's") or row.get('error'):
                print('stopping; the next call carries on')
                break
    elif cmd == 'report':
        v, why, a = verdict(load(), planned=len(draw()))
        print(json.dumps(a, indent=1, default=str))
        print(v, '; '.join(why))
        print('excluded runs:', exclusions(load()) or 'none', '| slots given up:', given_up() or 'none')
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
