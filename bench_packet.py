#!/usr/bin/env python3
"""What a reviewer starts from, in one file: the card, the diff with generated files out, the changed
tests' and the guards' results, and the callers of changed functions, and what changed in the card's acceptance since the card was first written
(HARNESS-42). Stands alone; it reads the
repository in the current folder.

    packet.py BASE_COMMIT CARD_FILE OUT_FILE [--keep-html]

--keep-html: only the map's built pages and model.json are left out of the diff, so
hand-written HTML and the map's documents stay in. Without it every HTML file and the map folder are left out.
"""
import ast, difflib, os, re, subprocess, sys

GENERATED = [':(exclude)docs/architecture-map', ':(exclude,glob)**/*.html']
BUILT = [f':(exclude)docs/architecture-map/{name}' for name in ('atlas.html', 'index.html', 'model.json')]
GUARDS = ['scripts/ci/check_broad_except.py', 'scripts/ci/check_deletions.py',
          'tools/architecture_map/model/check.py']
TEST_FILE = re.compile(r'(^|/)test_[^/]*\.py$')
TAIL, CALLERS = 30, 15
ACCEPTANCE = re.compile(r'^##\s+(done when|acceptance)\b', re.I)


def git(*args):
    return subprocess.run(['git', *args], capture_output=True, text=True, errors='replace').stdout


def run(args):
    try:
        r = subprocess.run([sys.executable, *args], capture_output=True, text=True, errors='replace', timeout=900,
                           env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
    except subprocess.TimeoutExpired:
        return 124, 'timed out after 900 s'
    return r.returncode, '\n'.join((r.stdout + r.stderr).strip().split('\n')[-TAIL:])


def definitions(source):
    """{name: source text} of the functions and methods."""
    out = {}
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return out
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out[node.name] = out.get(node.name, '') + ast.get_source_segment(source, node)
    return out


def changed_functions(base, path):
    with open(path, encoding='utf-8-sig', errors='replace') as fh:
        now = definitions(fh.read())
    old = definitions(git('show', f'{base}:{path}').lstrip('\ufeff'))
    return sorted(n for n, body in now.items() if old.get(n, '').strip() != body.strip() and not n.startswith('__'))


def callers(name):
    lines = git('grep', '-nwI', '--untracked', name, '--', '*.py', ':(exclude)tests').split('\n')
    hits = [x[:200] for x in lines if x and not re.search(rf'\bdef\s+{name}\b', x)]
    more = [f'... {len(hits) - CALLERS} more'] if len(hits) > CALLERS else []
    return hits[:CALLERS] + more


def acceptance(text):
    """The lines of the card's acceptance sections, each with its heading."""
    out, inside = [], False
    for line in text.lstrip('\ufeff').splitlines():
        if line.startswith('## '):
            inside = bool(ACCEPTANCE.match(line))
        if inside:
            out.append(line)
    return out


def acceptance_changes(card_file):
    """The card's acceptance now against the card's first commit, as a diff or one line saying why not."""
    folder, name = os.path.split(os.path.abspath(card_file))
    log = git('-C', folder, 'log', '--follow', '--name-only', '--format=%x00%h %as', '--', name)
    first = [x for x in log.split('\0') if x.strip()]
    if not first:
        return 'the card is not in git: nothing to compare'
    head, _, path = first[-1].strip().partition('\n')
    old = acceptance(git('-C', folder, 'show', f'{head.split()[0]}:{path.strip()}'))
    with open(card_file, encoding='utf-8') as fh:
        now = acceptance(fh.read())
    if not old and not now:
        return 'no acceptance section in the card ("Done when" or "Acceptance")'
    old, now = [x.rstrip() for x in old], [x.rstrip() for x in now]
    if [x for x in old if x] == [x for x in now if x]:
        return f'unchanged since {head}'
    diff = difflib.unified_diff(old, now, f'as first written ({head})', 'now', lineterm='')
    return '\n'.join(['```diff', *diff, '```'])


def packet(base, card, left_out=GENERATED, changes=None):
    new = [f for f in git('ls-files', '--others', '--exclude-standard', '--', '.', *left_out).split('\n') if f]
    changed = [f for f in git('diff', '--name-only', '--diff-filter=AM', base, '--', '.', *left_out).split('\n') if f]
    changed += new
    diff = git('diff', base, '--', '.', *left_out)
    diff += ''.join(git('diff', '--no-index', '--', '/dev/null', f) for f in new)
    out = ['# Story card', card, *(['# The card\'s acceptance since it was first written', changes] if changes else []),
           '# The diff (generated files left out)', '```diff', diff, '```', '# Changed tests']
    tests = [f for f in changed if TEST_FILE.search(f) and os.path.exists(f)]
    if tests:
        code, tail = run(['-m', 'pytest', '-q', '-p', 'no:cacheprovider', *tests])
        out += [f'exit {code}: {" ".join(tests)}', '```', tail, '```']
    else:
        out.append('none changed')
    out.append('# Project guards')
    for guard in GUARDS:
        if os.path.exists(guard):
            code, tail = run([guard])
            out.append(f'{guard}: exit {code}' + (f'\n```\n{tail}\n```' if code else ''))
    out.append('# Callers of changed functions (tests left out)')
    for path in changed:
        if path.endswith('.py') and not path.startswith('tests/') and os.path.exists(path):
            for name in changed_functions(base, path):
                out += [f'## {name} ({path})', *(callers(name) or ['no caller found'])]
    return '\n'.join(out) + '\n'


def main(argv):
    base, card_file, out_file = argv[1:4]
    with open(card_file, encoding='utf-8') as fh:
        card = fh.read()
    with open(out_file, 'w', encoding='utf-8') as fh:
        fh.write(packet(base, card, BUILT if '--keep-html' in argv[4:] else GENERATED, acceptance_changes(card_file)))
    print(f'wrote {out_file}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
