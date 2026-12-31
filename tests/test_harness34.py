"""HARNESS-34: the push window is the product's own check (`push.check`), one push a window.

What must hold: the check replaces the file's fixed window and never stands beside it; it is asked before the
suite (open for the suite's 45 minutes, and the app asked) and again, in the copy that is pushed, just before
the push; a check that says anything but 0 pushes nothing and is tried again; a window has one push;
documents alone still go only in the night; and no proof or suite starts beside a guarded run of the box.
The check is asked in what goes out, never in an unfinished checkout, and reads no terminal.
Everything here is invented.
"""
import fcntl
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from test_box_events import SOURCE, harness_toml, script  # noqa: E402
from test_decide import bash, function  # noqa: E402

OPEN = "push window: open until Wed 09 Dec 05:45 IST"
NEXT = "push window: open until Wed 09 Dec 11:20 IST"


class TheSetting(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness34-"))

    def read(self, push: str) -> dict:
        text = harness_toml(self.root, self.root)
        text = text[: text.index("[push]")] + push
        return config.settings(tomllib.loads(text), str(self.root), str(self.root / "repo"))

    CHECK = '[push]\ncheck = [".stockai/bin/python", "scripts/ci/push_window.py"]\ndocs_alone_from = "04:00"\nhold_story = "OPS-1"\n'

    def test_a_check_replaces_the_window(self):
        got = self.read(self.CHECK)
        self.assertEqual(got["CFG_PUSH_CHECK"], [".stockai/bin/python", "scripts/ci/push_window.py"])
        self.assertEqual((got["CFG_PUSH_FROM"], got["CFG_PUSH_TO"], got["CFG_PUSH_NEVER_DOM"], got["CFG_PUSH_BLACKOUT"]),
                         (0, 0, "", ""))
        self.assertEqual(got["CFG_DOCS_LATE"], 240)

    def test_a_fixed_window_still_reads_and_names_no_check(self):
        got = self.read('[push]\nwindow = "00:10-06:20"\nnever_day_of_month = [1]\nblackout = []\n'
                        'docs_alone_from = "04:45"\nhold_story = "OPS-1"\n')
        self.assertEqual((got["CFG_PUSH_CHECK"], got["CFG_PUSH_FROM"], got["CFG_PUSH_TO"]), ([], 10, 380))

    def test_one_of_the_two_never_both(self):
        for old in ('window = "00:10-06:20"', "never_day_of_month = [1]", "blackout = []"):
            with self.assertRaisesRegex(config.Bad, "push.check replaces"):
                self.read(self.CHECK + old + "\n")

    def test_an_empty_check_or_a_missing_setting_is_refused(self):
        with self.assertRaisesRegex(config.Bad, "push.check"):
            self.read(self.CHECK.replace('[".stockai/bin/python", "scripts/ci/push_window.py"]', "[]"))
        with self.assertRaisesRegex(config.Bad, "push.docs_alone_from is missing"):
            self.read(self.CHECK.replace('docs_alone_from = "04:00"\n', ""))
        with self.assertRaisesRegex(config.Bad, "push.window is missing"):
            self.read('[push]\ndocs_alone_from = "04:00"\nhold_story = "OPS-1"\n')


STAND_INS = r"""
set -u
CFG_HOLD_STORY=X REPO=$PWD/repo PUSH_COPY=$PWD/copy CFG_STATE_DIR=$PWD LOG=$PWD/log OWNER_LOG=/dev/null FLAGS=$PWD
CFG_ERR="" CFG_ZONE=UTC CFG_DOCS_LATE=240 CHECK_LIMIT_S=30 PREPUSH=suite
CFG_PUSH_CHECK=("$PWD/check" first)
say() { echo "$*"; }
log() { say "log: $*"; }; note() { :; }; left_behind() { echo nothing; }
now() { echo now; }; ahead() { echo 2; }; box_gate() { :; }; push_clear() { :; }
docs_only() { return 1; }; copy_on() { :; }; story_busy() { [ -e "$FLAGS/story_on" ]; }
box_busy() { [ -e "$FLAGS/box_on" ]; }
push_copy() { mkdir -p "$PUSH_COPY"; }
suite() { echo "suite in $(basename "$PWD")" >> "$FLAGS/suites"; }   # its output goes to a log
git() { case " $* " in
    *" rev-parse "*) echo 0123456789abcdef ;;
    *" log "*) : ;;
    *" push "*) say push ;;
    *) : ;;
  esac; }
"""


class ThePush(unittest.TestCase):
    """maybe_push with a check, driven by a stand-in check that answers from a file."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness34-"))
        (self.root / "repo").mkdir()
        # each call takes the next line of `answers`: "<exit> <line>", and notes where and with what it ran
        script(self.root / "check", '#!/usr/bin/env bash\ncd_name=$(basename "$PWD")\n'
               f'echo "$cd_name $*" >> {self.root}/asked\nread -r rc line < <(head -n 1 {self.root}/answers)\n'
               f'sed -i 1d {self.root}/answers\necho "$line"\nexit "$rc"\n')

    def push(self, *answers: tuple[int, str], times: int = 1) -> list[str]:
        (self.root / "answers").write_text("".join(f"{rc} {line}\n" for rc, line in answers))
        (self.root / "asked").write_text("")
        (self.root / "suites").write_text("")
        text = STAND_INS + "\n".join(function(n) for n in ("shadow", "in_window", "said_once", "docs_wait", "mark_next", "maybe_push"))
        text += "\n" + "\n".join('maybe_push; say "rc $?"' for _ in range(times)) + "\n"
        return bash(text, self.root).splitlines()

    def suites(self) -> list[str]:
        return (self.root / "suites").read_text().splitlines()

    def asked(self) -> list[str]:
        return (self.root / "asked").read_text().splitlines()

    def test_asked_before_the_suite_and_again_in_the_copy_before_the_push(self):
        got = self.push((0, OPEN), (0, OPEN), (0, OPEN))
        self.assertEqual(self.asked(), ["copy first --for 45", "copy first --for 45 --live", "copy first --live"])
        self.assertEqual((self.suites(), [g for g in got if not g.startswith("log:")]), (["suite in copy"], ["push", "rc 0"]))
        self.assertEqual((self.root / "pushed_in").read_text().strip(), OPEN)

    def test_closed_before_the_suite_runs_nothing_and_is_tried_again(self):
        line = "push window: closed, morning_brief is due at 08:45; opens later"
        got = self.push((1, line), (1, line))
        self.assertEqual((self.suites(), [g for g in got if not g.startswith("log:")]), ([], ["rc 6"]))
        self.assertIn("morning_brief is due at 08:45", got[0])

    def test_a_check_that_fails_is_closed(self):
        got = self.push((2, "cannot read the arguments"), (2, "cannot read the arguments"))
        self.assertEqual(got[-1], "rc 6")
        self.assertEqual(self.suites(), [])
        os.unlink(self.root / "check")                                   # not there at all
        self.assertEqual(self.push()[-1], "rc 6")

    def test_a_job_that_runs_after_the_suite_holds_the_push(self):
        got = self.push((0, OPEN), (0, OPEN), (1, "push window: closed, a job runs now: weekly_review"))
        self.assertEqual((self.suites(), [g for g in got if not g.startswith("log:")]), (["suite in copy"], ["rc 6"]))
        self.assertIn("a job runs now: weekly_review", "\n".join(got))
        self.assertFalse((self.root / "pushed_in").exists())

    def test_a_closed_window_is_said_once_however_often_it_is_asked(self):
        line = "push window: closed, morning_brief is due at 08:45; opens later"
        got = self.push(*[(1, line)] * 6, times=3)
        self.assertEqual((got.count("rc 6"), sum("morning_brief" in g for g in got)), (3, 1))

    def test_a_guarded_run_on_the_box_holds_the_push_before_the_app_is_asked(self):
        (self.root / "box_on").touch()
        got = self.push((0, OPEN), (0, OPEN), times=2)
        # only the timetable, for the mark (HARNESS-38): the app (--live) is not asked
        self.assertEqual((got.count("rc 6"), self.asked(), self.suites()), (2, ["repo first --for 45"] * 2, []))
        self.assertEqual(sum("holds the box" in g for g in got), 1)

    def test_any_guarded_run_marks_the_push_next_in_line(self):               # HARNESS-38
        (self.root / "box_on").touch()
        self.assertEqual(self.push((1, "push window: closed"))[-1], "rc 6")
        self.assertFalse((self.root / "push_held").exists())             # it could not have gone
        self.assertEqual(self.push((0, OPEN))[-1], "rc 6")
        self.assertTrue((self.root / "push_held").exists())
        self.assertEqual(self.suites(), [])

    def test_a_push_the_guard_refuses_after_all_is_next_in_line_too(self):    # HARNESS-38
        text = STAND_INS + "\n".join(function(n) for n in ("shadow", "in_window", "said_once", "docs_wait", "mark_next",
                                                             "maybe_push"))
        (self.root / "answers").write_text(f"0 {OPEN}\n" * 3)
        got = bash(f'{text}\nsuite() {{ return 6; }}\nmaybe_push; say "rc $?"\n', self.root).splitlines()
        self.assertEqual(got[-1], "rc 6", got)
        self.assertTrue((self.root / "push_held").exists())

    def test_a_mark_is_asked_for_the_suites_minutes(self):                   # HARNESS-38
        text = STAND_INS + "\n".join(function(n) for n in ("in_window", "push_is_next"))
        (self.root / "push_held").touch()
        (self.root / "answers").write_text(f"1 closed, under 45 minutes\n0 {OPEN}\n")
        got = bash(f'{text}\nSES=x NEXT_MAX_S=60; tmux() {{ :; }}; pusher_running() {{ return 1; }}\npush_is_next; say "rc $?"; push_is_next; say "rc $?"\n',
                   self.root).splitlines()
        self.assertEqual(got, ["rc 1", "rc 0"])
        self.assertEqual(self.asked(), ["repo first --for 45"] * 2)

    def test_a_storys_suite_holds_the_push_and_marks_it_only_if_it_could_have_gone(self):
        (self.root / "story_on").touch()
        self.assertEqual(self.push((1, "push window: closed"))[-1], "rc 6")
        self.assertFalse((self.root / "push_held").exists())
        self.assertEqual(self.asked(), ["repo first --for 45"])          # open for the suite's minutes
        (self.root / "pushed_in").write_text(OPEN + "\n")
        self.assertEqual(self.push((0, OPEN))[-1], "rc 6")
        self.assertFalse((self.root / "push_held").exists())             # this window has had its push
        self.assertEqual(self.push((0, NEXT))[-1], "rc 6")
        self.assertTrue((self.root / "push_held").exists())
        self.assertEqual(self.suites(), [])

    def test_a_failed_fetch_or_copy_is_tried_again_not_the_end_of_the_waiting(self):
        text = STAND_INS + "\n".join(function(n) for n in ("shadow", "in_window", "said_once", "docs_wait", "mark_next", "maybe_push"))
        for stub in ('git() { case " $* " in *" fetch "*) return 1 ;; esac; }',
                     "push_copy() { echo no room; return 1; }"):
            got = bash(f'{text}\n{stub}\nmaybe_push; say "rc $?"; maybe_push; say "rc $?"\n', self.root).splitlines()
            self.assertEqual(got.count("rc 6"), 2, got)
        self.assertEqual(sum("could not be made" in g for g in got), 1)

    def test_the_check_is_given_no_terminal(self):
        script(self.root / "check", f'#!/usr/bin/env bash\ncat | wc -c > {self.root}/typed\necho closed\nexit 1\n')
        text = STAND_INS + function("in_window") + '\nprintf "yes\\n" | { in_window --live; }; say "rc $?"\n'
        self.assertEqual(bash(text, self.root).splitlines()[-1], "rc 1")
        self.assertEqual((self.root / "typed").read_text().strip(), "0")

    def test_a_window_has_one_push_and_the_next_window_has_its_own(self):
        got = self.push(*[(0, OPEN)] * 5, times=3)
        self.assertEqual(got.count("push"), 1)
        self.assertEqual(self.suites(), ["suite in copy"])
        self.assertEqual(sum("has had its push" in g for g in got), 1)   # said once, not every round
        self.assertEqual(self.asked()[3:], ["copy first --for 45"] * 2)  # the running app is left alone
        got = self.push((0, NEXT), (0, NEXT), (0, NEXT))
        self.assertEqual(got.count("push"), 1)


class TheDocuments(unittest.TestCase):
    def waits(self, minute: int, check: bool, age_h: int = 1) -> bool:
        root = Path(tempfile.mkdtemp(prefix="harness34-"))
        text = f"""set -u
CFG_ZONE=UTC CFG_DOCS_LATE=240 REPO=. DOCS_STALE=$((20 * 3600))
CFG_PUSH_CHECK=({'x' if check else ''})
date() {{ case "$*" in +%H) printf '%02d\\n' {minute // 60} ;; +%M) printf '%02d\\n' {minute % 60} ;; +%s) echo 1000000 ;; esac; }}
docs_only() {{ :; }}
git() {{ echo $((1000000 - {age_h} * 3600)); }}
{function("docs_wait")}
docs_wait x && echo waits || echo goes
"""
        return bash(text, root).strip() == "waits"

    def test_with_a_check_documents_go_alone_only_in_the_four_hours_from_their_time(self):
        for minute, waits in ((0, True), (239, True), (240, False), (479, False), (480, True), (1430, True)):
            self.assertEqual(self.waits(minute, True), waits, minute)

    def test_without_a_check_as_before(self):
        self.assertTrue(self.waits(239, False))
        self.assertFalse(self.waits(480, False))

    def test_a_day_old_document_goes_in_any_window(self):
        self.assertFalse(self.waits(600, True, age_h=21))


class NothingBesideAGuardedRun(unittest.TestCase):
    """A daytime window can fall inside another session's suite; the proof runs tests, so nothing starts."""

    def gate(self, held: bool) -> subprocess.CompletedProcess:
        root = Path(tempfile.mkdtemp(prefix="harness34-"))
        ap, home, work = root / "ap", root / "home", root / "work"
        for folder in (ap, home / ".cache", work):
            folder.mkdir(parents=True)
        (ap / "prepush-suite.sh").write_text((SOURCE / "prepush-suite.sh").read_text())
        script(ap / "autopilot.sh", "#!/bin/sh\nexit 0\n")
        lock = home / ".cache" / "stockagent-guarded-suite.lock"
        with open(lock, "w") as handle:
            if held:
                fcntl.flock(handle, fcntl.LOCK_EX)
            return subprocess.run(["bash", str(ap / "prepush-suite.sh")], cwd=work, capture_output=True, text=True,
                                  timeout=60, env={"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(home),
                                                   "GIT_CEILING_DIRECTORIES": str(root)})

    def test_a_held_lock_means_nothing_ran(self):
        done = self.gate(held=True)
        self.assertEqual(done.returncode, 6, done.stderr)
        self.assertNotIn("no commit", done.stderr)

    def test_a_free_lock_goes_on(self):
        done = self.gate(held=False)
        self.assertEqual(done.returncode, 1)                             # on to the next step: no commit here
        self.assertIn("no commit", done.stderr)


if __name__ == "__main__":
    unittest.main()
