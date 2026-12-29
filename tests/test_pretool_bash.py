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


HARNESS = ""            # a throwaway repository standing for the harness's own (set in setUpModule)
STOCK = ""              # one standing for StockAgent
_TMP = None


def git(where, *args):
    subprocess.run(["git", "-C", where, "-c", "user.name=t", "-c", "user.email=t@t", *args],
                   check=True, capture_output=True, text=True, timeout=20)


def setUpModule():
    """Two throwaway repositories; the hook is told that STOCK is StockAgent's."""
    global HARNESS, STOCK, _TMP, _OLD
    _TMP = tempfile.TemporaryDirectory(prefix="harness5-")
    HARNESS, STOCK = os.path.join(_TMP.name, "harness"), os.path.join(_TMP.name, "stock")
    for d in (HARNESS, STOCK):
        os.makedirs(d)
        git(d, "init", "-q")
        git(d, "symbolic-ref", "HEAD", "refs/heads/main")
        git(d, "commit", "-q", "--allow-empty", "-m", "x")
    _OLD = h.STOCKAGENT_GIT
    h.STOCKAGENT_GIT = os.path.realpath(os.path.join(STOCK, ".git"))


def tearDownModule():
    h.STOCKAGENT_GIT = _OLD
    _TMP.cleanup()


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
                     cwd=HARNESS)
        self.allowed("git -C /home/coder/project/autopilot push -u origin main 2>&1 | tail -3",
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


class BehindFlockAndTmux(Cases):
    """Found by the first routine run (29 Dec 2026): phases use both, and a command put behind either was not seen."""

    def test_what_flock_runs_is_seen(self):
        self.refused("recursive delete",
                     "flock /tmp/l rm -rf /home/coder/x",
                     "flock -n /tmp/l rm -rf /home/coder/x",
                     "flock -w 60 -E 9 /tmp/l rm -rf /home/coder/x",
                     "flock --timeout=60 /tmp/l nice -n 5 rm -rf /home/coder/x",
                     "timeout 60 flock /tmp/l rm -rf /home/coder/x",
                     "flock /tmp/l -c 'rm -rf /home/coder/x'",
                     "flock -n /tmp/l --command 'cd /tmp/a; rm -rf /home/coder/x'",
                     "(flock 9; rm -rf /home/coder/x) 9>/tmp/l",
                     "unshare -rn rm -rf /home/coder/x", "unshare -r --wd /tmp rm -rf /home/coder/x")
        self.refused("force push", "flock /tmp/l git push --force", "flock /tmp/l bash -c 'git push -f'")

    def test_what_tmux_starts_is_seen(self):
        self.refused("recursive delete",
                     "tmux new-session -d -s x 'rm -rf /home/coder/x'",
                     "tmux -L q new -d -s x -c /tmp 'ls && rm -rf /home/coder/x'",
                     "tmux new-session -d -s x rm -rf /home/coder/x",
                     "tmux new-window -t x: 'rm -rf /home/coder/x'",
                     "tmux split-window -h -l 20 'rm -rf /home/coder/x'",
                     "tmux run-shell 'rm -rf /home/coder/x'")
        self.refused("force push", "tmux new-session -d 'git push --force'")

    def test_ordinary_uses_pass(self):
        self.allowed("flock -n /tmp/l true && echo free",
                     "exec 9>/tmp/l; flock -w 5400 9; echo mine",
                     "flock -u 9", "flock", "flock -n", "flock /tmp/l -c",
                     "flock /tmp/l rm -rf /tmp/work/a",
                     "tmux ls", "tmux", "tmux -L q", "tmux new-session -d -s x", "tmux kill-session -t x",
                     "tmux -L q new-session -d -s x -c /home/coder 'python3 -I run.py next --max 6 >> /tmp/a/log 2>&1'",
                     "tmux new-session -d -s x 'cd /tmp/a && rm -rf b'",
                     "tmux send-keys -t x 'never rm -rf /home/coder/x' Enter")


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


class MainPush(Cases):
    """HARNESS-5 (owner, 14 Dec 2026): a phase never pushes StockAgent's main; the runner does."""
    WHY = "HARNESS-5"

    def setUp(self):
        env = mock.patch.dict(os.environ)          # the tests choose the owner's variable and the run id
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(h.OWNER_PUSH, None)
        os.environ.pop("AUTOPILOT_RUN_ID", None)
        git(STOCK, "symbolic-ref", "HEAD", "refs/heads/main")
        self.addCleanup(git, STOCK, "symbolic-ref", "HEAD", "refs/heads/main")

    def on_story_branch(self):
        git(STOCK, "symbolic-ref", "HEAD", "refs/heads/story/HARNESS-5")

    def test_every_spelling_that_reaches_main_is_refused(self):
        self.refused(self.WHY,
                     "git push", "git push origin", "git push -u origin main", "git push origin main",
                     "git push origin HEAD", "git push origin HEAD:main", "git push origin HEAD:refs/heads/main",
                     "git push origin abc1234:main", "git push origin story/X:main", "git push origin main:main",
                     "git push origin refs/heads/main", "git push origin master", "git push --all",
                     "git push --all origin", "git push --follow-tags origin main",
                     "git push origin :main", "git push --delete origin main",
                     "git push origin refs/heads/*:refs/heads/*", "git push -o ci.skip origin main",
                     "git push --push-option=x origin HEAD:main",
                     "git -c credential.username=someone push origin main",
                     "git push -q origin main 2>&1 | tail -3",
                     "git fetch && git push origin main",
                     "timeout 60 git push origin main",
                     'bash -c "git push origin main"',
                     "if true; then git push; fi",
                     cwd=STOCK)

    def test_it_is_found_by_where_the_push_runs(self):
        self.refused(self.WHY, f"git -C {STOCK} push origin main", f"cd {STOCK} && git push origin main",
                     f"(cd {STOCK}; git push)", cwd=HARNESS)
        self.refused(self.WHY, "cd $SOMEWHERE && git push origin main", cwd=HARNESS)
        wt = os.path.join(_TMP.name, "wt")
        git(STOCK, "worktree", "add", "-q", wt, "-b", "scratch-wt")
        self.addCleanup(git, STOCK, "worktree", "remove", "--force", wt)
        self.refused(self.WHY, "git push origin HEAD:main", cwd=wt)

    def test_other_pushes_pass(self):
        self.on_story_branch()
        self.allowed("git push", "git push origin", "git push -u origin story/HARNESS-5",
                     "git push origin story/HARNESS-5", "git push origin HEAD", "git push origin HEAD:story/HARNESS-5",
                     "git push origin main:story/HARNESS-5", "git push --tags", "git push origin v1.0",
                     "git push --delete origin story/HARNESS-5", "git push origin :story/old",
                     "git push origin HEAD:refs/heads/story/HARNESS-5", cwd=STOCK)

    def test_the_harness_repository_and_other_folders_may_push_main(self):
        self.allowed("git push", "git push origin main", "git push -u origin main", "git push origin HEAD:main",
                     "git push --all", cwd=HARNESS)
        self.allowed(f"git -C {HARNESS} push origin main", cwd=STOCK)
        self.allowed("git push origin main", cwd=os.path.join(_TMP.name))   # not a repository: git itself fails
        self.allowed("git commit -m 'git push origin main'", 'echo "git push origin main"',
                     "git log origin/main", "git fetch origin main", "git pull origin main",
                     "git merge main", cwd=STOCK)

    def test_the_owners_own_session_may_push(self):
        with mock.patch.dict(os.environ, {h.OWNER_PUSH: "1"}):
            os.environ.pop("AUTOPILOT_RUN_ID", None)      # not inside a phase
            self.allowed("git push origin main", "git push", "git push origin HEAD:main", cwd=STOCK)
            self.refused("force push", "git push --force origin main", cwd=STOCK)   # never

    def test_a_phase_cannot_grant_it_to_itself_in_its_command(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(h.OWNER_PUSH, None)
            self.refused(self.WHY, f"{h.OWNER_PUSH}=1 git push origin main", f"export {h.OWNER_PUSH}=1; git push",
                         f"env {h.OWNER_PUSH}=1 git push origin main", cwd=STOCK)
        with mock.patch.dict(os.environ, {h.OWNER_PUSH: "0"}):
            self.refused(self.WHY, "git push origin main", cwd=STOCK)

    def test_the_message_says_what_to_do_instead(self):
        why = h.decide("git push origin main", STOCK)
        for word in ("runner", "story/", "push pending", h.OWNER_PUSH):
            self.assertIn(word, why)

    def test_a_hook_that_cannot_run_git_still_refuses_an_explicit_push_of_main(self):
        with mock.patch.object(h.subprocess, "run", side_effect=OSError("no git")):
            self.assertIn(self.WHY, h.decide("git push origin main", STOCK) or "")

    # ---- the Opus check's findings (14 Dec 2026) ----
    def test_a_destination_that_git_resolves_to_main_is_refused(self):
        self.refused(self.WHY, "git push origin :", "git push origin heads/main", "git push origin HEAD:heads/main",
                     "git push origin @:main", "git push origin 'refs/heads/*:refs/heads/*'",
                     "git push origin '*:*'", "git push origin 'refs/heads/ma*'", "git push origin HEAD:refs/heads/main",
                     "B=main; git push origin $B", "B=main && git push origin \"$B\"",
                     "git push origin @", cwd=STOCK)
        # the checked-out branch is main, so a branch named by a command or variable may be main
        self.refused(self.WHY, 'git push origin "$(git branch --show-current)"',
                     "git push origin $(git rev-parse --abbrev-ref HEAD)", "git push origin `git branch --show-current`",
                     "git push origin $BRANCH", cwd=STOCK)

    def test_a_branch_named_by_a_command_passes_on_a_story_branch(self):
        self.on_story_branch()
        self.allowed('git push origin "$(git branch --show-current)"', "git push origin $BRANCH",
                     "B=story/x; git push origin $B", "git push origin @", "git push -n origin main",
                     "git push --dry-run origin main", "git push origin 'refs/tags/*'",
                     "git push origin 'refs/heads/story/*:refs/heads/story/*'", cwd=STOCK)

    def test_bundled_short_options_do_not_hide_the_destination(self):
        self.refused(self.WHY, "git push -qo ci.skip origin main", "git push -uo x origin HEAD:main", cwd=STOCK)
        self.on_story_branch()
        self.allowed("git push -qo ci.skip origin story/HARNESS-5", cwd=STOCK)

    def test_settings_that_send_a_push_to_main_are_refused(self):
        self.on_story_branch()
        self.refused(self.WHY, "git -c push.default=matching push", "git -c remote.origin.push=HEAD:main push origin",
                     "git -c push.default=upstream push", cwd=STOCK)

    def test_a_story_branch_that_tracks_main_pushes_to_main_under_push_default_upstream(self):
        git(STOCK, "branch", "-f", "story/HARNESS-5", "main")
        self.on_story_branch()
        git(STOCK, "remote", "add", "origin", "/nonexistent")
        git(STOCK, "update-ref", "refs/remotes/origin/main", "main")
        git(STOCK, "config", "branch.story/HARNESS-5.remote", "origin")
        git(STOCK, "config", "branch.story/HARNESS-5.merge", "refs/heads/main")
        git(STOCK, "config", "push.default", "upstream")
        def undo():
            for a in (("config", "--unset", "push.default"), ("remote", "remove", "origin")):
                git(STOCK, *a)
        self.addCleanup(undo)
        self.refused(self.WHY, "git push", "git push origin", cwd=STOCK)
        self.allowed("git push origin HEAD:story/HARNESS-5", cwd=STOCK)

    def test_the_repository_is_found_by_more_than_the_folder(self):
        gd = os.path.join(STOCK, ".git")
        self.refused(self.WHY, f"git --git-dir={gd} push origin main", f"git --git-dir {gd} push origin main",
                     f"GIT_DIR={gd} git push origin main", "git push git@github.com:x/StockAgent.git HEAD:main",
                     "git push https://github.com/x/stockagent main", cwd=HARNESS)

    def test_a_parser_crash_still_refuses_a_main_push_from_stockagent(self):
        with mock.patch.object(h, "parse", side_effect=ValueError("boom")):
            self.assertIn(self.WHY, h.decide("git push origin main", STOCK) or "")
            self.assertIn(self.WHY, h.decide("git push", STOCK) or "")
            self.assertIsNone(h.decide("git push origin main", HARNESS))
            self.assertIsNone(h.decide("git push origin story/X", STOCK))

    def test_inside_a_phase_the_owners_variable_means_nothing(self):
        # tmux hands a new session the environment of the server's first one; the phase script also
        # unsets it, and the hook ignores it whenever the run id is there
        with mock.patch.dict(os.environ, {h.OWNER_PUSH: "1", "AUTOPILOT_RUN_ID": "1214-1721-p7"}):
            self.refused(self.WHY, "git push origin main", cwd=STOCK)

    def test_the_phase_script_clears_the_owners_variable(self):
        text = (Path(__file__).resolve().parents[1] / "autopilot.sh").read_text()
        script = text[text.index('cat > "$CFG_STATE_DIR/runs/$id.sh" <<EOF'):]
        script = script[:script.index("\nEOF\n")]
        self.assertIn("unset " + h.OWNER_PUSH, script)

    # ---- the second Opus check (14 Dec 2026) ----
    def test_saved_settings_that_send_main_are_refused_on_a_story_branch(self):
        git(STOCK, "branch", "-f", "story/HARNESS-5", "main")
        self.on_story_branch()
        for key, value in (("push.default", "matching"), ("remote.origin.push", "refs/heads/*:refs/heads/*"),
                           ("remote.origin.push", "HEAD:refs/heads/main"), ("remote.origin.mirror", "true")):
            with self.subTest(key=key, value=value):
                git(STOCK, "config", key, value)
                try:
                    self.refused(self.WHY, "git push", "git push origin", cwd=STOCK)
                finally:
                    git(STOCK, "config", "--unset", key)
        self.allowed("git push", "git push origin", cwd=STOCK)       # nothing set: a story branch

    def test_abbreviated_long_options_still_count(self):
        self.on_story_branch()
        self.refused(self.WHY, "git push --al origin", "git push --bran origin",
                     "git push --dry-run --no-dry-run origin main",
                     "git push --dry --no-dry-run origin main", "echo main | xargs git push origin",
                     "git -c Push.Default=matching push", "GIT_CONFIG_COUNT=1 git push",
                     "git --config-env=push.default=X push", cwd=STOCK)
        self.refused("force push", "git push --mi origin", "git push --mirro origin", cwd=STOCK)   # a mirror push is a force push
        self.allowed("git push --dry-run origin main", "git push --dry origin main",
                     "git push --no-dry-run --dry-run origin main", cwd=STOCK)

    def test_a_remote_whose_address_is_stockagents_counts(self):
        git(HARNESS, "remote", "add", "sa", "git@github.com:x/StockAgent.git")
        self.addCleanup(git, HARNESS, "remote", "remove", "sa")
        self.refused(self.WHY, "git push sa main", "git push --repo=sa HEAD:main", "git push --repo sa HEAD:main",
                     cwd=HARNESS)
        self.allowed("git push origin main", "git push", cwd=HARNESS)

    # ---- the third Opus check (14 Dec 2026) ----
    def test_the_branch_is_the_one_the_command_line_has_switched_to(self):
        git(STOCK, "branch", "-f", "story/HARNESS-5", "main")
        self.on_story_branch()
        self.refused(self.WHY, "git checkout main && git push", "git checkout main && git merge --ff-only story/A && git push origin HEAD",
                     "git switch main; git push", "git config push.default matching && git push",
                     "git checkout $B && git push", cwd=STOCK)
        self.allowed("git checkout story/A && git push", "git switch story/B && git push origin HEAD",
                     "git branch --show-current && git push", "git config --get push.default && git push",
                     "git config --list | head && git push origin HEAD", cwd=STOCK)
        git(STOCK, "symbolic-ref", "HEAD", "refs/heads/main")
        self.allowed("git checkout -b story/NEW && git push -u origin HEAD", "git switch -c story/NEW && git push",
                     cwd=STOCK)

    def test_patterns_that_reach_main_through_the_full_name(self):
        self.refused(self.WHY, "git push origin 'refs/*'", "git push origin 'refs/*:refs/*'",
                     "git push origin 'refs/h*'", "git push origin 'r*:r*'", cwd=STOCK)

    def test_saved_push_settings_are_read_as_refspecs(self):
        git(STOCK, "branch", "-f", "story/HARNESS-5", "main")
        self.on_story_branch()
        for key, value, refused in (("remote.origin.push", ":", True), ("remote.origin.push", "+:", True),
                                    ("remote.origin.push", "refs/heads/story/*:refs/tags/x/*", False),
                                    ("remote.origin.push", "HEAD:refs/heads/story/X", False),
                                    ("remote.origin.push", "refs/tags/*", False),
                                    ("remote.origin.push", "story/x-main", False)):
            with self.subTest(value=value):
                git(STOCK, "config", key, value)
                try:
                    got = h.decide("git push", STOCK)
                    self.assertEqual(bool(got), refused, got)
                finally:
                    git(STOCK, "config", "--unset", key)

    def test_settings_on_the_command_line_do_not_matter_when_the_push_names_its_branch(self):
        self.on_story_branch()
        self.allowed("git -c push.autoSetupRemote=true push", "git -c remote.origin.pushurl=x push origin story/HARNESS-5",
                     "GIT_CONFIG_NOSYSTEM=1 git push origin story/HARNESS-5",
                     "git -c push.default=matching push origin story/HARNESS-5", cwd=STOCK)
        self.refused(self.WHY, "git -c push.default=matching push", "git -c remote.origin.push=:  push",
                     cwd=STOCK)

    def test_the_space_form_of_config_env_is_skipped_as_an_option(self):
        self.on_story_branch()
        self.refused(self.WHY, "X=matching git --config-env push.default=X push", cwd=STOCK)
        self.refused("force push", "X=y git --config-env push.default=X push --force", cwd=STOCK)

    def test_a_remote_alias_hides_behind_bundled_short_options_no_longer(self):
        git(HARNESS, "remote", "add", "sa", "git@github.com:x/StockAgent.git")
        self.addCleanup(git, HARNESS, "remote", "remove", "sa")
        self.refused(self.WHY, "git push -qo x sa main", cwd=HARNESS)

    def test_a_folder_that_is_not_there_yet_counts_as_stockagent(self):
        self.refused(self.WHY, "git worktree add /tmp/not-there-w -b t origin/main && cd /tmp/not-there-w && git push origin HEAD:main",
                     cwd=HARNESS)

    def test_an_error_in_a_helper_does_not_let_the_push_through(self):
        with mock.patch.object(h, "_git_out", side_effect=ValueError("undecodable")):
            self.assertIn(self.WHY, h.decide("git push origin HEAD", STOCK) or "")
            self.assertIn(self.WHY, h.decide("git push", STOCK) or "")
        with mock.patch.object(h, "parse", side_effect=ValueError("boom")), \
                mock.patch.object(h, "_git_out", side_effect=ValueError("undecodable")):
            self.assertIn(self.WHY, h.decide("git push origin main", STOCK) or "")

    # ---- the fourth Opus check (14 Dec 2026) ----
    def test_a_checkout_of_a_path_or_a_missing_branch_changes_nothing(self):
        self.refused(self.WHY, "git checkout STATE.json && git push", "git checkout . && git push",
                     "git checkout HEAD file && git push origin HEAD", "git switch story/nonexistent; git push origin HEAD",
                     cwd=STOCK)
        git(STOCK, "branch", "-f", "story/A", "main")
        self.refused(self.WHY, "git switch story/A && git switch - && git push",
                     "git checkout story/A && git checkout @{-1} && git push", cwd=STOCK)
        # the hook cannot tell that a checkout of an existing branch worked: it goes by the branch it sees
        self.refused(self.WHY, "git checkout story/A && git push", cwd=STOCK)

    def test_a_folder_made_on_the_same_line_is_judged_by_nothing_it_can_read(self):
        self.refused(self.WHY, "git clone git@github.com:o/StockAgent.git /tmp/not-here-sa && cd /tmp/not-here-sa && git push",
                     "cd /tmp/not-here-sa2 && git push origin HEAD", cwd=HARNESS)

    def test_a_push_option_value_that_ends_in_n_is_not_a_dry_run(self):
        self.refused(self.WHY, "git push -on origin main", "git push -qon origin main", cwd=STOCK)
        self.allowed("git push -qn origin main", "git push -nq origin main", cwd=STOCK)

    def test_saved_settings_count_after_a_checkout_too(self):
        git(STOCK, "branch", "-f", "story/A", "main")
        git(STOCK, "config", "push.default", "matching")
        self.addCleanup(git, STOCK, "config", "--unset", "push.default")
        self.refused(self.WHY, "git checkout story/A && git push", cwd=STOCK)

    def test_a_remote_changed_on_the_same_line_is_judged_by_its_new_address(self):
        sa = "git@github.com:o/StockAgent.git"
        self.refused(self.WHY, f"git remote add sa {sa} && git push sa main",
                     f"git remote set-url origin {sa} && git push origin main",
                     f"git -c remote.x.url={sa} push x main", f"git -c remote.origin.pushurl={sa} push origin main",
                     cwd=HARNESS)

    def test_ordinary_story_branch_work_is_not_blocked_by_config_reads_and_branch_setup(self):
        self.on_story_branch()
        self.allowed("git branch -u origin/story/HARNESS-5 && git push", "git branch --set-upstream-to=origin/story/HARNESS-5 && git push",
                     "git config push.autoSetupRemote true && git push", "git config user.email x@y && git push",
                     "git config get push.default && git push", 'git push origin "story/$ID"',
                     'git push origin "HEAD:story/$ID"', cwd=STOCK)
        self.refused(self.WHY, "git config push.default matching && git push",
                     "git config remote.origin.push ':' && git push", cwd=STOCK)

    # ---- the fifth Opus check (14 Dec 2026); written after the code change it asked for ----
    def test_a_checkout_of_a_branch_with_paths_or_patch_does_not_move_the_branch(self):
        git(STOCK, "branch", "-f", "story/A", "main")
        self.refused(self.WHY, "git checkout story/A STATE.json && git push", "git checkout story/A -- STATE.json && git push",
                     "git checkout -p story/A && git push", "git checkout --patch story/A && git push", cwd=STOCK)

    def test_a_checkout_that_may_fail_does_not_vouch_for_the_push_after_it(self):
        self.refused(self.WHY, "git checkout -b story/NEW; git push", "git checkout -b story/NEW || git push",
                     "git checkout -b story/NEW & git push", cwd=STOCK)
        self.allowed("git checkout -b story/NEW && git push -u origin HEAD", cwd=STOCK)

    def test_a_checkout_in_another_folder_or_a_subshell_does_not_move_this_one(self):
        self.refused(self.WHY, "git -C /tmp/other checkout -b story/NEW && git push",
                     "(git checkout -b story/NEW) && git push", "(git checkout -b story/NEW; true) && git push",
                     "cd /tmp/other && git checkout -b story/NEW && cd - && git push", cwd=STOCK)

    def test_saved_push_settings_written_by_any_form_of_git_config_count(self):
        self.on_story_branch()
        self.refused(self.WHY, "git config --file .git/config push.default matching && git push",
                     "git config -f .git/config push.default matching && git push",
                     "git config --type=bool push.default matching && git push",
                     "git config --local --replace-all remote.origin.push ':' && git push", cwd=STOCK)
        self.allowed("git config --local user.name x && git push", "git config --file x.cfg user.name y && git push",
                     cwd=STOCK)

    def test_a_remote_address_set_by_git_config_is_judged_by_its_new_value(self):
        sa = "git@github.com:o/StockAgent.git"
        self.refused(self.WHY, f"git config remote.origin.url {sa} && git push origin main",
                     f"git config --local remote.origin.pushurl {sa} && git push origin main", cwd=HARNESS)

    # ---- the sixth Opus check (14 Dec 2026): tests first, they failed before the fixes ----
    def test_a_subshell_or_command_substitution_after_a_main_checkout_does_not_hide_it(self):
        self.on_story_branch()
        self.refused(self.WHY, 'git checkout main && git merge --no-ff story/X -m "$(cat file)" && git push',
                     'git checkout main && echo "$(date)" && git push',
                     'git checkout main && git push origin "$(git branch --show-current)"',
                     "(git checkout main) && git push", "(git checkout main); git push", cwd=STOCK)

    def test_a_main_checkout_in_one_folder_counts_for_a_push_in_another_folder_of_the_worktree(self):
        self.on_story_branch()
        os.makedirs(os.path.join(STOCK, "sub"), exist_ok=True)
        self.refused(self.WHY, "git checkout main && cd sub && git push", "git checkout main && git -C sub push",
                     cwd=STOCK)
        self.refused(self.WHY, "git -C .. checkout main && git push", cwd=os.path.join(STOCK, "sub"))

    def test_abbreviated_mirror_branches_and_no_dry_run_still_count(self):
        self.on_story_branch()
        self.refused(self.WHY, "git push --b origin",
                     "git push --dry-run --no-dr origin main", cwd=STOCK)
        self.refused("force push", "git push --m origin", "git push --mi origin", cwd=STOCK)

    def test_a_checkout_of_files_or_a_patch_from_main_does_not_move_a_story_branch(self):
        self.on_story_branch()
        self.allowed("git checkout main STATE.json && git push origin HEAD", "git checkout -p main && git push origin HEAD",
                     "git checkout -- main && git push origin HEAD", cwd=STOCK)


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

    def test_a_push_of_stockagents_main_is_denied_through_the_hook(self):
        out = run({"tool_name": "Bash", "cwd": REPO, "tool_input": {"command": "git push origin main"}})
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")
        out = run({"tool_name": "Bash", "cwd": os.path.dirname(SRC), "tool_input": {"command": "git push origin main"}})
        self.assertEqual(out, "")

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
                self.assertIsNone(h.decide(c, HARNESS), c)


if __name__ == "__main__":
    unittest.main()
