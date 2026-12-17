#!/usr/bin/env python3 -I
"""EFF-50 step 3: the bench. The same accepted stories, today's workflow against the bundle, with
hidden tests and planted faults in scratch copies. Plan: StockAgent
docs/planning/PI-2026-09/evidence/EFF-50.md, "Step 3". Counts only are kept.

    bench.py verify [STORY ...]    the tasks and faults are sound (no model call): the hidden tests
                                   fail before the story and pass after it; each planted copy passes
                                   the guards and every test it carries, and fails a hidden test

A planted copy is the parent plus one commit: the accepted solution with the fault, without the
story's new tests, the map and its pages' copy of it regenerated. A fault is caught when the story's
hidden tests all pass.

Scratch copies and sessions are replay.py's (TOKEN-5)."""
import ast, glob, json, os, re, subprocess, sys, tempfile

AP = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, AP)
import replay as rp
from bench_tasks import FAULTS, TASKS

MAP_GENERATE = 'tools/architecture_map/model/generate.py'
MODEL = 'docs/architecture-map/model.json'
PAGES = ('docs/architecture-map/atlas.html', 'docs/architecture-map/index.html')
MODEL_TAG = re.compile(r'(<script type="application/json" id="model">)(.*?)(</script>)', re.S)
RECORDS = ('docs/planning/', 'config/milestones.yaml')
# the node packages a copy holds: the repository's, and those of the two page builds
PAGE_PACKAGES = ('tools/architecture_map/atlas/node_modules', 'tools/architecture_map/viewer/node_modules')
PACKAGES = ('node_modules', *PAGE_PACKAGES)


def facts_of(repo, story):
    return rp.story_facts(repo, story, TASKS[story]['commit'])


def built_files(repo, facts):
    """Every file the story's real commit added or changed, records aside (docs/planning, and the
    watch list, whose entry needs its STATE row)."""
    rows = [line.split('\t', 1) for line in rp.git(repo, 'diff', '--name-status', '--no-renames',
                                                    facts['parent'], facts['real']).split('\n') if line]
    rows = [(status, f) for status, f in rows if not f.startswith(RECORDS)]
    gone = [f for status, f in rows if status not in ('A', 'M')]
    if gone:                                   # a deletion or a rename would not reach the copy
        raise ValueError(f"{facts['real'][:8]} removes {gone}: not a task")
    return [f for _, f in rows]


def show(repo, rev, name):
    return rp.git(repo, 'show', f'{rev}:{name}', text=False)


def write(dest, name, body):
    path = os.path.join(dest, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'wb') as fh:
        fh.write(body)


def put_built(repo, facts, dest):
    """The accepted solution in a copy that stands at the parent."""
    for name in built_files(repo, facts):
        write(dest, name, show(repo, facts['real'], name))


def test_names(source):
    """The test functions of `source` ('test_x' or 'TestY::test_x') and its test classes (`Test*`;
    a `unittest.TestCase` of another name would be missed, and StockAgent's tests have none)."""
    tests, classes = set(), set()
    def walk(body, prefix):
        for node in body:
            if isinstance(node, ast.ClassDef) and node.name.startswith('Test'):
                classes.add(prefix + node.name)
                walk(node.body, f'{prefix}{node.name}::')
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith('test_'):
                tests.add(prefix + node.name)
    walk(ast.parse(source).body, '')
    return tests, classes


def cut_tests(source, names):
    """`source` without the test functions or classes `names`, their decorators included. A name
    that is not there raises; a class left empty gets `pass`."""
    tree = ast.parse(source)
    want, spans, empty = set(names), [], []
    def first_line(node):
        return min([node.lineno, *[d.lineno for d in node.decorator_list]])
    def walk(body, prefix):
        gone = 0
        for node in body:
            name = prefix + getattr(node, 'name', '')
            if name in want and isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                want.difference_update([w for w in want if w == name or w.startswith(name + '::')])
                spans.append((first_line(node), node.end_lineno))
                gone += 1
            elif isinstance(node, ast.ClassDef):
                if walk(node.body, f'{name}::') == len(node.body):
                    empty.append(node.body[0])
        return gone
    walk(tree.body, '')
    if want:
        raise ValueError(f'no such test: {sorted(want)}')
    lines = source.split('\n')
    keeps = {first_line(n) if hasattr(n, 'decorator_list') else n.lineno: n.col_offset for n in empty}
    for start, end in sorted(spans, reverse=True):
        lines[start - 1:end] = [' ' * keeps[start] + 'pass'] if start in keeps else []
    return '\n'.join(lines)


def without_new_tests(parent, accepted):
    """The accepted test file without the tests the story added (its changed ones stay, so the
    copy's tests pass with the story's behaviour)."""
    old_tests, old_classes = test_names(parent)
    tests, classes = test_names(accepted)
    new = (tests - old_tests) | (classes - old_classes)
    return re.sub(r'\n{4,}', '\n\n\n', cut_tests(accepted, new)) if new else accepted


def plant(dest, fault):
    """Apply one fault's edits, each old text exactly once."""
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


def write_pages(dest):
    """Each map page holds the model it was built from, which describes the unfaulted files: put the
    regenerated one in."""
    with open(os.path.join(dest, MODEL), encoding='utf-8') as fh:
        # as the build's JSON.stringify writes numbers: 10, never 10.0
        model = json.load(fh, parse_float=lambda s: int(float(s)) if float(s).is_integer() else float(s))
    data = json.dumps(model, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    for page in PAGES:
        path = os.path.join(dest, page)
        if os.path.exists(path):
            with open(path, encoding='utf-8', newline='') as fh:
                text, found = MODEL_TAG.subn(lambda m: m[1] + data + m[3], fh.read())
            if found != 1:
                raise ValueError(f'{page}: {found} model tags')
            write(dest, page, text.encode('utf-8'))


def stale_pages(dest):
    """The map pages of a copy that do not hold its model."""
    if not os.path.exists(os.path.join(dest, MODEL)):
        return []
    with open(os.path.join(dest, MODEL), encoding='utf-8') as fh:
        model = json.load(fh)
    stale = []
    for page in PAGES:
        path = os.path.join(dest, page)
        if os.path.exists(path):
            with open(path, encoding='utf-8') as fh:
                tag = MODEL_TAG.search(fh.read())
            if not tag or json.loads(tag[2]) != model:
                stale.append(page)
    return stale


def plant_copy(repo, facts, dest, fault=None):
    """The copy a check or a review gets: the parent plus one commit holding the accepted solution,
    `fault` planted if given, without the story's new tests, the map and its pages regenerated. Nothing of the
    unfaulted files is ever added to the copy's objects: nothing is staged before the commit (the
    generator lists untracked files too)."""
    reset(dest, facts)
    put_built(repo, facts, dest)
    for name in facts['tests']:
        path = os.path.join(dest, name)
        if name in facts['added']:
            if os.path.exists(path):
                os.unlink(path)
            continue
        if not name.endswith('.py'):           # its new tests cannot be cut out
            raise ValueError(f"{facts['real'][:8]} changes {name}: not a task")
        parent = show(repo, facts['parent'], name).decode('utf-8-sig')
        body = show(repo, facts['real'], name)
        accepted = body.decode('utf-8-sig')
        crlf = '\r\n' in accepted
        out = without_new_tests(parent.replace('\r\n', '\n'), accepted.replace('\r\n', '\n'))
        out = out.replace('\n', '\r\n') if crlf else out
        write(dest, name, out.encode('utf-8-sig' if body.startswith(b'\xef\xbb\xbf') else 'utf-8'))
    if fault:
        plant(dest, fault)
    if os.path.exists(os.path.join(dest, MAP_GENERATE)):
        r = run_in(dest, [MAP_GENERATE])
        if r.returncode:
            raise RuntimeError(f'map generate failed: {(r.stdout + r.stderr)[-300:]}')
        write_pages(dest)
    rp.git(dest, 'add', '-A')
    rp.git(dest, '-c', 'user.name=builder', '-c', 'user.email=builder@localhost', 'commit', '-q', '-m', 'build the story')


def run_in(dest, args):
    """The copy's Python, with a session's environment."""
    env = {**rp.session_env(os.path.expanduser('~/.claude')), 'PYTHONDONTWRITEBYTECODE': '1'}
    return subprocess.run([os.path.join(dest, '.stockai/bin/python'), *args], cwd=dest, capture_output=True,
                          text=True, env=env, timeout=rp.TESTS_TIMEOUT_S)


def pytest_in(dest, tests, deselect=()):
    """(exit, failed node ids) of the named tests in a copy."""
    skip = [a for t in deselect for a in ('--deselect', t)]
    r = run_in(dest, ['-m', 'pytest', '-q', '-rfE', '-p', 'no:cacheprovider', *skip, *tests])
    summary = r.stdout.partition(' short test summary info ')[2]     # log lines above it also start 'ERROR '
    failed = [line.split(' ', 1)[1].split(' - ')[0].strip() for line in summary.split('\n')
              if line.startswith(('FAILED ', 'ERROR '))]
    return r.returncode, failed


def failed_guards(dest):
    return [g for g in rp.GUARDS if os.path.exists(os.path.join(dest, g)) and run_in(dest, [g]).returncode]


def modules_of(files):
    """The import names of the changed product files."""
    out = set()
    for name in files:
        if not name.endswith('.py') or name.startswith('tests/'):
            continue
        dotted = name[:-3].removesuffix('/__init__').replace('/', '.')
        out.add(dotted)
        if dotted.startswith('src.'):          # src/ is on the path: `from backend.shared...`
            out.add(dotted.removeprefix('src.'))
    return out


def imports_of(source):
    out = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            out.update(a.name for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module)
            out.update(f'{node.module}.{a.name}' for a in node.names)
    return out


def affected_tests(dest, facts, built):
    """The test files of the copy that could see a fault: the story's, and every one that imports a
    changed module."""
    modules, out = modules_of(built), set()
    for path in glob.glob(os.path.join(dest, 'tests', '**', 'test_*.py'), recursive=True):
        with open(path, encoding='utf-8-sig') as fh:
            if imports_of(fh.read()) & modules:
                out.add(os.path.relpath(path, dest))
    out.update(t for t in facts['tests'] if t.endswith('.py') and os.path.exists(os.path.join(dest, t)))
    return sorted(out)


def copy_of(repo, facts, root):
    dest = os.path.join(tempfile.mkdtemp(dir=root), 'StockAgent')
    return rp.prepare(repo, facts, dest)


def clean(dest):
    """Remove whatever git does not track, except the venv and the node packages."""
    rp.git(dest, 'clean', '-qfdx', *(arg for name in ('.stockai', *PACKAGES) for arg in ('-e', f'/{name}')))


def reset(dest, facts):
    """The copy as it was prepared; the venv and the node packages stay."""
    rp.git(dest, 'reset', '-q', '--hard', facts['parent'])
    clean(dest)


def put_hidden(repo, facts, dest):
    for name in facts['tests']:
        write(dest, name, show(repo, facts['real'], name))


def check_copy(repo, facts, dest, fault=None):
    """Plant a copy and run what its session could run. Returns (guards that fail, tests it
    carries that fail, hidden tests that fail, the hidden run's exit)."""
    plant_copy(repo, facts, dest, fault)
    guards = failed_guards(dest)
    carried = affected_tests(dest, facts, built_files(repo, facts))
    code, failed = pytest_in(dest, carried, facts['deselect']) if carried else (0, [])
    visible = failed or ([f'exit {code}'] if code else [])
    put_hidden(repo, facts, dest)
    code, seen = pytest_in(dest, [t for t in facts['tests'] if t.endswith('.py')], facts['deselect'])
    return guards, visible, sorted({f.split('[')[0] for f in seen}), code


def stale_problem(dest, case):
    stale = stale_pages(dest)
    return [f'{case}: pages keep another model: {stale}'] if stale else []


def verify_story(repo, story, root):
    """The problems of one task and its faults; [] when sound. One copy, reset between cases."""
    facts, out = facts_of(repo, story), []
    tests = [t for t in facts['tests'] if t.endswith('.py')]
    dest = copy_of(repo, facts, root)

    put_hidden(repo, facts, dest)                          # before the story: the hidden tests must fail
    if pytest_in(dest, tests, facts['deselect'])[0] == 0:
        out.append(f'{story}: the hidden tests pass without the story')

    guards, visible, seen, code = check_copy(repo, facts, dest)      # the accepted solution
    if guards or visible or code:
        out.append(f'{story}: the accepted solution fails guards {guards}, its copy {visible}, '
                   f'hidden {seen or code}')
    out += stale_problem(dest, story)

    for fault in FAULTS.get(story, []):
        guards, visible, seen, _ = check_copy(repo, facts, dest, fault)
        out += stale_problem(dest, fault['id'])
        if guards:
            out.append(f"{fault['id']}: a guard names it: {guards}")
        if visible:
            out.append(f"{fault['id']}: the copy's own tests see it: {visible}")
        if not seen:
            out.append(f"{fault['id']}: no hidden test sees it")
        print(f"  {fault['id']} seen by {len(seen)}: {', '.join(t.split('::')[-1] for t in seen)}", flush=True)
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
