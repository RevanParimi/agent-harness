#!/usr/bin/env python3
"""A note over its size limit is not committed (owner's word, 30 Dec 2026). Run by githooks/pre-commit in the repository
that commits, on what is staged there and not on the files in the folder.

Why: a resume note went in at 2,344 bytes and again at 2,056 (limit 2,048), once although its check had printed FAIL; the
fault came out only in the half-hour suite before a push, and the push window was lost.

The limits are the product's own: LIMIT_BYTES in its scripts/ci/check_resume.py and check_handoff_size.py. A product
without them has no such notes. When this script itself cannot read them it says so and lets the commit go: the push gate
(prepush-suite.sh) runs the same checks again. Standard library only. Exit 1 refuses the commit.
"""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

RESUME, HANDOFF = "scripts/ci/check_resume.py", "scripts/ci/check_handoff_size.py"


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def product(root: Path, rel: str):
    """The product's own check as a module, or None where it has none."""
    if not (root / rel).is_file():
        return None
    spec = importlib.util.spec_from_file_location(Path(rel).stem, root / rel)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def faults(root: Path) -> list[str]:
    staged = git("diff", "--cached", "--name-only", "--diff-filter=d", "-z").decode("utf-8", "surrogateescape").split("\0")
    out = []
    notes = [n for n in staged if n.startswith("docs/planning/") and n.endswith("-resume.md")]
    check = product(root, RESUME) if notes else None
    for name in notes if check else ():
        size = len(git("show", f":{name}"))
        if size > check.LIMIT_BYTES:
            out.append(f"{name} is {size:,} bytes, over {check.LIMIT_BYTES:,}: take out {size - check.LIMIT_BYTES:,} or more")
    check = product(root, HANDOFF)
    if check:
        name = Path(check.HANDOFF).resolve().relative_to(root.resolve()).as_posix()
        if name in staged:
            size = check.section_bytes(git("show", f":{name}").decode("utf-8"))
            if size > check.LIMIT_BYTES:
                out.append(f"{name}: its current section is {size:,} bytes, over {check.LIMIT_BYTES:,}: "
                           f"take out {size - check.LIMIT_BYTES:,} or more")
    return out


def main() -> int:
    sys.dont_write_bytecode = True
    try:
        found = faults(Path(git("rev-parse", "--show-toplevel").decode().strip()))
    except Exception as exc:  # a fault of this script's must not stop all work; the push gate checks again
        print(f"note check: could not run ({exc!r}); the commit goes on, the push gate checks the notes again", file=sys.stderr)
        return 0
    for line in found:
        print(f"note check: {line}. Nothing was committed.", file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
