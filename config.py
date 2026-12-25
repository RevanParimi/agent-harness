#!/usr/bin/env python3
"""The product's settings (HARNESS-10): harness.toml in the product's own repository.

    python3 -I config.py REPO HARNESS_DIR [REF]     shell assignments for autopilot.sh and prepush-suite.sh

The file is read as committed (REF, `main` unless given), never from the working folder: an unfinished edit or
another branch in the checkout changes nothing. Every setting is required and no other is accepted, so a
mistyped name cannot silently drop a rule. A missing or bad file exits 2 with one line that says why.
Standard library only.
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
import tomllib
import zoneinfo

NAME = "harness.toml"
DAYS = {d: n for n, d in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"), 1)}
CLOCK = r"([01][0-9]|2[0-3]):([0-5][0-9])"
SETTINGS = {
    "product": ("name", "timezone"),
    "paths": ("workspace", "state", "owner_log", "push_copy", "push_links", "python"),
    "tracker": ("file",),
    "suite": ("command", "log", "timeout_s"),
    "push": ("window", "never_day_of_month", "blackout", "check", "docs_alone_from", "hold_story"),
}
FIXED_WINDOW = ("window", "never_day_of_month", "blackout")   # push.check says the same things, its own way (HARNESS-34)


class Bad(Exception):
    pass


def committed(repo: str, ref: str) -> str:
    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", repo, *args], capture_output=True)

    at = ref.removeprefix("refs/heads/")
    if git("rev-parse", "--verify", "-q", f"{ref}^{{commit}}").returncode != 0:
        raise Bad(f"{repo}: {NAME} cannot be read, there is no commit at {at}")
    done = git("cat-file", "blob", f"{ref}:{NAME}")
    if done.returncode != 0:
        raise Bad(f"{repo}: {NAME} is not committed on {at} (a file that is only in the working folder does not count)")
    try:
        return done.stdout.decode("utf-8")
    except UnicodeDecodeError:
        raise Bad(f"{repo}: {NAME} is not valid TOML: not UTF-8") from None


def text(key: str, value: object, empty: bool = False) -> str:
    if not isinstance(value, str) or (not value and not empty) or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise Bad(f"{key} must be {'a' if empty else 'a non-empty'} string on one line")
    return value


def folder(key: str, value: object) -> str:
    path = os.path.expanduser(text(key, value))
    if not os.path.isabs(path):
        raise Bad(f"{key} must be an absolute path (or start with ~), not {value!r}")
    return path


def inside(key: str, value: object, empty: bool = False) -> str:
    """A path inside the repository, without a trailing slash."""
    path = text(key, value, empty)
    if not path:
        return path
    if os.path.isabs(path) or ".." in path.split("/") or os.path.normpath(path) == ".":
        raise Bad(f"{key} must be a path inside the repository, not {path!r}")
    return os.path.normpath(path)


def texts(key: str, value: object) -> list[str]:
    if not isinstance(value, list):
        raise Bad(f"{key} must be a list")
    return [text(key, item) for item in value]


def minutes(key: str, value: str) -> int:
    found = re.fullmatch(CLOCK, value)
    if not found:
        raise Bad(f"{key} needs a time as HH:MM, not {value!r}")
    return int(found[1]) * 60 + int(found[2])


def span(key: str, value: str) -> tuple[int, int]:
    start, dash, end = value.partition("-")
    if not dash:
        raise Bad(f"{key} needs HH:MM-HH:MM, not {value!r}")
    first, last = minutes(key, start), minutes(key, end)
    if first >= last:
        raise Bad(f"{key} must start before it ends, inside one day, not {value!r}")
    return first, last


def bare_pytest(command: list[str]) -> bool:
    """pytest named as a program or a module (`env pytest`, `uv run pytest`, `python -m pytest`). A guard against
    the plain mistake only: a shell string or a script that calls pytest itself passes."""
    return any(os.path.basename(a) in ("pytest", "py.test") or (a.startswith("-") and a.endswith("mpytest"))
               for a in command)


def holds(folder_: str, other: str) -> bool:
    """Is `other` this folder, or inside it?"""
    return os.path.join(os.path.realpath(other), "").startswith(os.path.join(os.path.realpath(folder_), ""))


def settings(data: dict, harness: str, checkout: str) -> dict[str, object]:
    for table, value in data.items():
        if table not in SETTINGS or not isinstance(value, dict):
            raise Bad(f"{table} is not a table this harness knows ({', '.join(SETTINGS)})")
        for key in value:
            if key not in SETTINGS[table]:
                raise Bad(f"{table}.{key} is not a setting ({table} has {', '.join(SETTINGS[table])})")
    for table, keys in SETTINGS.items():
        own_check = table == "push" and "check" in data.get(table, {})
        if own_check and any(key in data[table] for key in FIXED_WINDOW):
            raise Bad(f"push.check replaces push.{', push.'.join(FIXED_WINDOW)}: keep one of the two")
        unused = FIXED_WINDOW if own_check else ("check",) if table == "push" else ()
        for key in keys:
            if key not in unused and key not in data.get(table, {}):
                raise Bad(f"{table}.{key} is missing")
    product, paths, suite, push = data["product"], data["paths"], data["suite"], data["push"]
    text("product.name", product["name"])
    zone = text("product.timezone", product["timezone"])
    try:
        zoneinfo.ZoneInfo(zone)       # `TZ=<anything> date` silently gives UTC, so a typo is caught here
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError):
        raise Bad(f"product.timezone: there is no time zone {zone!r}") from None
    state = folder("paths.state", paths["state"])
    if os.path.realpath(state) != os.path.realpath(harness):
        raise Bad(f"paths.state must be the harness's own folder, {harness}: the hooks and tools still write "
                  "beside their code, so another folder would split the live state")
    command = texts("suite.command", suite["command"])
    if not command:
        raise Bad("suite.command must name the program that runs the tests")
    if bare_pytest(command):
        raise Bad("suite.command must not be bare pytest: it skips the memory guard")
    timeout = suite["timeout_s"]
    if type(timeout) is not int or timeout <= 0:
        raise Bad("suite.timeout_s must be a whole number of seconds above 0")
    check = texts("push.check", push["check"]) if "check" in push else []
    if "check" in push and not check:
        raise Bad("push.check must name the program that says whether main may be pushed")
    days = push.get("never_day_of_month", [])
    if not isinstance(days, list) or any(type(d) is not int or not 1 <= d <= 31 for d in days):
        raise Bad("push.never_day_of_month must be a list of days, 1 to 31")
    blackout = []
    for entry in texts("push.blackout", push.get("blackout", [])):
        day, _, hours = entry.partition(" ")
        if day not in DAYS:
            raise Bad(f"push.blackout needs 'Mon HH:MM-HH:MM' (Mon to Sun), not {entry!r}")
        first, last = span("push.blackout", hours)
        blackout.append(f"{DAYS[day]}:{first}:{last}")
    first, last = (0, 0) if check else span("push.window", text("push.window", push["window"]))
    workspace, owner_log = folder("paths.workspace", paths["workspace"]), folder("paths.owner_log", paths["owner_log"])
    # The runner removes and remakes push_copy before each push, so it may not be, or hold, anything that matters.
    copy = folder("paths.push_copy", paths["push_copy"])
    for kept in (checkout, harness, workspace, owner_log, os.path.expanduser("~")):
        if holds(copy, kept):
            raise Bad(f"paths.push_copy must be a folder of its own: {copy} is or holds {kept}")
    return {
        "CFG_ZONE": zone,
        "CFG_WORKSPACE": workspace,
        "CFG_STATE_DIR": state,
        "CFG_OWNER_LOG": owner_log,
        "CFG_PUSH_COPY": copy,
        "CFG_PUSH_LINKS": "\n".join(inside("paths.push_links", p) for p in texts("paths.push_links", paths["push_links"])),
        "CFG_PYTHON": inside("paths.python", paths["python"]),
        "CFG_TRACKER": inside("tracker.file", data["tracker"]["file"]),
        "CFG_SUITE": command,
        "CFG_SUITE_LOG": inside("suite.log", suite["log"], empty=True),
        "CFG_SUITE_TIMEOUT": timeout,
        "CFG_PUSH_CHECK": check,
        "CFG_PUSH_FROM": first,
        "CFG_PUSH_TO": last,
        "CFG_PUSH_NEVER_DOM": " ".join(str(d) for d in days),
        "CFG_PUSH_BLACKOUT": " ".join(blackout),
        "CFG_DOCS_LATE": minutes("push.docs_alone_from", text("push.docs_alone_from", push["docs_alone_from"])),
        "CFG_HOLD_STORY": text("push.hold_story", push["hold_story"], empty=True),
    }


def checkout_of(repo: str) -> str:
    """The repository's own folder, also when `repo` is a worktree of it (the push copy, where the gate reads)."""
    done = subprocess.run(["git", "-C", repo, "rev-parse", "--path-format=absolute", "--git-common-dir"],
                          capture_output=True, text=True)
    return os.path.dirname(done.stdout.strip()) if done.returncode == 0 else repo


def load(repo: str, harness: str, ref: str = "refs/heads/main") -> dict[str, object]:
    source = committed(repo, ref)
    try:
        data = tomllib.loads(source)
    except tomllib.TOMLDecodeError as error:
        raise Bad(f"{repo}: {NAME} is not valid TOML: {error}") from None
    try:
        return settings(data, harness, checkout_of(repo))
    except Bad as error:
        raise Bad(f"{repo}: {NAME} on {ref.removeprefix('refs/heads/')}: {error}") from None


def shell(values: dict[str, object]) -> str:
    lines = []
    for name, value in values.items():
        if isinstance(value, list):
            lines.append(f"{name}=({' '.join(shlex.quote(v) for v in value)})")
        else:
            lines.append(f"{name}={shlex.quote(str(value))}")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if len(argv) not in (2, 3):
        print("usage: config.py REPO HARNESS_DIR [REF]", file=sys.stderr)
        return 2
    try:
        print(shell(load(*argv)))
    except (Bad, OSError) as error:
        print(error)          # stdout, with exit 2: the callers eval stdout only on exit 0, so a warning never is
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
