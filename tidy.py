#!/usr/bin/env python3
"""The monthly clean-up check (CLEAN-008 step 3; owner, 24 Dec 2026: "the scheduler just checks them
monthly, no need complete review all the time"). A script: no model, no tokens.

It compares the project folder with `cleanup-known.json`, what the full review judged, and names only
what is new since: a new top-level file or folder that nothing names, a file nothing refers to, a
document whose code is all gone, a merged branch, a finished work copy, a folder that grew by more
than 200 MB; and what leftovers.py finds: functions nothing uses, documents that name something gone,
switches nobody has moved for months. It moves and deletes nothing. Each thing is named once (flags/tidy.json); a folder it
cannot read is said at every run. When something is found, the list goes to tidy/ and one line to
the inbox; when nothing is, one line goes to the log.

  tidy.py             check now (autopilot.sh tidy)
  tidy.py --look      print what a check would name, and write nothing
  tidy.py --if-due    for evening.py: from the month's first Sunday, 18:30 IST, once a month
"""
from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

AP = Path(__file__).resolve().parent
sys.path.insert(0, str(AP))               # python3 -I leaves the script's own folder out
import leftovers  # noqa: E402

ROOT = AP.parent                          # the project folder the known file's paths are under
KNOWN = "devops-product/docs/cleanup-known.json"
STATE_JSON = "docs/planning/PI-2026-09/STATE.json"
REPOS = ("StockAgent", "autopilot")
# Folders outside git whose documents also name things (not the clean-up list: it names everything).
NOTES = ("devops-product/docs", "harness-ui")
IST = timezone(timedelta(hours=5, minutes=30))
RUN_AT = (18, 30)
GREW_MB = 200
READ_LIMIT = 8_000_000                    # a longer file is not searched for names

TOKEN = re.compile(r"[\w.\-/]+")
CODE_NAMED = re.compile(r"(?<![\w/.-])(?:src|core|services|scripts|tools|tests)/[\w./-]+\.(?:py|js|mjs|ts|sh)\b")
PLANNING = "docs/planning/"               # evidence: never judged, and a mention there is no use of code
# Lists of every file: being listed there is not being used.
INVENTORY = re.compile(r"^(docs/architecture-map/|docs/PRODUCT_MAP\.md$|CODEBASE\.md$|"
                       r"tools/architecture_map/model/(model\.json$|curated/))")
CODE = (".py", ".js", ".mjs", ".ts", ".sh")
BY_CONVENTION = {"__init__.py", "conftest.py", "README.md", "LICENSE", "Dockerfile", "docker-compose.yml",
                 "package.json", "package-lock.json", "pyproject.toml", "config.yaml", "harness.toml"}
RUN_LITTER = {"__pycache__", ".pytest_cache", "node_modules", "tidy"}


class Unreadable(Exception):
    pass


def git(folder: Path, *args: str) -> str:
    try:
        r = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Unreadable(f"git in {folder}: {type(exc).__name__}") from None
    if r.returncode != 0:
        raise Unreadable(f"git {args[0]} in {folder}: {(r.stderr.strip().splitlines() or ['failed'])[-1][:160]}")
    return r.stdout


class Names:
    """Which files name what. A name counts when a file other than the named one holds it."""

    def __init__(self) -> None:
        self.code: dict[str, set[str]] = {}     # sources that can use code: all but planning and inventories
        self.any: dict[str, set[str]] = {}      # sources that can name anything else
        self.folders: set[str] = set()          # "parent/name" as written anywhere
        self.alone: set[tuple] = set()          # (top folder of the writer, "name"): written by itself

    def add(self, table: dict, token: str, source: str) -> None:
        held = table.setdefault(token, set())
        if len(held) < 2:
            held.add(source)

    def read(self, source: str, rel: str, text: str) -> None:
        tables = [self.any] if rel.startswith(PLANNING) else [self.any, self.code]
        tokens = set()
        for raw in set(TOKEN.findall(text)):
            token = raw.strip(".-/")
            if "/" in token or raw.endswith("/"):
                parts = token.split("/")
                self.folders.update(f"{a}/{b}" for a, b in zip(parts, parts[1:]))
                # A folder by itself: `name/`, or a file under it. Prose ("empty/old") is neither.
                if not raw.startswith("/") and (len(parts) == 1 or "." in parts[-1]):
                    self.alone.add((source.split("/", 1)[0], parts[0]))
                tokens.update((token, parts[-1]))
                token = parts[-1]
            dotted = token.split(".")
            tokens.update(".".join(dotted[:n]) for n in range(1, len(dotted) + 1) if n > 1 or len(dotted) == 1)
        if rel.endswith(".py"):
            tokens.update(imported(rel, text))
        for token in tokens:
            for table in tables:
                self.add(table, token, source)

    def used(self, table: dict, token: str, own: str) -> bool:
        return bool(table.get(token, set()) - {own})


def imported(rel: str, text: str) -> set[str]:
    """The modules a Python file imports, as dotted names; a sibling import also as `folder::name`."""
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return set()
    package, found = rel.split("/")[:-1], set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            mods = [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = package[:len(package) - node.level + 1] if node.level else []
            head = ".".join([*base, *([node.module] if node.module else [])])
            mods = [head] + [f"{head}.{a.name}" if head else a.name for a in node.names]
        else:
            continue
        for mod in mods:
            if mod:
                found.add(mod)
                found.add(f"{'/'.join(package)}::{mod.split('.')[0]}")
    return found


def repo_files(root: Path, errors: list) -> dict[str, list[str]]:
    out = {}
    for repo in REPOS:
        try:
            out[repo] = [f for f in git(root / repo, "ls-files", "-z").split("\0") if f]
        except Unreadable as exc:
            errors.append(str(exc))
    return out


def index(root: Path, files: dict, errors: list) -> tuple[Names, dict]:
    names, texts = Names(), {}
    for repo, rels in files.items():
        for rel in rels:
            path = root / repo / rel
            if INVENTORY.match(rel):
                continue
            try:
                if path.is_symlink() or path.stat().st_size > READ_LIMIT:
                    continue
                data = path.read_bytes()
            except FileNotFoundError:
                continue                        # removed, not yet committed
            except OSError as exc:
                where = f"{repo}/{rel}"
                shut = None                       # one line for the folder that is shut, not one a file
                for folder in path.parents:
                    if folder == root / repo or os.access(folder, os.X_OK):
                        break
                    shut = folder
                if shut:
                    where = f"{repo}/{shut.relative_to(root / repo)}/"
                errors.append(f"cannot read {where} ({type(exc).__name__})")
                continue
            if b"\0" in data:
                continue
            text = data.decode("utf-8-sig", "replace")      # a BOM would stop the parse
            names.read(f"{repo}/{rel}", rel, text)
            texts[f"{repo}/{rel}"] = text
    for folder in NOTES:
        for path in sorted((root / folder).glob("*.md")):
            if path.name != "CLEANUP-LIST.md":
                try:
                    names.read(f"{folder}/{path.name}", PLANNING, path.read_text("utf-8-sig", "replace"))
                except OSError as exc:
                    errors.append(f"cannot read {folder}/{path.name} ({type(exc).__name__})")
    return names, texts


def known_paths(known: dict) -> set[str]:
    """Every path the review judged by name: its items' and the files it kept that nothing names."""
    out = {f"StockAgent/{p}" for p in known.get("unnamed_but_kept", [])}
    out.update(p for item in known.get("items", []) for p in item.get("paths", []))
    out.update(p.rstrip("/") for p in known.get("kept_at_step3", {}))     # as the list prints a folder
    return out


def unreferred(files: dict, names: Names, known: dict) -> list[str]:
    judged = known_paths(known)
    # A folder that holds files the review kept unnamed is loaded by its name (lenses, seeds, fixtures).
    # Tests and files found by their name by convention do not make their folder one of those.
    by_folder = {f"StockAgent/{p}".rsplit("/", 1)[0] for p in known.get("unnamed_but_kept", [])
                 if "/" in p and (base := p.rsplit("/", 1)[1]) not in BY_CONVENTION and not base.startswith("test_")}
    out = []
    for repo, rels in files.items():
        for rel in rels:
            full, base = f"{repo}/{rel}", rel.rsplit("/", 1)[-1]
            if (full in judged or full.rsplit("/", 1)[0] in by_folder or INVENTORY.match(rel)
                    or rel.startswith(PLANNING) or any(p.startswith(".") for p in rel.split("/"))
                    or base in BY_CONVENTION or base.startswith("test_") or ".test." in base):
                continue
            code = base.endswith(CODE)
            table = names.code if code else names.any
            wanted = [base, rel]
            if base.endswith(".py"):
                folder = "/".join(rel.split("/")[:-1])
                wanted += [rel[:-3].replace("/", "."), f"{folder}::{base[:-3]}"]
            if not any(names.used(table, w, full) for w in wanted):
                out.append(full)
    return out


def subject_gone(root: Path, files: dict, texts: dict, known: dict) -> list[str]:
    """Documents that name code files of which not one is left. Planning records are history."""
    judged, out = known_paths(known), []
    held = {rel for rels in files.values() for rel in rels}
    for full, text in texts.items():
        repo, rel = full.split("/", 1)
        if not rel.endswith(".md") or full in judged or rel.startswith(PLANNING) or INVENTORY.match(rel):
            continue
        named = set(CODE_NAMED.findall(text))
        if named and not any(n in held or os.path.exists(root / r / n) for n in named for r in REPOS):
            out.append(full)
    return out


def left_over(root: Path, files: dict, texts: dict, known: dict, now: datetime, errors: list) -> dict[str, list[str]]:
    """What leftovers.py names, without what was judged: a line's first word is its name in the known file."""
    held = {rel for rels in files.values() for rel in rels}
    commands = leftovers.shell_commands(texts.get("autopilot/autopilot.sh", ""))
    found: dict[str, list[str]] = {"Functions nothing uses": [], "Functions only tests use": [],
                                   "Documents that name something gone": [], "Switches nobody has moved for months": []}
    unused, tested, documents, switches = found.values()

    def exists(name: str) -> bool:
        return name in held or any(os.path.exists(root / r / name) for r in REPOS)

    def skip(rel: str) -> bool:
        return rel.startswith(PLANNING) or bool(INVENTORY.match(rel))

    for repo in files:
        own = {full.split("/", 1)[1]: text for full, text in texts.items() if full.startswith(repo + "/")}
        for table, more in zip((unused, tested), leftovers.functions(repo, own, skip)):
            table += more
        documents += leftovers.documents(repo, own, skip, CODE_NAMED, exists, commands)
        if "config.yaml" in own:
            try:
                switches += leftovers.switches(repo, "config.yaml", git(root / repo, "blame", "--line-porcelain", "main", "--", "config.yaml"), now)
            except Unreadable as exc:
                errors.append(str(exc))
    judged = known_paths(known)
    gone = set(subject_gone(root, files, texts, known))          # named already as a whole
    documents[:] = [d for d in documents if d.split(" ", 1)[0] not in gone]
    return {kind: [i for i in items if i.split(" ", 1)[0] not in judged] for kind, items in found.items()}


def new_entries(root: Path, known: dict, files: dict, names: Names, errors: list) -> list[str]:
    tracked = {f"{repo}/{rel}" for repo, rels in files.items() for rel in rels}
    judged, out = known_paths(known), []
    for folder, had in known.get("top_level", {}).items():
        path = root if folder == "." else root / folder
        try:
            now = sorted(os.listdir(path))
        except FileNotFoundError:
            continue                            # gone is not new
        except OSError as exc:
            errors.append(f"cannot read {folder}/ ({type(exc).__name__})")
            continue
        for name in now:
            full = name if folder == "." else f"{folder}/{name}"
            if name in had or name in RUN_LITTER or full in judged or full in tracked:
                continue                        # a tracked file is judged by what refers to it
            if os.path.isdir(path / name):
                parent = (root if folder == "." else path).name
                if (any(t.startswith(full + "/") for t in tracked)
                        or f"{parent}/{name}" in names.folders or (folder.split("/")[0], name) in names.alone):
                    continue
                out.append(full + "/")
            elif not names.used(names.any, name, full):
                out.append(full)
    return out


def merged_branches(root: Path, errors: list) -> tuple[list[str], list[str]]:
    """(merged branches, finished work copies). A story branch whose task is not done is left alone."""
    try:
        done = {t["id"] for t in json.loads(git(root / "StockAgent", "show", f"main:{STATE_JSON}"))["tasks"]
                if t["status"] == "done"}
    except (Unreadable, ValueError, KeyError, TypeError):
        errors.append("cannot read STATE.json on main: story branches are not judged")
        done = set()
    branches, copies = [], []
    for repo in REPOS:
        try:
            listed = git(root / repo, "for-each-ref", "--merged=main", "--format=%(refname:short)%09%(worktreepath)",
                         "refs/heads")
        except Unreadable as exc:
            errors.append(str(exc))
            continue
        for line in listed.splitlines():
            branch, _, tree = line.partition("\t")
            if branch == "main" or branch.startswith("story/") and branch.split("/", 1)[1] not in done:
                continue
            if not tree:
                branches.append(f"{repo}: {branch}")
            elif Path(tree).resolve() != (root / repo).resolve():
                try:
                    if not git(Path(tree), "--no-optional-locks", "status", "--porcelain").strip():
                        copies.append(f"{tree} ({branch})")
                except Unreadable as exc:
                    errors.append(str(exc))
    return branches, copies


def sizes(root: Path, folders: list, free: dict, errors: list) -> tuple[dict, set]:
    """Apparent size of each folder in MB (1,000,000 bytes), one walk; and the folders not read whole.
    A folder in `free` (kept on purpose, so its growth asks for nothing) counts in no size."""
    total = {f: 0 for f in folders}
    broken: set[str] = set()

    def inside(rel: str) -> list[str]:
        return [f for f in folders if f == "." or rel == f or rel.startswith(f + "/")]

    def failed(exc: OSError) -> None:
        if isinstance(exc, FileNotFoundError):
            return                              # gone while we walked (a test's scratch copy)
        rel = os.path.relpath(exc.filename or str(root), root)
        errors.append(f"cannot read {rel}/ ({type(exc).__name__})")
        broken.update(inside(rel))

    for here, dirs, names in os.walk(root, onerror=failed):
        rel = os.path.relpath(here, root)
        if rel in free:
            dirs.clear()
            continue
        found = 0
        for name in [*names, *(d for d in dirs if os.path.islink(os.path.join(here, d)))]:
            try:
                found += os.lstat(os.path.join(here, name)).st_size
            except OSError as exc:
                failed(exc)
        for f in inside(rel):
            total[f] += found
    return {f: round(n / 1_000_000) for f, n in total.items() if os.path.isdir(root / f)}, broken


def under(child: str, parent: str) -> bool:
    return child != parent and (parent == "." or child.startswith(parent + "/"))


def grown(now: dict, base: dict) -> dict[str, int]:
    """Folders over their baseline by more than GREW_MB, deepest first. A parent is named only for
    growth that the folders named inside it do not explain."""
    out: dict[str, int] = {}
    for f in sorted(now, key=lambda f: -1 if f == "." else f.count("/"), reverse=True):
        if f not in base:
            continue
        below = [c for c in out if under(c, f)]
        explained = sum(out[c] for c in below if not any(under(c, p) for p in below))
        if now[f] - base[f] - explained > GREW_MB:
            out[f] = now[f] - base[f]
    return out


def check(root: Path, known: dict, state: dict, when: datetime | None = None) -> tuple[dict, list, dict]:
    """(found by kind, what could not be read, the folder baselines to keep)"""
    errors: list[str] = []
    files = repo_files(root, errors)
    names, texts = index(root, files, errors)
    branches, copies = merged_branches(root, errors)
    now, broken = sizes(root, list(known.get("size_mb", {})), known.get("grows_freely", {}), errors)
    base = {f: state.get("sizes", {}).get(f, mb) for f, mb in known.get("size_mb", {}).items()}
    big = grown(now, base)          # a folder not read whole is at least this big
    # A baseline follows a folder down, and up once it is named, its parents' with it.
    keep = {}
    for f, mb in base.items():
        said = f in big or any(under(c, f) for c in big)
        if f in broken:                 # a partial size may raise a baseline, never lower it
            keep[f] = max(now.get(f, mb), mb) if said else mb
        else:
            keep[f] = now[f] if f in now and (said or now[f] < mb) else mb
    found = {
        "New top-level files and folders that nothing names": new_entries(root, known, files, names, errors),
        "Files nothing refers to": unreferred(files, names, known),
        "Documents whose code is all gone": subject_gone(root, files, texts, known),
        "Merged branches": branches,
        "Finished work copies (merged, nothing uncommitted; ignored files not looked at)": copies,
        "Folders grown by more than 200 MB": [f"{f}/: {base[f]} MB then, {now[f]} MB now" for f in big],
        **left_over(root, files, texts, known, when or datetime.now(IST), errors),
    }
    return found, errors, keep


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(path: Path, state: dict) -> Path:
    """Written beside the file; the caller renames it into place."""
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True))
    return tmp


def run(now: datetime, look: bool = False, month: str = "") -> tuple[int, str]:
    """A check that cannot report returns 1 with a line that stays the same from try to try and writes
    nothing: evening.py logs it once and tries again."""
    known = load(ROOT / KNOWN)
    if not known.get("top_level"):
        return 1, f"not checked: {ROOT / KNOWN} is missing or unreadable"
    inbox = AP / "INBOX.md"
    text = inbox.read_text() if inbox.exists() else "# Owner's inbox\n\n## New\n\n## Taken\n"
    if "## New\n" not in text and not look:
        return 1, f"not checked: {inbox} has no '## New' line"
    state_path = AP / "flags" / "tidy.json"
    state = load(state_path)
    found, errors, keep = check(ROOT, known, state, now)
    named = set(state.get("named", []))
    every = {f"{kind}|{item}" for kind, items in found.items() for item in items}
    fresh = {kind: [i for i in items if f"{kind}|{i}" not in named] for kind, items in found.items()}
    fresh = {kind: sorted(items) for kind, items in fresh.items() if items}
    if errors:
        fresh["Could not be read (said at every run)"] = sorted(set(errors))
    count = sum(len(v) for v in fresh.values())
    body = "".join(f"\n## {kind}\n\n" + "".join(f"- {i}\n" for i in items) for kind, items in fresh.items())
    if look:
        return 0, body.strip() or "nothing new since the review"
    state["sizes"] = keep
    # What is gone is forgotten, so its return is named; not when something could not be read.
    state["named"] = sorted(named | every if errors else every)
    if month:
        state["month"] = month
    try:
        saved = save(state_path, state)       # first: what cannot be saved is not told, or it is told again and again
        said = "nothing new since the review"
        if count:
            listed = AP / "tidy" / f"tidy-{now:%Y-%m-%d}.md"
            listed.parent.mkdir(exist_ok=True)
            with listed.open("a") as fh:      # a second run the same day adds to it
                fh.write(f"# Monthly clean-up check, {now:%Y-%m-%d %H:%M} IST\n\nNothing was moved or deleted.\n{body}\n")
            text = inbox.read_text() if inbox.exists() else text        # as it is now, not as before the walk
            if "## New\n" not in text:
                return 1, f"not checked: {inbox} has no '## New' line"
            line = (f"- (monthly check) **{count} thing(s) new since the clean-up review:** the list is {listed}. "
                    "For each, find who uses it, then keep it or clean it (CLEAN-008's rules: logs and data are "
                    "never deleted).\n")
            inbox.write_text(text.replace("## New\n", f"## New\n\n{line}", 1))
            said = f"{count} new, the list is {listed}; one line in the inbox"
        saved.replace(state_path)
        with (AP / "autopilot.log").open("a") as fh:
            fh.write(f"{now:%Y-%m-%d %H:%M} IST  tidy: {said}\n")
    except OSError as exc:
        return 1, f"not checked: what it found cannot be written ({type(exc).__name__} under {AP})"
    return 0, said


def due(now: datetime) -> bool:
    """From the month's first Sunday at RUN_AT, until that month's run is done: a box that was off then
    catches up. The review's own month counts as done."""
    first = now.replace(day=1, hour=RUN_AT[0], minute=RUN_AT[1], second=0, microsecond=0)
    first += timedelta(days=(6 - first.weekday()) % 7)
    done = max(str(load(AP / "flags" / "tidy.json").get("month", "")), str(load(ROOT / KNOWN).get("judged_at", ""))[:7])
    return now >= first and f"{now:%Y-%m}" > done


def main(argv: list[str], now: datetime | None = None) -> int:
    now = now or datetime.now(IST)
    if argv not in ([], ["--look"], ["--if-due"]):
        print("tidy, tidy --look or tidy --if-due")
        return 2
    if argv == ["--if-due"] and not due(now):
        return 0
    rc, said = run(now, look=argv == ["--look"], month=f"{now:%Y-%m}" if argv == ["--if-due"] else "")
    print(said)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
