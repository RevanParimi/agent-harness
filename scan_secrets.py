#!/usr/bin/env python3
"""No secret leaves the box (HARNESS-15, owner 14 Dec 2026): a scan before every commit and push.

StockAgent and agent-harness are both public, so a key committed is exposed the moment it is pushed.
This scans what a commit or a push would publish, with a short list of high-confidence rules, and
prints the file, the line and the rule, never the value (a short fingerprint of it, for the ignore
file). Standard library only; no network.

  scan_secrets.py --staged            what `git commit` would record (pre-commit, pre-merge-commit)
  scan_secrets.py --message FILE      a commit message (commit-msg hook); git's `#` comment lines are skipped
  scan_secrets.py --range REV...      the commits REV... names (`new --not old`); pre-push, push gate
  scan_secrets.py --history           every commit of every branch, once (the first run)
  scan_secrets.py --repo DIR          the repository to read (default: the current folder's)
  scan_secrets.py --label NAME        the ignore file's name for it (default: stockagent or harness)
  scan_secrets.py --switch on|off|status   the way back: one flag file, flags/secret_scan_off
  scan_secrets.py --integrity [--expect-hooks]   the hooks and the ignore file are as committed (the push gate)

Exit 0 clean (or switched off), 1 a hit, 2 the scan itself failed. A failed scan refuses: the way
back is the switch, not a silent pass.

The ignore file, secret-scan-ignore.txt, holds one false alarm per line:
    repo | path glob | rule | fingerprint or * | until YYYY-MM-DD | reason
An entry without a reason or a date, or past its date, applies to nothing. Phases cannot change it
(pretool_bash.py, pretool_files.py, and the commit hook below); the owner does.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import os
import re
import subprocess
import sys
from datetime import date
from pathlib import Path
from typing import Iterator, NamedTuple

AP = Path(__file__).resolve().parent
IGNORE = AP / "secret-scan-ignore.txt"
INBOX = AP / "INBOX.md"
SWITCH = AP / "flags" / "secret_scan_off"
LONG_LINE = 20000          # a longer line is read in overlapping windows of this size
WINDOW_OVERLAP = 1000      # wider than any key
SHOW_AT_MOST = 60          # hits printed; the rest are counted
PROTECTED = ("secret-scan-ignore.txt", "githooks/")      # a phase may not change these (harness repo)


# ---- the rules -------------------------------------------------------------------------------------

def _rule(name: str, pattern: str, flags: int = 0, group: int = 0):
    return name, re.compile(pattern, flags), group


STRONG_NAME = re.compile(r"(?i)api[_-]?key|secret|token|passw|credential|private[_-]?key")
SEGMENTED = re.compile(r"[-_:]")        # a cache key, an id, a sort key: words joined by separators, not a random key
KEYWORD = r"(?:api[_-]?key|secret|token|passw(?:or)?d|credential|private[_-]?key|[_-]key)"
NAME = r"(?<![\w-])(?P<n>[\w-]{0,60}" + KEYWORD + r"[\w-]{0,40})"       # bounded: no run-time blow-up on a long line
RULES = [
    _rule("private-key", r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY(?: BLOCK)?-----"),
    _rule("aws-access-key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    _rule("github-token", r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})"),
    _rule("anthropic-key", r"\bsk-ant-[A-Za-z0-9_-]{20,}"),
    _rule("openrouter-key", r"\bsk-or-v1-[0-9a-f]{40,}"),
    _rule("openai-key", r"\bsk-(?!ant-|or-)(?:proj-|svcacct-)?[A-Za-z0-9_-]{32,}"),
    _rule("tavily-key", r"\btvly-[A-Za-z0-9_-]{20,}"),
    _rule("groq-key", r"\bgsk_[A-Za-z0-9]{40,}"),
    _rule("resend-key", r"\bre_[A-Za-z0-9]{6,}_[A-Za-z0-9]{16,}"),
    _rule("google-api-key", r"\bAIza[0-9A-Za-z_-]{35}(?![0-9A-Za-z_-])"),
    _rule("slack-token", r"\bxox[baprs]-[0-9A-Za-z-]{10,}"),
    _rule("discord-webhook", r"discord(?:app)?\.com/api/webhooks/\d+/[\w-]{30,}"),
    _rule("healthchecks-ping-key", r"hc-ping\.com/[A-Za-z0-9_-]{20,}"),
    _rule("telegram-bot-token", r"(?<!\d)\d{8,10}:[A-Za-z0-9_-]{35}\b"),
    _rule("bearer-token", r"(?i)\bbearer\s+([A-Za-z0-9_.~+/=-]{20,})", 0, 1),
    _rule("url-credentials", r"\b[a-z][a-z0-9+.-]{1,15}://[^\s:/@\"']{1,40}:([^\s@/\"']{6,})@", 0, 1),
    # NAME_KEY = "a long random-looking value": Serper, Tavily, Railway and the other services whose
    # keys have no fixed shape. Quoted, or env style (NAME=value, NAME = value) or YAML (name: value), also
    # os.environ["NAME"] = "value"; the value must look random and must not look like a placeholder.
    _rule("secret-assignment",
          r"(?i)" + NAME + r"[\"'\])]{0,2}(?:\s*[:=]\s*[\"'](?P<v1>[^\"'\s]{20,})[\"']|\s*=\s*(?P<v2>[A-Za-z0-9_+/=.-]{20,})"
          r"|:\s+(?P<v3>[A-Za-z0-9_+/=.-]{20,}))", 0, -1),
    # os.getenv("NAME", "value"), environ.get(...), setenv(...): a key written as the default
    _rule("secret-assignment",
          r"(?i)(?:getenv|environ\.get|setenv|putenv|get)\(\s*[\"'](?P<n>[\w-]{0,60}" + KEYWORD + r"[\w-]{0,40})[\"']\s*,\s*"
          r"[\"'](?P<v1>[^\"'\s]{20,})[\"']", 0, -1),
]
TRIGGER = re.compile(r"(?i)BEGIN |AKIA|ASIA|gh[pousr]_|github_pat_|sk-|tvly-|gsk_|re_|AIza|xox[baprs]-|webhooks/|hc-ping|bearer|://|"
                     r"key|secret|token|passw|credential|\d{8,10}:[A-Za-z0-9_-]{35}")
PLACEHOLDER = re.compile(r"(?i)example|sample|dummy|placeholder|change[_-]?me|your[_-]|xxxx|test|fake|"
                         r"invented|redacted|\*\*\*|\.\.\.|^[a-z_.]+$|environ|getenv|\$\{|\$\(|\{\{|<[^>]*>|%\(|%s")
# what a name says is not a secret: a URL, a path, a header name, an environment variable's name, a label
BENIGN_NAME = re.compile(r"(?i)(?:url|uri|path|file|header|dir|name|endpoint|env|var|field|label|param|prefix)$")
BENIGN_VALUE = re.compile(r"^(?:[a-z][a-z0-9+.-]*://[^@\s]*|(?:/|\./|\.\./|~/)\S*|\S+\.(?:json|ya?ml|pem|txt|py|db|toml|ini|cfg))$",
                          re.I)
SECRET_FILE = re.compile(r"(?i)^(?:\.env(?:\..+)?|id_(?:rsa|dsa|ecdsa|ed25519)|.+\.(?:pem|p12|pfx|jks)|"
                         r"\.hc_(?:api|ping)_key|service-account.*\.json)$")
TEMPLATE_SUFFIX = (".example", ".sample", ".template", ".dist", ".tpl")
LONG_RUN = re.compile(r"[a-z0-9]{16,}")           # ...unless it holds a long run of key-like characters (shpat_<32 hex>)
SNAKE_IDENTIFIER = re.compile(r"^[a-z][a-z0-9]*(?:_[a-z0-9]+)+$")      # an unquoted value that is code, not a key
DOCUMENTED_EXAMPLE = "EXAMPLE"      # AWS's own documentation keys end in it (AKIAIOSFODNN7EXAMPLE)


class Hit(NamedTuple):
    commit: str      # "" for a staged change
    path: str
    line: int        # 0 for a file's name
    rule: str
    fp: str          # a short fingerprint of the value, for the ignore file


def _fp(rule: str, value: str) -> str:
    return hashlib.sha256((rule + ":" + value).encode("utf-8", "replace")).hexdigest()[:10]


CODE_REFERENCE = re.compile(r"^[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+$")       # self._cfg.s3_secret_access_key
HEADER_WORDS = re.compile(r"^(?:[A-Z][a-z]+-){2,}[A-Za-z0-9]*$")        # X-Api-Key-For-Service2


def looks_random(value: str) -> bool:
    return (not CODE_REFERENCE.match(value) and not BENIGN_VALUE.match(value) and not HEADER_WORDS.match(value)
            and len(set(value)) >= 8 and any(c.isdigit() for c in value) and any(c.isalpha() for c in value)
            and not PLACEHOLDER.search(value))


def _windows(line: str):
    if len(line) <= LONG_LINE:
        yield line
        return
    step = LONG_LINE - WINDOW_OVERLAP
    for i in range(0, len(line), step):
        yield line[i:i + LONG_LINE]
        if i + LONG_LINE >= len(line):
            return


def scan_line(line: str) -> list:
    """[(rule, fingerprint)] for one added line (a long one in overlapping windows)."""
    out, done = [], set()
    for part in _windows(line):
        for hit in _scan_part(part):
            if hit not in done:
                done.add(hit)
                out.append(hit)
    return out


def _scan_part(line: str) -> list:
    if not TRIGGER.search(line):
        return []
    out, seen = [], set()
    for name, rx, group in RULES:
        for m in rx.finditer(line):
            if group == -1:
                value = next((m.group(g) for g in ("v1", "v2", "v3") if g in rx.groupindex and m.group(g)), None)
                if not value or BENIGN_NAME.search(m.group("n")) or not looks_random(value):
                    continue
                if not m.groupdict().get("v1") and SNAKE_IDENTIFIER.match(value) and not LONG_RUN.search(value):
                    continue                  # unquoted and snake_case: a function or variable, not a key
                if not STRONG_NAME.search(m.group("n")) and (":" in value or len(SEGMENTED.findall(value)) >= 4):
                    continue                  # a name that says only "_key": not a cache key or an id
            else:
                value = m.group(group)
            if name == "openai-key" and not looks_random(value):
                continue
            if name == "bearer-token" and not looks_random(value):
                continue
            if name == "url-credentials" and (PLACEHOLDER.search(value) or len(set(value)) < 4):
                continue
            if name == "aws-access-key" and value.endswith(DOCUMENTED_EXAMPLE):
                continue
            if any(value in v or v in value for v in seen):
                continue                      # one key, one hit: a longer rule already named it
            seen.add(value)
            out.append((name, _fp(name, value)))
    return out


def scan_path(path: str) -> list:
    base = path.rsplit("/", 1)[-1]
    if base.lower().endswith(TEMPLATE_SUFFIX):
        return []
    return [("secret-file", _fp("secret-file", path))] if SECRET_FILE.match(base) else []


# ---- the ignore file -------------------------------------------------------------------------------

def _clean_env() -> dict:
    """Inside a linked worktree git exports its own GIT_DIR to a hook: ours must read the harness repo."""
    return {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}


def _ignore_text(path: Path | None) -> str:
    """A phase works with the COMMITTED ignore file: an uncommitted widening counts for nothing (the owner's
    session, with no AUTOPILOT_RUN_ID, reads the file as it is)."""
    if path is None and os.environ.get("AUTOPILOT_RUN_ID"):
        try:
            r = subprocess.run(["git", "-C", str(AP), "show", "HEAD:" + IGNORE.name], capture_output=True,
                               text=True, timeout=10, env=_clean_env())
            if r.returncode == 0:
                return r.stdout
        except (OSError, subprocess.SubprocessError):
            pass
    return (path or IGNORE).read_text(encoding="utf-8")


def load_ignore(today: date | None = None, path: Path | None = None):
    """(entries that apply, warnings). A line without a reason or a date applies to nothing."""
    today = today or date.today()
    entries, warnings = [], []
    try:
        text = _ignore_text(path)
    except FileNotFoundError:
        return [], []
    for n, raw in enumerate(text.splitlines(), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        parts = [p.strip() for p in raw.split("|")]
        if len(parts) != 6 or not all(parts):
            warnings.append(f"ignore file line {n}: needs repo | path | rule | fingerprint or * | until | reason")
            continue
        repo, glob, rule, fp, until, reason = parts
        try:
            end = date.fromisoformat(until)
        except ValueError:
            warnings.append(f"ignore file line {n}: the date {until!r} is not YYYY-MM-DD")
            continue
        if end < today:
            warnings.append(f"ignore file line {n}: ended {until}; it applies to nothing now")
            continue
        entries.append((repo, glob, rule, fp))
    return entries, warnings


def ignored(hit: Hit, label: str, entries: list) -> bool:
    return any(repo in ("*", label) and fnmatch.fnmatchcase(hit.path, glob) and rule in ("*", hit.rule)
               and fp in ("*", hit.fp)
               for repo, glob, rule, fp in entries)


# ---- reading git's diffs ---------------------------------------------------------------------------

DIFF_FLAGS = ["-c", "core.quotepath=false", "--no-pager"]
COMMON = ["-p", "-U0", "--no-color", "--no-ext-diff", "--no-textconv", "--no-renames", "--text", "--full-index",
          "--src-prefix=a/", "--dst-prefix=b/"]
# a merge is read against its first parent (what it brings in, a conflict's resolution too); the message is read
LOG_FLAGS = [*COMMON, "--diff-merges=first-parent", "--format=%x01%H%n%x02%B%x03"]
HUNK = re.compile(r"^@@ -\S+ \+(\d+)")
MESSAGE = "(commit message)"


def _stream(repo: str, args: list) -> Iterator[bytes]:
    p = subprocess.Popen(["git", "-C", repo, *DIFF_FLAGS, *args], stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE)
    assert p.stdout is not None
    yield from p.stdout
    err = p.stderr.read().decode("utf-8", "replace").strip() if p.stderr else ""
    if p.wait() != 0:
        raise RuntimeError(f"git {' '.join(args[:3])} failed: {err[:200]}")


def hits_in(lines: Iterator[bytes]) -> Iterator[Hit]:
    """Walk a `git log -p -U0` or `git diff -U0` stream; yield each hit."""
    commit, path, lineno, header, msg, msg_no = "", "", 0, False, False, 0
    pending = []                 # a secret file's name, waiting for its blob id (the `index` line)

    def flush():
        for rule, name in pending:
            yield Hit(commit, name, 0, rule, _fp(rule, name))
        pending.clear()

    for raw in lines:
        line = raw.decode("utf-8", "replace").rstrip("\n")
        if not msg and line.startswith("\x01"):
            yield from flush()
            commit, path = line[1:9], ""
            continue
        if not msg and line.startswith("\x02"):
            msg, msg_no, line = True, 1, line[1:]
        if msg:                                  # a commit message: read like a file of its own
            end = "\x03" in line
            for rule, fp in scan_line(line.split("\x03")[0]):
                yield Hit(commit, MESSAGE, msg_no, rule, fp)
            msg_no += 1
            msg = not end
            continue
        if line.startswith("diff --git "):
            yield from flush()
            rest = line[len("diff --git a/"):]
            n = (len(rest) - 3) // 2
            path = rest[:n] if rest[n:n + 3] == " b/" and rest[:n] == rest[n + 3:] else ""
            lineno, header = 0, True
            pending.extend((rule, path) for rule, _ in scan_path(path)) if path else None
        elif header and line.startswith("index "):
            blob = line.split()[1].split("..")[-1]
            for rule, _name in pending:
                if blob.strip("0"):                                   # all zeros: the file is being deleted
                    yield Hit(commit, path, 0, rule, _fp(rule, blob))     # pinned by the content, not the name
            pending.clear()
        elif header and line.startswith("+++ "):
            if line.startswith("+++ b/"):
                path = line[6:].rstrip("\t")
        elif line.startswith("@@"):
            m = HUNK.match(line)
            header, lineno = False, int(m.group(1)) if m else 0
        elif not header and line.startswith("+"):
            for rule, fp in scan_line(line[1:]):
                yield Hit(commit, path, lineno, rule, fp)
            lineno += 1
    yield from flush()


def message_hits(path: str) -> Iterator[Hit]:
    """A commit message as git hands it to the commit-msg hook: its `#` lines are git's own comments."""
    for n, line in enumerate(Path(path).read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if not line.startswith("#"):
            for rule, fp in scan_line(line):
                yield Hit("", MESSAGE, n, rule, fp)


def staged_hits(repo: str) -> Iterator[Hit]:
    yield from hits_in(_stream(repo, ["diff", "--cached", *COMMON]))


def range_hits(repo: str, revs: list) -> Iterator[Hit]:
    yield from hits_in(_stream(repo, ["log", *LOG_FLAGS, *revs, "--"]))


def history_hits(repo: str) -> Iterator[Hit]:
    yield from hits_in(_stream(repo, ["log", *LOG_FLAGS, "--all", "--"]))


def integrity(repos: list, expect_hooks: bool) -> list:
    """What would let a commit or push past the scan: the harness's hooks or ignore file changed from what is
    committed, a hook that git would skip (not executable), a repository that does not take the hooks."""
    problems = []
    watched = ["githooks", IGNORE.name, "scan_secrets.py"]
    env = _clean_env()
    top = subprocess.run(["git", "-C", str(AP), "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=10, env=env)
    if top.returncode == 0 and Path(top.stdout.strip()).resolve() == AP:
        changed = subprocess.run(["git", "-C", str(AP), "diff", "HEAD", "--name-only", "-z", "--", *watched],
                                 capture_output=True, text=True, timeout=30, env=env)
        if changed.returncode != 0:
            problems.append("the hooks and the ignore file could not be compared with what is committed")
        problems += [f"{n} differs from what is committed" for n in changed.stdout.split("\0") if n]
        tracked = subprocess.run(["git", "-C", str(AP), "ls-files", "-s", "-z", "--", "githooks"],
                                 capture_output=True, text=True, timeout=30, env=env)
        for entry in tracked.stdout.split("\0"):
            if entry and entry.split()[0] == "100755" and not os.access(AP / entry.split("\t", 1)[1], os.X_OK):
                problems.append(f"{entry.split(chr(9), 1)[1]} is not executable (git skips it)")
    if expect_hooks and (AP / "githooks").is_dir():
        for r in repos + [str(AP)]:
            got = subprocess.run(["git", "-C", r, "config", "--get", "core.hooksPath"], capture_output=True,
                                 text=True, timeout=10).stdout.strip()
            if os.path.realpath(got) != str(AP / "githooks"):
                problems.append(f"{r} takes its hooks from {got or 'nothing'}, not githooks")
    return problems


def protected_changes(repo: str, label: str) -> list:
    """A phase changing the ignore file or the hooks (the harness repository only): those paths. A
    new file is allowed once (their first commit); changing or deleting one later is the owner's."""
    if label != "harness" or not os.environ.get("AUTOPILOT_RUN_ID"):
        return []
    out = subprocess.run(["git", "-C", repo, "diff", "--cached", "--name-status", "--no-renames", "-z"],
                         capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise RuntimeError("git diff --cached failed")
    fields = out.stdout.split("\0")
    bad = []
    for status, name in zip(fields[0::2], fields[1::2]):
        if status != "A" and any(name == p or (p.endswith("/") and name.startswith(p)) for p in PROTECTED):
            bad.append(name)
    return bad


# ---- the run ---------------------------------------------------------------------------------------

def label_for(repo: str) -> str:
    try:
        url = subprocess.run(["git", "-C", repo, "remote", "get-url", "origin"], capture_output=True,
                             text=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        url = ""
    return "harness" if "agent-harness" in url or os.path.realpath(repo) == str(AP) else "stockagent"


def switch(action: str) -> int:
    if action in ("on", "off") and os.environ.get("AUTOPILOT_RUN_ID"):
        print("scan_secrets: the switch is the owner's; a phase cannot change it", file=sys.stderr)
        return 2
    if action == "off":
        SWITCH.parent.mkdir(parents=True, exist_ok=True)
        SWITCH.write_text("the owner switched the secret scan off\n")
        print("secret scan: OFF (hooks pass everything). Back on: scan_secrets.py --switch on")
    elif action == "on":
        SWITCH.unlink(missing_ok=True)
        print("secret scan: ON")
    else:
        print("secret scan: " + ("OFF" if SWITCH.is_file() else "ON"))
    return 0


def to_inbox(live: list) -> None:
    """One line, once, so that the next phase reads it first: what held the push (never a value)."""
    text = INBOX.read_text() if INBOX.exists() else "# Owner's inbox\n\n## New\n\n## Taken\n"
    mark = "the secret scan held the push"
    if mark in text.split("## Taken")[0] or "## New\n" not in text:
        return
    where = ", ".join(sorted({f"{h.path}" + (f":{h.line}" if h.line else "") + f" ({h.rule}, fp {h.fp})" for h in live})[:6])
    line = (f"- (push gate) **{mark}:** {len(live)} possible secret(s), at {where}. Look at each in the commit "
            "named by `scan_secrets.py --range origin/main..main`: a real key is taken out and the service issues a "
            "new one (Needs you: the owner replaces it); a false alarm goes to the owner for the ignore file.\n")
    INBOX.write_text(text.replace("## New\n", f"## New\n\n{line}", 1))


def report(hits: list, label: str, entries: list, warnings: list, what: str, inbox: bool = False) -> int:
    for w in warnings:
        print(f"scan_secrets: {w}", file=sys.stderr)
    live = [h for h in hits if not ignored(h, label, entries)]
    if not live:
        return 0
    if inbox:
        to_inbox(live)
    print(f"scan_secrets: REFUSED, {len(live)} possible secret(s) in {what} (the value is never printed):",
          file=sys.stderr)
    for h in live[:SHOW_AT_MOST]:
        where = f"{h.path}:{h.line}" if h.line else h.path
        print(f"  {('commit ' + h.commit + ' ') if h.commit else ''}{where}  rule={h.rule}  fp={h.fp}",
              file=sys.stderr)
    if len(live) > SHOW_AT_MOST:
        print(f"  ... and {len(live) - SHOW_AT_MOST} more", file=sys.stderr)
    print("A real key: take it out, and have the service issue a new one (a key once pushed is exposed). "
          "A false alarm: the owner adds a line to secret-scan-ignore.txt (repo | path | rule | fp | until | "
          "reason). A phase does not leave the change in the checkout (it would hold every push): an invented test "
          "value is built from parts or carries 'fake'/'test' in it; anything else is put aside with `git stash "
          "push -u -m \"<ID> held by the secret scan\"` and recorded under \"Needs you\" (rule and fp).",
          file=sys.stderr)
    return 1


def main(argv: list | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], allow_abbrev=False)
    ap.add_argument("--repo", default=".")
    ap.add_argument("--label")
    ap.add_argument("--staged", action="store_true")
    ap.add_argument("--message", help="a commit message file (the commit-msg hook)")
    ap.add_argument("--history", action="store_true")
    ap.add_argument("--range", action="store_true", help="the revisions to read follow, e.g. new --not old")
    ap.add_argument("--inbox", action="store_true", help="with --range: a hit also writes one INBOX.md line")
    ap.add_argument("--switch", choices=("on", "off", "status"))
    ap.add_argument("--integrity", action="store_true", help="the hooks and the ignore file are as committed")
    ap.add_argument("--expect-hooks", action="store_true", help="with --integrity: --repo and the harness take the hooks")
    argv = sys.argv[1:] if argv is None else list(argv)
    revs: list = []
    if "--range" in argv:                      # everything after it is git's: `new --not --remotes`
        i = argv.index("--range")
        argv, revs = argv[:i + 1], argv[i + 1:]
    args = ap.parse_args(argv)
    if args.switch:
        return switch(args.switch)
    if SWITCH.is_file():            # a folder of that name is not the switch
        print("scan_secrets: the scan is switched OFF (flags/secret_scan_off); nothing was checked",
              file=sys.stderr)
        return 0
    try:
        repo = subprocess.run(["git", "-C", args.repo, "rev-parse", "--show-toplevel"], capture_output=True,
                              text=True, timeout=10, check=True).stdout.strip()
        label = args.label or label_for(repo)
        if args.integrity:
            problems = integrity([repo], args.expect_hooks)
            for pr in problems:
                print("scan_secrets: INTEGRITY: " + pr, file=sys.stderr)
            return 1 if problems else 0
        entries, warnings = load_ignore()
        if args.staged:
            bad = protected_changes(repo, label)
            if bad:
                print("scan_secrets: REFUSED: a phase may not change " + ", ".join(bad) + " (HARNESS-15: the "
                      "ignore file and the hooks change only at the owner's word)", file=sys.stderr)
                return 1
            return report(list(staged_hits(repo)), label, entries, warnings, "the staged change")
        if args.message:
            return report(list(message_hits(args.message)), label, entries, warnings, "the commit message")
        if args.range:
            if not revs:
                ap.error("--range needs revisions")
            return report(list(range_hits(repo, revs)), label, entries, warnings, "the commits to push", args.inbox)
        if args.history:
            return report(list(history_hits(repo)), label, entries, warnings, "the history")
        ap.error("one of --staged, --message, --range, --history, --switch")
    except SystemExit:
        raise
    except Exception as e:      # the scan failing refuses, loudly: the switch is the way back
        print(f"scan_secrets: the scan itself failed ({type(e).__name__}: {str(e)[:200]}). Nothing was "
              "let through. To go on without it: scan_secrets.py --switch off (the owner's).", file=sys.stderr)
        return 2
    return 2


if __name__ == "__main__":
    sys.exit(main())
