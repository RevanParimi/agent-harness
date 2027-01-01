#!/usr/bin/env python3
"""Renew a Claude sign-in without it landing on the wrong account (HARNESS-39): `autopilot.sh login a|b`.

The sign-in link approves whoever is signed in to the browser. On 1 Jan 2027 that was the other account, and
`claude auth login`, run straight in b's folder, had overwritten b's sign-in before anyone could see it. So
the sign-in is made in an empty folder beside, its account is compared with the folder's own, and only the
same account is put in place. Otherwise the old sign-in stays as it was, and the account that came is named.

Run by autopilot.sh:  login.py <claude> <b's folder> a|b      Prints account names and dates, never a token.
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
ENDINGS = (signal.SIGHUP, signal.SIGTERM, signal.SIGINT)          # a closed window, a kill, Ctrl-C


class Folder:
    """Where one sign-in lives: a's in ~/.claude with its settings in the home folder, any other in its own."""

    def __init__(self, own: Path | None):
        self.file = (own or Path.home() / ".claude") / ".credentials.json"
        self.config = (own or Path.home()) / ".claude.json"
        # the caller's account, or a key in its environment, must not answer for this one
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC"))}
        if own:
            self.env["CLAUDE_CONFIG_DIR"] = str(own)

    def account(self, claude: str) -> tuple[str, str] | None:
        """(email, organisation) as `claude auth status` says it; signed out, as the folder remembers it."""
        try:
            said = subprocess.run([claude, "auth", "status"], env=self.env, stdin=subprocess.DEVNULL,
                                  capture_output=True, text=True, timeout=60).stdout
            status = json.loads(said)
            got = status.get("email"), status.get("orgId")
            if not status.get("loggedIn"):
                kept = json.loads(self.config.read_text())["oauthAccount"]
                got = kept["emailAddress"], kept["organizationUuid"]
        except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.TimeoutExpired):
            return None
        return (str(got[0]).lower(), str(got[1])) if all(got) else None

    def held(self) -> dict:
        """The whole sign-in file, the connectors' own sign-ins too. {}: there is none. ValueError: unreadable."""
        try:
            held = json.loads(self.file.read_text())
        except FileNotFoundError:
            return {}
        if not isinstance(held, dict):
            raise ValueError
        return held

    def put(self, signin: dict) -> None:
        """Only the Claude sign-in is exchanged, in one step: a session at work reads the old file or the new."""
        whole = json.dumps({**self.held(), "claudeAiOauth": signin})
        beside = self.file.with_name(f"{self.file.name}.login-{os.getpid()}")
        try:
            with open(os.open(beside, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
                f.write(whole)
                f.flush()
                os.fsync(f.fileno())
            os.replace(beside, self.file)
        finally:
            beside.unlink(missing_ok=True)


def renew(claude: str, name: str, real: Folder) -> str:
    """What was put in place, in words. SystemExit, with the reason: nothing was changed."""
    own = f"{'claude' if name == 'a' else 'claude-' + name} auth login"
    was = real.account(claude)
    if was is None:
        raise SystemExit(f"Not started: account {name}'s folder does not say whose it is, so there is nothing to "
                         f"compare with. If it is signed out, sign in there directly: {own}")
    try:
        real.held()
    except (OSError, ValueError):
        raise SystemExit(f"Not started: {real.file} cannot be read. Look at it first.") from None
    print(f"Account {name} is {was[0]}. Open the link in a browser signed in to Claude as {was[0]}: it approves "
          "whoever is signed in there.\n", flush=True)
    with tempfile.TemporaryDirectory(prefix="claude-login-") as side:
        new = Folder(Path(side))
        done = subprocess.run([claude, "auth", "login", "--email", was[0]], env=new.env).returncode == 0
        try:
            signin = new.held().get("claudeAiOauth")
        except (OSError, ValueError):
            signin = None
        if not done or not isinstance(signin, dict) or not signin.get("accessToken"):
            raise SystemExit(f"\nThe sign-in was not finished. Account {name} keeps its old sign-in.")
        came = new.account(claude)
        if came != was:
            who = "an account it does not name" if came is None else came[0]
            if came and came[0] == was[0]:
                who += " in another organisation"
            raise SystemExit(f"\nWRONG ACCOUNT: {who} came, account {name} is {was[0]}. It was not put in place: "
                             f"{name} keeps its old sign-in. Sign in to Claude as {was[0]} in the browser, then run "
                             "this again.")
        if real.account(claude) != was:
            raise SystemExit(f"\nAccount {name}'s folder changed meanwhile (another sign-in there?). It was left "
                             "alone. Look at it, then run this again.")
        deaf()                                    # from here it is done to the end, and what is said is true
        try:
            real.put(signin)
        except (OSError, ValueError) as exc:
            raise SystemExit(f"\n{real.file} could not be written ({type(exc).__name__}). Account {name} keeps its "
                             "old sign-in.") from None
    try:
        ends = datetime.fromtimestamp(signin["refreshTokenExpiresAt"] / 1000, IST).date().isoformat()
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        ends = "on a day it does not say"
    return (f"\nAccount {name} ({was[0]}) is renewed; the sign-in ends {ends}. Write that date at its entry in the "
            "product's config/expiries.yaml.")


def deaf() -> None:
    for s in ENDINGS:
        signal.signal(s, signal.SIG_IGN)


def ended(signum, _frame):
    deaf()                                        # the side folder is being removed: a second one must not cut that
    raise SystemExit(f"\nEnded by {signal.Signals(signum).name}. The old sign-in stays.")


def main(argv: list[str]) -> int:
    claude, b_folder, *which = argv
    if which not in (["a"], ["b"]):
        raise SystemExit("autopilot.sh login a|b: say which account to renew")
    for s in ENDINGS:
        signal.signal(s, ended)
    print(renew(claude, which[0], Folder(Path(b_folder) if which[0] == "b" else None)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
