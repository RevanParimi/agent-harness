#!/usr/bin/env python3
"""Three more parts of the monthly check (owner, 29 Dec 2026: "group into compatible schedulers instead of
having too many"): tidy.py calls them, so they share its one list, its one inbox line and its memory of what
was said. No model; nothing is changed.

  functions   a function or class nothing uses, or only tests use
  documents   a document that names a code file or an autopilot.sh command that is gone
  switches    an on/off switch with a rollback note that nobody has moved for 60 days: its other side may go

Each is a candidate to judge, not a verdict: a name built at run time is not seen. To keep one, put its first
word (as the list prints it) in `kept_at_step3` of the known file.
"""
from __future__ import annotations

import ast
import re
from collections import Counter
from datetime import datetime

WORD = re.compile(r"[A-Za-z_]\w*")
USES = (".py", ".sh", ".js", ".mjs", ".ts", ".html", ".json", ".yaml", ".yml", ".toml")     # what can call a function
# called by a framework, by name
BY_NAME = re.compile(r"(__|visit_|test_)\w*|model_post_init|do_GET|do_POST|log_message|handle_error|process_request|"
                     r"server_close|redirect_request|main")
DATED = re.compile(r"\d{4}-\d\d-\d\d|(^|/)(audit|archive|evidence)/")     # a record of its day names what was there then
SWITCH = re.compile(r"^(\s*)([\w-]+):\s*(true|false)\b(.*)$", re.I)
KEY = re.compile(r"^(\s*)([\w-]+):")
STILL_DAYS = 60


def is_test(rel: str) -> bool:
    return rel.startswith("tests/") or "/tests/" in rel or rel.rsplit("/", 1)[-1].startswith("test_") or ".test." in rel


def definitions(tree: ast.Module):
    """(name, lines) of the functions and classes at the top of a file or of a class. A decorated one is
    skipped: its decorator hands it to somebody (a route, a validator, a fixture)."""
    waiting = list(tree.body)
    while waiting:
        node = waiting.pop(0)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if not node.decorator_list and not BY_NAME.fullmatch(node.name):
                yield node.name, node.end_lineno - node.lineno + 1
            if isinstance(node, ast.ClassDef):
                waiting = node.body + waiting


def functions(repo: str, texts: dict[str, str], skip) -> tuple[list[str], list[str]]:
    """(nothing uses it, only tests use it). `texts`: the repository's files; `skip`: is this path no evidence?"""
    app, tests = Counter(), Counter()
    for rel, text in texts.items():
        if rel.endswith(USES) and not skip(rel):
            (tests if is_test(rel) else app).update(WORD.findall(text))
    unused, tested = [], []
    for rel, text in sorted(texts.items()):
        if not rel.endswith(".py") or is_test(rel) or skip(rel):
            continue
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            continue
        for name, lines in definitions(tree):
            if app[name] <= 1:
                (tested if tests[name] else unused).append(f"{repo}/{rel}::{name} ({lines} lines)")
    return unused, tested


def documents(repo: str, texts: dict[str, str], skip, code_named, exists, commands: set[str]) -> list[str]:
    """Documents that name a code file which is gone (`exists` knows), or a command autopilot.sh has not."""
    out = []
    for rel, text in sorted(texts.items()):
        if not rel.endswith(".md") or skip(rel) or DATED.search(rel):
            continue
        gone = {n for n in code_named.findall(text) if not exists(n)}
        if commands:
            gone |= {f"autopilot.sh {c}" for c in re.findall(r"`[^`\n]*?autopilot\.sh ([a-z]+)", text) if c not in commands}
        if gone:
            out.append(f"{repo}/{rel} names " + ", ".join(sorted(gone)))
    return out


def shell_commands(text: str) -> set[str]:
    """What a shell script's `case` answers to."""
    return {c for row in re.findall(r"^\s*([\w|-]+)\)(?:\s|$)", text, re.M) for c in row.split("|")}


def switches(repo: str, rel: str, blame: str, now: datetime) -> list[str]:
    """The config's true/false keys with "rollback" in their comment (beside or right above), unmoved since
    STILL_DAYS. `blame`: git blame --line-porcelain of the file."""
    out, above, path, moved = [], "", [], 0
    for row in blame.splitlines():
        if row.startswith("committer-time "):
            moved = int(row.split()[1])
        if not row.startswith("\t"):
            continue
        line = row[1:]
        if line.strip().startswith("#"):
            above += line.lower()
            continue
        key, hit = KEY.match(line), SWITCH.match(line)
        if key:
            path = [p for p in path if p[0] < len(key[1])] + [(len(key[1]), key[2])]
        days = (now.timestamp() - moved) / 86400
        if hit and "rollback" in above + hit[4].lower() and days >= STILL_DAYS:
            out.append(f"{repo}/{rel}::{'.'.join(p[1] for p in path)} is {hit[3].lower()}, not moved for {STILL_DAYS} days or more")
        above = ""
    return out
