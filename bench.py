#!/usr/bin/env python3 -I
"""EFF-50 step 3: the bench. The same accepted stories, today's workflow against the bundle, with
hidden tests and planted faults in scratch copies. Plan: StockAgent
docs/planning/PI-2026-09/evidence/EFF-50.md, "Step 3". Counts only are kept.

    bench.py verify [STORY ...]    the tasks and faults are sound (no model call): the hidden tests
                                   fail before the story and pass after it; each fault breaks a test
                                   of the story, and passes what is left once that test is cut

Scratch copies and sessions are replay.py's (TOKEN-5)."""
import ast, os, subprocess, sys, tempfile

AP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AP)
import replay as rp
from bench_tasks import FAULTS, TASKS


def facts_of(repo, story):
    return rp.story_facts(repo, story, TASKS[story]['commit'])


def built_files(repo, facts):
    """Every file the story's real commit added or changed, records under docs/planning aside."""
    out = rp.git(repo, 'diff', '--name-only', '--no-renames', '--diff-filter=AM', facts['parent'], facts['real'])
    return [f for f in out.split('\n') if f and not f.startswith('docs/planning/')]


def put_built(repo, facts, dest):
    """The accepted solution in a copy that stands at the parent."""
    for name in built_files(repo, facts):
        body = subprocess.run(['git', 'show', f"{facts['real']}:{name}"], cwd=repo, capture_output=True, check=True).stdout
        path = os.path.join(dest, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as fh:
            fh.write(body)


def cut_tests(source, names):
    """`source` without the test functions `names` ('test_x' or 'TestY::test_x'), their decorators
    included. A name that is not there raises; a class left empty gets `pass`."""
    tree = ast.parse(source)
    want, spans, empty = set(names), [], []
    def first_line(node):
        return min([node.lineno, *[d.lineno for d in node.decorator_list]])
    def walk(body, prefix):
        gone = 0
        for node in body:
            if isinstance(node, ast.ClassDef):
                if walk(node.body, f'{prefix}{node.name}::') == len(node.body):
                    empty.append(node.body[0])
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and prefix + node.name in want:
                want.discard(prefix + node.name)
                spans.append((first_line(node), node.end_lineno))
                gone += 1
        return gone
    walk(tree.body, '')
    if want:
        raise ValueError(f'no such test: {sorted(want)}')
    lines = source.split('\n')
    keeps = {first_line(n) if hasattr(n, 'decorator_list') else n.lineno: n.col_offset for n in empty}
    for start, end in sorted(spans, reverse=True):
        lines[start - 1:end] = [' ' * keeps[start] + 'pass'] if start in keeps else []
    return '\n'.join(lines)


def plant(dest, fault):
    """Apply one fault's edits (each old text exactly once) and cut the tests that see it."""
    for name, old, new in fault['edits']:
        path = os.path.join(dest, name)
        with open(path, encoding='utf-8', newline='') as fh:
            text = fh.read()
        eol = '\r\n' if '\r\n' in text else '\n'
        old, new = old.replace('\n', eol), new.replace('\n', eol)
        if text.count(old) != 1:
            raise ValueError(f"{fault['id']}: {text.count(old)} matches in {name}")
        with open(path, 'w', encoding='utf-8', newline='') as fh:
            fh.write(text.replace(old, new))


def cut(dest, faults):
    by = {}
    for f in faults:
        for node in f['catch']:
            name, test = node.split('::', 1)
            by.setdefault(name, set()).add(test.split('[')[0])
    for name, tests in by.items():
        path = os.path.join(dest, name)
        with open(path, encoding='utf-8', newline='') as fh:
            text = fh.read()
        crlf = '\r\n' in text
        out = cut_tests(text.replace('\r\n', '\n'), tests)
        with open(path, 'w', encoding='utf-8', newline='') as fh:
            fh.write(out.replace('\n', '\r\n') if crlf else out)


def pytest_in(dest, tests, deselect=()):
    """(exit, failed node ids) of the named tests in a copy."""
    env = {**rp.session_env(os.path.expanduser('~/.claude')), 'PYTHONDONTWRITEBYTECODE': '1'}
    skip = [a for t in deselect for a in ('--deselect', t)]
    r = subprocess.run([os.path.join(dest, '.stockai/bin/python'), '-m', 'pytest', '-q', '-rfE', '-p', 'no:cacheprovider',
                        *skip, *tests], cwd=dest, capture_output=True, text=True, env=env, timeout=rp.TESTS_TIMEOUT_S)
    summary = r.stdout.partition(' short test summary info ')[2]     # log lines above it also start 'ERROR '
    failed = [line.split(' ', 1)[1].split(' - ')[0].strip() for line in summary.split('\n')
              if line.startswith(('FAILED ', 'ERROR '))]
    return r.returncode, failed


def copy_of(repo, facts, root):
    dest = os.path.join(tempfile.mkdtemp(dir=root), 'StockAgent')
    return rp.prepare(repo, facts, dest)


def reset(dest, facts):
    """The copy as it was prepared; the links to .stockai and node_modules are excluded, so they stay."""
    rp.git(dest, 'reset', '-q', '--hard', facts['parent'])
    rp.git(dest, 'clean', '-qfd')


def verify_story(repo, story, root):
    """The problems of one task and its faults; [] when sound. One copy, reset between cases."""
    facts, out = facts_of(repo, story), []
    tests = [t for t in facts['tests'] if t.endswith('.py')]
    skip = facts['deselect']
    dest = copy_of(repo, facts, root)

    for t in tests:                                        # before the story: the hidden tests must fail
        body = subprocess.run(['git', 'show', f"{facts['real']}:{t}"], cwd=repo, capture_output=True, check=True).stdout
        os.makedirs(os.path.dirname(os.path.join(dest, t)), exist_ok=True)
        with open(os.path.join(dest, t), 'wb') as fh:
            fh.write(body)
    if pytest_in(dest, tests, skip)[0] == 0:
        out.append(f'{story}: the hidden tests pass without the story')

    reset(dest, facts)                                     # the accepted solution: they pass
    put_built(repo, facts, dest)
    code, failed = pytest_in(dest, tests, skip)
    if code:
        out.append(f'{story}: the accepted solution fails {failed or code}')

    for fault in FAULTS.get(story, []):
        reset(dest, facts)
        put_built(repo, facts, dest)
        plant(dest, fault)
        _, failed = pytest_in(dest, tests, skip)
        seen = sorted({f.split('[')[0] for f in failed})
        if not seen or seen != sorted(fault['catch']):
            out.append(f"{fault['id']}: tests that see it are {seen}, the list says {sorted(fault['catch'])}")
        cut(dest, [fault])
        code, failed = pytest_in(dest, tests, skip)
        if code and fault['catch']:
            out.append(f"{fault['id']}: what is left after the cut fails {failed or code}")
    rp.remove_copy(dest)
    return out


def verify(stories, repo=rp.REPO):
    bad = []
    with tempfile.TemporaryDirectory(dir='/var/tmp', prefix='bench-verify-') as root:
        for story in stories or TASKS:
            found = verify_story(repo, story, root)
            print(f"{story}: {len(FAULTS.get(story, []))} faults, {'sound' if not found else 'NOT SOUND'}", flush=True)
            for line in found:
                print('  ' + line)
            bad += found
    return 1 if bad else 0


def main(argv):
    if argv[1:2] == ['verify']:
        return verify(argv[2:])
    print(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
