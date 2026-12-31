#!/usr/bin/env python3
"""No change without a test that proves it: fixes (owner, 10 Dec 2026: "any fix should test it. It can
miss a fix but it shouldn't miss testing") and, since HARNESS-6, features and other story changes.

A fix (subject with FIX-<n>, or starting "fix"), grouped by its id, and every other commit, grouped
by the story id that leads its subject (or by its own hash when none does):
  1. if its commits change a product file, they must change a test file;
  2. those tests, run with the group's product files put back as they were before it, must FAIL;
  3. and with the change, they must PASS.
A test that passes either way proves nothing.

For a story change, not a product file: documents (.md), the dated registers in config/, the guards'
baselines, the architecture map, and a .py file whose code is unchanged (comments and layout only).
A fix answers for all of these, except the dated registers in a commit whose subject starts with
"Records" or "docs" and which changes no other product file (a watch added or closed).
One exemption can be written, for a refactor (no change of behaviour, dead code included), as a line
of a commit's body, with a reason of four words or more:
    Proof-exempt: refactor, <why>              this commit
    Proof-exempt: refactor <hash>, <why>       an earlier commit in the range (an empty commit will do)
It is printed at every run and never covers a setting (config.yaml, config/, Dockerfile,
requirements*.txt and .lock) or a fix. A fix has no exemption: one that cannot be tested is held.

  proof.py [RANGE]      default origin/main..HEAD; exit 0 all proven, 7 something is not
  proof.py --inbox ...  also put what is missing into INBOX.md (the push gate does)

Runs in a scratch worktree; the checkout is never touched. A proof is kept in runs/proofs/ under the
content it was made for, so an unchanged change is not run again. prepush-suite.sh runs this before
every push by the runner; a phase runs `autopilot.sh proof` before it calls a fix or a story done.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

AP = Path(__file__).resolve().parent
REPO = Path(os.environ.get("AUTOPILOT_REPO", "/home/coder/project/StockAgent"))
PROOFS = AP / "runs" / "proofs"
INBOX = AP / "INBOX.md"
LIMIT_S = int(os.environ.get("AUTOPILOT_PROOF_LIMIT_S", "1500"))      # one run of one fix's tests
NOT_PROVEN = 7
FIX = re.compile(r"\bFIX-\d+\b")
# pytest's "FAILED tests/x.py::test_y - why" and node's "✖ name (12ms)" or "not ok 2 - name"
FAILED = re.compile(r"^\s*(?:FAILED|✖|not ok \d+ -) (?!failing tests)(.+?)(?: \([\d.]+ms\))?$")
PRODUCT = re.compile(r"^(core|services|src|scripts|config|tools)/|^(config\.yaml|Dockerfile|requirements[^/]*\.(txt|lock))$")
SETTING = re.compile(r"^(config\.yaml|Dockerfile|requirements[^/]*\.(txt|lock))$|^config/")
NOT_CODE = re.compile(r"\.md$|^tools/architecture_map/|^config/(milestones|expiries|decision_changes)\.yaml$"
                      r"|^scripts/ci/\w+\.txt$")   # for a story change; a fix keeps the whole of PRODUCT
# Read beside the code by the drift guards: put back with it, so that their failure is not read as proof.
BESIDE = re.compile(r"^(tools|docs)/architecture[-_]map/|^config/(milestones|expiries|decision_changes)\.yaml$"
                    r"|^scripts/ci/\w+\.txt$")
REGISTER = re.compile(r"^config/(milestones|expiries|decision_changes)\.yaml$")
RECORDS = re.compile(r"^(records|docs)\b", re.I)          # "Records: FIX-76 built; FIX-14-W1 passed" (B-377)
MAP_TEST = re.compile(r"^tests/unit/architecture_map/|^tests/frontend/(architecture_map|atlas)")   # prove a map change only
# The id that leads a subject: "PR-028: ...", "feat: PORT-UI-4, ...", "WIP SA-041: ...".
STORY = re.compile(r"^(?:WIP:? |[A-Za-z]+(?:\([^)]*\))?!?: )?"
                   r"((?:[A-Z]{2,}(?:-[A-Z]+)*|B)-[A-Z]?\d+[a-z]?(?:-[A-Z]\d+)?)\b")
BY_HASH = re.compile(r"^(?:[A-Za-z]+(?:\([^)]*\))?: )?([0-9a-f]{7,40})\b")   # "<hash>: its test"
EXEMPT = re.compile(r"^Proof-exempt:[ \t]*refactor\b[ \t,:;—-]*([0-9a-f]{7,40}\b)?[ \t,:;—-]*(.*)$", re.M)
HASH_LIKE = re.compile(r"\b(?:(?=[0-9a-f]*\d)[0-9a-f]{7,40}|(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{4,6})\b")
YAML_SAME = ("import json,sys,yaml\na,b=json.load(sys.stdin)\n"
             "sys.exit(repr(list(yaml.safe_load_all(a)))!=repr(list(yaml.safe_load_all(b))))")
PY_TEST = re.compile(r"^tests/(.*/)?test_[^/]+\.py$")
JS_TEST = re.compile(r"^tests/.*\.test\.mjs$")


def git(*args: str, cwd: Path | None = None) -> str:
    r = subprocess.run(["git", "-C", str(cwd or REPO), *args], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"git {args[0]}: {r.stderr.strip()[:200]}")
    return r.stdout


def log(span: str) -> list[list[str]]:
    """[hash, subject], oldest first. Merges are left out: the commits they bring are in the range."""
    text = git("log", "--reverse", "--no-merges", "--format=%H%x09%s", span)
    return [line.split("\t", 1) for line in text.splitlines()]


def body(sha: str) -> str:
    return git("log", "-1", "--format=%B", sha)


def join(out: dict[str, list[str]], key: str, sha: str, subject: str) -> None:
    """A subject led by the hash of a commit that named nothing belongs to that commit."""
    led = BY_HASH.match(subject)
    if led:
        key = next((k for k in out if out[k][0].startswith(led[1])), key)
    out.setdefault(key, []).append(sha)


def fixes(span: str) -> dict[str, list[str]]:
    """Fix id (or the commit, when it names none) to its commits, oldest first."""
    out: dict[str, list[str]] = {}
    for sha, subject in log(span):
        named = FIX.search(subject)
        led = BY_HASH.match(subject)
        owner = next((k for k, held in out.items() if led and held[0].startswith(led[1])), None)
        if owner:
            out[owner].append(sha)
            continue
        # "PR-040 done ... (found FIX-9)" is about something else: the id leads, or the subject says fix.
        if named and named.start() < 25 or re.match(r"fix\b", subject, re.I):
            out.setdefault(named[0] if named else sha[:9], []).append(sha)
    return out


def changed(shas: list[str]) -> list[str]:
    files = {}
    for sha in shas:
        for path in git("diff-tree", "-r", "--root", "--no-commit-id", "--name-only", "--no-renames", sha).splitlines():
            files[path] = 1
    return sorted(files)


def stories(span: str, fixed: set[str]) -> dict[str, list[str]]:
    """The other commits, oldest first, by the story id that leads the subject, else by their own hash."""
    out: dict[str, list[str]] = {}
    for sha, subject in log(span):
        if sha not in fixed:
            named = STORY.match(subject)
            if named:
                out.setdefault(named[1], []).append(sha)
            else:
                join(out, sha[:9], sha, subject)
    return out


def exemptions(span: str) -> dict[str, str]:
    """Commit (full hash) to the reason written for it, over every commit of the range."""
    shas = [sha for sha, _ in log(span)]
    out = {}
    for sha in shas:
        for named, reason in EXEMPT.findall(body(sha)):
            target = next((x for x in shas if x.startswith(named)), None) if named else sha
            # A hash left in the reason was meant to name another commit: the line must not cover its own.
            why = ("no such commit in the range" if not target else
                   "write the hash straight after `refactor`" if not named and HASH_LIKE.search(reason) else
                   "its reason has fewer than four words" if len(reason.split()) < 4 else "")
            if why:
                print(f"NOTE  {sha[:9]}: a Proof-exempt line not honoured: {why}", flush=True)
            else:
                out[target] = reason.strip()[:200]
    return out


def at(rev: str, path: str) -> str:
    """The file's entry at a commit; empty when it has none."""
    return git("ls-tree", rev, "--", path)


def same_code(sha: str, path: str) -> bool:
    """A .py or .yaml file the commit left meaning the same: comments and layout only."""
    if not path.endswith((".py", ".yaml", ".yml")):
        return False
    try:
        old, new = git("show", f"{sha}^:{path}"), git("show", f"{sha}:{path}")
        if path.endswith(".py"):
            return ast.dump(ast.parse(old)) == ast.dump(ast.parse(new))
        return subprocess.run([str(REPO / ".stockai/bin/python"), "-I", "-c", YAML_SAME], input=json.dumps([old, new]),
                              capture_output=True, text=True, timeout=60).returncode == 0
    except (RuntimeError, SyntaxError, ValueError, OSError, subprocess.SubprocessError):
        return False                            # new, gone or unreadable: it counts


def records(sha: str, files: list[str]) -> bool:
    """A commit its subject calls records, whose only product files are the dated registers: a watch that
    came or went. It names fixes, and is none itself."""
    product = [p for p in files if PRODUCT.match(p)]
    return (bool(product) and all(REGISTER.match(p) for p in product)
            and bool(RECORDS.match(git("log", "-1", "--format=%s", sha))))


def exists(rev: str, path: str) -> bool:
    return subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", f"{rev}:{path}"],
                          capture_output=True, timeout=60).returncode == 0


def run_tests(tree: Path, tests: list[str], strict: bool = False, keep: bool = False) -> tuple[bool | None, str]:
    """(passed, the last words). None: no verdict (timed out, nothing ran; with `strict`, the Python
    tests did not even load). `keep`: a failure's whole output goes to last-failed.log."""
    said = []
    for command in (
        [str(REPO / ".stockai/bin/python"), "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *[t for t in tests if PY_TEST.match(t)]],
        ["node", "--test", "--test-concurrency=1", *[t for t in tests if JS_TEST.match(t)]],
    ):
        if not any(t in command for t in tests):
            continue
        try:
            r = subprocess.run(command, cwd=tree, capture_output=True, text=True, timeout=LIMIT_S, stdin=subprocess.DEVNULL)
        except subprocess.TimeoutExpired:
            return None, f"no verdict in {LIMIT_S} s"
        lines = [x for x in (r.stdout + r.stderr).splitlines() if x.strip()]
        said.append(lines[-1][:160] if lines else "no output")
        if r.returncode == 5 and "pytest" in command:
            return None, "pytest found no test"
        if strict and "pytest" in command and r.returncode not in (0, 1):
            return None, f"they fail to load: {said[-1]}"
        if r.returncode != 0:
            if keep:
                PROOFS.mkdir(parents=True, exist_ok=True)
                (PROOFS / "last-failed.log").write_text("\n".join(lines)[-200_000:])
            names = list(dict.fromkeys(m.group(1) for m in map(FAILED.match, lines) if m))
            return False, "; ".join([x[:120] for x in names[:3]] + [said[-1]])
    return True, "; ".join(said)


def prove(name: str, shas: list[str], end: str, exempt: dict[str, str] | None = None) -> dict | None:
    """{"ok", "why", ...} for one group; kept and reused while its files do not change. `exempt` is given
    for a story change (None back: nothing in it needs a test); a fix answers for every product file."""
    story = exempt is not None
    what = "change" if story else "fix"
    touched = {sha: changed([sha]) for sha in shas}
    base: dict[str, str] = {}      # product file -> the commit before the first that has to answer for it
    beside: dict[str, str] = {}
    for sha in shas:
        noted = not story and records(sha, touched[sha])
        for path in touched[sha]:
            aside = story and sha in exempt
            if BESIDE.search(path) and not aside:
                beside.setdefault(path, f"{sha}^")
            if noted or not PRODUCT.match(path):
                continue
            if story and (NOT_CODE.search(path) or aside and not SETTING.match(path) or same_code(sha, path)):
                continue
            base.setdefault(path, f"{sha}^")
    # A records commit is no tip: on main beside a story branch it does not hold the code.
    working = [s for s in shas if any(PRODUCT.match(p) or PY_TEST.match(p) or JS_TEST.match(p) for p in touched[s])]
    tip = working[-1] if working else shas[-1]
    if any(subprocess.run(["git", "-C", str(REPO), "merge-base", "--is-ancestor", s, tip],
                          capture_output=True, timeout=60).returncode for s in working):
        tip = end                               # no one commit of the group holds it all: what is pushed does
    product = sorted(p for p, before in base.items() if at(before, p) != at(tip, p))
    if story and not product:
        return None
    tests = sorted({p for s in shas for p in touched[s] if (PY_TEST.match(p) or JS_TEST.match(p)) and exists(tip, p)})
    if not all(p.startswith("tools/architecture_map/") for p in product):
        tests = [t for t in tests if not MAP_TEST.match(t)]
    about = {"fix": name, "commits": [s[:9] for s in shas], "tests": tests}
    if not product:
        return {**about, "ok": True, "why": "changes no product file"}
    if not tests:
        return {**about, "ok": False, "why": f"it changes {len(product)} product file(s) and no test"}
    back = {p: base[p] for p in product}
    beside = {p: before for p, before in beside.items() if p not in back}
    under = {**beside, **back}
    content = git("ls-tree", "-r", tip, "--", *under, *tests) + "".join(f"{p}\n{at(under[p], p)}" for p in sorted(under))
    content += f"exempt {sorted(s for s in shas if s in (exempt or {}))}"
    held = PROOFS / f"{hashlib.sha1(content.encode()).hexdigest()[:16]}.json"
    if held.exists():
        return {**json.loads(held.read_text()), "fix": name, "kept": True}
    scratch = Path(tempfile.mkdtemp(prefix="proof-"))
    tree = scratch / "tree"
    try:
        git("worktree", "add", "-q", "--detach", str(tree), tip)
        if (REPO / "node_modules").is_dir():
            (tree / "node_modules").symlink_to(REPO / "node_modules")
        with_fix, said_with = run_tests(tree, tests, keep=True)
        if with_fix is not True:
            return {**about, "ok": False, "why": f"its tests do not pass with the {what} ({said_with})"}
        # It must fail both ways: with the product files alone put back (a test that only reads a register
        # or the map passes), and with those put back too (a guard that only finds them ahead passes).
        for files in [back] + ([beside] if beside else []):
            for path, before in files.items():
                if exists(before, path):
                    git("checkout", "-q", before, "--", path, cwd=tree)
                else:
                    (tree / path).unlink(missing_ok=True)
            # An exempt rename beside a change: a test that only stops loading says nothing about it.
            without, said_without = run_tests(tree, tests, strict=any(s in (exempt or {}) and set(touched[s]) & set(product) for s in shas))
            if without is not False:
                why = ((f"its tests pass without the {what} too, so they do not catch "
                        + ("the bug" if what == "fix" else "the change")) if without
                       else f"its tests gave no verdict without the {what} ({said_without})")
                return {**about, "ok": False, "why": why}
        result = {**about, "ok": True, "why": f"fails without the {what} ({said_without}), passes with it ({said_with})"}
        PROOFS.mkdir(parents=True, exist_ok=True)
        held.write_text(json.dumps(result, indent=1))
        return result
    finally:
        subprocess.run(["git", "-C", str(REPO), "worktree", "remove", "--force", str(tree)], capture_output=True, timeout=120)
        shutil.rmtree(scratch, ignore_errors=True)


def to_inbox(missing: list[dict]) -> None:
    """One line per group, once: the next phase reads the inbox first and writes the test."""
    text = INBOX.read_text() if INBOX.exists() else "# Owner's inbox\n\n## New\n\n## Taken\n"
    for r in missing:
        mark = f"{r['fix']} is not proven by a test"
        if f"**{mark}" in text.split("## Taken")[0] or "## New\n" not in text:
            continue
        line = (f"- (push gate) **{mark}, so no push goes out:** {r['why']}. Write a test that fails without it "
                f"and passes with it (subject led by {r['fix']}), then `autopilot.sh proof`."
                + ("" if r.get("is_fix") else " A change of no behaviour: an empty commit with the body line "
                   "`Proof-exempt: refactor <hash>, <why>`.") + "\n")
        text = text.replace("## New\n", f"## New\n\n{line}", 1)
    INBOX.write_text(text)


def show(r: dict) -> None:
    print(f"{'proven' if r['ok'] else 'NOT PROVEN'}  {r['fix']}: {r['why']}{' [kept]' if r.get('kept') else ''}", flush=True)


def main(argv: list[str]) -> int:
    inbox = "--inbox" in argv
    span = next((a for a in argv if not a.startswith("-")), "origin/main..HEAD")
    results = []
    try:
        end = span.split("..")[-1] or "HEAD"
        fixed = fixes(span)
        for name, shas in fixed.items():
            results.append({**prove(name, shas, end), "is_fix": True})
            show(results[-1])
        exempt = exemptions(span)
        covered = {s for shas in fixed.values() for s in shas}
        for name, shas in stories(span, covered).items():
            for sha in shas:
                if sha in exempt:
                    print(f"EXEMPT  {name}: {sha[:9]} refactor: {exempt[sha]}", flush=True)
            r = prove(name, shas, end, exempt)
            if r:                               # documents and records: nothing to prove, nothing to say
                results.append(r)
                show(r)
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"NOT PROVEN  the check itself failed ({type(exc).__name__}: {str(exc)[:200]})")
        return NOT_PROVEN                      # a gate that cannot look does not open
    missing = [r for r in results if not r["ok"]]
    if missing and inbox:
        to_inbox(missing)
    count = sum(1 for r in results if r.get("is_fix"))
    print(f"proof: {count} fix(es) and {len(results) - count} other change(s) in {span}, {len(missing)} not proven")
    return NOT_PROVEN if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
