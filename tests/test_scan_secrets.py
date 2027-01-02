"""scan_secrets.py and its git hooks (HARNESS-15, owner 14 Dec 2026): no secret leaves the box.

The keys here are invented and built from parts, so this file holds none for the scan to find (the
repository is public). The hooks run for real, in throwaway repositories, against a copy of the
scanner in a throwaway harness folder (the ignore file and the switch live beside the script).
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "tests"))
from test_box_events import harness_toml  # noqa: E402
spec = importlib.util.spec_from_file_location("scan_under_test", HERE / "scan_secrets.py")
S = importlib.util.module_from_spec(spec)
spec.loader.exec_module(S)

# invented values, joined at run time
AWS = "AK" + "IA" + "7QZ3XK2M9WDLE4B5"
GH = "gh" + "p_" + "aB3dE5gH7jK9mN1pQ3rS5tU7vW9xY1zA3bC5"
ANT = "sk-" + "ant-api03-Zx9Qw3Er5Ty7Ui1Op2As4Df6Gh8"
OAI = "sk-" + "proj-Zx9Qw3Er5Ty7Ui1Op2As4Df6Gh8Jk0L"
PEM = "-----BEGIN " + "RSA PRIVATE KEY-----"
TG = "bot1234567890:" + "AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw1"
RANDOM_VALUE = "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0"


class Lines(unittest.TestCase):
    def rules(self, line):
        return [r for r, _ in S.scan_line(line)]

    def test_each_rule_finds_its_invented_key(self):
        cases = {
            "private-key": PEM, "aws-access-key": f"id = '{AWS}'", "github-token": f"t = {GH}",
            "anthropic-key": f"k = '{ANT}'", "openai-key": f"k = '{OAI}'", "telegram-bot-token": TG,
            "secret-assignment": f'SERPER_API_KEY="{RANDOM_VALUE}"',
            "slack-token": "x" + "oxb-1234567890-abcdefghij",
            "google-api-key": "AI" + "za" + "SyA-1234567890abcdefghijklmnopqrstu",
            "discord-webhook": "https://discord.com/api/webhooks/123456789012345678/" + "aB3dE5gH7jK9mN1pQ3rS5tU7vW9xY1zA3bC5dE7",
            "healthchecks-ping-key": "https://hc-ping.com/" + "aB3dE5gH7jK9mN1pQ3rS5t/slug",
        }
        for rule, line in cases.items():
            with self.subTest(rule):
                self.assertIn(rule, self.rules(line))

    def test_env_and_yaml_styles_are_found_and_the_value_is_never_in_the_output(self):
        for line in (f"RAILWAY_TOKEN={RANDOM_VALUE}", f"api_key: {RANDOM_VALUE}", f'{{"secret": "{RANDOM_VALUE}"}}'):
            with self.subTest(line):
                hits = S.scan_line(line)
                self.assertEqual([r for r, _ in hits], ["secret-assignment"])
                self.assertNotIn(RANDOM_VALUE, " ".join(fp for _, fp in hits))

    def test_one_key_is_one_hit(self):
        self.assertEqual(self.rules(f'ANTHROPIC_API_KEY="{ANT}"'), ["anthropic-key"])

    def test_code_and_placeholders_are_not_secrets(self):
        for line in ("API_KEY = os.environ['SERPER_API_KEY']", "key=self._cfg.s3_secret_access_key,",
                     "SERPER_API_KEY=<your key here>", "token: ${{ secrets.GITHUB_TOKEN_VALUE_X }}",
                     "password = 'changeme-changeme-1234'", "const readToken = typeFooBarBazQuxCorgiGraultX ? a : b",
                     "OPENAI_API_KEY=", "the token budget is 200000 tokens per phase and 1000 per call"):
            with self.subTest(line):
                self.assertEqual(S.scan_line(line), [])

    def test_a_template_env_file_is_allowed_a_real_one_is_not(self):
        self.assertTrue(S.scan_path("config/.env"))
        self.assertTrue(S.scan_path(".env.production"))
        self.assertTrue(S.scan_path("keys/server.pem"))
        self.assertEqual(S.scan_path(".env.example"), [])
        self.assertEqual(S.scan_path("docs/environment.md"), [])

    def test_a_huge_line_does_not_stall_the_scan(self):
        started = time.time()
        S.scan_line("token " + "ab" * 400000)
        self.assertLess(time.time() - started, 2)


class MoreRules(unittest.TestCase):
    """Opus check of 15 Dec (H1, H2, M1, L2, L3, L4, L7): what the first rules missed or got wrong."""

    def rules(self, line):
        return [r for r, _ in S.scan_line(line)]

    def test_code_that_looks_like_a_value_is_not_a_key_L5(self):
        for line in ("access_token = jwt_encode_payload_hs256(payload)", "token = create_access_token_for_user2(u)",
                     "self.refresh_token = response_json_refresh_token_v2"):
            with self.subTest(line):
                self.assertEqual(self.rules(line), [])
        self.assertEqual(self.rules("secret_key = " + RANDOM_VALUE), ["secret-assignment"])

    def test_an_unquoted_prefixed_key_is_still_a_key_third_opus_check(self):
        for line in ("SHOPIFY_TOKEN=shpat_" + "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6",
                     "api_token: live_" + "a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6"):
            with self.subTest(line):
                self.assertEqual(self.rules(line), ["secret-assignment"])

    def test_a_key_across_a_window_boundary_in_a_long_line_is_found_L6(self):
        line = " " * (S.LONG_LINE - 10) + GH + " " * 200
        self.assertIn("github-token", self.rules(line))

    def test_names_that_end_in_key_are_found_H2(self):
        for name in ("HC_PING_KEY", "SCHEDULER_KEY", "BACKUP_ENCRYPTION_KEY", "VAPID_PRIVATE_KEY", "hc-ping-key"):
            with self.subTest(name):
                self.assertEqual(self.rules(f'{name}="{RANDOM_VALUE}"'), ["secret-assignment"])

    def test_environment_calls_that_hold_a_key_H2(self):
        for line in (f'os.environ["SERPER_API_KEY"] = "{RANDOM_VALUE}"', f'os.getenv("TAVILY_API_KEY", "{RANDOM_VALUE}")',
                     f'monkeypatch.setenv("X_API_KEY", "{RANDOM_VALUE}")', f"environ.get('SECRET_THING', '{RANDOM_VALUE}')"):
            with self.subTest(line):
                self.assertTrue(self.rules(line), line)
        self.assertEqual(self.rules('os.getenv("TAVILY_API_KEY", "")'), [])
        self.assertEqual(self.rules('os.environ.get("SERPER_API_KEY", "your-key-here-please-change")'), [])

    def test_other_shapes_H2(self):
        cases = {"bare Tavily key": "tv" + "ly-" + "dev-Zx9Qw3Er5Ty7Ui1Op2As4Df6",
                 "Bearer uuid": "Authorization: Bearer " + "-".join(["3f2a9c1e", "7b4d", "4e8a", "9c3b", "1a2b3c4d5e6f"]),
                 "unquoted INI": "secret_key = " + RANDOM_VALUE,
                 "URL password": "postgres://app:" + "Zx9Qw3Er5Ty7Ui1" + "@db.internal:5432/x",
                 "Healthchecks without a slash": "curl https://hc-ping.com/" + "aB3dE5gH7jK9mN1pQ3rS5t",
                 "Google key ending in a dash": "AI" + "za" + "SyA-1234567890abcdefghijklmnopqrst-"}
        for label, line in cases.items():
            with self.subTest(label):
                self.assertTrue(self.rules(line), label)
        for line in ("postgres://user:password@localhost:5432/db", "https://example.com/path:a@b", "see hc-ping.com/ for details",
                     "Authorization: Bearer ${TOKEN_VALUE_HERE_XYZ}", "Bearer token"):
            with self.subTest(line):
                self.assertEqual(self.rules(line), [], line)

    def test_aws_documented_example_is_not_a_hit_H1(self):
        self.assertEqual(self.rules("id = '" + "AKIA" + "IOSFODNN7" + "EXAMPLE" + "'"), [])
        self.assertEqual(self.rules("a | " + "AKIA" + "IOSFODNN7" + "EXAMPLE" + " | b"), [])
        self.assertIn("aws-access-key", self.rules(f"id = '{AWS}'"))

    def test_the_harness_does_not_trip_its_own_scan_H1(self):
        """Its own files are committed and pushed through the hooks: nothing in them may be a hit."""
        for path in [HERE / "scan_secrets.py", HERE / "pretool_files.py", HERE / "pretool_bash.py", HERE / "prepush-suite.sh",
                     *sorted((HERE / "tests").glob("*.py")), *sorted((HERE / "githooks").glob("*"))]:
            for n, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                with self.subTest(file=path.name, line=n):
                    self.assertEqual(S.scan_line(line), [], f"{path.name}:{n}")

    def test_a_secret_file_pin_does_not_change_as_the_repository_grows_L1(self):
        self.assertIn("--full-index", S.COMMON)
        diff = (b"diff --git a/.env b/.env\nnew file mode 100644\nindex 0000000000000000000000000000000000000000.."
                b"dc5c0a68aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa\n--- /dev/null\n+++ b/.env\n@@ -0,0 +1 @@\n+A=1\n").splitlines(True)
        self.assertEqual(next(S.hits_in(iter(diff))).fp, S._fp("secret-file", "dc5c0a68aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"))

    def test_a_password_with_a_dollar_or_percent_is_found_a_template_is_not_L6(self):
        self.assertTrue(self.rules("postgres://app:" + "Zx9$Qw3%Er5" + "@db.internal/x"))
        self.assertEqual(self.rules("postgres://app:${DB_PASSWORD}@db.internal/x"), [])
        self.assertEqual(self.rules("postgres://app:%(password)s@db.internal/x"), [])

    def test_names_that_hold_no_secret_L7(self):
        for line in ('TOKEN_URL = "https://auth.example-corp.com/oauth2/token"', "token_file: /var/lib/app/token_v2.json",
                     'API_KEY_HEADER = "X-Api-Key-For-Service2"', 'credentials_path = "/etc/app/credentials-prod-2.json"',
                     'SECRET_NAME = "projects/p1/secrets/serper-prod-9"', "api_key_env: SERPER_API_KEY_V2_PRODUCTION",
                     'cache_key = "nse:quote:RELIANCE:2026-12-15-abc"', 'idempotency_key = "order-2026-12-15-buy-RELIANCE-01"',
                     "sort_key: created_at_desc_2026_v2_xyz_abc", 'LOCK_KEY = "stockagent-lock-scorecard-v2-2026"'):
            with self.subTest(line):
                self.assertEqual(self.rules(line), [], line)

    def test_slow_inputs_finish_M1(self):
        for line in ("api_key-" * 1000, "secret_" * 2000 + "x", "token " + "ab" * 400000, "=" + "a1" * 100000,
                     ("key: " + "a-" * 50) * 300):
            started = time.time()
            S.scan_line(line)
            self.assertLess(time.time() - started, 2, line[:20])

    def test_a_long_line_is_read_in_windows_and_loses_nothing_L3(self):
        pad = "x " * 40000
        self.assertEqual(self.rules(pad + f" k = '{GH}' " + pad), ["github-token"])

    def test_groq_and_resend_keys_are_found_by_shape_fifth_opus_check(self):
        groq = "gs" + "k_" + "aB3dE5gH7jK9mN1pQ3rS5tU7vW9xY1zA3bC5dE7fG9hJ1kL3mN5p"
        resend = "r" + "e_" + "Ab12Cd34_" + "Ef56Gh78Ij90Kl12Mn34Op56"
        self.assertIn("groq-key", self.rules(f'client = Groq("{groq}")'))
        self.assertIn("groq-key", self.rules('{"groq": "' + groq + '"}'))
        self.assertIn("resend-key", self.rules(f'resend.Client("{resend}")'))
        for fine in ("gsk_ is the prefix of a Groq key", "re_run_the_failed_tests_later_please", "were_ok_now"):
            self.assertEqual(self.rules(fine), [], fine)

    def test_a_line_that_starts_with_plusplus_is_still_content_L2(self):
        diff = ("diff --git a/x.py b/x.py\n--- a/x.py\n+++ b/x.py\n@@ -0,0 +1,2 @@\n"
                f"+++k = '{GH}'\n+ok\n").encode().splitlines(True)
        self.assertEqual([(h.path, h.line, h.rule) for h in S.hits_in(iter(diff))], [("x.py", 1, "github-token")])

    def test_a_path_with_spaces_matches_its_ignore_glob_L4(self):
        diff = ("diff --git a/my dir/cfg.py b/my dir/cfg.py\n--- a/my dir/cfg.py\t\n+++ b/my dir/cfg.py\t\n@@ -0,0 +1 @@\n"
                f"+k = '{GH}'\n").encode().splitlines(True)
        hit = next(S.hits_in(iter(diff)))
        self.assertEqual(hit.path, "my dir/cfg.py")
        self.assertTrue(S.ignored(hit, "stockagent", [("stockagent", "my dir/*", "github-token", "*")]))

    def test_a_secret_file_is_pinned_by_its_content_not_its_name_M4(self):
        def hits(blob):
            diff = (f"diff --git a/.env b/.env\nnew file mode 100644\nindex 0000000..{blob} \n--- /dev/null\n+++ b/.env\n"
                    "@@ -0,0 +1 @@\n+A=1\n").encode().splitlines(True)
            return [h for h in S.hits_in(iter(diff)) if h.rule == "secret-file"]
        a, b = hits("1111111"), hits("2222222")
        self.assertEqual(len(a), 1)
        self.assertNotEqual(a[0].fp, b[0].fp)           # another content under the same name is another hit


class IgnoreFile(unittest.TestCase):
    def load(self, text, today=date(2026, 12, 15)):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "ignore.txt")
            p.write_text(text)
            return S.load_ignore(today, p)

    def test_an_entry_needs_a_reason_and_a_date_and_ends(self):
        good = "stockagent | tests/*.py | secret-assignment | * | 2027-01-01 | invented fixtures"
        for text in (good, good + "\n# a comment\n\n"):
            self.assertEqual(len(self.load(text)[0]), 1)
        entries, warnings = self.load("\n".join([
            "stockagent | a.py | secret-assignment | * | 2027-01-01 |",                       # no reason
            "stockagent | b.py | secret-assignment | * | next year | why",                    # no date
            "stockagent | c.py | secret-assignment | * | 2026-12-14 | ended yesterday",       # ended
            "stockagent | d.py | secret-assignment | why"]))                                  # short
        self.assertEqual(entries, [])
        self.assertEqual(len(warnings), 4)

    def test_an_entry_holds_through_its_last_day_L6(self):
        text = "stockagent | a.py | secret-assignment | * | 2026-12-15 | last day"
        self.assertEqual(len(self.load(text, date(2026, 12, 15))[0]), 1)
        self.assertEqual(self.load(text, date(2026, 12, 16))[0], [])

    def test_matching_by_repo_path_rule_and_fingerprint(self):
        hit = S.Hit("", "tests/x.py", 3, "secret-assignment", "abc123")
        entry = lambda repo="stockagent", glob="tests/*.py", rule="secret-assignment", fp="*": [(repo, glob, rule, fp)]
        self.assertTrue(S.ignored(hit, "stockagent", entry()))
        self.assertTrue(S.ignored(hit, "stockagent", entry(fp="abc123", repo="*")))
        self.assertFalse(S.ignored(hit, "harness", entry()))
        self.assertFalse(S.ignored(hit, "stockagent", entry(fp="other")))
        self.assertFalse(S.ignored(hit, "stockagent", entry(rule="aws-access-key")))
        self.assertFalse(S.ignored(hit, "stockagent", entry(glob="docs/*")))

    def test_the_real_ignore_file_parses_without_a_warning(self):
        self.assertEqual(S.load_ignore(date(2026, 12, 15))[1], [])


class Hooks(unittest.TestCase):
    """The hooks as git runs them: a clean commit, a planted key, the bypass, the push, the switch."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="harness15-")
        root = Path(cls.tmp.name)
        cls.ap = root / "ap"
        (cls.ap / "flags").mkdir(parents=True)
        shutil.copy(HERE / "scan_secrets.py", cls.ap)
        shutil.copytree(HERE / "githooks", cls.ap / "githooks")
        (cls.ap / "secret-scan-ignore.txt").write_text("# none\n")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        stamp = str(time.time_ns())
        self.repo = Path(self.tmp.name) / ("work" + stamp)
        self.repo.mkdir()
        self.bare = Path(self.tmp.name) / ("remote" + stamp + ".git")     # a fresh remote for each test
        subprocess.run(["git", "init", "-q", "--bare", str(self.bare)], check=True)
        for args in (["init", "-q"], ["symbolic-ref", "HEAD", "refs/heads/main"],
                     ["config", "core.hooksPath", str(self.ap / "githooks")],
                     ["config", "user.name", "t"], ["config", "user.email", "t@t"],
                     ["remote", "add", "up", str(self.bare)]):
            self.git(*args)
        self.write("README.md", "hello\n")
        self.commit("first")
        (self.ap / "flags" / "secret_scan_off").unlink(missing_ok=True)

    def git(self, *args, env=None, check=True):
        e = {**os.environ, "AUTOPILOT_RUN_ID": "", **(env or {})}
        e.pop("AUTOPILOT_RUN_ID") if not e["AUTOPILOT_RUN_ID"] else None
        r = subprocess.run(["git", "-C", str(self.repo), *args], capture_output=True, text=True, timeout=60, env=e)
        if check and r.returncode:
            raise AssertionError(f"git {args}: {r.stderr}")
        return r

    def write(self, name, text):
        p = self.repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        self.git("add", name)

    def commit(self, msg, *extra, env=None, check=True):
        return self.git("commit", "-q", "-m", msg, *extra, env=env, check=check)

    def count(self):
        return int(self.git("rev-list", "--count", "HEAD").stdout)

    def test_a_clean_commit_goes_through_in_under_five_seconds(self):
        self.write("a.py", "x = 1\n" * 2000)
        started = time.time()
        self.assertEqual(self.commit("clean", check=False).returncode, 0)
        self.assertLess(time.time() - started, 5)

    def test_a_planted_key_is_refused_at_the_commit_and_never_printed(self):
        before = self.count()
        self.write("cfg.py", f'SERPER_API_KEY = "{RANDOM_VALUE}"\n')
        r = self.commit("leak", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertEqual(self.count(), before)
        self.assertIn("cfg.py:1", r.stderr)
        self.assertIn("secret-assignment", r.stderr)
        self.assertNotIn(RANDOM_VALUE, r.stdout + r.stderr)

    def test_with_the_commit_hook_bypassed_the_push_refuses(self):
        self.write("cfg.py", f"token = '{GH}'\n")
        self.assertEqual(self.commit("leak", "--no-verify", check=False).returncode, 0)   # the bypass worked
        r = self.git("push", "up", "main", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("github-token", r.stderr)
        self.assertNotIn(GH, r.stdout + r.stderr)
        self.assertEqual(subprocess.run(["git", "-C", str(self.bare), "branch", "--list", "main"], capture_output=True,
                                        text=True).stdout.strip(), "")     # the remote got nothing

    def test_a_key_added_and_removed_inside_the_pushed_range_is_still_refused(self):
        self.write("cfg.py", f"token = '{GH}'\n")
        self.commit("leak", "--no-verify")
        self.git("rm", "-q", "cfg.py")
        self.commit("remove it")
        self.assertNotEqual(self.git("push", "up", "main", check=False).returncode, 0)   # history is published too

    def test_a_clean_push_and_a_following_push_go_through(self):
        self.assertEqual(self.git("push", "up", "main", check=False).returncode, 0)
        self.write("b.py", "y = 2\n")
        self.commit("more")
        self.assertEqual(self.git("push", "up", "main", check=False).returncode, 0)

    def test_the_story_before_the_bad_commit_still_pushes_when_the_bad_one_is_not_in_range(self):
        self.write("ok.py", "z = 3\n")
        self.commit("ok")
        good = self.git("rev-parse", "HEAD").stdout.strip()
        self.write("cfg.py", f"k = '{ANT}'\n")
        self.commit("leak", "--no-verify")
        self.assertEqual(self.git("push", "up", f"{good}:refs/heads/main", check=False).returncode, 0)
        self.assertNotEqual(self.git("push", "up", "main", check=False).returncode, 0)

    def test_a_merge_that_brings_a_key_is_refused(self):
        self.git("checkout", "-q", "-b", "story/X")
        self.write("cfg.py", f"k = '{OAI}'\n")
        self.commit("leak", "--no-verify")
        self.git("checkout", "-q", "main")
        self.write("other.py", "q = 1\n")
        self.commit("diverge")
        r = self.git("merge", "--no-ff", "-m", "merge", "story/X", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("openai-key", r.stderr)

    def test_a_private_key_and_an_env_file_are_refused_a_template_is_not(self):
        self.write(".env", "A=1\n")
        self.assertNotEqual(self.commit("env", check=False).returncode, 0)
        self.git("rm", "-q", "--cached", ".env")
        self.write(".env.example", "SERPER_API_KEY=\n")
        self.assertEqual(self.commit("template", check=False).returncode, 0)
        self.write("k.txt", PEM + "\n")
        self.assertNotEqual(self.commit("pem", check=False).returncode, 0)

    def test_the_way_back_is_one_switch_and_it_is_tested(self):
        self.write("cfg.py", f"k = '{AWS}'\n")
        self.assertNotEqual(self.commit("leak", check=False).returncode, 0)
        owner = {k: v for k, v in os.environ.items() if k != "AUTOPILOT_RUN_ID"}      # the switch is the owner's
        subprocess.run([sys.executable, "-I", str(self.ap / "scan_secrets.py"), "--switch", "off"], check=True,
                       capture_output=True, env=owner)
        self.assertEqual(self.commit("leak, scan off", check=False).returncode, 0)
        self.assertEqual(self.git("push", "up", "main", check=False).returncode, 0)
        out = subprocess.run([sys.executable, "-I", str(self.ap / "scan_secrets.py"), "--switch", "on"],
                             capture_output=True, text=True, check=True, env=owner).stdout
        self.assertIn("ON", out)
        self.write("cfg2.py", f"k = '{AWS}'\n")
        self.assertNotEqual(self.commit("leak again", check=False).returncode, 0)

    def test_a_scan_that_cannot_run_refuses_and_says_how_to_go_on(self):
        (self.ap / "scan_secrets.py").rename(self.ap / "scan_secrets.py.off")
        try:
            self.write("a.py", "x = 1\n")
            self.assertNotEqual(self.commit("no scanner", check=False).returncode, 0)
        finally:
            (self.ap / "scan_secrets.py.off").rename(self.ap / "scan_secrets.py")

    def test_an_ignore_entry_lets_a_false_alarm_through_until_its_date(self):
        ignore = self.ap / "secret-scan-ignore.txt"
        self.write("fixture.py", f'API_KEY = "{RANDOM_VALUE}"\n')
        try:
            ignore.write_text("* | fixture.py | secret-assignment | * | %s | invented fixture\n"
                              % (date.today() - timedelta(days=1)))
            self.assertNotEqual(self.commit("ended", check=False).returncode, 0)
            ignore.write_text("* | fixture.py | secret-assignment | * | %s | invented fixture\n"
                              % (date.today() + timedelta(days=30)))
            self.assertEqual(self.commit("allowed", check=False).returncode, 0)
        finally:
            ignore.write_text("# none\n")

    def test_a_false_alarm_holds_its_own_commit_not_the_next_story(self):
        self.write("fixture.py", f'API_KEY = "{RANDOM_VALUE}"\n')
        self.assertNotEqual(self.commit("held", check=False).returncode, 0)
        self.git("reset", "-q")
        (self.repo / "fixture.py").unlink()
        self.write("next.py", "ok = True\n")
        self.assertEqual(self.commit("next story", check=False).returncode, 0)
        self.assertEqual(self.git("push", "up", "main", check=False).returncode, 0)

    def test_a_key_in_a_commit_message_is_refused_at_the_commit_not_only_at_the_push_fifth_opus_check(self):
        before = self.count()
        r = self.commit(f"note\n\nthe token is {GH}", "--allow-empty", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("github-token", r.stderr)
        self.assertNotIn(GH, r.stderr + r.stdout)
        self.assertEqual(self.count(), before)
        self.write("next.py", "ok = True\n")                     # the next story is not held by it
        self.assertEqual(self.commit("next story", check=False).returncode, 0)
        self.assertEqual(self.git("push", "up", "main", check=False).returncode, 0)

    def test_git_comment_lines_of_a_message_are_not_scanned_fifth_opus_check(self):
        msg = self.repo / "msg.txt"
        msg.write_text("fine\n# Please enter the commit message; token " + GH + "\n")
        r = subprocess.run([sys.executable, "-I", str(self.ap / "scan_secrets.py"), "--message", str(msg)],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_the_refusal_says_how_to_put_the_change_aside_not_to_leave_it_in_the_checkout_fifth_opus_check(self):
        self.write("fixture.py", f'API_KEY = "{RANDOM_VALUE}"\n')
        r = self.commit("held", check=False)
        self.assertIn("git stash", r.stderr)
        self.assertNotIn("leaves the commit unmade", r.stderr)

    def test_deleting_a_tracked_env_file_is_not_refused_fifth_opus_check(self):
        self.write(".env", "A=1\n")
        self.git("commit", "-q", "--no-verify", "-m", "oops")
        self.git("rm", "-q", ".env")
        self.assertEqual(self.commit("remove it", check=False).returncode, 0)

    def test_history_finds_a_key_that_a_later_commit_removed(self):
        self.write("cfg.py", f"k = '{GH}'\n")
        self.commit("leak", "--no-verify")
        self.git("rm", "-q", "cfg.py")
        self.commit("remove", "--no-verify")
        r = subprocess.run([sys.executable, "-I", str(self.ap / "scan_secrets.py"), "--repo", str(self.repo),
                            "--history"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("cfg.py:1", r.stderr)
        self.assertNotIn(GH, r.stderr)

    def test_a_merge_commit_that_adds_a_key_is_refused_at_the_push_M2(self):
        self.git("checkout", "-q", "-b", "story/Y")
        self.write("side.py", "s = 1\n")
        self.commit("side")
        self.git("checkout", "-q", "main")
        self.write("main.py", "m = 1\n")
        self.commit("main")
        self.git("merge", "--no-ff", "--no-commit", "story/Y")
        self.write("cfg.py", f"k = '{GH}'\n")                 # added in the merge itself
        self.commit("merge", "--no-verify")
        r = self.git("push", "up", "main", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("github-token", r.stderr)

    def test_a_file_git_calls_binary_is_read_M2(self):
        self.write(".gitattributes", "*.dat -diff\n")
        self.commit("attrs")
        (self.repo / "k.dat").write_bytes(b"\0\0" + f"token = '{GH}'\n".encode())
        self.git("add", "k.dat")
        r = self.commit("binary", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("k.dat", r.stderr)
        self.assertNotIn(GH, r.stderr)

    def test_a_key_in_a_commit_message_is_refused_at_the_push_L5(self):
        self.git("commit", "-q", "--allow-empty", "--no-verify", "-m", f"note\n\nthe token is {GH}")
        r = self.git("push", "up", "main", check=False)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("github-token", r.stderr)
        self.assertNotIn(GH, r.stderr)

    def test_a_clean_branch_of_a_pushed_remote_is_not_read_again_L5(self):
        self.assertEqual(self.git("push", "up", "main", check=False).returncode, 0)
        self.git("checkout", "-q", "-b", "story/Z")
        self.write("z.py", "z = 1\n")
        self.commit("z")
        self.assertEqual(self.git("push", "up", "story/Z", check=False).returncode, 0)

    def test_a_commit_already_on_another_remote_is_still_read_for_this_one_L5(self):
        other = Path(self.tmp.name) / ("other" + str(time.time_ns()) + ".git")
        subprocess.run(["git", "init", "-q", "--bare", str(other)], check=True)
        self.git("remote", "add", "priv", str(other))
        self.write("cfg.py", f"k = '{ANT}'\n")
        self.commit("leak", "--no-verify")
        self.assertEqual(self.git("push", "--no-verify", "priv", "main", check=False).returncode, 0)   # a private remote
        r = self.git("push", "up", "main", check=False)                                              # the public one
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("anthropic-key", r.stderr)

    def test_the_hook_says_how_to_go_on_when_the_scanner_is_missing_L10(self):
        (self.ap / "scan_secrets.py").rename(self.ap / "scan_secrets.py.off")
        try:
            self.write("a.py", "x = 1\n")
            r = self.commit("no scanner", check=False)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("secretscan off", r.stderr)
        finally:
            (self.ap / "scan_secrets.py.off").rename(self.ap / "scan_secrets.py")


class PushGate(unittest.TestCase):
    """The runner's gate: prepush-suite.sh scans origin/main..main before the suite, and a hit writes one
    INBOX.md line."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="harness15c-")
        root = Path(self.tmp.name)
        self.ap, self.repo, self.bare = root / "ap", root / "repo", root / "origin.git"
        self.ap.mkdir()
        for name in ("scan_secrets.py", "prepush-suite.sh", "config.py"):
            shutil.copy2(HERE / name, self.ap / name)
        (self.ap / "autopilot.sh").write_text("#!/bin/sh\nexit 0\n")           # the box check: clear
        (self.ap / "autopilot.sh").chmod(0o755)
        (self.ap / "secret-scan-ignore.txt").write_text("# none\n")
        (self.ap / "INBOX.md").write_text("# Owner's inbox\n\n## New\n\n## Taken\n")
        subprocess.run(["git", "init", "-q", "--bare", str(self.bare)], check=True)
        self.repo.mkdir()
        for args in (["init", "-q"], ["symbolic-ref", "HEAD", "refs/heads/main"], ["config", "user.name", "t"],
                     ["config", "user.email", "t@t"], ["remote", "add", "origin", str(self.bare)]):
            self.git(*args)
        stub = self.repo / ".stockai" / "bin"
        stub.mkdir(parents=True)
        # stands for the product's Python: `-I <check>` runs the check (and is noted), anything else is the guarded suite
        (stub / "python").write_text('#!/bin/sh\nif [ "$1" = -I ]; then echo "$2" >> "$SUITE_LOG.checks"; exec python3 "$@"; fi\n'
                                     'echo ran >> "$SUITE_LOG"\n')
        (stub / "python").chmod(0o755)
        (self.repo / "scripts" / "ci").mkdir(parents=True)
        self.commit("harness.toml", harness_toml(root, self.ap))
        self.commit("a.py", "x = 1\n")
        self.git("push", "-q", "origin", "main")
        self.suite = root / "suite.log"

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True, text=True)

    def commit(self, name, text):
        (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / name).write_text(text)
        self.git("add", name)
        self.git("commit", "-q", "--no-verify", "-m", "c " + name)

    def gate(self):
        # a home of its own: the gate looks for the box's suite lock there, and a run of the real one holds it
        env = {**os.environ, "SUITE_LOG": str(self.suite), "HOME": tempfile.mkdtemp(prefix="gate-home-")}
        return subprocess.run(["bash", str(self.ap / "prepush-suite.sh")], cwd=self.repo, env=env,
                              capture_output=True, text=True, timeout=60)

    def test_clean_commits_reach_the_suite(self):
        self.commit("b.py", "y = 2\n")
        self.assertEqual(self.gate().returncode, 0)
        self.assertTrue(self.suite.exists())

    def test_a_note_that_fails_its_own_check_holds_the_push_before_the_suite(self):
        for name in ("check_resume.py", "check_handoff_size.py", "check_reviewed_code.py"):
            with self.subTest(name):
                self.commit(f"scripts/ci/{name}", "raise SystemExit('FAIL: the note is 2,056 bytes')\n")
                r = self.gate()
                self.assertEqual(r.returncode, 1)
                self.assertIn("2,056 bytes", r.stderr)
                self.assertIn(name, r.stderr)
                self.assertFalse(self.suite.exists(), "the suite must not run on a held push")
                self.commit(f"scripts/ci/{name}", "print('OK')\n")
        self.assertEqual(self.gate().returncode, 0)
        self.assertTrue(self.suite.exists())

    # HARNESS-43: CI's other document steps, which the gate did not run (2 Jan 2027: one broken link, CI red, the
    # deployment skipped). They need the product's packages, so the product's own Python runs them.
    DOCUMENTS = ("scripts/docs/check_kt_docs.py", "scripts/ci/check_watches.py", "tools/architecture_map/model/check.py")
    # a stand-in link check: every link in README.md names a file that is there
    LINKS = ("import pathlib, re, sys\n"
             "bad = [h for h in re.findall(r'[(]([^)]+)[)]', pathlib.Path('README.md').read_text()) if not pathlib.Path(h).exists()]\n"
             "print(''.join(f'Broken link in README.md: {h}\\n' for h in bad))\n"
             "sys.exit(1 if bad else 0)\n")

    def test_a_broken_link_holds_the_push_before_the_suite_and_whole_links_let_it_go(self):
        self.commit("scripts/docs/check_kt_docs.py", self.LINKS)
        self.commit("README.md", "[the entry](evidence/moved.md)\n")
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertIn("Broken link in README.md: evidence/moved.md", r.stderr)
        self.assertIn("check_kt_docs.py", r.stderr)
        self.assertFalse(self.suite.exists(), "the suite must not run on a held push")
        self.commit("README.md", "[the code](a.py)\n")
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(self.suite.exists())

    def test_every_document_step_of_ci_runs_in_the_products_python_and_any_of_them_holds_the_push(self):
        for name in self.DOCUMENTS:
            with self.subTest(name):
                self.commit(name, "raise SystemExit('FAIL: out of step')\n")
                r = self.gate()
                self.assertEqual(r.returncode, 1, r.stderr)
                self.assertIn("FAIL: out of step", r.stderr)
                self.assertIn(name, r.stderr)
                self.assertFalse(self.suite.exists(), "the suite must not run on a held push")
                self.commit(name, "print('a long report of what is well')\n")
        r = self.gate()
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn("a long report", r.stdout + r.stderr)      # a passing check does not fill the runner's log
        ran = Path(f"{self.suite}.checks").read_text().split()
        self.assertEqual(ran[-len(self.DOCUMENTS):], list(self.DOCUMENTS))

    def test_a_key_in_the_commits_to_push_holds_the_push_before_the_suite_and_writes_one_inbox_line(self):
        self.commit("cfg.py", f"k = '{GH}'\n")
        for _ in range(2):                                            # the second run adds no second line
            r = self.gate()
            self.assertEqual(r.returncode, 8)
            self.assertFalse(self.suite.exists(), "the suite must not run on a held push")
            self.assertNotIn(GH, r.stdout + r.stderr)
        inbox = (self.ap / "INBOX.md").read_text()
        self.assertEqual(inbox.count("the secret scan held the push"), 1)
        self.assertIn("cfg.py:1", inbox)
        self.assertIn("github-token", inbox)
        self.assertNotIn(GH, inbox)

    def test_the_switch_lets_the_gate_through(self):
        self.commit("cfg.py", f"k = '{GH}'\n")
        (self.ap / "flags").mkdir()
        (self.ap / "flags" / "secret_scan_off").write_text("off\n")
        self.assertEqual(self.gate().returncode, 0)

    def test_a_phase_cannot_switch_the_scan_off_by_an_abbreviation_fourth_round(self):
        for flag in ("--sw", "--swi", "--switc", "--switch"):
            with self.subTest(flag):
                r = subprocess.run([sys.executable, "-I", str(self.ap / "scan_secrets.py"), flag, "off"], capture_output=True,
                                   text=True, env={**os.environ, "AUTOPILOT_RUN_ID": "1215-x"}, cwd=self.repo)
                self.assertFalse((self.ap / "flags" / "secret_scan_off").exists())
                self.assertNotEqual(r.returncode, 0)
        r = subprocess.run([sys.executable, "-I", str(self.ap / "scan_secrets.py"), "--switch", "off"], capture_output=True,
                           text=True, env={k: v for k, v in os.environ.items() if k != "AUTOPILOT_RUN_ID"}, cwd=self.repo)
        self.assertTrue((self.ap / "flags" / "secret_scan_off").is_file(), r.stderr)    # the owner can

    def test_a_scan_that_cannot_run_holds_the_push_and_says_so_without_an_inbox_line_L1(self):
        self.commit("b.py", "y = 2\n")
        self.git("update-ref", "-d", "refs/remotes/origin/main")        # origin/main..main cannot be read
        r = self.gate()
        self.assertEqual(r.returncode, 8)
        self.assertFalse(self.suite.exists())
        self.assertIn("could not run", r.stderr)
        self.assertNotIn("the secret scan held the push", (self.ap / "INBOX.md").read_text())

    def test_a_directory_named_like_the_switch_does_not_switch_the_scan_off_second_opus_check(self):
        self.commit("cfg.py", f"k = '{GH}'\n")
        (self.ap / "flags" / "secret_scan_off").mkdir(parents=True)
        r = self.gate()
        self.assertEqual(r.returncode, 8)
        self.assertNotIn("switched OFF", r.stderr)

    def test_a_tracked_scanner_gone_with_the_hooks_holds_the_push_second_opus_check(self):
        self.commit("b.py", "y = 2\n")
        run = lambda *a: subprocess.run(["git", "-C", str(self.ap), *a], check=True, capture_output=True)
        run("init", "-q")
        run("config", "user.name", "t")
        run("config", "user.email", "t@t")
        run("add", "scan_secrets.py")
        run("commit", "-q", "--no-verify", "-m", "x")
        (self.ap / "scan_secrets.py").unlink()
        self.assertEqual(self.gate().returncode, 8)
        self.assertFalse(self.suite.exists())

    def test_a_changed_ignore_file_holds_the_push_before_the_suite_fifth_opus_check(self):
        self.commit("b.py", "y = 2\n")
        run = lambda *a: subprocess.run(["git", "-C", str(self.ap), *a], check=True, capture_output=True)
        run("init", "-q")
        run("config", "user.name", "t")
        run("config", "user.email", "t@t")
        run("add", "scan_secrets.py", "secret-scan-ignore.txt")
        run("commit", "-q", "--no-verify", "-m", "x")
        (self.ap / "secret-scan-ignore.txt").write_text("# widened by a phase\n")
        r = self.gate()
        self.assertEqual(r.returncode, 8)
        self.assertIn("not as committed", r.stderr)
        self.assertFalse(self.suite.exists())

    def test_the_gate_installs_the_hooks_itself_before_it_checks_them_second_opus_check(self):
        (self.ap / "githooks").mkdir()
        log = self.ap / "calls.log"
        (self.ap / "autopilot.sh").write_text(f'#!/bin/sh\necho "$@" >> {log}\nexit 0\n')
        self.commit("b.py", "y = 2\n")
        self.gate()
        self.assertIn("secretscan install", log.read_text())

    def test_a_missing_scanner_holds_the_push_when_the_hooks_are_installed_L1(self):
        self.commit("b.py", "y = 2\n")
        (self.ap / "githooks").mkdir()
        (self.ap / "scan_secrets.py").unlink()
        self.assertEqual(self.gate().returncode, 8)
        self.assertFalse(self.suite.exists())


class IntegrityFails(unittest.TestCase):
    def test_a_git_diff_that_fails_is_a_problem_not_a_pass_fifth_opus_check(self):
        real = subprocess.run

        def fake(cmd, *a, **k):
            if "diff" in cmd and "--name-only" in cmd:
                return subprocess.CompletedProcess(cmd, 128, "", "fatal")
            return real(cmd, *a, **k)
        with mock.patch.object(S.subprocess, "run", side_effect=fake):
            problems = S.integrity([], False)
        self.assertTrue(any("could not be compared" in p for p in problems), problems)


class PhaseBackstop(unittest.TestCase):
    """A phase cannot change the ignore file or the hooks, whatever tool wrote them (harness repo only)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="harness15b-")
        self.repo = Path(self.tmp.name)
        for args in (["init", "-q"], ["config", "user.name", "t"], ["config", "user.email", "t@t"],
                     ["remote", "add", "origin", "git@github-agent-harness:x/agent-harness.git"]):
            subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)
        (self.repo / "secret-scan-ignore.txt").write_text("# none\n")
        (self.repo / "githooks").mkdir()
        (self.repo / "githooks" / "pre-commit").write_text("#!/bin/sh\n")
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True)

    def tearDown(self):
        self.tmp.cleanup()
        shutil.rmtree(self.tmp.name + "-scanner", ignore_errors=True)

    def staged(self, phase):
        env = {**os.environ}
        env.pop("AUTOPILOT_RUN_ID", None)
        if phase:
            env["AUTOPILOT_RUN_ID"] = "1215-0713-p4"
        copy = Path(self.tmp.name + "-scanner")            # its own folder: the real flag file is not read (L10)
        copy.mkdir(exist_ok=True)
        shutil.copy(HERE / "scan_secrets.py", copy)
        return subprocess.run([sys.executable, "-I", str(copy / "scan_secrets.py"), "--repo", str(self.repo),
                               "--staged"], capture_output=True, text=True, env=env)

    def test_the_first_commit_of_the_files_is_allowed_a_later_change_is_the_owners(self):
        self.assertEqual(self.staged(phase=True).returncode, 0)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "--no-verify", "-m", "x"], check=True,
                       capture_output=True)
        (self.repo / "secret-scan-ignore.txt").write_text("* | a.py | private-key | * | 2027-01-01 | because\n")
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True)
        r = self.staged(phase=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("secret-scan-ignore.txt", r.stderr)
        self.assertEqual(self.staged(phase=False).returncode, 0)             # the owner's own session

    def test_deleting_a_hook_is_the_owners_too(self):
        subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "--no-verify", "-m", "x"], check=True,
                       capture_output=True)
        subprocess.run(["git", "-C", str(self.repo), "rm", "-q", "githooks/pre-commit"], check=True)
        self.assertEqual(self.staged(phase=True).returncode, 1)

    def test_a_phase_is_held_even_when_the_switch_in_the_real_folder_is_off_L10(self):
        self.assertEqual(self.staged(phase=True).returncode, 0)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "--no-verify", "-m", "x"], check=True, capture_output=True)
        (self.repo / "githooks" / "pre-commit").write_text("#!/bin/sh\nexit 0\n")
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True)
        r = self.staged(phase=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("githooks/pre-commit", r.stderr)

    def test_the_ignore_file_a_phase_works_with_is_the_committed_one_M3(self):
        """A phase's uncommitted widening of the ignore file counts for nothing; the owner's session reads the file."""
        (self.repo / "secret-scan-ignore.txt").write_text("stockagent | a.py | private-key | * | 2099-01-01 | because\n")
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "--no-verify", "-m", "x"], check=True, capture_output=True)
        (self.repo / "secret-scan-ignore.txt").write_text("*|*|*|*|2099-01-01|widened\n")
        patches = (mock.patch.object(S, "IGNORE", self.repo / "secret-scan-ignore.txt"), mock.patch.object(S, "AP", self.repo))
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        with mock.patch.dict(os.environ, {"AUTOPILOT_RUN_ID": "1215-x"}):
            self.assertEqual(S.load_ignore(date(2026, 12, 15))[0], [("stockagent", "a.py", "private-key", "*")])
        env = {k: v for k, v in os.environ.items() if k != "AUTOPILOT_RUN_ID"}
        with mock.patch.dict(os.environ, env, clear=True):
            self.assertEqual(S.load_ignore(date(2026, 12, 15))[0][0][0], "*")

    def test_integrity_sees_a_changed_or_unexecutable_hook_and_a_changed_ignore_file_M3(self):
        ap = self.repo / "ap2"
        (ap / "githooks").mkdir(parents=True)
        shutil.copy(HERE / "scan_secrets.py", ap)
        (ap / "githooks" / "pre-commit").write_text("#!/bin/sh\nexit 0\n")
        (ap / "githooks" / "pre-commit").chmod(0o755)
        (ap / "secret-scan-ignore.txt").write_text("# none\n")
        run = lambda *a: subprocess.run(["git", "-C", str(ap), *a], check=True, capture_output=True)
        run("init", "-q")
        run("config", "user.name", "t")
        run("config", "user.email", "t@t")
        run("add", "-A")
        run("commit", "-q", "--no-verify", "-m", "x")
        check = lambda: subprocess.run([sys.executable, "-I", str(ap / "scan_secrets.py"), "--integrity"],
                                       capture_output=True, text=True, cwd=str(ap))
        self.assertEqual(check().returncode, 0)
        (ap / "githooks" / "pre-commit").chmod(0o644)
        r = check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("pre-commit", r.stderr)
        (ap / "githooks" / "pre-commit").chmod(0o755)
        (ap / "secret-scan-ignore.txt").write_text("*|*|*|*|2099-01-01|widened\n")
        r = check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("secret-scan-ignore.txt", r.stderr)
        (ap / "secret-scan-ignore.txt").write_text("# none\n")
        (ap / "scan_secrets.py").write_text((ap / "scan_secrets.py").read_text() + "\n# changed\n")
        r = check()
        self.assertEqual(r.returncode, 1)
        self.assertIn("scan_secrets.py", r.stderr)


if __name__ == "__main__":
    unittest.main()
