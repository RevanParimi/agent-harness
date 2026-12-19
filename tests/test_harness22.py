"""HARNESS-22: the check on Sonnet's code is the `checker` agent HARNESS-20 measured, started from the packet.
The stories of record: StockAgent docs/planning/PI-2026-09/stories/HARNESS-22.md and evidence/HARNESS-20.md."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_box_events import SOURCE, Sandbox

sys.path.insert(0, str(SOURCE))
import check_bench as cb

KEEP_ARGS = 'printf "%s\\0" "$@" > "$SCEN/args$n"; finish NOTHING_LEFT'


def bullet() -> str:
    """The protocol's rule for the check, on one line."""
    text = (SOURCE / "protocol.md").read_text()
    start = text.index("- **Sonnet builds, Opus checks**")
    return " ".join(text[start:text.index("\n- **", start + 10)].split())


class Definition(unittest.TestCase):
    def test_the_checker_is_the_one_the_bench_measured_at_its_model_and_effort(self):
        agents = json.loads((SOURCE / "agents.json").read_text())
        self.assertEqual(list(agents), ["checker"])
        checker = dict(agents["checker"])
        self.assertEqual((checker.pop("model"), checker.pop("effort")), ("opus", "xhigh"))
        self.assertEqual(checker, cb.CHECKER["checker"], "description, tools and prompt as measured")
        self.assertIn('subagent_type "checker", model "opus", effort "xhigh"', " ".join(cb.ASK_K.split()))


class Rule(unittest.TestCase):
    def test_the_phase_is_told_to_start_the_checker_from_the_packet(self):
        rule = bullet()
        for words in ('subagent_type "checker", model "opus", effort "xhigh"', "bench_packet.py",
                      'use "general-purpose"', "cannot be built", "BASE CARD OUT --keep-html", "git add -N",
                      "/home/coder/project/StockAgent/docs/planning/PI-2026-09/stories/<ID>.md",
                      "one packet for each repository", "git reset -q -- <files>"):
            self.assertIn(words, rule)

    def test_the_check_still_covers_everything_it_covered(self):
        rule = bullet()
        for words in ("correctness, edge cases", "tests that check the behaviour rather than mirror the code",
                      "AGENTS.md's boundaries", "Fix what it finds, or record why not",
                      "Name the check and its findings in the receipt and the summary",
                      "accepted without a fresh-session review", "before committing"):
            self.assertIn(words, rule)
        whole = " ".join((SOURCE / "protocol.md").read_text().split())
        self.assertIn("keep it under 100 threads and processes", whole)
        self.assertIn("Put this rule in every reviewer's brief", whole)


class Packet(unittest.TestCase):
    """The packet as a phase builds it (--keep-html). Without the flag it stays the one the bench measures."""
    HAND, BUILT = "src/frontend/prototypes/index.html", "docs/architecture-map/atlas.html"

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness22-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.repo, self.card, self.out = self.root / "repo", self.root / "card.md", self.root / "packet.md"
        self.card.write_text("card")
        self.repo.mkdir()
        self.git("init", "-q")
        for name in (self.HAND, self.BUILT, "docs/architecture-map/DESIGN.md"):
            self.put(name, "<p>before</p>\n")
        self.git("add", "-A")
        self.git("commit", "-qm", "seed")
        for name in (self.HAND, self.BUILT, "docs/architecture-map/DESIGN.md"):
            self.put(name, f"<p>after {name}</p>\n")

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                       cwd=self.repo, check=True, capture_output=True)

    def put(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def packet(self, *flags) -> str:
        subprocess.run([sys.executable, str(SOURCE / "bench_packet.py"), "HEAD", str(self.card), str(self.out),
                        *flags], cwd=self.repo, check=True, capture_output=True, timeout=120)
        return self.out.read_text()

    def test_a_phases_packet_holds_hand_written_html_and_leaves_out_only_built_files(self):
        text = self.packet("--keep-html")
        self.assertIn(f"+<p>after {self.HAND}</p>", text)
        self.assertIn("+<p>after docs/architecture-map/DESIGN.md</p>", text)
        self.assertNotIn(f"+<p>after {self.BUILT}</p>", text)

    def test_the_benchs_packet_is_unchanged(self):
        self.assertNotIn("<p>after", self.packet())


class Runner(Sandbox):
    def args_of_the_first_phase(self) -> list[str]:
        self.make_repo()
        self.quiet_log()
        self.scenario("phase1.sh", KEEP_ARGS)
        self.run_autopilot(max_phases=1)
        return (self.scen / "args1").read_text().split("\0")[:-1]

    def test_a_phase_is_started_with_the_checker_agent(self):
        shutil.copy2(SOURCE / "agents.json", self.ap / "agents.json")
        args = self.args_of_the_first_phase()
        self.assertEqual(args.count("--agents"), 1, args)
        given = json.loads(args[args.index("--agents") + 1])
        self.assertEqual(given, json.loads((SOURCE / "agents.json").read_text()))
        self.assertEqual(args[-1], "continue")

    def test_a_file_claude_would_refuse_is_logged_and_the_phase_still_starts(self):
        # each is valid JSON that claude 2.1.353 stops on (exit 1), seen by the check of this change
        good = json.loads((SOURCE / "agents.json").read_text())["checker"]
        refused = [{"checker": "x"}, {"checker": {**good, "effort": "xhig"}}, {"checker": {**good, "tools": "Bash"}},
                   {"checker": {**good, "tools": [1]}}, {"checker": good, "other": "x"}]
        self.make_repo()
        self.quiet_log()
        for n, agents in enumerate(refused, 1):
            with self.subTest(agents=str(agents)[-60:]):
                (self.ap / "agents.json").write_text(json.dumps(agents))
                self.scenario(f"phase{n}.sh", KEEP_ARGS)
                self.run_autopilot(max_phases=1)
                args = (self.scen / f"args{n}").read_text().split("\0")[:-1]
                self.assertNotIn("--agents", args)
                self.assertEqual(args[-1], "continue")
        self.assertEqual(self.runner_log().count("without the checker agent"), len(refused))


if __name__ == "__main__":
    unittest.main()
