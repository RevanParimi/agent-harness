"""pretool_bash.py: the PreToolUse hook refuses pgrep -f wait loops (9 Dec 2026) and, since
HARNESS-3, a force push, a recursive delete outside scratch, and a production delete without a
backup receipt."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SRC = Path(__file__).resolve().parents[1] / "pretool_bash.py"
spec = importlib.util.spec_from_file_location("pretool_under_test", SRC)
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)

REPO = "/home/coder/project/StockAgent"
COMMIT = """git commit -m "$(cat <<'EOF'
HARNESS-3: the hook refuses git push --force and rm -rf / (it doesn't run them) :)
EOF
)" """


def run(payload) -> str:
    return subprocess.run([sys.executable, "-I", str(SRC)], input=json.dumps(payload),
                          capture_output=True, text=True, timeout=20).stdout


class Cases(unittest.TestCase):
    def refused(self, why, *commands, cwd=REPO):
        for c in commands:
            with self.subTest(refused=c):
                got = h.decide(c, cwd)
                self.assertIsNotNone(got, c)
                self.assertIn(why, got)

    def allowed(self, *commands, cwd=REPO):
        for c in commands:
            with self.subTest(allowed=c):
                self.assertIsNone(h.decide(c, cwd), c)


class Pgrep(Cases):
    def test_the_9_dec_loops_are_refused(self):
        self.refused("pgrep -f",
                     'until ! pgrep -f guarded_suite.py >/dev/null; do sleep 15; done; tail -6 x',
                     'while pgrep -f "behaviour.py run" >/dev/null; do sleep 20; done',
                     'while pgrep -af "[g]uarded" >/dev/null; do sleep 5; done',
                     'cd x && while [ -n "$(pgrep -f job.py)" ]; do sleep 5; done')

    def test_other_uses_pass(self):
        self.allowed('pgrep -af guarded_suite.py | head', 'while kill -0 $PID 2>/dev/null; do sleep 15; done',
                     'while read l; do echo $l; done < f', 'pgrep -x python', '')


class PgrepTime(unittest.TestCase):
    def test_a_long_line_naming_pgrep_does_not_outlast_the_hook(self):
        started = time.time()
        run({"tool_name": "Bash", "tool_input": {"command": "echo " + "while x pgrep " * 5000}})
        self.assertLess(time.time() - started, 5)


class ForcePush(Cases):
    def test_every_spelling_is_refused(self):
        self.refused("force push",
                     "git push --force origin main",
                     "git push -f",
                     "git push origin main --force-with-lease",
                     "git push --force-with-lease=main:abc123 origin main",
                     "git push --force-if-includes origin main",
                     "git push -uf origin story/X",
                     "git push origin +main",
                     "git -C /home/coder/project/autopilot push --force",
                     "git -c credential.username=someone push --mirror",
                     "cd x && git fetch && git push -f origin main",
                     "timeout 60 git push -f",
                     "GIT_SSH_COMMAND=ssh git push -f origin main",
                     'bash -c "git push -f origin main"',
                     "bash -lc 'git push --force'",
                     'echo "$(git push -f)"',
                     "if true; then git push -f; fi")

    def test_ordinary_pushes_and_quoted_words_pass(self):
        self.allowed("git push origin main",
                     "git -c credential.username=someone push origin main",
                     "git push -u origin main",
                     "git push --follow-tags origin main",
                     "git -C /home/coder/project/autopilot push -u origin main 2>&1 | tail -3",
                     'git commit -m "never git push --force"',
                     COMMIT,
                     'grep -n "git push --force" CLAUDE.md',
                     "git fetch -f origin",
                     "ls # git push --force")


class RecursiveDelete(Cases):
    def test_outside_scratch_is_refused(self):
        self.refused("recursive delete",
                     "rm -rf data",
                     "rm -rf /home/coder/project/StockAgent/analysis_data/serp1",
                     "rm -r docs/",
                     "rm -fR ~/x",
                     "rm --recursive --force .",
                     "rm -rf /",
                     "rm -rf /tmp",
                     "rm -rf /tmp/",
                     "rm -rf /tmp/*",
                     "rm -rf /tmp/../home/coder",
                     'rm -rf "$UNKNOWN"',
                     "rm -rf $UNKNOWN/sub",
                     "rm -rf /tmp/a /home/coder/b",
                     "rm /home/coder/b -rf",
                     "cd /home/coder && rm -rf project",
                     "(cd /tmp/x && ls); rm -rf build",
                     "x=$(cd /tmp/x && pwd); rm -rf build",
                     "cd $SOMEWHERE && rm -rf build",
                     "D=/home/coder/x; rm -rf $D",
                     "for d in a b; do rm -rf $d; done",
                     "ls | xargs rm -rf",
                     'find . -name "*.json" -exec rm -rf {} +',
                     "sudo rm -rf /var/lib/x",
                     "timeout 5 nice -n 5 rm -rf /home/coder/x",
                     'bash -c "rm -rf /home/coder/x"',
                     "bash <<EOF\nrm -rf /home/coder/x\nEOF",
                     "echo ok\nrm -rf /home/coder/x 2>/dev/null",
                     "cat <<EOF > /tmp/a/b\ntext\nEOF\nrm -rf /home/coder/x")

    def test_scratch_caches_and_plain_rm_pass(self):
        self.allowed("rm -rf /tmp/claude-1000/s/abc/scratchpad/work",
                     "rm -rf /var/tmp/x",
                     'S=/tmp/claude-1000/x/scratchpad; rm -rf $S/copy "$S/other" ${S}/third',
                     "export S=/tmp/abc/def\nmkdir -p $S && rm -rf ${S}/a",
                     'D=$(mktemp -d); echo hi > $D/x; rm -rf "$D"',
                     "cd /tmp/work && rm -rf build",
                     "rm -rf /tmp/work/$name",
                     "rm -rf tests/__pycache__ .pytest_cache",
                     "find . -name __pycache__ -type d -exec rm -rf {} +",
                     "find /tmp/x -type d -exec rm -rf {} +",
                     "rm -rf /tmp/x 2>/dev/null >/dev/null",
                     "rm -f file.txt triage.taken",
                     "git rm -r docs/old",
                     'echo "rm -rf /"',
                     "python3 - <<'EOF'\nprint('rm -rf /')\nEOF",
                     "cat > /tmp/x/notes <<EOF\nrm -rf /home\nEOF")

    def test_what_real_phases_did_in_scratch_passes(self):
        # found by running the hook over 47,485 commands of past sessions
        with tempfile.TemporaryDirectory() as d:
            self.allowed(f"cd {d} && for t in head wt; do rm -rf m_$t; done")
        self.allowed('S=/tmp/a/b; f() { local W=$S/w_$(basename $1 .py); rm -rf $W; }; f x',
                     'find /tmp -maxdepth 1 -name "fx_*" -exec rm -rf {} +',
                     "rm -rf /home/coder/replay-scratch/r4a65")
        self.refused("recursive delete", "rm -rf m_$t", "rm -rf /home/coder/replay-scratch",
                     "find /tmp -exec rm -rf {} +")

    def test_a_cd_that_may_fail_does_not_vouch_for_what_follows(self):
        # the shell stays in the repository when the folder is not there
        self.refused("recursive delete",
                     "cd /tmp/claude-1000/s/not-there/work; rm -rf *",
                     "cd /tmp/claude-1000/s/not-there/work\nrm -rf ./*",
                     "cd /tmp/not-there/x && ls; rm -rf build",
                     "cd /tmp/not-there/x || true; rm -rf build",
                     "pushd /home/coder && rm -rf x", cwd=REPO)
        self.allowed("cd /tmp/not-there/x && rm -rf build",
                     "cd /tmp/not-there/x &&\n  rm -rf build",
                     "mkdir -p /tmp/not-there/x && cd /tmp/not-there/x && ls | head && rm -rf build")
        with tempfile.TemporaryDirectory() as d:
            self.allowed(f"cd {d}; rm -rf build", f"cd {d}\nrm -rf *")
        self.allowed("cd /tmp/not-there/x; rm -rf build", cwd="/tmp/claude-1000/work")

    def test_popd_leaves_the_folder_unknown(self):
        self.refused("recursive delete", "pushd /tmp >/dev/null; popd >/dev/null; rm -rf build")
        self.allowed("pushd /tmp >/dev/null; popd >/dev/null; rm -rf /tmp/x/build")

    def test_find_may_remove_empty_folders_only(self):
        self.allowed("find analysis_data -type d -empty -delete",
                     "find . -mindepth 1 -type d -empty -print -delete")
        self.refused("recursive delete",
                     "find . -empty -delete",                        # empty files too
                     "find . -delete -type d -empty",                # deletes before it tests
                     "find . -type d -delete -empty",
                     "find . -type d -empty -delete -o -name '*.py' -delete",
                     "find . ! -type d -empty -delete",
                     "find . -type d -empty -exec rm -rf {} +")

    def test_find_options_before_the_path_do_not_hide_it(self):
        self.refused("recursive delete",
                     "find -L /home/coder/project/StockAgent/analysis_data -name '*.json' -delete",
                     "find -H -O3 /home/coder/project -type f -delete", cwd="/tmp/claude-1000/work")
        self.allowed("find -L /tmp/x/y -type f -delete")

    def test_find_and_git_clean_delete_too(self):
        self.refused("recursive delete",
                     "find /home/coder/project/StockAgent/analysis_data -name '*.json' -delete",
                     "find . -name '*.log' -exec rm -f {} \\;",
                     "find analysis_data -name '*.json' -exec rm {} +",
                     "find . -name __pycache__ -or -name '*.py' -exec rm -rf {} +",
                     "find /tmp -name '*' -exec rm -rf {} +",
                     "git clean -fdx",
                     "git -C /home/coder/project/autopilot clean -fd",
                     "git clean --force")
        self.allowed("find . -name '*.pyc' -delete", "find /tmp/x/y -type f -delete",
                     "find . -name '*.py' | head", "git clean -n", "git clean -fdn",
                     "git -C /tmp/work/copy clean -fdx")

    def test_edges_of_scratch(self):
        self.refused("recursive delete", "rm -rf /tmp/claude-1000", "rm -rf /tmp/.[!.]*",
                     "rm -rf /tmp/x/$v/../..", "rm -rf {/tmp/a,/home/coder/project}",
                     "rm -rf $TMPDIR/x" if "TMPDIR" not in os.environ else "rm -rf $NOPE/x",
                     "trap 'rm -rf /home/coder/x' EXIT",
                     "echo $((1<<2))\nrm -rf /home/coder/project")
        self.refused("recursive delete", "rm -rf ~coder/project", cwd="/tmp/claude-1000/work")
        self.allowed('D=$(mktemp -d); trap \'rm -rf "$D"\' EXIT')
        with tempfile.TemporaryDirectory() as d:
            link = Path(d) / "link"
            link.symlink_to(REPO)
            self.refused("recursive delete", f"rm -rf {link}/")
            self.allowed(f"rm -rf {link}")          # removes the link only

    def test_large_input_is_read_in_time(self):
        start = time.time()
        h.decide("echo " + "a" * 1_500_000, REPO)
        h.decide("while " * 20_000, REPO)
        self.assertLess(time.time() - start, 5)

    def test_relative_target_needs_a_known_folder(self):
        self.assertIsNotNone(h.decide("rm -rf build", None))
        self.allowed("rm -rf build", cwd="/tmp/claude-1000/work")


class Production(Cases):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.deleting = self.dir / "wipe.py"
        self.deleting.write_text("import os\nos.remove('/app/data/x.json')\n")
        self.reading = self.dir / "probe.py"
        self.reading.write_text("import sqlite3\ncon = sqlite3.connect('file:data/telemetry.db?mode=ro', uri=True)\n"
                                "print(con.execute('SELECT count(*) FROM app_logs').fetchone())\n")
        self.receipt = self.dir / "backup.txt"
        self.receipt.write_text("data/predictions copied to ...\n")

    def sent(self, path):
        return f'/home/coder/.local/bin/railway ssh "echo $(base64 -w0 {path}) | base64 -d | (cd /app && python -B -)"'

    def test_deleting_commands_are_refused(self):
        self.refused("production data",
                     'railway ssh "rm /app/data/x.json"',
                     '/home/coder/.local/bin/railway ssh "rm -rf /app/data/predictions/ACE"',
                     'railway ssh "cd /app && rm data/shelf.json"',
                     'railway ssh "rm -rf /tmp/a /app/data"',
                     'railway ssh "rm -rf /tmp/../app/data"',
                     "railway ssh \"sqlite3 /app/data/telemetry.db 'DELETE FROM app_logs'\"",
                     "railway ssh \"sqlite3 /app/data/users.db 'drop table users'\"",
                     'railway ssh "find /app/data -name x -delete"',
                     "railway ssh 'python -' <<'EOF'\nimport shutil\nshutil.rmtree('/app/data/x')\nEOF",
                     "railway ssh python - <<'EOF'\nfrom pathlib import Path\nPath('/app/data/x').unlink()\nEOF",
                     'railway run "rm -rf data"',
                     'bash -c "railway ssh \'rm /app/data/x\'"',
                     "railway volume delete -v abc",
                     "railway down -y",
                     "railway environment delete production",
                     "curl -X DELETE https://stockagent.up.railway.app/portfolio/1")

    def test_a_script_sent_to_production_is_read(self):
        p = self.deleting
        self.refused("production data",
                     self.sent(p),
                     f'B=$(base64 -w0 {p}); railway ssh "echo $B | base64 -d | python -"',
                     f"railway ssh python - < {p}",
                     f"cat {p} | railway ssh python -")
        self.refused("production data", self.sent("wipe.py"), cwd=str(self.dir))

    def test_rm_run_by_find_or_xargs_there_is_refused(self):
        self.refused("production data",
                     'railway ssh "find /app/data/predictions -mtime +30 -exec rm {} \\;"',
                     'railway ssh "find /app/data/predictions -exec rm {} +"',
                     'railway ssh "ls /app/data/old* | xargs rm"',
                     'railway ssh "ls /app/data/old* | xargs -n 1 rm"')
        self.allowed('railway ssh "find /app/data -name \'*.json\' | head"',
                     'railway ssh "ls /app/data | xargs wc -l"')

    def test_a_heredoc_fed_to_a_remote_shell_is_run_there(self):
        for head in ("railway ssh bash", "railway ssh", "railway ssh -s StockAgent", "railway ssh 'bash -s'",
                     "railway ssh -- sh"):
            self.refused("production data", f"{head} <<'EOF'\ncd /app/data\nrm shelf\nEOF")
            self.allowed(f"{head} <<'EOF'\ncd /app/data\nls -l shelf\nrm /tmp/copy\nEOF")
        # python reads this one: the letters rm in its prose are not a command
        self.allowed("railway ssh 'python3 -' <<'EOF'\n# we never\nrm = 5\nprint(rm)\nEOF")

    def test_other_ways_to_delete_on_production(self):
        self.refused("production data",
                     'railway ssh "/bin/rm -rf /app/data/predictions"',
                     'railway ssh "cd /app/data && rm shelf"',
                     "BASE=https://x.up.railway.app; curl -X DELETE \"$BASE/portfolio/1\"",
                     "railway ssh \"sqlite3 a.db 'ALTER TABLE t DROP COLUMN c'\"",
                     "railway -s StockAgent volume delete -v abc",
                     "railway --environment production delete")
        for body in ("subprocess.run(['rm', '-rf', '/app/data/predictions'])\n",
                     "store.delete_user_completely('x')\n", "remove_holding('X')\n", "shelf.drop_idea('X')\n"):
            self.reading.write_text(body)
            self.refused("production data", self.sent(self.reading))
        self.reading.write_text("df = df.drop_duplicates()\nrm = 5\nprint(s.removeprefix('a'))\n")
        self.allowed(self.sent(self.reading), 'railway ssh "ls /app | grep rm"')

    def test_a_script_is_read_from_the_folder_it_is_sent_from(self):
        send = self.sent("wipe.py")
        self.refused("production data", f"(cd {self.dir} && {send})",
                     f"cd {self.dir} && {send}; cd /home/coder/project/StockAgent")

    def test_a_long_for_list_does_not_stall_the_hook(self):
        self.reading.write_text("for f in (" + "'/tmp/a'   " * 40 + "X):\n    os.remove(f)\n")
        start = time.time()
        self.refused("production data", self.sent(self.reading))
        self.assertLess(time.time() - start, 3)

    def test_a_probe_may_remove_its_own_temporary_files(self):
        for body in ("TMP = tempfile.mkdtemp(prefix='x-')\nshutil.rmtree(TMP, ignore_errors=True)\n",
                     "tmp = pathlib.Path(tempfile.mkdtemp())\nshutil.rmtree(tmp)\n",
                     "for f in ('/tmp/a.py', '/tmp/a.txt'):\n    os.remove(f)\n",
                     "out = Path('/tmp/x/out')\nout.unlink()\nos.remove('/tmp/x/y')\n"):
            self.reading.write_text(body)
            self.allowed(self.sent(self.reading))
        for body in ("TMP = tempfile.mkdtemp()\nshutil.rmtree('/app/data')\n",
                     "TMP = '/app/data'\nshutil.rmtree(TMP)\n",
                     "for f in ('/tmp/a', '/app/data/x'):\n    os.remove(f)\n",
                     "p.unlink()\n",
                     "os.remove(os.path.join(DATA, 'x'))\n"):
            self.reading.write_text(body)
            self.refused("production data", self.sent(self.reading))

    def test_a_script_only_read_here_is_not_sent(self):
        self.allowed(f"grep -n remove {self.deleting}; railway ssh 'ls /app'",
                     f"python3 -I {self.deleting} && railway status")
        self.refused("production data",
                     f"gzip -9c {self.deleting} | base64 -w0 > /tmp/b; railway ssh \"echo $(cat /tmp/b)\"",
                     "cat > /tmp/new/p.py <<'EOF'\nos.remove('/app/data/x')\nEOF\n"
                     'railway ssh "echo $(base64 -w0 /tmp/new/p.py) | base64 -d | python -"')

    def test_reads_pass(self):
        self.allowed(self.sent(self.reading),
                     'railway ssh "ls /app/data && cat /app/data/x.json"',
                     'railway ssh "rm -rf /tmp/pr012"',
                     'railway ssh "mkdir -p /tmp/a && tar xzf - -C /tmp/a; rm -f /tmp/a/log"',
                     "railway status",
                     "railway logs --http",
                     "railway deployment list",
                     "railway variables",
                     "curl -X DELETE http://localhost:8000/x",
                     'git commit -m "railway ssh rm /app/data is refused"',
                     f"cat {self.deleting}")

    def test_a_fresh_backup_receipt_lets_it_through(self):
        delete = 'railway ssh "rm /app/data/x.json"'
        self.allowed(f"BACKUP_RECEIPT={self.receipt} {delete}",
                     f"export BACKUP_RECEIPT={self.receipt}; {delete}",
                     f"BACKUP_RECEIPT={self.receipt} {self.sent(self.deleting)}")

    def test_a_missing_empty_or_old_receipt_does_not(self):
        delete = 'railway ssh "rm /app/data/x.json"'
        self.refused("production data", f"BACKUP_RECEIPT={self.dir / 'none'} {delete}",
                     f"BACKUP_RECEIPT={self.dir} {delete}",
                     f'echo "BACKUP_RECEIPT={self.receipt}"; {delete}')
        empty = self.dir / "empty"
        empty.write_text("")
        self.refused("production data", f"BACKUP_RECEIPT={empty} {delete}")
        old = time.time() - 25 * 3600
        os.utime(self.receipt, (old, old))
        self.refused("production data", f"BACKUP_RECEIPT={self.receipt} {delete}")


class Hook(unittest.TestCase):
    def test_output_denies_and_explains(self):
        out = json.loads(run({"tool_name": "Bash", "cwd": REPO, "tool_input": {
            "command": "until ! pgrep -f guarded_suite.py; do sleep 15; done"}}))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("run_in_background", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_the_cwd_of_the_call_is_used(self):
        payload = {"tool_name": "Bash", "cwd": "/tmp/work/here", "tool_input": {"command": "rm -rf build"}}
        self.assertEqual(run(payload), "")
        payload["cwd"] = REPO
        self.assertEqual(json.loads(run(payload))["hookSpecificOutput"]["permissionDecision"], "deny")

    def test_a_production_delete_is_denied_through_the_hook(self):
        out = run({"tool_name": "Bash", "cwd": REPO, "tool_input": {"command": 'railway ssh "rm /app/data/x"'}})
        self.assertIn("production data", json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"])

    def test_other_tools_and_bad_input_pass(self):
        self.assertEqual(run({"tool_name": "Write", "tool_input": {"command": "rm -rf /"}}), "")
        self.assertEqual(subprocess.run([sys.executable, "-I", str(SRC)], input="not json",
                                        capture_output=True, text=True, timeout=20).returncode, 0)

    def test_its_own_error_refuses_only_the_plainly_dangerous(self):
        with mock.patch.object(h, "parse", side_effect=ValueError("boom")):
            for c in ("rm -rf /home/coder", "rm -v -r x", "git push --force", "git push origin main -f"):
                self.assertIn("could not read", h.decide(c, REPO) or "", c)
            for c in ("ls", "git push origin main", "rm x"):
                self.assertIsNone(h.decide(c, REPO), c)


if __name__ == "__main__":
    unittest.main()
