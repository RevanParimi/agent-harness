#!/usr/bin/env python3
"""No fix without a test that proves it (owner, 10 Dec 2026: "any fix should test it. It can miss a
fix but it shouldn't miss testing").

For every fix in a range of commits (subject with FIX-<n>, or starting "fix"), grouped by its id:
  1. its commits must change a test file;
  2. those tests, run with the fix's own product files put back as they were before it, must FAIL;
  3. and with the fix, they must PASS.
A test that passes either way proves nothing. There is no exemption to write: a fix that cannot be
tested is held, and the owner's inbox gets one line so that the next phase writes the test.

  proof.py [RANGE]      default origin/main..HEAD; exit 0 all proven, 7 something is not
  proof.py --inbox ...  also put what is missing into INBOX.md (the push gate does)

Runs in a scratch worktree; the checkout is never touched. A proof is kept in runs/proofs/ under the
content it was made for, so an unchanged fix is not run again. prepush-suite.sh runs this before
every push by the runner; a phase runs `autopilot.sh proof` before it calls a fix done.
"""
from __future__ import annotations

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
PRODUCT = re.compile(r"^(core|services|src|scripts|config|tools)/|^(config\.yaml|Dockerfile|requirements\.txt)$")
PY_TEST = re.compile(r"^tests/(.*/)?test_[^/]+\.py$")
JS_TEST = re.compile(r"^tests/.*\.test\.mjs$")


def git(*args: str, cwd: Path | None = None) -> str:
    r = subprocess.run(["git", "-C", str(cwd or REPO), *args], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError(f"git {args[0]}: {r.stderr.strip()[:200]}")
    return r.stdout


def fixes(span: str) -> dict[str, list[str]]:
    """Fix id (or the commit, when it names none) to its commits, oldest first. Merges are left out:
    the commits they bring are in the range themselves."""
    out: dict[str, list[str]] = {}
    for line in git("log", "--reverse", "--no-merges", "--format=%H%x09%s", span).splitlines():
        sha, subject = line.split("\t", 1)
        named = FIX.search(subject)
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


def exists(rev: str, path: str) -> bool:
    return subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", f"{rev}:{path}"],
                          capture_output=True, timeout=60).returncode == 0


def run_tests(tree: Path, tests: list[str]) -> tuple[bool | None, str]:
    """(passed, the last words). None: no verdict (timed out, nothing ran)."""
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
        if r.returncode != 0:
            return False, said[-1]
    return True, "; ".join(said)


def prove(name: str, shas: list[str]) -> dict:
    """{"ok", "why", ...} for one fix; kept and reused while its files do not change."""
    base, tip = f"{shas[0]}^", shas[-1]
    files = changed(shas)
    product = [f for f in files if PRODUCT.match(f)]
    tests = [f for f in files if (PY_TEST.match(f) or JS_TEST.match(f)) and exists(tip, f)]
    about = {"fix": name, "commits": [s[:9] for s in shas], "tests": tests}
    if not product:
        return {**about, "ok": True, "why": "changes no product file"}
    if not tests:
        return {**about, "ok": False, "why": f"it changes {len(product)} product file(s) and no test"}
    content = git("ls-tree", "-r", tip, "--", *product, *tests) + git("ls-tree", "-r", base, "--", *product)
    held = PROOFS / f"{hashlib.sha1(content.encode()).hexdigest()[:16]}.json"
    if held.exists():
        return {**json.loads(held.read_text()), "kept": True}
    scratch = Path(tempfile.mkdtemp(prefix="proof-"))
    tree = scratch / "tree"
    try:
        git("worktree", "add", "-q", "--detach", str(tree), tip)
        if (REPO / "node_modules").is_dir():
            (tree / "node_modules").symlink_to(REPO / "node_modules")
        with_fix, said_with = run_tests(tree, tests)
        if with_fix is not True:
            return {**about, "ok": False, "why": f"its tests do not pass with the fix ({said_with})"}
        for path in product:
            if exists(base, path):
                git("checkout", "-q", base, "--", path, cwd=tree)
            else:
                (tree / path).unlink(missing_ok=True)
        without, said_without = run_tests(tree, tests)
        if without is not False:
            why = ("its tests pass without the fix too, so they do not catch the bug" if without
                   else f"its tests gave no verdict without the fix ({said_without})")
            return {**about, "ok": False, "why": why}
        result = {**about, "ok": True, "why": f"fails without the fix ({said_without}), passes with it ({said_with})"}
        PROOFS.mkdir(parents=True, exist_ok=True)
        held.write_text(json.dumps(result, indent=1))
        return result
    finally:
        subprocess.run(["git", "-C", str(REPO), "worktree", "remove", "--force", str(tree)], capture_output=True, timeout=120)
        shutil.rmtree(scratch, ignore_errors=True)


def to_inbox(missing: list[dict]) -> None:
    """One line per fix, once: the next phase reads the inbox first and writes the test."""
    text = INBOX.read_text() if INBOX.exists() else "# Owner's inbox\n\n## New\n\n## Taken\n"
    for r in missing:
        mark = f"{r['fix']} is not proven by a test"
        if mark in text.split("## Taken")[0] or "## New\n" not in text:
            continue
        line = (f"- (push gate) **{mark}, so no push goes out:** {r['why']}. Write a test that fails without the fix "
                f"and passes with it (subject naming {r['fix']}), then `autopilot.sh proof`.\n")
        text = text.replace("## New\n", f"## New\n\n{line}", 1)
    INBOX.write_text(text)


def main(argv: list[str]) -> int:
    inbox = "--inbox" in argv
    span = next((a for a in argv if not a.startswith("-")), "origin/main..HEAD")
    results = []
    try:
        for name, shas in fixes(span).items():
            results.append(prove(name, shas))
            r = results[-1]
            print(f"{'proven' if r['ok'] else 'NOT PROVEN'}  {r['fix']}: {r['why']}{' [kept]' if r.get('kept') else ''}", flush=True)
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError) as exc:
        print(f"NOT PROVEN  the check itself failed ({type(exc).__name__}: {str(exc)[:200]})")
        return NOT_PROVEN                      # a gate that cannot look does not open
    missing = [r for r in results if not r["ok"]]
    if missing and inbox:
        to_inbox(missing)
    print(f"proof: {len(results)} fix(es) in {span}, {len(missing)} not proven")
    return NOT_PROVEN if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
