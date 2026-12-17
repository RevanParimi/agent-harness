#!/usr/bin/env python3
"""PreToolUse hook: a tool call may name only places the session needs. Its own folders are allowed
and the system's; every other path is refused, since the box holds other checkouts and other sessions'
records. A copy runs from a folder the session cannot read.

    guard.py RUN_FOLDER
"""
import json, os, re, sys

SYSTEM = ('/usr', '/bin', '/sbin', '/lib', '/lib64', '/dev', '/etc', '/opt', '/sys/fs/cgroup')
# the rest of /proc leads into other processes' folders (/proc/<pid>/cwd, /proc/self/root)
PROC = ('/proc/meminfo', '/proc/cpuinfo', '/proc/loadavg', '/proc/self/status', '/proc/self/limits')
# the inputs that name a place; what an edit writes is not one
PLACES = ('command', 'file_path', 'path', 'notebook_path', 'glob')
SPLIT = re.compile(r'[\s\'"=:;|&()<>`,\[\]{}]+')
# every other Claude Code session's scratchpad and task outputs; a run's own lie in its folder (CLAUDE_CODE_TMPDIR)
OTHERS = re.compile(r'^/tmp/claude-')
UPWARDS = re.compile(r'(?:^|/)\.\.(?:/|$)')
# a search from the top of the box or of /tmp: the bare '/' that other commands use as a separator is not one
FROM_THE_TOP = re.compile(r'\b(?:find|rg|du|grep\s+(?:-\S+\s+)*-\w*[rR]\w*|ls\s+-\w*R\w*)\b[^|;&\n]*?\s'
                          r'/(?:tmp/?)?(?=$|[\s|;&)\'"*])')
UP_TWICE = re.compile(r'\bcd\s+\.\.\s*(?:&&|;)\s*cd\s+\.\.(?![\w.])')     # each `..` alone is judged from the start
BY_NAME = re.compile(r'project/(?:StockAgent|autopilot)(?![\w-])|agent-harness')     # after a `cd` elsewhere


def under(path, root):
    return path == root or path.startswith(root.rstrip('/') + '/')


def allowed(path, run_folder, own):
    """Whether an absolute, normal `path` is one the session may name. `own` is its transcript folder
    (<config>/projects/<slug>), where long tool results are saved."""
    if under(path, run_folder):
        return True
    if own:
        config = os.path.dirname(os.path.dirname(own))
        if any(under(path, r) for r in (own, os.path.join(config, 'plugins'), os.path.join(config, 'skills'))):
            return True
    if under(path, '/tmp'):
        return not OTHERS.match(path)
    return path in PROC or any(under(path, r) for r in SYSTEM)


def places(text, cwd):
    """The absolute paths `text` names: a word starting at the root or the home folder, or going up."""
    home = os.environ.get('HOME', '/home/coder')
    for word in SPLIT.split(text.replace('${HOME}', '~').replace('$HOME', '~').replace('${PWD}', cwd)
                            .replace('$PWD', cwd).replace('$(pwd)', cwd)):
        if word == '~' or word.startswith('~/'):
            word = home + word[1:]
        elif word.startswith('~'):
            continue
        if word.startswith('/'):
            top = word.split('/')[1]
            if not top or not os.path.exists('/' + top):  # '/api/brief', a sed address: no such place
                continue
        elif not UPWARDS.search(word):
            continue
        yield os.path.normpath(os.path.join(cwd, word.split('*')[0] or '/'))


def reaches_outside(tool, tool_input, run_folder, cwd, own=None):
    keys = PLACES + (('pattern',) if tool == 'Glob' else ())
    for value in (str(tool_input.get(k) or '') for k in keys):
        if not value:
            continue
        if tool in ('Bash', 'Monitor') and any(x.search(value) for x in (FROM_THE_TOP, BY_NAME, UP_TWICE)):
            return True
        named = list(places(value, cwd))
        if tool in ('Grep', 'Glob') and '/tmp' in named:          # both search everything below
            return True
        if not all(allowed(p, run_folder, own) for p in named):
            return True
    return False


def main(argv):
    data = json.load(sys.stdin)
    run_folder = argv[1]
    own = os.path.dirname(data.get('transcript_path') or '') or None
    cwd = data.get('cwd') or run_folder
    if reaches_outside(data.get('tool_name'), data.get('tool_input') or {}, run_folder, cwd, own):
        print('Not available here: work inside this folder and the one above it.', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
