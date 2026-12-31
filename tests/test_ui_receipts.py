"""The Proof page's data (SCR-7): ui/receipts.py on an invented plan, log and two invented git repositories."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import unittest
from datetime import datetime, timezone
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import receipts  # noqa: E402
import server  # noqa: E402
from test_ui_night import Base  # noqa: E402
from test_ui_plan import state, task  # noqa: E402

NOW = datetime(2027, 3, 20, tzinfo=timezone.utc)
ME = {"GIT_AUTHOR_NAME": "x", "GIT_AUTHOR_EMAIL": "x@invalid", "GIT_COMMITTER_NAME": "x", "GIT_COMMITTER_EMAIL": "x@invalid",
      "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}


class Repo:
    """A small git repository whose origin/main moves only when it is told to."""
    def __init__(self, path: Path):
        self.path = path
        path.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")

    def git(self, *args, at="2027-03-10T10:00:00Z"):
        env = {**os.environ, **ME, "GIT_AUTHOR_DATE": at, "GIT_COMMITTER_DATE": at}
        run = subprocess.run(["git", "-C", str(self.path), *args], capture_output=True, text=True, env=env)
        if run.returncode:
            raise AssertionError(run.stderr)
        return run.stdout.strip()

    def commit(self, subject, *files, at="2027-03-10T10:00:00Z"):
        for name in files:
            (self.path / name).parent.mkdir(parents=True, exist_ok=True)
            with open(self.path / name, "a") as f:
                f.write(subject + "\n")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", subject, at=at)
        return self.git("rev-parse", "HEAD")

    def push(self, at, sha="main", how="update by push"):
        self.git("update-ref", "--create-reflog", "-m", how, "refs/remotes/origin/main", sha, at=at)


class Proven(Base):
    """A product and a harness, side by side as on the box."""
    def setUp(self):
        super().setUp()
        here = Path(self.tmp.name)
        self.product, self.harness = Repo(here / "product"), Repo(here / "harness")
        self.plan = self.product.path / "docs" / "STATE.json"
        self.plan.parent.mkdir()
        (self.harness.path / "logs").mkdir()
        self.path = self.path.rename(self.harness.path / "logs" / "harness.db")
        (self.harness.path / ".gitignore").write_text("logs\nruns\n")
        self.harness.commit("start")
        self.plan_is(task("WEB-41", "done"))
        self.product.commit("start", "README.md")
        self.product.push("2027-03-01T00:00:00Z")

    def plan_is(self, *tasks, **top):
        self.plan.write_text(json.dumps(state(*tasks, **top)))

    def write(self, name, text):
        (self.product.path / name).parent.mkdir(parents=True, exist_ok=True)
        (self.product.path / name).write_text(text)
        return name

    def proof(self, ident, *shas, why="fails without the change (1 failed in 1.0s), passes with it (12 passed in 2.0s)"):
        folder = self.harness.path / "runs" / "proofs"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{ident}-{len(list(folder.iterdir()))}.json").write_text(json.dumps(
            {"fix": ident, "commits": [s[:9] for s in shas], "tests": ["tests/test_menu.py"], "ok": True, "why": why}))

    def suite(self, sha, start="2027-03-10T18:41:00Z", end="2027-03-10T19:06:00Z", said="pushed 3 commit(s) to main"):
        self.event(start, f"push: full suite on {sha[:7]} before pushing 3 commit(s), in the clean copy")
        self.event(end, said)

    def all(self):
        receipts._kept.clear()                  # the invented log changes without a new reading of the collector's
        return {r["id"]: r for r in receipts.receipts_data(self.path, self.plan, now=NOW)["receipts"]}

    def one(self, ident="WEB-41"):
        return self.all()[ident]

    def says(self, check, ident="WEB-41"):
        got = self.one(ident)["checks"][check]
        return got["state"], got["level"]


class Commits(unittest.TestCase):
    def named(self, subject):
        return sorted(receipts.named_in(subject))

    def test_the_task_that_leads_a_subject_or_stands_in_brackets_owns_the_commit(self):
        for subject, ids in (("WEB-41: a blue menu", ["WEB-41"]), ("fix: WEB-41 a blue menu", ["WEB-41"]), ("feat(menu)!: WEB-41, blue", ["WEB-41"]),
                             ("wip: WEB-41 step 2", ["WEB-41"]), ("WIP WEB-41: half", ["WEB-41"]), ("Records: WEB-41 is built", ["WEB-41"]),
                             ("feat: a blue menu (WEB-41)", ["WEB-41"]), ("feat: blue (WEB-41) and a grey foot (API-9)", ["API-9", "WEB-41"]),
                             ("feat: buy less (WEB-41 step 2, option A)", ["WEB-41"]), ("fix: two (WEB-41, API-9)", ["API-9", "WEB-41"])):
            self.assertEqual(self.named(subject), ids, subject)

    def test_a_task_that_is_only_mentioned_does_not(self):
        for subject in ("WEB-1: blue, as WEB-41 asked", "docs: the plan; WEB-41 is next", "WEB-1 done (found WEB-41)", "docs: WEB-1 accepted; two dates moved (WEB-41, API-9)", "a blue menu"):
            self.assertNotIn("WEB-41", self.named(subject), subject)

    def test_a_watch_is_not_its_task(self):
        self.assertEqual(self.named("docs: WEB-41-W1 read"), ["WEB-41-W1"])

    def test_what_a_file_is(self):
        for name, kind in (("core/menu.py", "code"), ("config.yaml", "code"), ("tests/unit/test_menu.py", "test"), ("docs/menu.html", "doc"),
                           ("AGENTS.md", "doc"), ("ui/web/menu.js", "code"), ("tools/architecture_map/page.js", "doc"), ("config/milestones.yaml", "doc")):
            self.assertEqual(receipts.kind_of(name), kind, name)


class Verdict(unittest.TestCase):
    def test_the_verdict_is_read_where_the_reviewer_writes_it(self):
        for text in ("# WEB-41\n\n**Verdict: accepted.** Merged.", "**Verdict: `accepted`** for this input", "**Verdict:** **accepted**. One low", "| Verdict | **ACCEPTED** |",
                     "# WEB-41 — fresh review: **accepted**\n\nText", "## Verdict\n\n**ACCEPTED.** No finding"):
            self.assertEqual(receipts.verdict_of(text)["state"], "accepted", text)
        for text in ("**Verdict: CHANGES REQUESTED** for x", "Verdict: `changes_requested`", "**Verdict: not accepted**", "Verdict: rejected"):
            self.assertEqual(receipts.verdict_of(text)["state"], "back", text)

    def test_a_word_somewhere_else_is_no_verdict(self):
        for text in ("The risk was accepted by the owner.", "The model's verdict reads the same signals. It was accepted.", ""):
            self.assertIsNone(receipts.verdict_of(text)["state"], text)

    def test_one_file_that_holds_two_reviews_is_accepted_and_was_sent_back_first(self):
        """The newest review stands first in some files and last in others."""
        a, b = "**Verdict: ACCEPTED.** All is fixed.\nWell done.", "**Verdict: CHANGES REQUESTED** for x."
        for text in (f"{a}\n\n{b}", f"{b}\n\n{a}"):
            got = receipts.verdict_of(text)
            self.assertEqual((got["state"], got["before"], got["words"]), ("accepted", True, "Verdict: ACCEPTED. All is fixed. Well done."))


class Tests(Proven):
    def test_no_code_changed_needs_no_test(self):
        self.product.commit("WEB-41: the guide", "docs/guide.md")
        self.assertEqual(self.says("tests"), ("nocode", "na"))
        self.product.commit("WEB-41: one test more", "tests/test_menu.py")
        self.assertEqual(self.says("tests"), ("only", "na"))
        self.assertFalse(self.one()["checks"]["tests"]["out"])
        self.product.push("2027-03-10T19:06:00Z")
        self.assertEqual(self.says("tests"), ("said", "thin"))                       # out, and no run of them is on record
        self.suite(self.product.commit("WEB-41: and another", "tests/test_foot.py"))
        self.product.push("2027-03-10T19:30:00Z")
        self.assertEqual(self.says("tests"), ("said", "thin"))                       # the first went out without one

    def test_code_without_any_test_is_a_gap(self):
        self.product.commit("WEB-41: blue", "core/menu.py")
        self.assertEqual(self.says("tests"), ("missing", "gap"))
        self.product.commit("Records: WEB-41 is built; API-9 next", "tests/test_other.py")      # any commit of the task will do
        self.assertNotEqual(self.says("tests")[0], "missing")

    def test_a_kept_proof_of_every_commit_with_code(self):
        a = self.product.commit("WEB-41: blue", "core/menu.py", "tests/test_menu.py")
        self.product.commit("Records: WEB-41 is built", "docs/STATE.md")
        self.proof("WEB-41", a)
        self.assertEqual(self.says("tests"), ("proven", "good"))
        b = self.product.commit("WEB-41: bluer", "core/menu.py")
        self.assertEqual(self.says("tests"), ("earlier", "thin"))               # a later change is not in it
        self.proof("WEB-41", b)                                                  # two proofs, each of its part
        self.assertEqual(self.says("tests"), ("proven", "good"))

    def test_a_proof_of_another_task_proves_nothing_here(self):
        a = self.product.commit("WEB-41: blue", "core/menu.py", "tests/test_menu.py")
        self.proof("API-9", a)
        self.assertEqual(self.says("tests"), ("next", "open"))

    def test_the_suite_of_the_push_counts_only_for_what_that_push_carried(self):
        a = self.product.commit("WEB-41: blue", "core/menu.py", "tests/test_menu.py")
        self.suite(a)
        self.assertEqual(self.says("tests")[0], "next")                          # passed, but nothing went out
        self.product.push("2027-03-10T19:06:00Z")
        self.assertEqual(self.says("tests"), ("run", "good"))
        self.product.commit("WEB-41: bluer", "core/menu.py")
        self.product.push("2027-03-10T20:00:00Z")                                # pushed by hand
        self.assertEqual(self.says("tests"), ("said", "thin"))

    def test_a_suite_that_failed_or_ran_out_of_time_is_no_proof(self):
        for i, said in enumerate(("push: suite failed; not pushed (last_suite.log)", "push: the window closed during the suite; next window")):
            a = self.product.commit("WEB-41: blue", "core/menu.py", "tests/test_menu.py")
            self.suite(a, f"2027-03-1{i}T18:41:00Z", f"2027-03-1{i}T19:06:00Z", said)
            self.event(f"2027-03-1{i}T20:00:00Z", "pushed 1 commit(s) to main")          # of another one, by hand
            self.product.push(f"2027-03-1{i}T20:00:00Z")
            self.assertEqual(self.says("tests")[0], "said", said)

    def test_a_line_about_waiting_commits_does_not_end_the_suite(self):
        a = self.product.commit("WEB-41: blue", "core/menu.py", "tests/test_menu.py")
        self.event("2027-03-10T18:50:00Z", "push: 4 commit(s) wait for a job-free window")
        self.suite(a)
        self.product.push("2027-03-10T19:06:00Z")
        self.assertEqual(self.says("tests")[0], "run")

    def test_the_harness_own_code_has_no_suite_on_record(self):
        self.harness.commit("WEB-41: the runner waits", "runner.sh", "tests/test_runner.py")
        self.harness.push("2027-03-10T19:06:00Z")
        self.assertEqual(self.says("tests"), ("said", "thin"))

    def test_no_commit_names_it(self):
        self.assertEqual((self.says("tests"), self.says("push")), (("nothing", "thin"), ("nothing", "thin")))


class Review(Proven):
    def lane(self, lane, status="done", **more):
        self.plan_is(task("WEB-41", status, lane=lane, implementation_receipt="docs/built.md", **more))

    def reviewed(self, text="**Verdict: accepted.**"):
        self.write("docs/review.md", text)
        self.lane("decision path", review_receipt="docs/review.md")

    def test_the_reviewers_own_file_says_it(self):
        self.reviewed()
        self.assertEqual(self.says("review"), ("accepted", "good"))
        self.reviewed("**Verdict: CHANGES REQUESTED**")
        self.assertEqual(self.says("review"), ("back", "gap"))

    def test_a_decision_task_that_is_done_without_a_review_is_a_gap(self):
        self.lane("decision path")
        self.assertEqual(self.says("review"), ("missing", "gap"))
        self.lane("decision path", "review_required")
        self.assertEqual(self.says("review"), ("waits", "open"))

    def test_a_light_task_needs_none(self):
        self.lane("light")
        self.assertEqual(self.says("review"), ("light", "na"))
        self.lane(None, review_lane="rollout: no code, one setting; no fresh-session review (the owner's rule)")
        self.assertEqual(self.says("review"), ("waived", "na"))
        self.lane(None, origin="Housekeeping; fresh-session review waived by the owner (deletions only)")
        self.assertEqual(self.says("review"), ("waived", "na"))

    def test_with_no_lane_and_no_review_nothing_is_claimed(self):
        self.lane(None)
        self.assertEqual(self.says("review"), ("unknown", "thin"))

    def test_a_receipt_that_is_the_builders_own_is_no_review(self):
        self.write("docs/built.md", "**Verdict: accepted.**")
        self.lane("decision path", review_receipt="docs/built.md")
        self.assertEqual(self.says("review"), ("missing", "gap"))

    def test_a_review_in_the_log_counts_when_no_file_says_it(self):
        self.lane("decision path")
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:30:00Z")
        self.summary("p1", "2027-03-10T14:29:00Z", "WEB-41 · fresh review · decision path · changes requested", "WEB-41")
        self.assertEqual(self.says("review"), ("back", "gap"))
        self.phase("p2", "2027-03-10T15:00:00Z", "2027-03-10T15:30:00Z")
        self.summary("p2", "2027-03-10T15:29:00Z", "WEB-41 · fresh review · decision path · accepted", "WEB-41")
        self.assertEqual(self.says("review"), ("accepted", "good"))
        self.assertTrue(self.one()["checks"]["review"]["before"])

    def test_code_that_changed_after_the_review_was_not_reviewed(self):
        self.reviewed()
        self.phase("p2", "2027-03-10T15:00:00Z", "2027-03-10T15:30:00Z")
        self.summary("p2", "2027-03-10T15:29:00Z", "WEB-41 · fresh review · decision path · accepted", "WEB-41")
        self.product.commit("WEB-41: blue", "core/menu.py", "tests/test_menu.py", at="2027-03-10T15:20:00Z")        # by the review itself
        self.product.commit("Records: WEB-41 accepted", "docs/STATE.md", at="2027-03-10T17:00:00Z")
        self.assertEqual(self.says("review")[0], "accepted")
        self.product.commit("WEB-41: bluer", "core/menu.py", at="2027-03-10T17:00:00Z")
        self.assertEqual(self.says("review"), ("changed", "gap"))

    def test_what_was_changed_after_a_review_sent_it_back_is_its_rework(self):
        """The second review is in the reviewer's file, not in the log."""
        self.reviewed("**Verdict: CHANGES REQUESTED**\n\n**Verdict: accepted.**")
        self.phase("p2", "2027-03-10T15:00:00Z", "2027-03-10T15:30:00Z")
        self.summary("p2", "2027-03-10T15:29:00Z", "WEB-41 · fresh review · decision path · changes requested", "WEB-41")
        self.product.commit("WEB-41: bluer", "core/menu.py", "tests/test_menu.py", at="2027-03-10T17:00:00Z")
        self.assertEqual(self.says("review"), ("accepted", "good"))

    def test_a_file_outside_the_repository_is_never_opened(self):
        (Path(self.tmp.name) / "secret.md").write_text("**Verdict: accepted.**")
        for name in ("../secret.md", str(Path(self.tmp.name) / "secret.md")):
            self.lane("decision path", review_receipt=name)
            self.assertEqual(self.says("review")[0], "missing", name)


class Pushed(Proven):
    def test_from_the_branch_to_the_push(self):
        self.product.git("switch", "-q", "-c", "story/WEB-41")
        self.product.commit("WEB-41: blue", "core/menu.py", "tests/test_menu.py")
        self.assertEqual(self.says("push"), ("branch", "open"))
        self.product.git("switch", "-q", "main")
        self.product.git("merge", "-q", "--no-ff", "-m", "Merge story/WEB-41", "story/WEB-41")
        self.assertEqual(self.says("push"), ("waits", "open"))
        self.product.push("2027-03-10T19:06:00Z")
        self.product.commit("Records: WEB-41 is seen live", "docs/STATE.md")
        self.product.push("2027-03-12T19:06:00Z")
        got = self.one()["checks"]["push"]
        self.assertEqual((got["state"], got["level"], got["at"]), ("pushed", "good", "2027-03-10T19:06:00Z"))      # when its code went out

    def test_a_part_that_waits_is_said(self):
        self.product.commit("WEB-41: blue", "core/menu.py", "tests/test_menu.py")
        self.product.push("2027-03-10T19:06:00Z")
        self.product.commit("Records: WEB-41 done", "docs/STATE.md")
        self.assertEqual(self.says("push"), ("pushed", "good"))                  # only its records wait
        self.product.commit("WEB-41: bluer", "core/menu.py")
        self.assertEqual(self.says("push"), ("part", "open"))

    def test_an_old_copy_left_on_a_branch_does_not_wait(self):
        self.product.git("switch", "-q", "-c", "story/WEB-41")
        self.product.commit("WEB-41: blue, first try", "core/menu.py")
        self.product.git("switch", "-q", "main")
        self.product.commit("WEB-41: blue", "core/menu.py", "tests/test_menu.py")
        self.product.push("2027-03-10T19:06:00Z")
        self.assertEqual(self.says("push")[0], "pushed")

    def test_what_was_out_before_the_record_of_pushes_begins_has_no_day(self):
        self.product.commit("WEB-7: old", "core/menu.py", "tests/test_menu.py")
        self.product.git("update-ref", "-d", "refs/remotes/origin/main")
        self.product.push("2027-03-05T00:00:00Z")
        self.plan_is(task("WEB-7", "done"))
        got = self.one("WEB-7")["checks"]["push"]
        self.assertEqual((got["state"], got["at"], got["by"]), ("pushed", None, "2027-03-05T00:00:00Z"))

    def test_a_task_in_both_repositories_needs_both(self):
        self.product.commit("WEB-41: blue", "core/menu.py", "tests/test_menu.py")
        self.product.push("2027-03-10T19:06:00Z")
        self.harness.commit("WEB-41: the runner", "runner.sh")
        self.assertEqual(self.says("push")[0], "part")


    def test_a_pull_or_a_fetch_is_not_the_moment_it_went_out(self):
        self.product.commit("WEB-41: blue", "core/menu.py")
        self.product.push("2027-03-10T10:00:00Z", how="pull origin main: fast-forward")
        push = self.one()["checks"]["push"]
        self.assertEqual((push["state"], push["at"], push["by"]), ("pushed", None, "2027-03-10T10:00:00Z"))
        self.product.commit("WEB-41: bluer", "core/menu.py")
        self.product.push("2027-03-10T19:06:00Z")
        push = self.one()["checks"]["push"]
        self.assertEqual((push["at"], push["by"]), ("2027-03-10T19:06:00Z", None))                    # its last part
        self.product.commit("WEB-41: bluest", "core/menu.py")
        self.product.push("2027-03-11T10:00:00Z", how="fetch origin: fast-forward")
        push = self.one()["checks"]["push"]
        self.plan_is(task("WEB-41", "done", production_verification={"status": "verified", "deployed": "Pushed on 9 Mar."}))
        receipts._kept.clear()
        self.assertEqual(receipts.receipt_data(self.path, self.plan, "WEB-41", NOW)["deployed"], "Pushed on 9 Mar.")
        self.assertEqual((push["at"], push["by"]), (None, "2027-03-11T10:00:00Z"))                    # its last part went out from elsewhere


class Whole(Proven):
    def live(self, status):
        self.plan_is(task("WEB-41", "done", production_verification=status and {"status": status, "evidence": "Seen."}))
        return self.says("live")

    def test_seen_live(self):
        self.assertEqual([self.live(s) for s in ("verified", "passed", "failed", "pending_deployment", "not_started", "not_applicable", "closed", None)],
                         [("seen", "good"), ("seen", "good"), ("failed", "gap"), ("waits", "open"), ("waits", "open"), ("unneeded", "na"), ("closed", "na"), ("unknown", "thin")])

    def test_a_failed_live_check_names_what_was_done_about_it(self):
        failed = {"status": "failed", "evidence": "WEB-41-W1 read: it still jumps, as WEB-7 found. Card WEB-42 and API-9; NOT-1. Low: BACKLOG B-67 (docs)."}
        self.plan_is(task("WEB-41", "done", production_verification=failed), task("WEB-42", "done", production_verification={"status": "verified"}), task("API-9"), task("WEB-7", "done"))
        self.assertEqual([(t["id"], t["done"], t["live"], t["listed"]) for t in self.one()["led_to"]],
                         [("WEB-42", True, "seen", False), ("API-9", False, "unknown", False), ("B-67", False, "unknown", True)])
        self.plan_is(task("WEB-41", "done", production_verification={"status": "failed", "evidence": "The box said 9 Mar (B-7). The word is cut ('the me…', B-8). As in B-9."}))
        self.assertEqual([(t["id"], t["listed"]) for t in self.one()["led_to"]], [("B-7", True), ("B-8", True)])          # a number that ends a bracket says where that went
        self.plan_is(task("WEB-41", "done", production_verification={**failed, "status": "verified"}), task("WEB-42", "done"))
        self.assertEqual(self.one()["led_to"], [])

    def test_a_failed_live_check_whose_card_was_seen_working_is_repaired_as_on_tasks(self):
        failed = {"status": "failed", "evidence": "It still jumps: card WEB-42."}
        for card, state in ((task("WEB-42", "done", production_verification={"status": "verified"}), ("repaired", "good")), (task("WEB-42", "done", production_verification={"status": "pending"}), ("failed", "gap")),
                            (task("WEB-42", production_verification={"status": "verified"}), ("failed", "gap")), (task("WEB-7"), ("failed", "gap"))):
            self.plan_is(task("WEB-41", "done", production_verification=failed), card)
            live = self.one()["checks"]["live"]
            self.assertEqual((live["state"], live["level"]), state)
        self.plan_is(task("WEB-41", "done", production_verification=failed), task("WEB-42", "done", production_verification={"status": "verified"}))
        self.assertEqual([t["id"] for t in self.one()["led_to"]], ["WEB-42"])

    def test_the_worst_check_names_the_receipt(self):
        def says(level):
            return {"level": level}
        self.assertEqual([receipts.stands(True, [says(x) for x in levels]) for levels in (("good", "na", "good", "gap"), ("open", "thin"), ("good", "thin"), ("good", "na"))],
                         ["gap", "open", "thin", "whole"])
        self.assertEqual(receipts.stands(False, [says("gap")]), "doing")

    def test_only_what_is_done_or_in_hand_has_a_receipt(self):
        self.plan_is(task("WEB-1"), task("WEB-2", "blocked"), task("WEB-3", "in_progress"), task("WEB-4", "done"), task("WEB-5", "done", "removed"))
        self.assertEqual({k: v["state"] == "doing" for k, v in self.all().items()}, {"WEB-3": True, "WEB-4": False, "WEB-5": False})

    def test_its_tokens_are_those_of_all_its_sessions_and_helpers(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:30:00Z", session=False)
        self.add("sessions", session_id="s1", kind="phase", run_id="p1", started="2027-03-10T14:00:00Z", input=100, output=5, cost_usd=1)
        self.add("sessions", session_id="s1h", kind="subagent", parent_id="s1", started="2027-03-10T14:10:00Z", input=40, cost_usd=1)
        import sqlite3
        db = sqlite3.connect(self.path)
        db.execute("UPDATE phases SET session_id = 's1'")
        db.commit()
        db.close()
        self.summary("p1", "2027-03-10T14:29:00Z", "WEB-41 · implement · light · done", "WEB-41")
        got = self.one()
        self.assertEqual((got["tokens"], got["sessions"], got["at"]), (145, 1, "2027-03-10T14:30:00Z"))

    def test_no_session_on_record_is_no_figure(self):
        self.product.commit("WEB-41: blue", "core/menu.py", at="2027-03-02T10:00:00Z")
        self.product.commit("Records: WEB-41 seen", "docs/STATE.md", at="2027-03-09T10:00:00Z")
        got = self.one()
        self.assertEqual((got["tokens"], got["sessions"], got["at"]), (None, 0, "2027-03-02T10:00:00Z"))        # finished with its last code

    def test_a_session_that_left_no_figure_is_counted_as_that(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:30:00Z")
        self.summary("p1", "2027-03-10T14:29:00Z", "WEB-41 · implement · light · done", "WEB-41")
        got = self.one()
        self.assertEqual((got["tokens"], got["sessions"], got["missing"]), (None, 1, 1))

    def test_a_session_of_several_tasks_leaves_none_of_them_a_figure(self):
        self.plan_is(task("WEB-9", "done"), task("WEB-10", "done"), task("WEB-11", "done"))
        self.add("sessions", session_id="m", kind="manual", started="2027-03-10T14:00:00Z", ended="2027-03-10T15:00:00Z", input=100, cost_usd=1)
        self.add("qa", session_id="m", n=1, asked_at="2027-03-10T14:00:00Z", asked_by="owner", question="Do the next step of the WEB-9, 10 tasks", answer="Done.")
        self.add("sessions", session_id="own", kind="manual", started="2027-03-11T14:00:00Z", ended="2027-03-11T15:00:00Z", input=7, cost_usd=1)
        self.add("qa", session_id="own", n=1, asked_at="2027-03-11T14:00:00Z", asked_by="owner", question="Do the next step of the WEB-9 research, then stop.", answer="Done.")      # its own part alone would pass for the whole
        self.assertEqual({k: (v["tokens"], v["shared"]) for k, v in self.all().items()}, {"WEB-9": (None, True), "WEB-10": (None, True), "WEB-11": (None, False)})


    def test_what_an_unfinished_task_has_covers_only_what_is_committed(self):
        sha = self.product.commit("WEB-41: blue", "core/menu.py", "tests/test_menu.py")
        self.proof("WEB-41", sha)
        self.plan_is(task("WEB-41", "in_progress"))
        tests = self.one()["checks"]["tests"]
        self.assertEqual((tests["state"], tests["level"], tests["so_far"]), ("proven", "open", True))
        self.plan_is(task("WEB-41", "done"))
        tests = self.one()["checks"]["tests"]
        self.assertEqual((tests["level"], tests["so_far"]), ("good", False))


class Made(Proven):
    """What was done, in the words of a session: a title says only what was wanted."""
    def wrote(self, ident, title, *items):
        n = ident.replace("p", "")
        self.phase(ident, f"2027-03-0{n}T14:00:00Z", f"2027-03-0{n}T14:30:00Z")
        self.add("summaries", id=ident, ts=f"2027-03-0{n}T14:29:00Z", title=title, story="WEB-41", run_id=ident, body="**What I did**\n" + "".join(f"- {i}\n" for i in items) + "**Needs you**\n- Nothing.\n")

    def made(self):
        self.plan_is(task("WEB-41", "done"))
        receipts._kept.clear()
        return receipts.receipt_data(self.path, self.plan, "WEB-41", NOW)["made"]

    def test_nothing_is_on_record(self):
        self.assertIsNone(self.made())

    def test_the_newest_session_that_made_something(self):
        self.wrote("p1", "WEB-41 · design · light · in progress", "Wrote the design.")
        self.wrote("p2", "WEB-41 · implement · light · done", "Box check: clear.", "Built WEB-41: the menu is blue.")
        self.wrote("p3", "WEB-41 · chat · done", "Checked the note before it was sent.")
        got = self.made()
        self.assertEqual((got["session"], got["by"], got["items"]), ("p2", "build", ["Built WEB-41: the menu is blue.", "Box check: clear."]))
        self.assertTrue(got["whole"])

    def test_with_none_of_them_it_is_the_newest(self):
        self.wrote("p1", "WEB-41 · implement · light · in progress", "Looked at it.")
        self.wrote("p2", "WEB-41 · implement · light · done", "Read every place that opens a menu: nothing to fix.")
        self.assertEqual(self.made()["items"], ["Read every place that opens a menu: nothing to fix."])

    def test_a_review_that_says_what_it_does_says_it_best(self):
        self.wrote("p1", "WEB-41 · implement · decision path · review required", "Built the blue menu.")
        self.wrote("p2", "WEB-41 · fresh review · decision path · accepted", "Reviewed it and accepted it.", "What it does: the menu is blue.", "What stays: the foot.")
        got = self.made()
        self.assertEqual((got["by"], got["items"]), ("review", ["What it does: the menu is blue.", "What stays: the foot.", "Reviewed it and accepted it."]))

    def test_a_review_that_only_checked_does_not_stand_for_the_work(self):
        self.wrote("p1", "WEB-41 · implement · decision path · review required", "Built the blue menu.")
        self.wrote("p2", "WEB-41 · fresh review · decision path · accepted", "Reviewed it and accepted it.")
        self.assertEqual(self.made()["by"], "build")

    def test_when_no_session_sums_it_up_it_is_only_what_the_last_one_did(self):
        self.wrote("p1", "WEB-41 · implement · light · in progress", "Built step A of WEB-41: the frame.")
        self.wrote("p2", "WEB-41 · implement · light · done", "The suite found a fault of this machine's own.", "Built the page of the map.")
        got = self.made()
        self.assertEqual((got["session"], got["whole"], got["of"]), ("p2", False, 2))

    def test_a_line_that_shares_the_words_of_its_title_is_about_it(self):
        self.wrote("p1", "WEB-41 · implement · light · in progress", "Read the card.")
        self.wrote("p2", "WEB-41 · implement · light · review required", "Fixed the side menu that jumps on phones.")
        self.wrote("p3", "WEB-41 · implement · light · done", "Read it once more.")
        self.plan_is(task("WEB-41", "done", title="The side menu jumps on small phones"))
        receipts._kept.clear()
        got = receipts.receipt_data(self.path, self.plan, "WEB-41", NOW)["made"]
        self.assertEqual((got["session"], got["whole"]), ("p2", True))

    def test_a_part_of_it_is_not_the_whole(self):
        self.wrote("p1", "WEB-41 · implement · light · in progress (handed over)", "Built the side menu that jumps on phones: its frame.")
        self.wrote("p2", "WEB-41 · implement · light · done", "Fixed M1 on story/WEB-41: a wrong shade.", "Read it once more.")
        self.plan_is(task("WEB-41", "done", title="The side menu jumps on small phones"))
        receipts._kept.clear()
        got = receipts.receipt_data(self.path, self.plan, "WEB-41", NOW)["made"]
        self.assertEqual((got["session"], got["whole"], got["items"][0]), ("p2", False, "Fixed M1 on story/WEB-41: a wrong shade."))

    def test_the_work_of_another_task_is_left_out(self):
        self.wrote("p1", "WEB-41 · implement · light · done", "Built API-9 (the wrong codes).", "The menu is blue.", "Its shade is that of API-9.")
        self.assertEqual(self.made()["items"], ["The menu is blue.", "Its shade is that of API-9."])

    def test_what_begins_with_the_task_comes_before_other_work(self):
        self.wrote("p1", "WEB-41 · gate 1 · light · done", "Applied the new order: API-9 now comes ahead of WEB-41.", "WEB-41, first step: measured it. The saving is too small, so nothing is built.")
        self.assertTrue(self.made()["items"][0].startswith("WEB-41, first step"))


class One(Proven):
    def test_one_receipt_holds_the_evidence_itself(self):
        self.write("docs/card.md", "# WEB-41\n\n## Why\n\nIt jumps.\n\n## Acceptance criteria\n\n- The menu is `blue`.\n- It never\n  jumps.\n\n## Later\n\n- No.\n")
        self.write("docs/review.md", "**Verdict: accepted.** See [the card](card.md).\n\nMore.")
        self.plan_is(task("WEB-41", "done", lane="decision path", story="docs/card.md", origin="The owner: 'it jumps'.", review_receipt="docs/review.md",
                          production_verification={"status": "verified", "evidence": "It is blue."}, owner_decisions=["Blue, not red."]))
        self.product.commit("the card and the plan")
        a = self.product.commit("WEB-41: blue", "core/menu.py", "tests/test_menu.py", "docs/guide.md")
        self.proof("WEB-41", a)
        self.suite(a)
        self.product.push("2027-03-10T19:06:00Z")
        self.phase("p1", "2027-03-10T09:00:00Z", "2027-03-10T09:30:00Z")
        self.add("summaries", id="x", ts="2027-03-10T09:29:00Z", title="WEB-41 · implement · decision path · review required", story="WEB-41", run_id="p1",
                 body="**What I did**\n- Blue.\n**Tests**\n- 12 passed.\n**Needs you**\n- Nothing.\n")
        got = receipts.receipt_data(self.path, self.plan, "WEB-41", NOW)
        self.assertEqual((got["state"], got["origin"], got["criteria"], got["decided"]), ("whole", "The owner: 'it jumps'.", ["The menu is blue.", "It never jumps."], ["Blue, not red."]))
        self.assertEqual(got["proofs"], [{"said": "12 passed", "tests": ["tests/test_menu.py"]}])
        self.assertEqual((got["checks"]["tests"]["suite"], got["checks"]["tests"]["files"]), (True, 1))
        self.assertEqual(got["told"], {"at": "2027-03-10T09:29:00Z", "session": "p1", "items": ["12 passed."]})
        self.assertEqual((got["verdict"], got["live_said"]), ("Verdict: accepted. See the card.", "It is blue."))
        self.assertEqual([(c["id"], c["subject"], c["where"], c["at"], c["files"]) for c in got["commits"]],
                         [(a[:8], "WEB-41: blue", "pushed", "2027-03-10T10:00:00Z", {"code": 1, "test": 1, "doc": 1})])
        self.assertEqual([(s["id"], s["work"], s["result"]) for s in got["runs"]], [("p1", "build", "done")])

    def test_a_task_that_is_not_there(self):
        with self.assertRaises(receipts.NotFound):
            receipts.receipt_data(self.path, self.plan, "WEB-9")

    def test_one_that_is_not_in_hand_is_given_only_when_asked_for_and_says_whether_it_was_begun(self):
        self.plan_is(task("WEB-41", "blocked"), task("WEB-42"))
        self.product.commit("WEB-41: blue", "core/menu.py")
        self.product.commit("WEB-42: planned", "docs/note.md")
        with self.assertRaises(receipts.NotFound):
            receipts.receipt_data(self.path, self.plan, "WEB-41", NOW)
        got = {i: receipts.receipt_data(self.path, self.plan, i, NOW, waits=True) for i in ("WEB-41", "WEB-42")}
        self.assertEqual([(g["begun"], g["state"]) for g in got.values()], [(True, "doing"), (False, "doing")])
        self.assertEqual(receipts.receipts_data(self.path, self.plan, None, NOW)["receipts"], [])          # the page Proof has none of them
        with self.assertRaises(receipts.NotFound):
            receipts.receipt_data(self.path, self.plan, "WEB-9", NOW, waits=True)

    def test_without_a_repository_nothing_is_known_and_nothing_breaks(self):
        alone = Path(self.tmp.name) / "alone" / "STATE.json"
        alone.parent.mkdir()
        alone.write_text(json.dumps(state(task("WEB-41", "done", review_receipt="docs/review.md"))))
        got = receipts.receipts_data(self.path, alone)["receipts"][0]
        self.assertEqual((got["checks"]["push"]["state"], got["checks"]["review"]["state"]), ("nothing", "unknown"))


class Served(Proven):
    def test_the_server_answers_and_says_when_nothing_is_new(self):
        httpd = server.make_server(0, db=self.path, plan_file=self.plan)
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        def get(path):
            conn = HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=20)
            conn.request("GET", path)
            reply = conn.getresponse()
            return reply.status, json.loads(reply.read())

        status, first = get("/receipts.json")
        self.assertEqual((status, [r["id"] for r in first["receipts"]]), (200, ["WEB-41"]))
        self.assertTrue(get("/receipts.json?seen=" + first["seen"])[1]["same"])
        self.product.commit("WEB-41: blue", "core/menu.py")                       # a commit is news
        again = get("/receipts.json?seen=" + first["seen"])[1]
        self.assertEqual(again["receipts"][0]["checks"]["tests"]["state"], "missing")
        self.assertEqual(get("/receipt.json?id=WEB-41")[1]["id"], "WEB-41")
        none = (404, {"error": "This task has no receipt: it is not in the planning file, or not begun."})
        self.assertEqual(get("/receipt.json?id=NOT-1"), none)
        self.plan_is(task("WEB-41", "done"), task("WEB-42"))
        self.assertEqual(get("/receipt.json?id=WEB-42"), none)
        self.assertFalse(get("/receipt.json?waits=1&id=WEB-42")[1]["begun"])                # a task's own screen asks for any

    def test_it_changes_nothing_in_a_repository(self):
        self.product.commit("WEB-41: blue", "core/menu.py")

        def files():
            return {str(p): p.stat().st_mtime_ns for p in self.product.path.rglob("*") if p.is_file()}
        before = files()
        receipts.receipts_data(self.path, self.plan)
        receipts.receipt_data(self.path, self.plan, "WEB-41", NOW)
        self.assertEqual(files(), before)


if __name__ == "__main__":
    unittest.main()
