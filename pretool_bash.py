#!/usr/bin/env python3
"""PreToolUse hook for the autopilot's Bash calls: refuse commands that trap a phase or destroy things.

Rule 1 (9 Dec 2026): a wait loop on `pgrep -f`. Phase 1209-1356-p3 waited 2 h 45 min on
`until ! pgrep -f guarded_suite.py; do sleep 15; done`: the pattern is in the waiting shell's own
command line and in Claude's prompt, so pgrep never comes back empty. A bracket ("[g]uarded")
does not help, since the prompt still matches. rescue.py frees a phase caught this way; this
hook stops the loop being written.

Rule 5 (HARNESS-5, the owner's inbox of 14 Dec 2026): no push to StockAgent's `main`. Only the
runner pushes it, in a job-free window, after the full suite and the proof gate. A story branch and
the harness repository stay open; the owner's own session may push at their word.

Rule 6 (HARNESS-15, owner 14 Dec 2026): the secret scan cannot be got round. No `--no-verify` (or
`git commit -n`), no change of `core.hooksPath` or other git config through the environment, and no
write to the scan's ignore file, its hooks or its switch (a phase only; the owner's session has no
AUTOPILOT_RUN_ID). The Edit and Write tools are pretool_files.py's.

Rules 2 to 4 (HARNESS-3, the owner's beta grant, 9 Dec 2026: phases run in bypassPermissions, so
the safety rails are code):
  2. no force push;
  3. no recursive `rm` outside /tmp, /var/tmp and caches that rebuild themselves;
  4. nothing that deletes production data without BACKUP_RECEIPT=<a file written in the last 24 h>.
A guard against a mistake, not against someone trying to get past it: a command built at run
time, or a local script that deletes when run, is not seen.

Reads the hook's JSON on stdin; prints a deny decision, or nothing (allowed). On its own error it
allows the call, unless the text plainly holds a recursive rm or a force push.
"""
from __future__ import annotations

import fnmatch
import json
import os
import re
import shlex
import subprocess
import sys
import time
from typing import NamedTuple

# a loop word, then pgrep, then -f, on one line: three searches in turn, since one regex for it took
# 9 s on an 8 KB line, past the hook's time limit (a timed-out hook lets the command run)
LOOP_WORD = re.compile(r"\b(?:while|until)\b")
PGREP_WORD = re.compile(r"\bpgrep\b")
DASH_F = re.compile(r"\s-[A-Za-z]*f")
WHY = ("Refused by the autopilot (rescue rule, 9 Dec 2026): a while/until loop on `pgrep -f` "
       "matches its own shell and Claude's prompt, so it never ends; a phase sat 2 h 45 min on "
       "one. Instead start the long command with run_in_background and wait for its "
       "notification, or wait on its PID: `while kill -0 $PID 2>/dev/null; do sleep 15; done`, "
       "or on a file it writes when done.")
RAIL = "Refused by the safety rails (HARNESS-3, owner 9 Dec 2026): "
WHY_FORCE = (RAIL + "a force push can destroy history on GitHub. Push without --force, -f, a "
             "+refspec or --mirror; if origin moved, `git fetch` and rebase. The owner's 'forced "
             "push' means push now.")
WHY_RM = (RAIL + "a recursive delete outside scratch ({what}). Allowed: paths inside /tmp (your "
          "scratchpad) or /var/tmp, written so they can be read here, and __pycache__, "
          ".pytest_cache, .ruff_cache, node_modules. For tracked files use `git rm -r`, for a "
          "worktree `git worktree remove`; otherwise leave it and tell the owner.")
WHY_PROD = (RAIL + "this deletes production data ({what}) without a backup receipt. Back it up "
            "first, write what was saved and where to a file, and run again with "
            "BACKUP_RECEIPT=<that file> in front (not empty, written in the last 24 h). A "
            "read-only probe must not delete: take that line out.")
WHY_UNREAD = (RAIL + "the hook could not read this command, and it holds a recursive rm or a "
              "force push. Write it as plain separate commands.")
STOCKAGENT_GIT = os.path.realpath("/home/coder/project/StockAgent/.git")
# Set in the environment the owner starts their own session with, never read from a command: the
# hook's own environment is the session's, a phase cannot change it by writing `VAR=1 git push`.
OWNER_PUSH = "AUTOPILOT_OWNER_PUSH"
MAIN_BRANCHES = {"main", "master"}
PUSH_VALUE_OPTS = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
WHY_MAIN = (RAIL + "a phase does not push StockAgent's main (HARNESS-5, owner 14 Dec 2026). Only the "
            "runner pushes it, in a job-free window, after the full suite on that exact commit and "
            "the proof gate. Leave the commits on main and write \"push pending (next window)\"; "
            "a story branch is open (`git push origin story/<ID>`), and so is the "
            "agent-harness repository. At the owner's word they push from their own session, started "
            "with " + OWNER_PUSH + "=1 in its environment (setting it inside a command does nothing).")
PUSH_COARSE = re.compile(r"\bgit\b[^\n;|&]*\bpush\b(?![^\n;|&]*\bstory/)")
COARSE = re.compile(r"\brm\s+(?:-\S+\s+)*(?:-[A-Za-z]*[rR]|--recursive)"
                    r"|\bpush\b[^\n;|&]*\s(?:--force|-f\b)")

# the last one is where replay.py and behaviour.py build their throwaway copies
SCRATCH = ("/tmp", "/var/tmp", "/home/coder/replay-scratch")
CACHES = {"__pycache__", ".pytest_cache", ".ruff_cache", "node_modules"}
SHELLS = {"bash", "sh", "zsh", "dash"}
KEYWORDS = {"then", "do", "else", "elif", "if", "while", "until", "!", "{", "}", "time", "exec",
            "command", "builtin", "nohup", "setsid"}
# wrappers that run the rest of their line, with the options of theirs that take a value
WRAPPERS = {"sudo": {"-u", "-g"}, "env": {"-u", "-C"}, "nice": {"-n"}, "ionice": {"-c", "-n"},
            "stdbuf": {"-i", "-o", "-e"}, "timeout": {"-s", "-k", "--signal", "--kill-after"},
            "xargs": {"-I", "-n", "-P", "-L", "-d", "-a", "-E", "-s"},
            "unshare": {"-S", "-G", "-R", "-w", "--setuid", "--setgid", "--root", "--wd"},
            "flock": {"-w", "--wait", "--timeout", "-E", "--conflict-exit-code"}}
# tmux commands that start what follows them, with their options that take a value
TMUX_STARTS = {"new-session": "ceEFfnstxy", "new": "ceEFfnstxy", "new-window": "ceFnt", "neww": "ceFnt",
               "split-window": "ceFlpt", "splitw": "ceFlpt", "respawn-pane": "cet", "respawnp": "cet",
               "respawn-window": "cet", "respawnw": "cet", "run-shell": "cdt", "run": "cdt"}
ASSIGN = re.compile(r"^([A-Za-z_]\w*)\+?=(.*)$", re.S)
SENT_FILE = (".py", ".sh", ".sql")
SENDERS = {"base64", "cat", "gzip", "bzip2", "xz", "zstd", "tar"}   # what puts a local file on the wire
DECLARE = {"export", "local", "declare", "readonly", "typeset"}
RECEIPT_AGE_S = 24 * 3600


class Cmd(NamedTuple):
    words: list
    docs: list       # heredoc bodies: data, unless the command is a shell or reaches production
    inputs: list     # files read with <
    mark: str = ""   # "(" or ")" around a subshell or $( ): cd and variables stay inside
    chained: bool = False   # runs only if what came before succeeded (&&) or beside it (|)


# ---- reading a command as the shell would --------------------------------------------------------

def parse(script: str) -> list:
    out: list = []
    _script(script, 0, False, out)
    return out


def _sub(s: str, i: int, out: list) -> int:
    """A $( ) body starting at i; returns the index after its closing parenthesis."""
    out.append(Cmd([], [], [], "("))
    j = _script(s, i, True, out)
    out.append(Cmd([], [], [], ")"))
    return j


def _backtick(s: str, i: int, out: list) -> int:
    j = s.find("`", i + 1)
    j = len(s) if j < 0 else j
    out.append(Cmd([], [], [], "("))
    _script(s[i + 1:j], 0, False, out)
    out.append(Cmd([], [], [], ")"))
    return j + 1


def _script(s: str, i: int, nested: bool, out: list) -> int:
    words: list = []
    docs: list = []
    inputs: list = []
    waiting: list = []   # heredocs opened on this line: (delimiter, strip tabs, the command's docs)
    word = None          # the pieces of the word being read
    redirect = ""        # the next word is the target of this redirection
    depth = 0
    chained = False

    def add(text):
        nonlocal word
        if word is None:
            word = []
        word.append(text)

    def end_word():
        nonlocal word, redirect
        if word is not None:
            if not redirect:
                words.append("".join(word))
            elif redirect == "<":
                inputs.append("".join(word))
            redirect = ""
            word = None

    def end_cmd(then=None):
        """`then` is the operator that ended it; None (a parenthesis) leaves the chain as it was."""
        nonlocal words, docs, inputs, redirect, chained
        end_word()
        had = bool(words or docs or inputs or any(w[2] is docs for w in waiting))
        if had:
            out.append(Cmd(words, docs, inputs, "", chained))
        if then is not None and (had or then != "\n"):     # `a &&` at a line's end stays chained
            chained = then in ("&&", "|", "|&")
        words, docs, inputs, redirect = [], [], [], ""

    n = len(s)
    while i < n:
        c = s[i]
        if c == "\\":
            if s[i + 1:i + 2] != "\n":
                add(s[i + 1:i + 2])
            i += 2
        elif c == "'":
            j = s.find("'", i + 1)
            j = n if j < 0 else j
            add(s[i + 1:j])
            i = j + 1
        elif c == '"':
            add("")
            i += 1
            while i < n and s[i] != '"':
                if s[i] == "\\" and s[i + 1:i + 2] in ('"', "\\", "$", "`", "\n"):
                    if s[i + 1] != "\n":
                        add(s[i + 1])
                    i += 2
                elif s.startswith("$(", i) and not s.startswith("$((", i):
                    j = _sub(s, i + 2, out)
                    add(s[i:j])
                    i = j
                elif s[i] == "`":
                    j = _backtick(s, i, out)
                    add(s[i:j])
                    i = j
                else:
                    add(s[i])
                    i += 1
            i += 1
        elif s.startswith("$((", i) and "))" in s[i:]:
            j = s.find("))", i) + 2          # arithmetic: its << opens no heredoc
            add(s[i:j])
            i = j
        elif s.startswith("$(", i):
            j = _sub(s, i + 2, out)
            add(s[i:j])
            i = j
        elif c == "`":
            j = _backtick(s, i, out)
            add(s[i:j])
            i = j
        elif c == "#" and word is None:
            j = s.find("\n", i)
            i = n if j < 0 else j
        elif c == "\n":
            end_cmd("\n")
            i += 1
            for delim, strip, target in waiting:
                body = []
                while i < n:
                    j = s.find("\n", i)
                    j = n if j < 0 else j
                    line = s[i:j]
                    i = j + 1
                    if (line.lstrip("\t") if strip else line) == delim:
                        break
                    body.append(line)
                target.append("\n".join(body))
            waiting = []
        elif c in " \t":
            end_word()
            i += 1
        elif s.startswith("<<<", i):
            end_word()
            i += 3
        elif s.startswith("<<", i):
            m = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|\\?([^\s;&|<>()]+))").match(s, i)
            if not m:
                i += 2
                continue
            end_word()
            delim = next(g for g in m.groups()[1:] if g is not None)
            waiting.append((delim, bool(m.group(1)), docs))
            i = m.end()
        elif c in "<>" or s.startswith("&>", i):
            m = re.compile(r"&>>?|>>?[&|]?|<>|<&?").match(s, i)
            if word is not None and "".join(word).isdigit():
                word = None          # the 2 of 2>file
            end_word()
            redirect = m.group(0)
            i = m.end()
        elif c in ";&|":
            op = s[i:i + 2] if s[i:i + 2] in ("&&", "||", ";;", "|&") else c
            end_cmd(op)
            i += len(op)
        elif c == "(":
            end_cmd()
            out.append(Cmd([], [], [], "("))
            depth += 1
            i += 1
        elif c == ")":
            end_cmd()
            if nested and depth == 0:
                return i + 1
            out.append(Cmd([], [], [], ")"))
            depth -= 1
            i += 1
        else:
            add(c)
            i += 1
    end_cmd()
    return n


# ---- the rules -------------------------------------------------------------------------------------

def past_options(words: list, valued: str) -> list:
    """The words after the leading short options; the last letter of a group may take the next word."""
    w = list(words)
    while w and w[0].startswith("-") and len(w[0]) > 1:
        option = w.pop(0)
        if option[-1] in valued and not set(option[1:-1]) & set(valued) and w:
            w.pop(0)
    return w


def tmux_runs(args: list) -> list:
    """What `tmux [-L x] new-session [...] COMMAND` starts, as a shell's words; nothing for the rest of tmux."""
    w = past_options(args, "cfLST")
    if not w or w[0] not in TMUX_STARTS:
        return []
    ran = past_options(w[1:], TMUX_STARTS[w[0]])
    return ["bash", "-c", ran[0] if len(ran) == 1 else shlex.join(ran)] if ran else []


def unwrap(words: list):
    """The command a line really runs, and whether xargs feeds it more arguments."""
    w = list(words)
    from_stdin = False
    while w:
        head = os.path.basename(w[0])
        if ASSIGN.match(w[0]):
            w.pop(0)
        elif head in KEYWORDS:
            w.pop(0)
            while w and w[0].startswith("-"):
                w.pop(0)
        elif head in WRAPPERS:
            w.pop(0)
            while w and (w[0].startswith("-") or ASSIGN.match(w[0])):
                if w.pop(0) in WRAPPERS[head] and w:
                    w.pop(0)
            if head in ("timeout", "flock") and w:
                w.pop(0)                  # the time; the lock's file or number
            if head == "flock" and w and w[0] in ("-c", "--command"):
                w = ["bash", "-c", *w[1:2]]
            from_stdin = from_stdin or head == "xargs"
        elif head == "tmux" and tmux_runs(w[1:]):
            w = tmux_runs(w[1:])
        else:
            break
    return w, from_stdin


def expand(word: str, env: dict) -> str:
    return re.sub(r"\$\{(\w+)\}|\$(\w+)",
                  lambda m: env.get(m.group(1) or m.group(2), m.group(0)), word)


def resolve(path: str, cwd, env: dict):
    """The absolute path, or None when it cannot be known. A path with an unknown variable counts
    as the folder named literally before it."""
    p = expand(path, env)
    if p == "~" or p.startswith("~/"):
        p = env["HOME"] + p[1:]
    elif p.startswith("~"):
        p = os.path.expanduser(p)
    if p.startswith(("~", "{")):
        return None
    if "$" in p or "`" in p:
        if "/.." in p[len(re.split(r"[$`]", p)[0]):]:
            return None
        p = re.split(r"[$`]", p)[0]
        if "/" in p:
            p = p[:p.rfind("/")]
        elif p:
            p = "."                   # m_$t is inside the current folder
        if not p:
            return None
    if not os.path.isabs(p):
        if cwd is None:
            return None
        p = os.path.join(cwd, p)
    return re.sub(r"^/{2,}", "/", os.path.normpath(p))     # normpath keeps a leading "//"


def is_scratch(target: str, cwd, env: dict) -> bool:
    p = resolve(target, cwd, env)
    if p is None:
        return False
    if target.endswith("/"):
        p = os.path.realpath(p)       # `rm -rf link/` empties what the link points to
    else:
        p = os.path.join(os.path.realpath(os.path.dirname(p)), os.path.basename(p))
    if os.path.basename(p) in CACHES:
        return True
    for root in SCRATCH:
        if p.startswith(root + "/"):
            parts = p[len(root) + 1:].split("/")
            first = parts[0]
            if len(parts) == 1 and re.fullmatch(r"claude-\d+", first):
                return False          # every session's scratchpad
            if first.startswith(".") and set(first) & set("*?["):
                return False
            return first[:1] not in ("*", "?", "[", "")
    return False


def recursive_rm(args: list):
    """(is it recursive, its targets)"""
    recursive, targets, options = False, [], True
    for a in args:
        if options and a == "--":
            options = False
        elif options and a.startswith("-") and len(a) > 1:
            recursive = recursive or a == "--recursive" or (not a.startswith("--") and bool(set(a) & {"r", "R"}))
        else:
            targets.append(a)
    return recursive, targets


def only_empty_folders(args: list) -> bool:
    """`find ... -type d -empty -delete` can only remove empty folders. Both tests must come before
    -delete (find works left to right), with nothing joined by "or", turned round or run."""
    if {"-o", "-or", ",", "!", "-not", "-exec", "-execdir", "-ok", "-okdir"} & set(args):
        return False
    before = args[:args.index("-delete")]
    return "-empty" in before and any(before[i:i + 2] == ["-type", "d"] for i in range(len(before)))


def git_call(args: list):
    """(the folder given with -C or None, the subcommand and its arguments)"""
    i, folder = 0, None
    while i < len(args) and args[i].startswith("-"):
        if args[i] == "-C":
            folder = "".join(args[i + 1:i + 2])
        i += 2 if args[i] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env") else 1
    return folder, args[i:]


def forced_clean(args: list) -> bool:
    _, call = git_call(args)
    if call[:1] != ["clean"]:
        return False
    short = "".join(a[1:] for a in call[1:] if a.startswith("-") and not a.startswith("--"))
    return ("f" in short or "--force" in call) and not ("n" in short or "--dry-run" in call)


def force_push(args: list) -> bool:
    _, call = git_call(args)
    if call[:1] != ["push"]:
        return False
    for a in call[1:]:
        if _long_option(a, "--mirror", 3) or a.startswith(("--force", "+")) or re.match(r"-[A-Za-z]*f", a):
            return True
    return False


def _git_out(where: str, *args: str):
    """The output of git run in `where`: a string, None when git says no (not a repository), and
    an OSError or a timeout is raised."""
    r = subprocess.run(["git", "-C", where, *args], capture_output=True, text=True, timeout=3,
                       stdin=subprocess.DEVNULL, errors="replace")
    return r.stdout.strip() if r.returncode == 0 else None


def is_stockagent(where) -> bool:
    """Whether a folder is inside StockAgent's repository or one of its worktrees. An unknown folder,
    or a git that cannot be run, counts as yes: the hook is a guard, and it refuses when unsure."""
    if where is None or not os.path.isdir(where):
        return True                       # a folder not there yet may be a worktree of StockAgent
    try:
        common = _git_out(where, "rev-parse", "--git-common-dir")
        if common is None:
            return False
        return os.path.realpath(os.path.join(where, common)) == STOCKAGENT_GIT
    except Exception:                     # the hook must not fail open on an odd answer
        return True


def current_branch(where):
    """The checked-out branch, or None when it cannot be read (detached, no such folder, no git)."""
    try:
        return _git_out(where, "symbolic-ref", "-q", "--short", "HEAD")   # None: detached or unreadable
    except Exception:
        return None


def _name_hits_main(dest: str) -> bool:
    """Whether a destination ref, as git resolves it, can be main or master (a pattern too)."""
    if any(fnmatch.fnmatchcase("refs/heads/" + b, dest) for b in MAIN_BRANCHES):
        return True                       # refs/*, refs/h*, r*
    for prefix in ("refs/heads/", "heads/"):
        if dest.startswith(prefix):
            dest = dest[len(prefix):]
            break
    return any(fnmatch.fnmatchcase(b, dest) for b in MAIN_BRANCHES) or dest in MAIN_BRANCHES


def _tracked_branch_is_main(where: str) -> bool:
    """Whether a push with no refspec goes to main by the branch's own setup (push.default
    upstream, a branch made from origin/main), which its name does not show."""
    try:
        dest = _git_out(where, "rev-parse", "--symbolic-full-name", "@{push}")
    except Exception:
        return True
    return bool(dest) and dest.rsplit("/", 1)[-1] in MAIN_BRANCHES


def refspec_kind(r: str):
    """"main" when a refspec's destination can be main, "head" when it names the checked-out branch
    (HEAD, @, or a name the hook cannot know yet), else None."""
    r = r.lstrip("+")
    src, colon, dst = r.partition(":")
    dest = dst if colon else src
    if r == ":" or ("*" in dest and _name_hits_main(dest)):
        return "main"
    if colon and not dst:
        return None
    if dest.startswith(("story/", "refs/heads/story/", "refs/tags/")):
        return None                       # not main, whatever follows
    if "$" in dest or "`" in dest or dest in ("HEAD", "@"):
        return "head"
    return "main" if _name_hits_main(dest) else None


def _config_sends_main(where: str) -> bool:
    """Whether the repository's saved settings make a plain `git push` send main: push.default
    matching, a remote's push refspec naming main, a pattern or HEAD, or a mirror remote."""
    try:
        out = _git_out(where, "config", "--get-regexp", r"^(push\.default|remote\..*\.(push|mirror))$")
    except Exception:
        return True
    for line in (out or "").splitlines():
        key, _, value = line.partition(" ")
        key = key.lower()
        if key == "push.default" and value.strip().lower() == "matching":
            return True
        if key.endswith(".mirror") and value.strip().lower() in ("true", "yes", "on", "1"):
            return True
        if key.endswith(".push") and any(refspec_kind(v) == "main" for v in value.split()):
            return True
    return False


def _remote_is_stockagent(where, remote: str) -> bool:
    """Whether the remote's push address names StockAgent's repository (a clone, an alias)."""
    if where is None:
        return False
    try:
        url = _git_out(where, "remote", "get-url", "--push", remote or "origin")
    except Exception:
        return True
    return bool(url) and bool(re.search(r"stockagent", url, re.I))


def _long_option(flag: str, full: str, least: int) -> bool:
    """Git takes any unambiguous start of a long option: `--al` is `--all`."""
    name = flag.split("=", 1)[0]
    return name.startswith("--") and len(name) >= least and full.startswith(name)


def main_push(args: list, here, env: dict, piped: bool = False, branch_hint=None, config_changed: bool = False,
              remote_changed: bool = False):
    """The reason to refuse `git <args>` when it pushes StockAgent's main (HARNESS-5), else None.
    Reached: a destination that is main or master or a pattern or shorthand for it, `--all`,
    `--branches`, matching branches (`:`), a branch named by a variable or a command, and a push
    with no refspec or `HEAD` while main is checked out or the branch is set to push to main."""
    folder, call = git_call(args)
    if call[:1] != ["push"]:
        return None
    where = resolve(folder, here, env) if folder else here
    before = args[:len(args) - len(call)]
    flags, plain, skip, repo, dry = [], [], False, None, False
    for a in call[1:]:
        if skip:
            skip = False
            if repo == "":
                repo = a
        elif a.startswith("--repo="):
            repo = a.split("=", 1)[1]
        elif a == "--repo":
            skip, repo = True, ""
        elif a in PUSH_VALUE_OPTS:
            skip = True
        elif a.startswith("-") and not a.startswith("--"):
            flags.append(a)                       # a cluster: after an `o` the rest is its value
            head_, _, _ = a[1:].partition("o")
            dry = dry or "n" in head_
            skip = a.endswith("o")
        elif a.startswith("-"):
            flags.append(a)
            if _long_option(a, "--dry-run", 5):
                dry = True
            elif _long_option(a, "--no-dry-run", 7):
                dry = False                       # the last of the two counts
        else:
            plain.append(a)
    if dry:
        return None                               # sends nothing
    remote = repo if repo is not None else (plain[0] if plain else "")
    refspecs = plain[1:] if repo is None else plain
    # the repository may be named by something other than the folder
    named = remote_changed or bool(re.search(r"stockagent", remote, re.I)) \
        or any(re.match(r"remote\..*\.(push)?url=.*stockagent", a, re.I) for a in before)
    for i, a in enumerate(before):
        git_dir = a.split("=", 1)[1] if a.startswith("--git-dir=") else \
            "".join(before[i + 1:i + 2]) if a == "--git-dir" else None
        if git_dir is not None:
            d = resolve(git_dir, here, env)
            named = named or d is None or os.path.realpath(d) == STOCKAGENT_GIT
    if env.get("GIT_DIR"):
        d = resolve(env["GIT_DIR"], here, env)
        named = named or d is None or os.path.realpath(d) == STOCKAGENT_GIT
    config = config_changed or any(re.match(r"(push\.default|remote\..*\.(push|mirror))(=|$)", a, re.I)
                                   for a in before) \
        or any(a.startswith("--config-env") for a in before) \
        or any(k.startswith("GIT_CONFIG") for k in env)    # settings given on the command line
    explicit = piped or (config and not refspecs)   # a piped name cannot be read; settings matter when no branch is named
    implicit = False
    if any(_long_option(f, "--all", 4) or _long_option(f, "--branches", 3) or _long_option(f, "--mirror", 3)
           for f in flags):
        explicit = True
    elif not refspecs:
        implicit = "--tags" not in flags          # `git push --tags` sends no branch
    else:
        for r in refspecs:
            kind = refspec_kind(expand(r.lstrip("+"), env))
            explicit = explicit or kind == "main"
            implicit = implicit or kind == "head"
    if not (explicit or implicit):
        return None
    if not (named or is_stockagent(where) or _remote_is_stockagent(where, remote)):
        return None
    if os.environ.get(OWNER_PUSH) == "1" and not os.environ.get("AUTOPILOT_RUN_ID"):
        return None
    if not explicit and where is not None and not named:
        branch = current_branch(where)
        if branch_hint is not None and (branch_hint[0] in MAIN_BRANCHES or branch_hint[2] == where):
            # a checkout of main holds for the whole worktree; another branch only for the very folder
            name, created = branch_hint[0], branch_hint[1]
            if name in MAIN_BRANCHES:
                branch = name
            elif created:
                branch = name
        if branch is not None and branch not in MAIN_BRANCHES:
            if refspecs or not ((branch_hint is None and _tracked_branch_is_main(where))
                                or _config_sends_main(where)):
                return None                       # a story branch
    return WHY_MAIN


def railway_use(args: list):
    """("remote", args after ssh/run), ("destroy", what) or (None, None)."""
    plain, skip = [], False
    for a in args:
        if not skip and not a.startswith("-"):
            plain.append(a)
        skip = a in ("-s", "--service", "-e", "--environment", "-p", "--project")
    if plain[:1] and plain[0] in ("delete", "down"):
        return "destroy", "railway " + plain[0]
    if plain[:1] and plain[0] in ("volume", "environment", "service") and {"delete", "detach", "remove"} & set(plain[1:3]):
        return "destroy", "railway " + " ".join(plain[:2])
    for i, a in enumerate(args):
        if a in ("ssh", "run", "connect"):
            return "remote", args[i + 1:]
    return None, None


REMOTE_CALL = re.compile(
    r"\bDELETE\s+FROM\b|\bDROP\s+(?:TABLE|INDEX|VIEW|DATABASE|SCHEMA)\b|\bTRUNCATE\s+TABLE\b"
    r"|\bALTER\s+TABLE\s+\S+\s+DROP\b"
    r"|(?<![\w-])shred\s|(?<![\w-])truncate\s+-|\s-delete\b"
    r"|[\[(]\s*[\"'](?:/(?:usr/)?bin/)?rm[\"']\s*,"                  # subprocess.run(["rm", ...])
    # the app's own functions that delete
    r"|\b(?:delete|purge|wipe)_\w+\s*\(|\b(?:remove_holding|remove_user|remove_stock|drop_idea)\w*\s*\(", re.I)
# Python that removes a file: group 1 is what it removes, group 2 the object whose .unlink() it is
FILE_CALL = re.compile(r"\b(?:os\.(?:remove|unlink|rmdir|removedirs)|(?:shutil\.)?rmtree)\s*\(\s*([^,)\n]*)"
                       r"|(?:\b(\w+))?\.unlink\s*\(")
REMOTE_RM = re.compile(r"(?<![\w./-])(?:/(?:usr/)?bin/)?rm((?:[ \t]+-[\w-]+)*)((?:[ \t]+[\"']?[^\s;&|<>\"')]+[\"']?)*)")
# what may stand right before an rm that is really run: the start of a command, or find's -exec
STARTS_CMD = re.compile(r"(?:^|[;&|(\n]|\s-exec(?:dir)?)\s*$")
XARGS = re.compile(r"\bxargs(?:[ \t]+-\S+(?:[ \t]+(?:\d+|\{\}))?)*[ \t]+$")
RAILWAY_VALUE = {"-s", "--service", "-e", "--environment", "-p", "--project"}


def own_temp(what: str, text: str) -> bool:
    """Whether what the script removes is its own: a path under /tmp, or a name it filled from
    tempfile or a /tmp path. A read-only probe cleans up its copy this way."""
    what = what.strip()
    if re.match(r"f?[\"']/tmp/", what):
        return ".." not in what
    if not re.fullmatch(r"[A-Za-z_]\w*", what):
        return False
    n = re.escape(what)
    return bool(re.search(
        rf"\b{n}\s*=[^\n;]*\b(?:mkdtemp|mkstemp|TemporaryDirectory)\s*\("
        rf"|\b{n}\s*=\s*(?:[\w.]*Path\(\s*)?f?[\"']/tmp/"
        rf"|\bfor\s+{n}\s+in\s*[(\[](?:\s*f?[\"']/tmp/[^\"',\n]*[\"']\s*,)*"
        rf"(?:\s*f?[\"']/tmp/[^\"',\n]*[\"'])?\s*[)\]]", text))


def remote_delete(text: str, shell: bool = False):
    """What in the text sent to production deletes something, or None. Its /tmp is scratch.
    `shell`: the text is read by a shell there (the command line, or a heredoc fed to a remote
    shell), where an rm that starts a command is real."""
    m = REMOTE_CALL.search(text)
    if m:
        return m.group(0).strip()
    for m in FILE_CALL.finditer(text):
        if not own_temp(m.group(1) if m.group(1) is not None else m.group(2) or "", text):
            return m.group(0).strip()[:80]
    for m in REMOTE_RM.finditer(text):
        flags = m.group(1).split()
        targets = [t.strip("\"'") for t in m.group(2).split()]
        before = text[max(0, m.start() - 200):m.start()]     # not all of it: that is quadratic
        if shell and XARGS.search(before):
            return "xargs " + m.group(0).strip()[:70]        # its targets cannot be read
        starts = shell and targets and STARTS_CMD.search(before)
        if not starts and not flags and not any(set(t) & set("/*$.") for t in targets):
            continue                 # the letters "rm" in code or prose
        if not targets or not all(t.startswith("/tmp/") and ".." not in t for t in targets):
            return m.group(0).strip()[:80]
    return None


def reads_a_shell(rest: list) -> bool:
    """Whether `railway ssh <rest>` hands its stdin to a shell: it names one, or no command."""
    words = " ".join(rest).split()
    if any(os.path.basename(w) in SHELLS for w in words):
        return "-c" not in words
    skip = False
    for w in words:
        if not skip and not w.startswith("-"):
            return False
        skip = not skip and w in RAILWAY_VALUE
    return True


def sent_by(c: Cmd, words: list, cwd, env: dict) -> list:
    """What a command puts on the wire: the local scripts that `$(base64 -w0 probe.py)`,
    `cat x.sh |` or `< x.py` read, and its heredocs. A file only grepped or run here is not sent."""
    head = os.path.basename(words[0]) if words else ""
    if head != "railway" and head not in SENDERS:
        return []
    texts = list(c.docs)
    for name in (words[1:] if head in SENDERS else []) + c.inputs:
        p = resolve(name, cwd, env) if name.endswith(SENT_FILE) else None
        if p and os.path.isfile(p) and os.path.getsize(p) < 1_000_000:
            with open(p, errors="replace") as f:
                texts.append(f.read())
    return texts


def receipt_ok(path, cwd, env: dict) -> bool:
    p = resolve(path, cwd, env) if path else None
    try:
        st = os.stat(p) if p and os.path.isfile(p) else None
    except OSError:
        return False
    return bool(st and st.st_size > 0 and time.time() - st.st_mtime < RECEIPT_AGE_S)


def rails(command: str, cwd, env=None, depth: int = 0):
    """The reason to refuse the command, or None."""
    cmds = parse(command)
    if not env:
        env = {"HOME": os.environ.get("HOME", "/home/coder")}
        if os.environ.get("TMPDIR"):       # unset, "$TMPDIR/x" is /x
            env["TMPDIR"] = os.environ["TMPDIR"]
    env = dict(env)
    stack: list = []
    receipt = None
    deletes = None            # what the command deletes on production
    remote_lines: list = []   # the command lines it runs there
    sent: list = []           # the scripts it sends
    here = cwd
    unsure = None             # (the folder before) after a cd into a folder that is not there yet
    branch_hint = None        # the branch an earlier `git checkout`/`switch` of this line moved to
    config_changed = False    # an earlier `git config` of this line may have changed where a push goes
    remote_changed = False    # an earlier `git remote add/set-url` may have pointed a remote at StockAgent
    for c in cmds:
        if c.mark == "(":
            stack.append((here, dict(env), unsure, branch_hint))
            continue
        if c.mark == ")":
            if stack:
                here, env, unsure, before = stack.pop()
                # HEAD lives on disk: a checkout of main inside ( ) or $( ) stays, any other one is
                # gone with the subshell
                if not (branch_hint and branch_hint[0] in MAIN_BRANCHES):
                    branch_hint = before
            continue
        if unsure and not c.chained:
            # this runs even if that cd failed, which leaves the shell where it was
            if not (unsure[0] and is_scratch(unsure[0], unsure[0], env)):
                here = None
            unsure = None
        words, from_stdin = unwrap(c.words)
        lead = c.words[:len(c.words) - len(words)] if words else c.words
        if words and words[0] in DECLARE:
            lead = [w for w in words[1:] if not w.startswith("-")]
        for w in lead:
            m = ASSIGN.match(w)
            if not m:
                continue
            name, value = m.group(1), m.group(2)
            if name == "BACKUP_RECEIPT":
                receipt = resolve(value, here, env)
            if re.match(r"\$\(\s*mktemp\b[^)/]*\)$", value):
                value = "/tmp/mktemp." + name
            env[name] = expand(value, env)
        sent.extend(sent_by(c, words, here, env))
        if not words:
            continue
        head, args = os.path.basename(words[0]), words[1:]
        if branch_hint and not c.chained and branch_hint[0] not in MAIN_BRANCHES:
            branch_hint = None        # an earlier checkout may have failed: only an && chain trusts it
        if head == "git":
            folder_, sub = git_call(args)
            tracked = resolve(folder_, here, env) if folder_ else here
            if sub[:1] in (["checkout"], ["switch"]) and "--" not in sub:
                names = [a for a in sub[1:] if not a.startswith("-")]
                created = any(re.fullmatch(r"-[bBcC]", a) for a in sub[1:])
                patching = any(a in ("-p", "--patch") or a.startswith("--pathspec") for a in sub[1:])
                if "-" in sub[1:] or (names and names[0].startswith("@{")) or (names and re.search(r"[$`]", names[0])):
                    branch_hint = ("main", True, tracked)      # the branch before: unknown, so main
                elif names and not patching:
                    # a branch switch has one name; with -b/-c a start point may follow. Two names
                    # without -b/-c restore files from a branch and switch nothing.
                    if created or len(names) == 1:
                        branch_hint = (names[0], created, tracked)
            elif sub[:1] == ["config"] and not {"get", "--get", "--get-all", "--get-regexp", "--list", "-l"} & set(sub):
                if any(re.match(r"(push\.default|remote\..*\.(push|mirror))$", a, re.I) for a in sub[1:]):
                    config_changed = True
                if any(re.match(r"remote\..*\.(push)?url$", a, re.I) for a in sub[1:]):
                    remote_changed = True
            elif sub[:1] == ["branch"] and re.search(r"(?:-u|--set-upstream-to|--track)\b.*\b(?:main|master)\b", " ".join(sub[1:])):
                config_changed = True
            elif sub[:1] == ["remote"] and ({"add", "set-url"} & set(sub)):
                remote_changed = True
        if head == "for" and args:
            env.pop(args[0], None)
        elif head in ("cd", "pushd"):
            to = next((a for a in args if not a.startswith("-")), env["HOME"])
            before = here
            # `cd -` goes back to a folder the hook did not track: unknown, which counts as StockAgent
            here = None if ("$" in expand(to, env) or "-" in args) else resolve(to, here, env)
            if here and not os.path.isdir(here):
                unsure = unsure or (before,)
        elif head == "popd":
            here = None
        elif head in SHELLS or head in ("eval", "trap"):
            inner = []
            if head == "trap":
                inner = args[:1]
            elif head == "eval":
                inner = [" ".join(args)]
            else:
                flag = next((i for i, a in enumerate(args) if re.match(r"-[a-z]*c$", a)), None)
                inner = args[flag + 1:flag + 2] if flag is not None else c.docs
            for script in inner:
                why = rails(script, here, env, depth + 1) if depth < 4 else None
                if why:
                    return why
        elif head == "git" and force_push(args):
            return WHY_FORCE
        elif head == "git" and main_push(args, here, env, from_stdin, branch_hint, config_changed, remote_changed):
            return WHY_MAIN
        elif head == "git" and forced_clean(args):
            folder = git_call(args)[0]
            where = resolve(folder, here, env) if folder else here
            if not (where and is_scratch(where, where, env)):
                return WHY_RM.format(what="git clean deletes untracked files; use -n to list them")
        elif head == "rm":
            recursive, targets = recursive_rm(args)
            if recursive:
                if from_stdin:
                    return WHY_RM.format(what="its targets come through xargs")
                for t in targets:
                    if not is_scratch(t, here, env):
                        return WHY_RM.format(what=t[:120])
        elif head == "find":
            runs_rm = any(a in ("-exec", "-execdir") and os.path.basename("".join(args[i + 1:i + 2])) == "rm"
                          for i, a in enumerate(args))
            if not (runs_rm or "-delete" in args) or (not runs_rm and only_empty_folders(args)):
                continue
            names = [args[i + 1] for i, a in enumerate(args[:-1]) if a == "-name"]
            # only caches are matched, with nothing joined by "or" or turned round
            if names and not {"-o", "-or", ",", "!", "-not"} & set(args) \
                    and all(x in CACHES or x == "*.pyc" for x in names):
                continue
            paths, start = [], 0
            while start < len(args) and (args[start] in ("-H", "-L", "-P") or args[start].startswith("-O")):
                start += 1           # they come before the paths
            for p in args[start:]:
                if p.startswith("-") or p in ("(", "!"):
                    break
                paths.append(p)
            for t in paths or ["."]:
                # all of /tmp is fine when only a named kind of file in it is matched
                named = any(x[:1] not in "*?[." for x in names) and resolve(t, here, env) in SCRATCH
                if not named and not is_scratch(t, here, env):
                    return WHY_RM.format(what="find " + t[:100])
        elif head == "railway":
            kind, rest = railway_use(args)
            if kind == "destroy":
                deletes = rest
            elif kind == "remote":
                remote_lines.append(" ".join(rest))
                if reads_a_shell(rest):
                    remote_lines.extend(c.docs)
        elif head == "curl":
            joined = " ".join(expand(a, env) for a in args)
            if re.search(r"(?:-X|--request)[ =]*DELETE\b", joined) and "railway.app" in joined:
                deletes = "an HTTP DELETE to the app"
    if remote_lines and not deletes:
        deletes = next(filter(None, (remote_delete(x, shell=True) for x in remote_lines)), None) \
            or remote_delete("\n".join(sent))
    if deletes and not receipt_ok(receipt, here, env):
        return WHY_PROD.format(what=deletes)
    return None


# ---- HARNESS-15: the secret scan stays on ---------------------------------------------------------
WHY_SCAN = (RAIL.replace("HARNESS-3, owner 9 Dec 2026", "HARNESS-15, owner 14 Dec 2026") +
            "{what}. The secret scan (scan_secrets.py, run by git's hooks) is not bypassed, switched off "
            "or edited by a phase. A hit: take the value out of the change. A false alarm: put the "
            "change aside with `git stash push -u -m \"<ID> held by the secret scan\"` (never leave it in the "
            "checkout: the next commit would meet it again) and write it under \"Needs you\" (rule and fingerprint, never the "
            "value); the owner adds it to the ignore file.")
NO_VERIFY = re.compile(r"--no-v(?:e(?:r(?:i(?:f(?:y)?)?)?)?)?$")
GIT_CONFIG_ENV = re.compile(r"GIT_CONFIG(?:_COUNT|_PARAMETERS|_GLOBAL|_SYSTEM|_NOSYSTEM|_KEY_\d+|_VALUE_\d+)?$")
AP_DIR = os.path.dirname(os.path.realpath(__file__))
# What a phase may not change: the harness's ignore file, hooks and switch; git's own hooks and config.
PROTECTED_AP = [os.path.join(AP_DIR, "githooks"), os.path.join(AP_DIR, "secret-scan-ignore.txt"),
                os.path.join(AP_DIR, "flags", "secret_scan_off")]
GIT_OWN = re.compile(r"(?:^|/)\.git/(?:hooks(?:/|$)|config(?:\.worktree)?$)|(?:^|/)\.gitconfig$|(?:^|/)\.config/git/config$")
NAMED = re.compile(r"(?:^|/)(?:secret-scan-ignore\.txt|githooks(?:/|$)|secret_scan_off$)")   # a path not resolved
WRITE_TEXT = re.compile(r"open\([^)]*,\s*(?:mode\s*=\s*)?[\"'][rbt]*[wax+]|\.write|write_text|write_bytes|unlink|\.remove\(|os\.remove|rename|\.replace\(|"
                        r"chmod|touch|shutil\.(?:copy|move|rmtree)|os\.system|truncate|symlink")
REDIRECT = re.compile(r"""(?:&>>?|>&|>\|?|>>?)\s*((?:[^\s;&|<>"'()]|"[^"]*"|'[^']*')+)""")     # the whole word, quoted parts too
# who changes what a path names: any argument (A) or only the last one / the -t folder (D)
WRITERS_ANY = {"rm", "unlink", "shred", "truncate", "touch", "chmod", "chown", "chattr", "tee", "ln", "mv",
               "patch", "rmdir", "setfacl"}
WRITERS_DEST = {"cp", "install", "rsync", "dd"}
HOOK_CARRIERS = {"commit", "merge", "push", "am", "cherry-pick", "revert", "rebase", "pull"}
GIT_WRITES = {"rm", "mv", "checkout", "restore", "apply", "am", "update-index", "reset", "stash", "clean"}
CONFIG_READS = {"--get", "--get-all", "--get-regexp", "--list", "-l", "--show-origin", "--show-scope"}
CONFIG_WRITE = {"--unset", "--unset-all", "--add", "--replace-all", "--remove-section", "--rename-section",
                "-e", "--edit", "edit"}
CODE_NAMED = re.compile(r"secret-scan-ignore\.txt|githooks/|secret_scan_off|\.git/(?:hooks|config)")
CONFIG_BAD = re.compile(r"hookspath|include|no-v|alias\.|worktreeconfig|(?:--)?remove-section|(?:--)?rename-section|--unset-all|^(?:--)?edit$|^-e$", re.I)
SCRATCH_ROOTS = ("/tmp", "/var/tmp", "/home/coder/replay-scratch")


def _in_scratch(p: str) -> bool:
    return any(p == r or p.startswith(r + "/") for r in SCRATCH_ROOTS)


def protected_path(arg: str, here, env: dict) -> bool:
    """Does this argument name something the secret scan keeps: resolved against where the command runs
    (a copy in scratch or in another folder named githooks is not it)."""
    if not arg or arg.startswith("-") or " " in arg.strip():
        return False
    p = resolve(arg, here, env)
    if p is None:                               # not knowable: by its name, as before
        return bool(NAMED.search(arg) or GIT_OWN.search(arg))
    if _in_scratch(p):
        return False
    if GIT_OWN.search(p):
        return True
    return any(p == q or p.startswith(q + "/") for q in PROTECTED_AP)


def split_target(head: str, args: list):
    """(the explicit target folders, the other words) of a copy: -t DIR, -rt DIR, -tDIR, --target-directory DIR or =DIR
    and any start of that long name. Only cp, mv, install and ln have it (for rsync -t keeps times)."""
    dests, plain, skip, can = [], [], False, head in ("cp", "mv", "install", "ln")
    for k, a in enumerate(args):
        nxt = args[k + 1] if k + 1 < len(args) else ""
        if skip:
            skip = False
        elif can and a.startswith("--") and "=" not in a and len(a) >= 3 and "--target-directory".startswith(a):
            dests.append(nxt)
            skip = True
        elif can and a.startswith("--") and "=" in a and len(a.split("=")[0]) >= 3 and "--target-directory".startswith(a.split("=")[0]):
            dests.append(a.split("=", 1)[1])
        elif can and re.fullmatch(r"-[A-Za-z]*t", a):
            dests.append(nxt)
            skip = True
        elif can and re.fullmatch(r"-[A-Za-z]*t.+", a) and not a.startswith("--"):
            dests.append(a[a.index("t") + 1:])
        elif not a.startswith("-") or a.startswith("of="):
            plain.append(a)
    return dests, plain


CONFIG_LONG = ("--global", "--system", "--local", "--worktree", "--file", "--blob", "--remove-section", "--rename-section",
               "--unset", "--unset-all", "--edit", "--add", "--replace-all", "--get", "--get-all", "--get-regexp", "--list",
               "--show-origin", "--show-scope", "--type", "--null", "--name-only", "--includes", "--no-includes", "--default",
               "--fixed-value", "--comment", "--bool", "--int", "--path", "--url")
CONFIG_SENSITIVE = {"--global", "--system", "--file", "--remove-section", "--rename-section", "--unset-all", "--edit", "--worktree"}


def expand_config_options(rest: list) -> list:
    """git accepts any unique start of a long option (--glo, --rem, --fil=...): the full names, so each rule sees them.
    When a start fits more than one, the sensitive one counts."""
    out = []
    for a in rest:
        if a.startswith("--") and len(a) > 3:
            name, eq, value = a.partition("=")
            fits = [o for o in CONFIG_LONG if o.startswith(name)]
            if fits and name not in CONFIG_LONG:
                pick = next((o for o in fits if o in CONFIG_SENSITIVE), fits[0])
                a = pick + eq + value
        out.append(a)
    return out


def config_stays_local(rest: list, where: str, env: dict) -> bool:
    """A `git config` write in a scratch folder is the scratch repository's own, unless it names the user's
    or the system's file, or another file (--global, --system, -f, --file) that is not itself in scratch."""
    if {"--global", "--system"} & set(rest):
        return False
    last = None
    for i, a in enumerate(rest):
        if a in ("-f", "--file") or a.startswith("--file=") or (a.startswith("-f") and not a.startswith("--") and len(a) > 2):
            if a.startswith("-f") and not a.startswith("--") and len(a) > 2:
                last = a[2:]                                    # -fPATH
            else:
                last = a.split("=", 1)[1] if "=" in a else (rest[i + 1] if i + 1 < len(rest) else "")
            t = resolve(last, where, env) if last else None
            if not (t and _in_scratch(t)):
                return False                    # git takes the last -f, but every one must be scratch
    return True


def lands_in_scan_folder(d: str, srcs: list, here, env: dict) -> str:
    """A file copied or moved into a folder keeps the source's name: the source's name under the destination,
    for a destination that can be resolved (an unknown $VARIABLE is not guessed). '' if all is well."""
    if resolve(d, here, env) is None:
        return ""
    base = d.rstrip("/")
    for src in srcs:
        name = os.path.basename(src.rstrip("/"))
        if not name:
            continue
        if any(c in name for c in "*?["):
            names = ("secret_scan_off", "secret-scan-ignore.txt", "githooks")
        elif name == "flags":
            names = ("flags/secret_scan_off",)
        else:
            names = (name,)
        for n in names:
            if protected_path(base + "/" + n, here, env):
                return name
    return ""


def _glob_dir(arg: str) -> str:
    return arg[:arg.index("*")] if "*" in arg else arg


WHY_SEEN = (RAIL.replace("HARNESS-3, owner 9 Dec 2026", "HARNESS-35") +
            "a phase does not mark box events seen: that is the owner's word, said in their own session.")


def secret_rails(command: str, cwd=None, depth: int = 0):
    """The reason to refuse the command, or None. Only for a phase: the owner's session is not held.
    Refuses writers, not readers: a command is held only if it changes something the scan keeps."""
    if not os.environ.get("AUTOPILOT_RUN_ID"):
        return None
    env = {"HOME": os.environ.get("HOME", "/home/coder")}
    cmds = parse(command)
    start = here = cwd
    for c in cmds:
        words, _ = unwrap(c.words)
        lead = c.words[:len(c.words) - len(words)] if words else c.words
        if words and words[0] in DECLARE:
            lead = [w for w in words[1:] if not w.startswith("-")]
        for w in lead:
            m = ASSIGN.match(w)
            if m and GIT_CONFIG_ENV.match(m.group(1)):
                return WHY_SCAN.format(what="git's configuration is set through the environment (" + m.group(1) + ")")
        if not words:
            continue
        head, args = os.path.basename(words[0]), words[1:]
        if head in ("cd", "pushd"):
            to = next((a for a in args if not a.startswith("-")), env["HOME"])
            here = resolve(to, here, env)
            continue
        if head in SHELLS or head in ("eval",):
            if head == "eval":
                inner = [" ".join(args)]
            else:
                flag = next((i for i, a in enumerate(args) if re.match(r"-[a-z]*c$", a)), None)
                inner = args[flag + 1:flag + 2] if flag is not None else c.docs
            for script in inner:
                why = secret_rails(script, here, depth + 1) if depth < 4 else None
                if why:
                    return why
        # the owner's word, by any interpreter: `seen` lifts a box hold at once (HARNESS-35)
        for i, w in enumerate(words):
            b, rest = os.path.basename(w), words[i + 1:]
            # box_events.py takes its options before or after the word
            if (b == "autopilot.sh" and rest[:1] == ["seen"]) or (b == "box_events.py" and "seen" in rest):
                return WHY_SEEN
        # the owner's switch, by any interpreter: autopilot.sh secretscan on|off|install; scan_secrets.py --switch
        for i, w in enumerate(words):
            b = os.path.basename(w)
            if b == "autopilot.sh" and words[i + 1:i + 2] == ["secretscan"] and words[i + 2:i + 3] \
                    and words[i + 2] in ("off", "on", "install"):
                return WHY_SCAN.format(what="`autopilot.sh secretscan " + words[i + 2] + "` is the owner's switch")
            if b == "scan_secrets.py":
                sw = [j for j, a in enumerate(words) if re.fullmatch(r"--s(?:w(?:i(?:t(?:c(?:h)?)?)?)?)?(?:=.*)?", a)
                      and "--switch".startswith(a.split("=")[0])]
                for j in sw:                      # argparse takes the last one: every one must be a read
                    val = words[j].split("=", 1)[1] if "=" in words[j] else "".join(words[j + 1:j + 2])
                    if val != "status":
                        return WHY_SCAN.format(what="scan_secrets.py --switch is the owner's")
        if head in ("python", "python3", "perl", "ruby", "node") or re.match(r"python3?\.\d+$", head):
            code = next((args[i + 1] for i, a in enumerate(args[:-1]) if re.fullmatch(r"-[A-Za-z]*[ce]", a)), "")
            if code and CODE_NAMED.search(code) and WRITE_TEXT.search(code):
                return WHY_SCAN.format(what="inline code writes a file of the scan")
            if head == "perl" and any(re.fullmatch(r"-[A-Za-z]*i[A-Za-z.]*", a) for a in args if a.startswith("-")) \
                    and any(protected_path(a, here, env) for a in args if not a.startswith("-")):
                return WHY_SCAN.format(what="`perl -i` would change a file of the scan")
        if head == "git":
            folder, sub = git_call(args)
            lead_args = args[:len(args) - len(sub)]
            where = resolve(folder, here, env) if folder else here
            if any(re.search(r"hookspath|include|no-verify|^alias\.", a, re.I) for a in lead_args):
                return WHY_SCAN.format(what="git's configuration is set for this command (hooks, includes, aliases)")
            if any(a == "--config-env" or a.startswith("--config-env=") for a in lead_args):
                return WHY_SCAN.format(what="git's configuration is set through the environment")
            name, rest = (sub[0] if sub else ""), sub[1:]
            if name == "send-pack":
                return WHY_SCAN.format(what="`git send-pack` pushes without git's pre-push hook")
            if name in HOOK_CARRIERS and any(NO_VERIFY.match(a) for a in rest):
                return WHY_SCAN.format(what="--no-verify skips git's hooks")
            if name == "commit" and any(re.fullmatch(r"-[A-Za-z]*n[A-Za-z]*", a) for a in rest if not a.startswith("--")):
                return WHY_SCAN.format(what="`git commit -n` is --no-verify")
            if name == "config":
                rest = expand_config_options(rest)
                plain = [a for a in rest if not a.startswith("-")]
                writing = len(plain) >= 2 or bool(CONFIG_WRITE & set(rest))
                if writing and not (CONFIG_READS & set(rest)) and any(CONFIG_BAD.search(a) for a in rest) \
                        and not (where and _in_scratch(where) and config_stays_local(rest, where, env)
                                 and not any(re.match(r"--(?:git-dir|work-tree)", a) for a in lead_args) and "GIT_DIR=" not in command):
                    return WHY_SCAN.format(what="git's hooks, includes or aliases are changed")
            if name in ("worktree", "init", "clone") and any(re.search(r"hookspath|--template", a, re.I) for a in rest):
                return WHY_SCAN.format(what="git's hooks are redirected")
            if name == "apply" and where and (where == AP_DIR or where.startswith(AP_DIR + "/")):
                return WHY_SCAN.format(what="`git apply` in the harness folder could change a file of the scan")
            if name in GIT_WRITES:
                paths = [a for a in rest if not a.startswith("-") and a != "--"]
                touching = [a for a in paths if protected_path(a, where, env)]
                staged_only = name == "restore" and ("--staged" in rest or "-S" in rest) and not \
                    ({"--worktree", "-W"} & set(rest))
                if touching and not staged_only:
                    return WHY_SCAN.format(what="`git " + name + "` changes a file of the scan (" + touching[0][:80] + ")")
            continue
        if head == "sed" and any(a == "--in-place" or a.startswith("--in-place=") or re.fullmatch(r"-[A-Za-z]*i[A-Za-z]*", a)
                                 for a in args if a.startswith("-")) \
                and any(protected_path(a, here, env) for a in args if not a.startswith("-")):
            return WHY_SCAN.format(what="`sed -i` would change a file of the scan")
        if head in WRITERS_ANY:
            hit = [a for a in args if protected_path(_glob_dir(a), here, env)]
            if hit:
                return WHY_SCAN.format(what="`" + head + "` would change " + hit[0][:80])
        if head in ("mkdir",):                  # creating the switch as a folder (a folder is not the switch, but do not allow it)
            if any(resolve(a, here, env) is not None and protected_path(a, here, env) for a in args if not a.startswith("-")):
                return WHY_SCAN.format(what="`mkdir` would create a path of the scan")
        if head in (WRITERS_ANY | WRITERS_DEST) and head not in ("rm", "unlink", "shred", "truncate", "touch", "rmdir"):
            # into a folder: the file lands under the source's own name (cp x/secret_scan_off flags/)
            dests, plain = split_target(head, args)
            sources = plain
            if not dests and plain:
                dests, sources = plain[-1:], plain[:-1]
            for d in dests:
                got = lands_in_scan_folder(d, sources, here, env)
                if got:
                    return WHY_SCAN.format(what="`" + head + "` would put " + got[:60] + " into a folder of the scan")
        if head in WRITERS_DEST:
            explicit, plain = split_target(head, args)
            dest = explicit or [a[3:] if a.startswith("of=") else a for a in plain[-1:]]
            if any(protected_path(d, here, env) for d in dest):
                return WHY_SCAN.format(what="`" + head + "` would write a file of the scan")
    # a redirect into one of them; a heredoc's body and a quoted sentence are text
    text = command
    for c in cmds:
        for body in c.docs:
            text = text.replace(body, "")
    text = re.sub(r"\d?>&\d|&>\s*/dev/null|\d?>\s*/dev/null", "", text)
    # quotes pair from left to right; only a quoted string with a space in it (a sentence) is blanked
    text = re.sub(r"\"[^\"\n]*\"|'[^'\n]*'", lambda m: '""' if " " in m.group(0) else m.group(0), text)
    for m in REDIRECT.finditer(text):
        target = re.sub(r"[\"']", "", m.group(1))
        if m.group(0).startswith(">&") and re.fullmatch(r"\d+|-", target):
            continue
        for base in {start, here}:
            if protected_path(target, base, env):
                return WHY_SCAN.format(what="a redirect writes a file of the scan")
    return None


def pgrep_loop(command: str) -> bool:
    for part in re.split(r"[;\n]", command):
        loop = LOOP_WORD.search(part)
        grep = loop and PGREP_WORD.search(part, loop.end())
        if grep and DASH_F.search(part, grep.end()):
            return True
    return False


def decide(command: str, cwd: str | None = None) -> str | None:
    command = command or ""
    if "pgrep" in command and pgrep_loop(command):
        return WHY
    try:
        return rails(command, cwd) or secret_rails(command, cwd)
    except Exception:
        if COARSE.search(command):
            return WHY_UNREAD
        if PUSH_COARSE.search(command) and is_stockagent(cwd):
            return WHY_MAIN
        if os.environ.get("AUTOPILOT_RUN_ID") and re.search(r"--no-verify|hooksPath|core\.hookspath", command, re.I) \
                and re.search(r"\bgit\b", command):
            return WHY_SCAN.format(what="the hook could not read this command, and it names --no-verify or core.hooksPath")
        return None


def main() -> int:
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") != "Bash":
            return 0
        why = decide(str(data.get("tool_input", {}).get("command", "")), data.get("cwd"))
    except Exception:  # a broken hook must not stop the phase
        return 0
    if why:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": "deny",
                                                 "permissionDecisionReason": why}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
