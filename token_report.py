#!/usr/bin/env python3
"""Token use per Claude session on this box, counts only (no content). Owner, 3 Dec 2026 (TOKEN-1).
Usage: python3 -I token_report.py [days=3] [--since "YYYY-MM-DD HH:MM" (IST)]
       python3 -I token_report.py --phase <transcript.jsonl>      one phase's line (TOKEN-2)
       python3 -I token_report.py --stories [--since "YYYY-MM-DD HH:MM"]    cost per story (TOKEN-3)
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
--since counts only sessions that began at or after that time.   Reads ~/.claude*/projects/-home-coder-project-StockAgent/*.jsonl.

A transcript writes one line per block of a reply, each repeating that call's whole usage. Until
TOKEN-2 (5 Dec 2026) every line was counted as a call, so calls, re-read and output read about
twice the truth (peak did not). They are now counted once per model call; the report also prints
them the old way, which is what the baselines were measured in:
baseline 3 Dec 2026 (43 'continue' phases): median 259 calls, 355K peak context, 55M tokens re-read.
Subagents write their own transcripts and are not counted, as before."""
import glob, json, os, re, statistics as st, subprocess, sys, time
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
