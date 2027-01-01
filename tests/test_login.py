"""HARNESS-39: a renewed Claude sign-in cannot land on the wrong account (login.py, `autopilot.sh login a|b`).

On 1 Jan 2027 a sign-in meant for account b was approved in a browser signed in as account a, and b's folder
became account a. What must hold: the old sign-in stays, byte for byte, unless the new one is the same
account; nothing of a sign-in is ever printed or left behind. Throwaway folders and a made-up `claude` only.
"""
from __future__ import annotations

import json
import os
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

AP = Path(__file__).resolve().parents[1]
ANN = {"emailAddress": "ann@example.com", "organizationUuid": "org-ann", "accountUuid": "ann"}
BOB = {"emailAddress": "bob@example.com", "organizationUuid": "org-bob", "accountUuid": "bob"}
ENDS = 1801113007924        # 28 Jan 2027, IST

# It keeps its files where the real one does: the account beside the sign-in with CLAUDE_CONFIG_DIR,
# in the home folder without it. `auth status` says whose a sign-in is only while there is one.
FAKE = """#!{python} -I
import json, os, sys, time
from pathlib import Path
here = Path(__file__).parent
given = os.environ.get("CLAUDE_CONFIG_DIR")
folder = Path(given) if given else Path.home() / ".claude"
config = (Path(given) if given else Path.home()) / ".claude.json"
signin = folder / ".credentials.json"
with open(here / "calls", "a") as f:
    f.write(json.dumps([sys.argv[1:], given, sorted(k for k in os.environ if k.startswith("ANTHROPIC"))]) + "\\n")
if sys.argv[1:3] == ["auth", "status"]:
    if not signin.exists() or "claudeAiOauth" not in json.loads(signin.read_text()):
        print(json.dumps({{"loggedIn": False}})); sys.exit(1)
    who = json.loads(config.read_text())["oauthAccount"]
    print(json.dumps({{"loggedIn": True, "email": who["emailAddress"], "orgId": who["organizationUuid"]}}))
elif sys.argv[1:3] == ["auth", "login"]:
    plan = json.loads((here / "plan").read_text())
    if plan.get("meanwhile"):
        Path(plan["meanwhile"][0]).write_text(plan["meanwhile"][1])
    if plan.get("comes"):
        config.write_text(json.dumps({{"oauthAccount": plan["comes"]}}))
        signin.write_text(json.dumps({{"claudeAiOauth": {{"accessToken": "SECRET-new", "refreshToken": "SECRET-new-r",
                                                        "refreshTokenExpiresAt": {ends}}}}}))
    (here / "waiting").touch()
    time.sleep(plan.get("wait", 0))
    sys.exit(plan.get("rc", 0))
"""


class Login(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="login-test-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home, self.b, self.side = self.root / "home", self.root / "home/.claude-b", self.root / "tmp"
        for d in (self.home / ".claude", self.b, self.side):
            d.mkdir(parents=True)
        self.claude = self.root / "claude"
        self.claude.write_text(FAKE.format(python=sys.executable, ends=ENDS))
        self.claude.chmod(0o755)
        self.holds(self.home / ".claude", self.home / ".claude.json", ANN)
        self.holds(self.b, self.b / ".claude.json", BOB)
        self.env = {"HOME": str(self.home), "TMPDIR": str(self.side), "PATH": os.environ["PATH"],
                    "AUTOPILOT_CLAUDE": str(self.claude), "AUTOPILOT_ACCOUNT_B": str(self.b)}

    def holds(self, folder, config, who):
        config.write_text(json.dumps({"oauthAccount": who, "projects": {"kept": 1}}))
        (folder / ".credentials.json").write_text(json.dumps(
            {"mcpOAuth": {"notion": "SECRET-connector"}, "claudeAiOauth": {"accessToken": "SECRET-old"}}))

    def plan(self, **what):
        (self.root / "plan").write_text(json.dumps(what))

    def login(self, *args, rc=0, env=None):
        p = subprocess.run([str(AP / "autopilot.sh"), "login", *args], env={**self.env, **(env or {})},
                           capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        said = p.stdout + p.stderr
        self.assertEqual(p.returncode, rc, said)
        self.assertNotIn("SECRET", said)
        self.assertEqual(list(self.side.iterdir()), [], "a side folder was left behind")
        return said

    def files(self):
        return {str(p): p.read_bytes() for p in sorted(self.home.rglob("*")) if p.is_file()}

    def calls(self, verb):
        lines = (self.root / "calls").read_text().splitlines() if (self.root / "calls").exists() else []
        return [c for c in map(json.loads, lines) if c[0][:2] == ["auth", verb]]

    def refused(self, *args, **kw):
        before = self.files()
        said = self.login(*args, rc=1, **kw)
        self.assertEqual(self.files(), before, "a refused sign-in changed the folders")
        return said

    def test_the_same_account_is_put_in_place(self):
        self.plan(comes=BOB)
        before = self.files()
        said = self.login("b")
        now = json.loads((self.b / ".credentials.json").read_text())
        self.assertEqual(now["claudeAiOauth"]["accessToken"], "SECRET-new")
        self.assertEqual(now["mcpOAuth"], {"notion": "SECRET-connector"})      # the connectors' own sign-ins stay
        self.assertEqual(stat.S_IMODE((self.b / ".credentials.json").stat().st_mode), 0o600)
        after = self.files()
        for kept in before.keys() - {str(self.b / ".credentials.json")}:
            self.assertEqual(after[kept], before[kept], kept)
        self.assertEqual(after.keys(), before.keys())
        self.assertIn("bob@example.com", said)
        self.assertIn("2027-01-28", said)

    def test_another_account_changes_nothing_and_is_named(self):
        """1 Jan 2027: the link was approved in a browser signed in as the other account."""
        self.plan(comes=ANN)
        said = self.refused("b")
        self.assertIn("ann@example.com", said)
        self.assertIn("bob@example.com", said)

    def test_the_sign_in_runs_beside_and_names_the_account_first(self):
        self.plan(comes=BOB)
        said = self.login("b", env={"ANTHROPIC_API_KEY": "x"})
        [[args, folder, keys]] = self.calls("login")
        self.assertEqual(args, ["auth", "login", "--email", "bob@example.com"])
        self.assertTrue(Path(folder).is_relative_to(self.side), folder)
        self.assertEqual(keys, [])            # a key in the caller's environment would answer for the sign-in
        self.assertLess(said.index("bob@example.com"), said.index("renewed"))

    def test_the_same_person_in_another_organisation_is_another_account(self):
        self.plan(comes={**BOB, "organizationUuid": "org-work"})
        self.refused("b")

    def test_account_a_from_a_session_on_b(self):
        self.plan(comes=ANN)
        self.login("a", env={"CLAUDE_CONFIG_DIR": str(self.b)})
        self.assertIn("SECRET-new", (self.home / ".claude/.credentials.json").read_text())
        self.assertIn("SECRET-old", (self.b / ".credentials.json").read_text())
        self.plan(comes=BOB)
        self.refused("a", env={"CLAUDE_CONFIG_DIR": str(self.b)})

    def test_a_sign_in_given_up_changes_nothing(self):
        self.plan(rc=1)
        self.refused("b")
        self.plan(comes=BOB, rc=1)
        self.refused("b")
        self.plan()                            # it ended well and left no sign-in
        self.refused("b")

    def test_a_signed_out_folder_still_knows_its_account(self):
        (self.b / ".credentials.json").unlink()
        self.plan(comes=ANN)
        self.refused("b")
        self.plan(comes=BOB)
        self.login("b")
        self.assertIn("SECRET-new", (self.b / ".credentials.json").read_text())
        self.assertEqual(stat.S_IMODE((self.b / ".credentials.json").stat().st_mode), 0o600)

    def test_no_sign_in_starts_when_there_is_nothing_to_compare(self):
        (self.b / ".credentials.json").unlink()
        (self.b / ".claude.json").write_text("{}")
        said = self.refused("b")
        self.assertIn("auth login", said)
        self.holds(self.b, self.b / ".claude.json", BOB)
        (self.b / ".credentials.json").write_text("{half")
        self.refused("b")
        self.assertEqual(self.calls("login"), [])

    def test_a_folder_changed_while_the_page_was_open_is_left_alone(self):
        self.plan(comes=BOB, meanwhile=[str(self.b / ".claude.json"), json.dumps({"oauthAccount": ANN})])
        said = self.login("b", rc=1)
        self.assertIn("SECRET-old", (self.b / ".credentials.json").read_text())
        self.assertIn("meanwhile", said)

    def test_ended_from_outside_it_leaves_no_sign_in_behind(self):
        for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGINT):       # a closed tmux window, a kill, Ctrl-C
            with self.subTest(sig=sig):
                (self.root / "waiting").unlink(missing_ok=True)
                self.plan(comes=BOB, wait=30)
                before = self.files()
                p = subprocess.Popen([str(AP / "autopilot.sh"), "login", "b"], env=self.env, stdin=subprocess.DEVNULL,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True)
                self.addCleanup(p.stdout.close)
                for _ in range(200):
                    if (self.root / "waiting").exists():
                        break
                    time.sleep(0.1)
                os.killpg(p.pid, sig)
                self.assertNotEqual(p.wait(20), 0)
                self.assertNotIn("SECRET", p.stdout.read())
                self.assertEqual(list(self.side.iterdir()), [])
                self.assertEqual(self.files(), before)

    def test_which_account_must_be_said(self):
        for args in ((), ("c",), ("a", "b")):
            self.assertIn("login a|b", self.refused(*args))
        self.assertEqual(self.calls("login"), [])


if __name__ == "__main__":
    unittest.main()
