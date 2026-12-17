#!/usr/bin/env python3
"""Token use per Claude session on this box, counts only (no content). Owner, 3 Dec 2026 (TOKEN-1).
Usage: python3 -I token_report.py [days=3] [--since "YYYY-MM-DD HH:MM" (IST)]
       python3 -I token_report.py --phase <transcript.jsonl>      one phase's line (TOKEN-2)
       python3 -I token_report.py --stories [--since "YYYY-MM-DD HH:MM"]    cost per story (TOKEN-3)
       python3 -I token_report.py --cost [--since "..."] [--each]   cost per ACCEPTED story (EFF-50)
--stories adds up every 'continue' phase of a story (implement, hand over, review), which it reads
from the phase's last SESSION_LOG header ("### <date> · <story> · ..."), and sizes the story from
its commits on main: files and lines changed and tests added, leaving out planning records and the
generated map. Accepted means 'done' in STATE.json. --since keeps stories with a phase begun at or
after that time, and still counts all of their phases.
       python3 -I token_report.py --ab       lever A: full start against lean start (TOKEN-3)
A phase's side is runs/<id>.lean, written by the runner while LEAN_START is on or ab: 'on' (lean)
or 'full'; any other word is no record. A story is on a side when every one of its phases ran that
way. A missing-tool error is a call to a tool or skill the session did not have, or a tool search
that found nothing, in the phase or its subagents. 'Context at call 2' is the median over a side's
phases of what the second model call read: the fixed start itself, little moved by a story's size.
--cost reads logs/harness.db (agentlog.py fills it, every 30 minutes; it outlives the transcripts)
and prices every model call, subagents included, at API prices: on a subscription that measures use,
it is not a bill. A story's cost is all its phases, on both accounts; its name is the whole id in the
summary header. Accepted means 'done' in STATE.json. Workflow is the lane, who built and who checked.
'Where it comes from' is an estimate (tool output is shared out by its length); the rest is counted.

--since counts only sessions that began at or after that time.   Reads ~/.claude*/projects/-home-coder-project-StockAgent/*.jsonl.

A transcript writes one line per block of a reply, each repeating that call's whole usage. Until
TOKEN-2 (5 Dec 2026) every line was counted as a call, so calls, re-read and output read about
twice the truth (peak did not). They are now counted once per model call; the report also prints
them the old way, which is what the baselines were measured in:
baseline 3 Dec 2026 (43 'continue' phases): median 259 calls, 355K peak context, 55M tokens re-read.
Subagents write their own transcripts and are not counted, as before."""
import glob, json, os, re, sqlite3, statistics as st, subprocess, sys, time
from collections import Counter
from datetime import datetime, timedelta, timezone


IST = timezone(timedelta(hours=5, minutes=30))
SESSIONS = ('~/.claude/projects/-home-coder-project-StockAgent/',
            '~/.claude-b/projects/-home-coder-project-StockAgent/')
REPO = '/home/coder/project/StockAgent'
# "### 2026-12-05 19:16 IST · FIX-045 · fresh review · ..." (the time is sometimes left out)
HEADER = re.compile(r'^\s*### \d{4}-\d\d-\d\d[^\n·]*·([^\n·]+)·', re.M)
STORY = re.compile(r'\b[A-Z]{2,}\d*-\d+')
NOT_SIZE = ('docs/planning/', 'docs/architecture-map/')          # records, and what a tool writes
PY_TEST = re.compile(r'^([+-])\s*(?:async\s+)?def\s+(test_\w+)')
JS_TEST = re.compile(r'^([+-])\s*(?:test|it)\(\s*([\'"`])(.+?)\2')


MISSING = re.compile(r'\s*(?:<tool_use_error>)?\s*(?:Error: )?(?:No such tool available|Unknown skill)'
                     r'(?::\s*([\w:.-]{1,60}))?')
RUNS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'runs')
NEEDED = 4                                       # accepted stories with files, on each side


def missing_tools(path):
    """The missing-tool errors in a phase's transcript and its subagents', one name each ('ToolSearch'
    for a search that found nothing, 'unnamed' where the error names none). Only a tool's own answer
    counts, so a phase that reads this file or a transcript is not charged for the words."""
    missing = []
    for name in [path, *glob.glob(path.removesuffix('.jsonl') + '/subagents/*.jsonl')]:
        searches = set()
        with open(name, errors='ignore') as fh:
            for line in fh:
                if 'tool_' not in line:
                    continue
                try:
                    content = (json.loads(line).get('message') or {}).get('content')
                except (ValueError, AttributeError):
                    continue
                for block in content if isinstance(content, list) else []:
                    if not isinstance(block, dict):
                        continue
                    if block.get('type') == 'tool_use' and block.get('name') == 'ToolSearch':
                        searches.add(block.get('id'))
                    elif block.get('type') == 'tool_result':
                        said = block.get('content')
                        if isinstance(said, list):
                            said = ' '.join(str(x.get('text', '')) for x in said if isinstance(x, dict))
                        said = said if isinstance(said, str) else ''
                        refused = block.get('is_error') and MISSING.match(said)
                        if refused:
                            missing.append((refused.group(1) or 'unnamed').rstrip('.'))
                        elif (block.get('tool_use_id') in searches
                              and said.lstrip().startswith('No matching deferred tools found')):
                            missing.append('ToolSearch')
    return missing


def sides(runs):
    """{session name: 'on' (lean start) or 'full'} from what the runner wrote per phase. A record
    holding anything else (a runner loaded before this wrote 'off' with no A/B) is not one."""
    found = {}
    for record in glob.glob(os.path.join(runs, '*.lean')):
        try:
            with open(record) as fh:
                side = fh.read().strip()
            if side not in ('on', 'full'):
                continue
            with open(record.removesuffix('.lean') + '.transcript') as fh:
                found[os.path.basename(fh.read().strip()).removesuffix('.jsonl')] = side
        except OSError:
            continue                             # a phase that wrote no transcript spent nothing
    return found


def story_side(phases, lean):
    """'on' or 'full' when every phase ran that way, 'mixed' otherwise, None when none was recorded."""
    found = {lean.get(s['name']) for s in phases}
    if found == {None}:
        return None
    return found.pop() if len(found) == 1 else 'mixed'


def header_story(text):
    """The story named by the last summary header in a text, or None."""
    found = None
    for match in HEADER.finditer(text):
        name = STORY.search(match.group(1))
        found = name.group(0) if name else found
    return found


def read_session(path):
    """{'first': the first user text, 'began': time or None, 'calls', 'out', 'peak', 'reread':
    once per model call, 'lines': the same four counted per transcript line, 'story': the story of
    the phase's last summary header (its reply first, else what it wrote to SESSION_LOG.md)}."""
    first = began = said = wrote = None
    calls, lines = {}, [0, 0, 0, 0]          # id -> (out, context, reread); calls, out, peak, reread
    with open(path, errors='ignore') as fh:
        for number, line in enumerate(fh):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if not isinstance(d, dict):
                continue
            if began is None and d.get('timestamp'):
                began = datetime.fromisoformat(d['timestamp'].replace('Z', '+00:00'))
            if d.get('type') == 'user' and first is None:
                m = (d.get('message') or {}).get('content'); first = m if isinstance(m, str) else ''
            if d.get('type') != 'assistant' or d.get('isSidechain'):
                continue
            message = d.get('message') or {}
            content = message.get('content')
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict):
                    continue
                if block.get('type') == 'text':
                    said = header_story(block.get('text') or '') or said
                elif block.get('type') == 'tool_use' and isinstance(block.get('input'), dict):
                    texts = [v for v in block['input'].values() if isinstance(v, str)]
                    if any('SESSION_LOG' in v for v in texts):
                        wrote = header_story('\n'.join(texts)) or wrote
            u = message.get('usage') or {}
            read, written = u.get('cache_read_input_tokens', 0), u.get('cache_creation_input_tokens', 0)
            context = u.get('input_tokens', 0) + read + written
            if not context:                  # no usage, or a line Claude Code writes itself
                continue
            out = u.get('output_tokens', 0)
            lines = [lines[0] + 1, lines[1] + out, max(lines[2], context), lines[3] + read]
            calls[message.get('id') or f'line {number}'] = (out, context, read)   # the last line holds
    rows = list(calls.values())
    start = rows[min(1, len(rows) - 1)][1] if rows else 0     # the second call: connectors are in by then
    return {'name': os.path.basename(path).removesuffix('.jsonl'), 'path': path, 'first': first, 'began': began, 'story': said or wrote, 'start': start, 'calls': len(calls),
            'out': sum(r[0] for r in rows), 'peak': max((r[1] for r in rows), default=0),
            'reread': sum(r[2] for r in rows),
            'lines': dict(zip(('calls', 'out', 'peak', 'reread'), lines))}


def phase_line(s):
    return (f"{s['calls']} calls · peak context {s['peak']/1e3:.0f}K · re-read {s['reread']/1e6:.1f}M"
            f" · output {s['out']/1e3:.0f}K")


def medians(rows):
    m = {k: st.median(r[k] for r in rows) for k in ('calls', 'out', 'peak', 'reread')}
    return (f"calls {m['calls']:.0f}, output incl. thinking {m['out']/1e3:.0f}K, "
            f"peak context {m['peak']/1e3:.0f}K, re-read {m['reread']/1e6:.1f}M")


def session_files():
    files = []
    for d in SESSIONS:
        files += glob.glob(os.path.expanduser(d) + '*.jsonl')
    return files


def story_sizes(repo, since):
    """{story: {'files', 'lines', 'tests'}} from the commits on main (no merges) since `since`
    whose subject names the story first. Tests added: test names the diffs add less those they
    remove, so a moved or edited test is not a new one."""
    done = subprocess.run(
        ['git', '-C', repo, '-c', 'core.quotepath=off', 'log', 'main', '--no-merges', '--no-renames',
         f'--since={since.isoformat()}', '--format=%x01%s', '--numstat', '-p', '-U0', '--',
         '.', *[f':(exclude){folder}' for folder in NOT_SIZE]],
        capture_output=True, text=True, errors='replace', timeout=60)
    if done.returncode:
        raise RuntimeError(done.stderr.strip().splitlines()[-1] if done.stderr.strip() else 'git failed')
    found, story, test_file = {}, None, False
    for line in done.stdout.split('\n'):
        if line.startswith('\x01'):
            name = STORY.search(line)
            story, test_file = (name.group(0) if name else None), False
            continue
        if story is None:
            continue
        row = found.setdefault(story, {'files': set(), 'lines': 0, 'added': Counter(), 'removed': Counter()})
        stat = re.match(r'^(\d+|-)\t(\d+|-)\t(.+)$', line)
        if stat:
            row['files'].add(stat.group(3))
            row['lines'] += sum(int(n) for n in stat.groups()[:2] if n != '-')
        elif line.startswith('diff --git '):
            target = line.rsplit(' b/', 1)[-1]
            test_file = target.startswith('tests/') or '.test.' in target or '.spec.' in target
        elif test_file:
            match = PY_TEST.match(line) or JS_TEST.match(line)
            if match:
                row['added' if match.group(1) == '+' else 'removed'][match.group(match.lastindex)] += 1
    return {name: {'files': len(r['files']), 'lines': r['lines'],
                   'tests': sum((r['added'] - r['removed']).values())} for name, r in found.items()}


def accepted_stories(repo):
    with open(os.path.join(repo, 'docs/planning/PI-2026-09/STATE.json')) as fh:
        return {t['id'] for t in json.load(fh)['tasks'] if t.get('status') == 'done'}


def gather(sessions, since, repo):
    """(rows, phases that name no story). A row: a story with all its phases, its size and whether
    it is accepted."""
    stories, unnamed = {}, []
    for s in sessions:
        if s['story']:
            stories.setdefault(s['story'], []).append(s)
        elif since is None or (s['began'] and s['began'] >= since):
            unnamed.append(s)
    if since:
        stories = {k: v for k, v in stories.items() if any(s['began'] and s['began'] >= since for s in v)}
    if not stories:
        return [], unnamed
    began = [s['began'] for v in stories.values() for s in v if s['began']]
    try:
        sizes = story_sizes(repo, min(began) - timedelta(days=1)) if began else {}
        accepted = accepted_stories(repo)
    except (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError) as exc:
        sys.exit(f'the repository cannot be read, so no story can be sized or called accepted: {exc}')
    rows = []
    for name, phases in sorted(stories.items(), key=lambda kv: min(str(s['began']) for s in kv[1])):
        rows.append({'story': name, 'phases': phases, 'accepted': name in accepted,
                     'total': {k: sum(s[k] for s in phases) for k in ('calls', 'out', 'reread')},
                     'size': sizes.get(name) or {'files': 0, 'lines': 0, 'tests': 0}})
    return rows, unnamed


def story_report(sessions, since, repo, lean):
    """The lines of --stories. `sessions`: every phase on the box, however old."""
    rows, unnamed = gather(sessions, since, repo)
    if not rows:
        return ['no stories in range']
    out, taken = [], []
    for row in rows:
        name, phases, total, size = row['story'], row['phases'], row['total'], row['size']
        side = story_side(phases, lean)
        per = f"{total['reread'] / size['files'] / 1e6:.1f}M per file" if size['files'] else 'no files in this repository'
        out.append(f"{name}: {len(phases)} phase{'s' * (len(phases) != 1)} · re-read {total['reread']/1e6:.1f}M"
                   f" · {total['calls']} calls · output {total['out']/1e3:.0f}K · {size['files']} files"
                   f" · {size['lines']} lines · {size['tests']} tests added · {per}"
                   f" · {'accepted' if row['accepted'] else 'not accepted'}"
                   + (f" · start {'lean' if side == 'on' else side}" if side else ''))
        if row['accepted']:
            taken.append((total['reread'], size['files']))
    if taken:
        sized = [(r, f) for r, f in taken if f]
        line = (f"accepted stories: {len(taken)} · median re-read per story "
                f"{st.median(r for r, _ in taken)/1e6:.1f}M")
        if sized:
            line += (f" · by size {sum(r for r, _ in sized)/sum(f for _, f in sized)/1e6:.1f}M per file changed"
                     f" ({len(sized)} stories with files)")
        out.append(line)
    if unnamed:                       # a phase cut off before its summary: its story reads too cheap
        out.append(f"phases that name no story in a summary header, in no line above: {len(unnamed)}, "
                   f"re-read {sum(s['reread'] for s in unnamed)/1e6:.1f}M: "
                   + ', '.join(f"{s['began'].astimezone(IST):%d %b %H:%M} {s['name'][:8]} "
                               f"{s['reread']/1e6:.1f}M" for s in sorted(unnamed, key=lambda s: str(s['began']))
                               if s['began']))
    out.append('subagents (reviews and checks they run) are not counted')
    return out


def ab_report(sessions, repo, lean):
    """The lines of --ab: what the card's pass rule can be read from here."""
    rows, _ = gather(sessions, None, repo)
    out, per_file, start, ready = [], {}, {}, True
    for side, label in (('on', 'lean start'), ('full', 'full start')):
        ran = [s for s in sessions if lean.get(s['name']) == side]
        stories = [r for r in rows if r['accepted'] and story_side(r['phases'], lean) == side]
        sized = [r for r in stories if r['size']['files']]
        missing = Counter(name for s in ran for name in missing_tools(s['path']))
        line = f"{label}: {len(ran)} phases, missing-tool errors {sum(missing.values())}"
        if missing:
            line += f" ({', '.join(f'{name} x{n}' for name, n in sorted(missing.items()))})"
        if ran:
            start[side] = st.median(s['start'] for s in ran)
            line += f" · median context at call 2 {start[side]/1e3:.1f}K"
        line += f" · accepted stories with files {len(sized)} of {NEEDED}"
        if sized:
            files = sum(r['size']['files'] for r in sized)
            per_file[side] = sum(r['total']['reread'] for r in sized) / files
            line += (f" ({', '.join(r['story'] for r in sized)}) · re-read {per_file[side]/1e6:.2f}M per file"
                     f" changed · tests added per story {sum(r['size']['tests'] for r in sized)/len(sized):.1f}")
        ready = ready and len(sized) >= NEEDED
        out.append(line)
    mixed = [r['story'] for r in rows if story_side(r['phases'], lean) == 'mixed']
    if mixed:
        out.append(f"in neither side (phases of both kinds, or from before the A/B): {', '.join(sorted(mixed))}")
    if len(start) == 2:   # the cost bar (owner, 6 Dec 2026): lean at least 5K below full at call 2
        out.append(f"lean starts {(start['full'] - start['on'])/1e3:.1f}K below full at call 2"
                   " (the card asks for at least 5K)")
    if len(per_file) == 2:
        out.append(f"lean costs {(1 - per_file['on'] / per_file['full']) * 100:.0f}% less per file changed"
                   " (reported, not judged)")
    out.append('ready to decide: yes (the card\'s pass rule; reviews and reopenings are read from the receipts)'
               if ready else 'ready to decide: no')
    return out

# --- EFF-50: cost per accepted story, from logs/harness.db ---------------------------------------

DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'logs', 'harness.db')
TITLE = re.compile(r'^\s*### \d{4}-\d\d-\d\d[^\n·]*·([^\n]+)', re.M)
# The whole id: HARNESS-UI-1, PORT-UI-1 and UI-1 are three stories (STORY above reads all as UI-1).
WHOLE_ID = re.compile(r'(?<![\w-])[A-Z]{2,}\d*(?:-[A-Z]{2,})*-\d+')
TYPES = ('fresh input', 'cache write', 'cache read', 'output')
CHARS_PER_TOKEN = 3.5            # used only when no call is large enough to measure it from


def short(model):
    """'claude-opus-5-5' -> 'opus'."""
    parts = (model or 'unknown').split('-')
    return parts[1] if len(parts) > 1 and parts[0] == 'claude' else parts[0]


def source(name, target):
    """What put a tool's output into the context (the categories of logs/token-split)."""
    t = target or ''
    if name == 'Read':
        if 'CLAUDE.md' in t or 'MEMORY' in t or '/memory/' in t:
            return 'read: memory'
        if 'tests/' in t or 'test_' in t:
            return 'read: tests'
        if t.endswith(('.png', '.jpg')):
            return 'read: screenshots'
        if 'docs/' in t or t.endswith('.md') or 'STATE.json' in t:
            return 'read: planning and docs'
        return 'read: source code'
    if name == 'Bash':
        if re.search(r'guarded_suite|pytest|playwright|last_suite|guard\.log', t):
            return 'shell: tests and suite'
        if re.search(r'\bgit\b', t):
            return 'shell: git'
        if re.search(r'STATE\.json|HANDOFF|SESSION_LOG|BACKLOG|stories/|evidence/|\.md\b', t):
            return 'shell: planning and docs'
        if re.search(r'\b(grep|rg|sed -n|cat|head|tail|find|ls|awk)\b', t):
            return 'shell: search and print code'
        return 'shell: other'
    if name in ('Edit', 'Write'):
        return 'edit and write'
    if name == 'Agent':
        return 'subagent reports'
    return 'other tools: ' + ('mcp' if name.startswith('mcp') else name)


def read_log(path):
    """Everything the cost report needs from harness.db, opened read only."""
    if not os.path.isfile(path):
        sys.exit(f'no harness log at {path}: run agentlog.py collect')
    db = sqlite3.connect(f'file:{path}?mode=ro', uri=True)
    try:
        log = {'prices': {r[0]: r[1:6] for r in db.execute('SELECT * FROM prices')},
               'collected': next((v for v, in db.execute("SELECT value FROM meta WHERE key='last_collect'")), 'never'),
               'phases': db.execute('SELECT run_id, session_id, kind, started FROM phases').fetchall(),
               'sessions': {r[0]: {'parent': r[1], 'kind': r[2], 'started': r[3], 'cost': r[4]} for r in
                            db.execute('SELECT session_id, parent_id, kind, started, cost_usd FROM sessions')},
               'continued': {sid for sid, in db.execute("SELECT session_id FROM qa WHERE n=1 AND question='continue'")},
               'calls': {}, 'tools': {}, 'answers': {}, 'titles': {}}
        for sid, *call in db.execute('SELECT session_id, n, model, input, cache_write_5m, cache_write_1h, '
                                     'cache_read, output FROM calls ORDER BY session_id, n'):
            log['calls'].setdefault(sid, []).append(call)
        for sid, n, name, target, chars in db.execute('SELECT session_id, call_n, name, target, out_chars FROM tools'):
            log['tools'].setdefault(sid, {}).setdefault(n, []).append((name, target, chars or 0))
        for sid, answer in db.execute('SELECT session_id, answer FROM qa ORDER BY session_id, n'):
            log['answers'].setdefault(sid, []).append(answer or '')
        for run, title in db.execute('SELECT run_id, title FROM summaries WHERE run_id IS NOT NULL ORDER BY ts'):
            log['titles'].setdefault(run, []).append(title or '')
    finally:
        db.close()
    return log


def phase_title(log, run, sid):
    """(story, the header's fields) of a phase: the last header in its replies that names an id, else
    the last one in SESSION_LOG.md that carries its run id. (None, []) when none does. A watch read
    ('FIX-901-W1') or a header naming several stories belongs to none: (None, fields)."""
    for texts in ([m.group(1) for a in log['answers'].get(sid, []) for m in TITLE.finditer(a)],
                  log['titles'].get(run, [])):
        for text in reversed(texts):
            fields = [f.strip() for f in text.split(' · ')]
            found = list(WHOLE_ID.finditer(fields[0]))
            if found:
                one = {m.group(0) for m in found}
                watch = any(re.match(r'-[A-Z]\d', fields[0][m.end():]) for m in found)
                return (one.pop() if len(one) == 1 and not watch else None), fields
    return None, []


def tally(log, sid):
    """One session: {'usd': {type: $}, 'tok': {type: tokens}, 'models': {model: [$, tokens]},
    'unpriced': [calls, tokens]}. A model with no price has tokens and no dollars, never a guess."""
    out = {'usd': Counter(), 'tok': Counter(), 'models': {}, 'unpriced': [0, 0]}
    for _, model, *tokens in log['calls'].get(sid, []):
        fresh, w5, w1, read, output = (t or 0 for t in tokens)
        counted = (fresh, w5 + w1, read, output)
        out['tok'].update(dict(zip(TYPES, counted)))
        row = out['models'].setdefault(short(model), [0.0, 0])
        row[1] += sum(counted)
        price = log['prices'].get(model)
        if not price:
            out['unpriced'][0] += 1
            out['unpriced'][1] += sum(counted)
            continue
        usd = (fresh * price[0], w5 * price[1] + w1 * price[2], read * price[3], output * price[4])
        out['usd'].update({k: v / 1e6 for k, v in zip(TYPES, usd)})
        row[0] += sum(usd) / 1e6
    return out


def merged(tallies):
    total = {'usd': Counter(), 'tok': Counter(), 'models': {}, 'unpriced': [0, 0]}
    for t in tallies:
        total['usd'].update(t['usd'])
        total['tok'].update(t['tok'])
        for model, (usd, tok) in t['models'].items():
            row = total['models'].setdefault(model, [0.0, 0])
            row[0] += usd
            row[1] += tok
        total['unpriced'] = [a + b for a, b in zip(total['unpriced'], t['unpriced'])]
    return total


def chars_per_token(log, ids):
    """Measured: tool output characters against the context they added, over the large ones."""
    ratios = []
    for sid in ids:
        calls, tools = log['calls'].get(sid, []), log['tools'].get(sid, {})
        for i in range(3, len(calls) - 1):
            chars = sum(x[2] for x in tools.get(calls[i][0], []))
            rest = sum(calls[i + 1][2:6]) - sum(calls[i][2:6]) - calls[i][6]
            if chars > 5000 and rest > 500:
                ratios.append(chars / rest)
    return st.median(ratios) if ratios else CHARS_PER_TOKEN


def origins(log, sid, per_token, into):
    """Adds to `into` the $ of each thing that entered the session's context: written once, then read
    again by every later call. An estimate: the shares are by length, a shrunk context is ignored."""
    calls, tools = log['calls'].get(sid, []), log['tools'].get(sid, {})
    price = log['prices'].get(calls[0][1]) if calls else None
    if not price:
        return
    w5, w1 = sum(c[3] or 0 for c in calls), sum(c[4] or 0 for c in calls)
    write = (w5 * price[1] + w1 * price[2]) / max(1, w5 + w1)
    entered = lambda tokens, later: (tokens * write + tokens * later * price[3]) / 1e6
    context = [sum(c[2:6]) for c in calls]
    first = calls[0]                                 # part of it is usually read from the cache
    into['the fixed start (first call)'] += (sum((first[i] or 0) * price[i - 2] for i in (2, 3, 4, 5))
                                             + context[0] * (len(calls) - 1) * price[3]) / 1e6
    into['output written'] += sum(c[6] or 0 for c in calls) * price[4] / 1e6
    for i in range(len(calls) - 1):
        grew, later = context[i + 1] - context[i], len(calls) - i - 2
        if grew <= 0:
            continue
        own = min(calls[i][6] or 0, grew)
        into['own output read again'] += entered(own, later)
        rest, used = grew - own, tools.get(calls[i][0], [])
        chars = sum(x[2] for x in used)
        known = min(rest, chars / per_token)
        if i < 3 and rest - known > 1500:          # connectors and skills land after the first call
            into['connectors and reminders after the first call'] += entered(rest - known, later)
        else:
            known = rest
        if not chars:
            into['reminders and notices'] += entered(known, later)
            continue
        for name, target, size in used:
            into[source(name, target)] += entered(known * size / chars, later)


def workflow_of(phases, state_lane):
    """'light · sonnet builds · opus check': the lane (the headers', else STATE's), the model of the
    building phases, and what checked it (an Opus subagent, a fresh review phase)."""
    lanes = [f[2].lower() for p in phases for f in [p['fields']] if len(f) > 2]
    lane = ('decision' if any(x.startswith('decision') for x in lanes) else
            'light' if any(x.startswith('light') for x in lanes) else state_lane)
    review = [p for p in phases if len(p['fields']) > 1
              and re.match(r'((second|third|final) )?((fresh|hard) )?review\b', p['fields'][1].lower())]
    built = [p for p in phases if p not in review] or phases
    builders = sorted({p['model'] for p in built})
    checks = (['opus check'] if any(p['opus_check'] for p in phases) else []) + (['fresh review'] if review else [])
    return lane, f"{lane} · {'+'.join(builders)} builds · {' + '.join(checks) or 'no second model'}"


def state_tasks(repo):
    """{story: (done?, lane)} from STATE.json."""
    with open(os.path.join(repo, 'docs/planning/PI-2026-09/STATE.json')) as fh:
        tasks = json.load(fh)['tasks']
    def lane(t):
        text = str(t.get('lane') or t.get('review_lane') or '').lower()
        return 'decision' if text.startswith('decision') else 'light' if text.startswith('light') else 'lane unknown'
    return {t['id']: (t.get('status') == 'done', lane(t)) for t in tasks}


def cost_stories(log, tasks, since):
    """(stories, phases naming no story, triage phases, watch-read and several-story phases, the
    sessions counted as phases that no runner phase is linked to). A story has all its phases;
    --since keeps a story with a phase of its own started then or later."""
    children = {}
    for sid, s in log['sessions'].items():
        if s['parent']:
            children.setdefault(s['parent'], []).append(sid)
    stories, unnamed, triage, shared = {}, [], [], []
    linked = {sid for _, sid, _, _ in log['phases']}
    # Phases the runner began a minute apart are linked to neither (agentlog.link_by_time).
    orphans = [sid for sid, s in log['sessions'].items()
               if sid in log['continued'] and sid not in linked and not s['parent'] and s['kind'] != 'bench']
    for run, sid, kind, started in [*log['phases'], *[(None, x, None, log['sessions'][x]['started']) for x in orphans]]:
        if sid not in log['sessions']:
            continue
        ids = [sid, *children.get(sid, [])]
        calls = log['calls'].get(sid, [])
        phase = {'run': run, 'sid': sid, 'ids': ids, 'started': started or '', 'cost': tally(log, sid),
                 'subs': merged(tally(log, x) for x in ids[1:]),
                 'model': short(calls[0][1]) if calls else 'unknown',
                 'opus_check': bool(calls) and short(calls[0][1]) != 'opus'
                 and any(short(c[1]) == 'opus' for x in ids[1:] for c in log['calls'].get(x, [])[:1])}
        story, phase['fields'] = (None, []) if kind == 'triage' else phase_title(log, run, sid)
        if story:
            stories.setdefault(story, []).append(phase)
        elif since is None or phase['started'] >= since:
            (triage if kind == 'triage' else shared if phase['fields'] else unnamed).append(phase)
    rows = []
    for name, phases in stories.items():
        if since and not any(p['started'] >= since for p in phases):
            continue
        accepted, state_lane = tasks.get(name, (False, 'lane unknown'))
        lane, workflow = workflow_of(phases, state_lane)
        total = merged(t for p in phases for t in (p['cost'], p['subs']))
        rows.append({'story': name, 'phases': phases, 'accepted': accepted, 'lane': lane, 'workflow': workflow,
                     'total': total, 'usd': sum(total['usd'].values()), 'tok': sum(total['tok'].values())})
    counted = [x for x in orphans if since is None or (log['sessions'][x]['started'] or '') >= since]
    return sorted(rows, key=lambda r: min(p['started'] for p in r['phases'])), unnamed, triage, shared, counted


def per_story(rows):
    return (f"{len(rows)} · ${st.median(r['usd'] for r in rows):.2f} median, ${st.mean(r['usd'] for r in rows):.2f} mean"
            f" · {st.median(r['tok'] for r in rows) / 1e6:.1f}M tokens median"
            f" · {st.mean(len(r['phases']) for r in rows):.1f} phases mean")


def cost_report(log, tasks, since, each):
    """The lines of --cost."""
    rows, unnamed, triage, shared, orphans = cost_stories(log, tasks, since)
    if not rows:
        return ['no stories in range']
    accepted = [r for r in rows if r['accepted']]
    story_phases = [p for r in rows for p in r['phases']]
    everything = merged(t for p in story_phases for t in (p['cost'], p['subs']))
    spent = sum(everything['usd'].values())
    usd = lambda phases: sum(sum(t['usd'].values()) for p in phases for t in (p['cost'], p['subs']))
    share = lambda value: f'{value / spent * 100:.0f}%' if spent else '-'
    out = [f"cost per accepted story, at API prices (a measure of use, not a bill) · log collected {log['collected']}"]
    if accepted:
        tokens = merged(r['total'] for r in accepted)['tok']
        loaded = spent + usd(unnamed) + usd(triage) + usd(shared)
        out += [f"accepted stories: {per_story(accepted)}",
                'their tokens per story (mean): ' + ', '.join(f"{k} {tokens[k] / len(accepted) / 1e6:.2f}M" for k in TYPES),
                f"loaded (every phase, not accepted, shared, no story and triage too; no manual chats) "
                f"per accepted story: ${loaded / len(accepted):.2f}"]
    for title, key in (('by lane', 'lane'), ('by workflow (lane, who built, who checked)', 'workflow')):
        out.append(f'accepted {title}:')
        groups = {}
        for r in accepted:
            groups.setdefault(r[key], []).append(r)
        out += [f"  {name}: {per_story(found)}" for name, found in sorted(groups.items(), key=lambda kv: -len(kv[1]))]
    out.append(f"all story phases ({len(story_phases)}, with subagents): ${spent:.2f}, by token type:")
    out += [f"  {k}: ${everything['usd'][k]:.2f} ({share(everything['usd'][k])}) · {everything['tok'][k] / 1e6:.1f}M tokens"
            for k in TYPES]
    out.append('by model and by who:')
    for who, key in (('phase session', 'cost'), ('its subagents', 'subs')):
        for model, (dollars, tokens) in sorted(merged(p[key] for p in story_phases)['models'].items(), key=lambda kv: -kv[1][0]):
            out.append(f"  {who}, {model}: ${dollars:.2f} ({share(dollars)}) · {tokens / 1e6:.1f}M tokens")
    ids = [x for p in story_phases for x in p['ids']]
    per_token, found = chars_per_token(log, ids), Counter()
    for sid in ids:
        origins(log, sid, per_token, found)
    estimated = sum(found.values())
    if estimated:
        out.append(f"where it comes from (ESTIMATE: {per_token:.1f} characters a token; "
                   f"covers {share(estimated)} of the counted dollars):")
        out += [f"  {name}: {value / estimated * 100:.1f}%" for name, value in found.most_common(12)]
    ratios = []
    for p in story_phases:
        own = log['sessions'][p['sid']]['cost']
        if own and own > 0.2:                        # Claude Code's total includes the subagents
            ratios.append(usd([p]) / own)
    if ratios:
        out.append(f"checked against Claude Code's own totals: {len(ratios)} phases, "
                   f"priced/own median {st.median(ratios):.3f}, lowest {min(ratios):.3f}, highest {max(ratios):.3f}")
    manual = [sid for sid, s in log['sessions'].items() if s['kind'] not in ('phase', 'bench') and not s['parent']
              and sid not in orphans and (since is None or (s['started'] or '') >= since)]
    manual += [sid for sid, s in log['sessions'].items() if s['parent'] in set(manual)]
    by_hand = merged(tally(log, x) for x in manual)
    trials = merged(tally(log, x) for x, s in log['sessions'].items()       # their subagents are bench too
                    if s['kind'] == 'bench' and (since is None or (s['started'] or '') >= since))
    open_rows = [r for r in rows if not r['accepted']]
    out.append(f"not in an accepted story: {len(open_rows)} stories not accepted ${sum(r['usd'] for r in open_rows):.2f}"
               f" · {len(unnamed)} phases naming no story ${usd(unnamed):.2f} · {len(triage)} triage phases ${usd(triage):.2f}"
               f" · {len(shared)} watch-read or several-story phases ${usd(shared):.2f}")
    out.append(f"not counted above: manual sessions ${sum(by_hand['usd'].values()):.2f}"
               f" · bench sessions ${sum(trials['usd'].values()):.2f}"
               f" · calls of a model with no price: {everything['unpriced'][0]} ({everything['unpriced'][1] / 1e6:.1f}M tokens)")
    lost = sum(1 for _, sid, _, started in log['phases'] if sid not in log['sessions']
               and (since is None or (started or '') >= since))
    gaps = (f"the log lacks: {lost} runner phases are linked to no session"
            f" ({len(orphans)} 'continue' sessions linked to no runner phase, counted as phases)")
    if since is None:                                # done by hand, or before the log began
        named = {r['story'] for r in rows}
        gaps += f" · {sum(1 for k, v in tasks.items() if v[0] and k not in named)} accepted stories with no phase"
    out.append(gaps)
    if each:
        out += [f"{r['story']}: ${r['usd']:.2f} · {r['tok'] / 1e6:.1f}M tokens · {len(r['phases'])} phases · "
                f"{r['workflow']} · {'accepted' if r['accepted'] else 'not accepted'}" for r in rows]
    return out


def main(args):
    if args[:1] == ['--phase']:
        if len(args) != 2:
            sys.exit('usage: token_report.py --phase <transcript.jsonl>')
        try:
            s = read_session(args[1])
        except OSError as exc:
            sys.exit(f'transcript unreadable: {exc.strerror}')
        if not s['calls']:
            sys.exit('no model calls in the transcript')
        errors = len(missing_tools(args[1]))
        print(phase_line(s) + (f' · missing-tool errors {errors}' if errors else ''))
        return
    since = None
    if '--since' in args:
        i = args.index('--since')
        since = datetime.strptime(args[i + 1], '%Y-%m-%d %H:%M').replace(tzinfo=IST)
        del args[i:i + 2]
    if args[:1] == ['--cost']:
        if args[1:] not in ([], ['--each']):
            sys.exit('usage: token_report.py --cost [--since "YYYY-MM-DD HH:MM"] [--each]')
        repo = os.environ.get('AUTOPILOT_REPO') or REPO
        try:
            log = read_log(os.environ.get('AUTOPILOT_DB') or DB)
            tasks = state_tasks(repo)
        except (OSError, ValueError, KeyError, sqlite3.Error) as exc:
            sys.exit(f'the log or STATE.json cannot be read: {exc}')
        stored = since.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if since else None
        print('\n'.join(cost_report(log, tasks, stored, args[1:] == ['--each'])))
        return
    if args[:1] in (['--stories'], ['--ab']):
        if len(args) != 1:
            sys.exit('usage: token_report.py --stories [--since "YYYY-MM-DD HH:MM"] | --ab')
        phases = [s for s in map(read_session, session_files()) if s['first'] == 'continue' and s['calls']]
        repo = os.environ.get('AUTOPILOT_REPO') or REPO
        lean = sides(os.environ.get('AUTOPILOT_RUNS') or RUNS)
        print('\n'.join(ab_report(phases, repo, lean) if args[0] == '--ab'
                        else story_report(phases, since, repo, lean)))
        return
    days = float(args[0]) if args else (time.time() - since.timestamp()) / 86400 + 1 if since else 3
    files = [f for f in session_files() if os.path.getmtime(f) > time.time() - days * 86400]
    R = []
    for f in files:
        s = read_session(f)
        # which sessions count as a phase is decided as before, so the old figures stay comparable
        if s['first'] == 'continue' and s['lines']['calls'] > 15 and (since is None or (s['began'] and s['began'] >= since)):
            R.append(s)
    if not R:
        sys.exit('no phases in range')
    print(f"{len(R)} phases in {days:g} days; median per phase, once per model call: {medians(R)}")
    print(f"the same counted per transcript line, as before TOKEN-2: {medians([r['lines'] for r in R])}"
          "  (baseline 3 Dec: 259 / 356K / 355K / 55M)")


if __name__ == '__main__':
    main(sys.argv[1:])
