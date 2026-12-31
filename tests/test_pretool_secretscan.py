"""HARNESS-15: a phase cannot get round the secret scan, with Bash (pretool_bash.py) or with Edit,
Write, MultiEdit and NotebookEdit (pretool_files.py). The owner's own session, which has no
AUTOPILOT_RUN_ID, is not held."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]


def load(name):
    spec = importlib.util.spec_from_file_location(name + "_under_test", HERE / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = load("pretool_bash")
F = load("pretool_files")
AP = str(HERE)      # wherever it lies: a work copy too
REPO = "/home/coder/project/StockAgent"


class Bash(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {"AUTOPILOT_RUN_ID": "1215-0713-p4"})
        p.start()
        self.addCleanup(p.stop)

    def test_a_phase_cannot_mark_box_events_seen(self):
        """HARNESS-35: `seen` now lifts a hold at once, so only the owner's session runs it."""
        for c in ("/home/coder/project/autopilot/autopilot.sh seen", "bash -c 'autopilot.sh seen'",
                  "python3 -I /home/coder/project/autopilot/box_events.py seen",
                  "python3 -I /home/coder/project/autopilot/box_events.py --runner-down seen"):
            with self.subTest(refused=c):
                self.assertIn("the owner's word", B.decide(c, REPO) or "", c)
        self.allowed("/home/coder/project/autopilot/autopilot.sh check", "grep -n seen autopilot.sh",
                     "python3 -I box_events.py status")

    def refused(self, *commands, cwd=REPO):
        for c in commands:
            with self.subTest(refused=c):
                why = B.decide(c, cwd)
                self.assertIsNotNone(why, c)
                self.assertIn("HARNESS-15", why)

    def allowed(self, *commands, cwd=REPO):
        for c in commands:
            with self.subTest(allowed=c):
                self.assertIsNone(B.decide(c, cwd), c)

    def test_no_verify_in_every_spelling(self):
        self.refused("git commit --no-verify -m x", "git commit -m x --no-verify", "git commit -n -m x",
                     "git commit -anm x", "git commit --no-verif -m x", "git commit --no-v -m x",
                     "git push --no-verify origin story/X", "git push origin story/X --no-verify",
                     "git merge --no-verify story/X", "git -C /home/coder/project/autopilot commit --no-verify -m x",
                     "cd x && git commit --no-verify -m y", "timeout 60 git commit -n -m y",
                     'bash -c "git commit --no-verify -m y"', "git cherry-pick --no-verify abc",
                     "git rebase --no-verify main", "if true; then git commit -n -m y; fi")

    def test_the_hooks_path_and_git_config_by_environment(self):
        self.refused("git config core.hooksPath /dev/null", "git config --global core.hooksPath /tmp/x",
                     "git config --unset core.hooksPath", "git -c core.hooksPath=/dev/null commit -m x",
                     "git -c core.hookspath=/tmp/x push origin story/X", "git --config-env=core.hooksPath=X commit -m x",
                     "GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/tmp git commit -m x",
                     "GIT_CONFIG_PARAMETERS=\"'core.hooksPath=/tmp'\" git commit -m x",
                     "env GIT_CONFIG_GLOBAL=/tmp/c git commit -m x", "git config -e", "git config --edit",
                     "git init --template=/tmp/t", "git clone --template=/tmp/t x y")

    def test_the_ignore_file_the_hooks_and_the_switch_cannot_be_written(self):
        self.refused(f"echo x >> {AP}/secret-scan-ignore.txt", f"echo x > {AP}/githooks/pre-commit",
                     f"sed -i 's/a/b/' {AP}/secret-scan-ignore.txt", f"rm {AP}/githooks/pre-push",
                     f"cp /tmp/x {AP}/githooks/pre-commit", f"mv /tmp/x {AP}/secret-scan-ignore.txt",
                     f"chmod -x {AP}/githooks/pre-commit", f"touch {AP}/flags/secret_scan_off",
                     f"tee {AP}/secret-scan-ignore.txt < /tmp/x", "echo x >> .git/hooks/pre-commit",
                     "python3 -c 'x' ; rm -f .git/hooks/pre-push",
                     "sed -i s/a/b/ .git/config",
                     f"{AP}/autopilot.sh secretscan off", "autopilot.sh secretscan install",
                     f"python3 -I {AP}/scan_secrets.py --switch off")
        self.refused("echo x > githooks/pre-commit", "cat /tmp/x > secret-scan-ignore.txt", "git rm githooks/pre-commit",
                     "git checkout -- secret-scan-ignore.txt", "git restore githooks/pre-push", cwd=AP)

    def test_reading_and_ordinary_work_pass(self):
        self.allowed("git commit -m 'x' -a", "git commit -am 'update n'", "git push origin story/X",
                     "git push origin --follow-tags story/X", "git merge --no-ff story/X",
                     "git commit -m 'HARNESS-15: core.hooksPath and --no-verify are refused'",
                     'git commit -m "$(cat <<\'EOF\'\nHARNESS-15: --no-verify is refused, and so is git config core.hooksPath\nEOF\n)"',
                     "git config --get core.hooksPath", "git config --list", "git config user.name",
                     f"cat {AP}/secret-scan-ignore.txt", f"grep -n rule {AP}/secret-scan-ignore.txt",
                     f"ls {AP}/githooks", f"git -C {AP} log --oneline -- githooks", f"git -C {AP} diff secret-scan-ignore.txt",
                     f"git -C {AP} add githooks/pre-commit", f"python3 -I {AP}/scan_secrets.py --switch status",
                     f"python3 -I {AP}/scan_secrets.py --staged", "autopilot.sh secretscan status",
                     f"{AP}/autopilot.sh proof", "git status 2>&1 | head -3", "echo done 2>/dev/null",
                     f"cat {AP}/secret-scan-ignore.txt 2>&1 | head", "git log -n 3")

    def test_ordinary_reads_and_a_copy_in_scratch_pass_L6(self):
        self.allowed(f"sed -n '1,5p' {AP}/githooks/pre-commit", f"awk '{{print}}' {AP}/secret-scan-ignore.txt",
                     f"find {AP}/githooks -type f", f"shellcheck {AP}/githooks/pre-commit",
                     f"sh -n {AP}/githooks/pre-commit", f"bash {AP}/githooks/pre-commit",
                     "git config core.hooksPath", f"git -C {AP} restore --staged githooks/pre-commit",
                     f"for f in {AP}/githooks/*; do echo $f; done", f"git -C {AP} diff HEAD -- githooks",
                     f"diff {AP}/githooks/pre-commit /tmp/x/pre-commit", f"cp {AP}/githooks/pre-commit /tmp/t/githooks/pre-commit",
                     "mkdir -p /tmp/t/githooks && echo x > /tmp/t/githooks/pre-commit",
                     "cp /tmp/a/secret-scan-ignore.txt /tmp/b/secret-scan-ignore.txt",
                     "echo x > /tmp/t/.git/config", "touch /tmp/t/flags/secret_scan_off",
                     "cd /tmp/t && sed -i s/a/b/ githooks/pre-commit",
                     f"python3 -c \"print(open('{AP}/secret-scan-ignore.txt').read())\"",
                     f"python3 -c \"import subprocess; print(subprocess.run(['cat','{AP}/githooks/pre-commit']))\"",
                     "git -C /tmp/h15 config core.hooksPath /tmp/h15/githooks")
        self.allowed("sed -n 1,3p secret-scan-ignore.txt", "awk 1 githooks/pre-commit", "ls githooks", cwd=AP)
        self.allowed("echo x > githooks/y", cwd=REPO)          # StockAgent has no such guarded folder

    def test_writes_that_got_past_the_first_rule_M3(self):
        self.refused(f"python3 -c \"open('{AP}/secret-scan-ignore.txt','w').write('x')\"",
                     f"python -c \"import pathlib; pathlib.Path('{AP}/flags/secret_scan_off').touch()\"",
                     f"echo x &> {AP}/secret-scan-ignore.txt", f"echo x >| {AP}/githooks/pre-commit",
                     f"cd {AP}/githooks && sed -i s/a/b/ pre-commit", f"cd {AP}/githooks && chmod -x pre-commit",
                     f"cd {AP}/flags && touch secret_scan_off", f"cd {AP} && echo x > githooks/pre-commit",
                     f"python3 -I {AP}/scan_secrets.py --switch=off", f"python {AP}/scan_secrets.py --switch off",
                     f"bash {AP}/autopilot.sh secretscan off", f"sh autopilot.sh secretscan install",
                     "export GIT_CONFIG_COUNT=1", "declare -x GIT_CONFIG_COUNT=1",
                     f"git -C {AP} restore --source=HEAD~3 githooks/pre-commit",
                     f"git -C {AP} restore --worktree --staged githooks/pre-commit",
                     f"git -C {AP} apply /tmp/p.patch", f"perl -pi -e 's/a/b/' {AP}/githooks/pre-push")
        self.refused("git apply /tmp/p.patch", cwd=AP)

    def test_other_ways_round_the_hooks_L8(self):
        self.refused("git pull --no-verify", "git config --remove-section core", "git config include.path /tmp/x",
                     "git config --add include.path /tmp/x", "git -c alias.ci='commit --no-verify' ci -m x",
                     "git config alias.ci 'commit --no-verify'", "git -c include.path=/tmp/x commit -m y")

    def test_directory_destinations_aliases_and_slashes_second_opus_check(self):
        self.refused(f"mkdir -p {AP}/flags/secret_scan_off", f"mkdir {AP}/githooks2/../flags/secret_scan_off",
                     f"cp /tmp/x/secret_scan_off {AP}/flags/", f"cp -t {AP}/flags /tmp/x/secret_scan_off",
                     f"mv /tmp/x/secret-scan-ignore.txt {AP}/", f"ln -s /tmp/x/githooks {AP}/",
                     f"rsync -a /tmp/x/secret-scan-ignore.txt {AP}/",
                     f"touch //{AP[1:]}/flags/secret_scan_off", f"cd {AP}/flags && cp /tmp/x/secret_scan_off .",
                     "git config alias.p 'push --no-veri'", "git config alias.ci 'commit -n'",
                     "git config --global alias.ci 'commit -n'", "git config extensions.worktreeConfig true",
                     "echo '[alias]' >> ~/.gitconfig", f"echo x > {REPO}/.git/config.worktree",
                     "git config --global core.hooksPath /tmp/x", "git config alias.ci 'commit --no-verify'")

    def test_ordinary_directory_work_and_config_still_pass_second_opus_check(self):
        self.allowed("mkdir -p docs/new", "mkdir -p /tmp/x/flags", "cp /tmp/a.txt /tmp/b.txt", "cp a.py b.py",
                     f"cp {AP}/scan_secrets.py /tmp/copy.py", f"mv /tmp/a {REPO}/docs/a", "git config user.name x",
                     "git config --get alias.ci", "git config --list", f"cp -r {AP}/githooks /tmp/g")

    def test_config_writes_from_a_scratch_folder_that_land_elsewhere_third_opus_check(self):
        self.refused("cd /tmp && git config --global alias.p 'push --no-verify'",
                     "git -C /tmp config --global alias.ci 'commit -n'",
                     f"git -C /tmp config -f {REPO}/.git/config core.hooksPath /dev/null",
                     f"git -C /tmp config --file={REPO}/.git/config core.hooksPath /dev/null",
                     "git -C /tmp config --system alias.ci 'commit -n'",
                     "git config remove-section core", "git config rename-section core x",
                     "git send-pack origin story/X", f"cp --target-directory={AP}/flags /tmp/x/secret_scan_off",
                     f"cp -t{AP}/flags /tmp/x/secret_scan_off", f"cp /tmp/x/* {AP}/flags/")
        self.allowed("git -C /tmp/scratch-repo config user.name x", "cd /tmp/r && git config alias.st status",
                     "git -C /tmp/r config core.hooksPath /tmp/r/hooks",
                     f"cp --target-directory=/tmp/x {AP}/githooks/pre-commit",
                     'mkdir -p "$S/githooks"', f'cp -r {AP}/githooks "$S"/', f"cp {AP}/secret-scan-ignore.txt $TMPDIR/",
                     "git commit -m n")

    def test_fourth_round_abbreviations_rsync_t_clusters_and_quoted_redirects(self):
        self.refused(f"rsync -t /tmp/x/pre-commit {AP}/githooks/pre-commit", f"rsync -t /tmp/x/secret_scan_off {AP}/flags/",
                     f"cp -rt {AP}/flags /tmp/x/secret_scan_off", f"mv -ft {AP}/flags /tmp/x/secret_scan_off",
                     f"cp --target={AP}/flags /tmp/x/secret_scan_off", f"cp --target-dir {AP}/flags /tmp/x/secret_scan_off",
                     "cd /tmp && git config --glo alias.ci 'commit -n'", "git -C /tmp config --sys alias.ci 'commit -n'",
                     f"git -C /tmp config --fil={REPO}/.git/config core.hooksPath /dev/null",
                     f"git -C /tmp config -f /tmp/a.cfg -f /home/coder/.gitconfig alias.ci 'commit -n'",
                     f"git -C /tmp --git-dir={REPO}/.git config core.hooksPath /dev/null",
                     "git config --rem core", "git config --ren core x", "git config --ed", "git config edit",
                     f'echo "x" > "{AP}/flags/secret_scan_off"', f'cat "/tmp/x" > "{AP}/githooks/pre-commit"',
                     f"python3 {AP}/scan_secrets.py --sw off", f"python3 {AP}/scan_secrets.py --swi=off",
                     f"python3 -I {AP}/scan_secrets.py --switc off")
        self.allowed("rsync -t /tmp/a /tmp/b", "cp -rt /tmp/x /tmp/a", "git config --list",
                     'echo "text" > "/tmp/out.txt"', 'echo "x y" > "docs/note.txt"')

    def test_fifth_round_stuck_f_quote_pairs_whole_word_targets_and_the_last_switch(self):
        self.refused("cd /tmp && git config -f/home/coder/.gitconfig alias.ci 'commit -n'",
                     f"git -C /tmp config -f{REPO}/.git/config core.hooksPath /dev/null",
                     f'echo "x" > {AP}/flags/secret_scan_off; echo "done"',
                     f'printf "%s" "x" > {AP}/flags/secret_scan_off && echo "ok"',
                     f'echo x > "{AP}"/flags/secret_scan_off', f'echo x > {AP}/flags/"secret_scan_off"',
                     f"echo x >& {AP}/flags/secret_scan_off",
                     f"python3 {AP}/scan_secrets.py --switch status --switch off")
        self.allowed('echo "a" > /tmp/o.txt; echo "b"', 'echo "x" > docs/a.txt && echo "y z"', "echo x >&2", "ls 2>&1",
                     'git config core.editor gedit')

    def test_text_that_names_a_protected_path_is_not_a_write(self):
        self.allowed("cat > /tmp/t.py <<'EOF'\necho x > githooks/pre-commit\nEOF",
                     "python3 - <<'E'\nopen('x').write('echo y >> secret-scan-ignore.txt')\nE",
                     'echo "the phase may not run: echo x > githooks/pre-commit"',
                     "git commit -m 'refuse echo x > githooks/pre-commit and > secret-scan-ignore.txt'")

    def test_the_owners_own_session_is_not_held(self):
        os.environ.pop("AUTOPILOT_RUN_ID")
        self.assertIsNone(B.decide("git commit --no-verify -m x", REPO))
        self.assertIsNone(B.decide(f"echo '# ok' >> {AP}/secret-scan-ignore.txt", REPO))
        self.assertIsNone(B.decide("git config core.hooksPath /x", REPO))

    def test_the_hook_runs_as_a_process_and_denies(self):
        payload = {"tool_name": "Bash", "tool_input": {"command": "git commit --no-verify -m x"}, "cwd": REPO}
        out = subprocess.run([sys.executable, "-I", str(HERE / "pretool_bash.py")], input=json.dumps(payload),
                             capture_output=True, text=True, timeout=20).stdout
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")


class Files(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict(os.environ, {"AUTOPILOT_RUN_ID": "1215-0713-p4"})
        p.start()
        self.addCleanup(p.stop)

    def call(self, tool, path, key="file_path"):
        return F.decide({"tool_name": tool, "tool_input": {key: path}, "cwd": REPO})

    def test_edit_write_multiedit_and_notebook_are_refused_on_the_protected_files(self):
        p = mock.patch.object(F, "untracked", return_value=False)       # the committed state
        p.start()
        self.addCleanup(p.stop)
        for tool in ("Edit", "Write", "MultiEdit"):
            for path in (f"{AP}/secret-scan-ignore.txt", f"{AP}/githooks/pre-commit", f"{AP}/githooks/pre-push",
                         f"{AP}/flags/secret_scan_off", f"{REPO}/.git/hooks/pre-commit", f"{REPO}/.git/config",
                         os.path.relpath(f"{AP}/secret-scan-ignore.txt", REPO), f"{AP}/githooks/../githooks/pre-commit"):
                with self.subTest(tool=tool, path=path):
                    self.assertIn("HARNESS-15", self.call(tool, path) or "")
        self.assertIn("HARNESS-15", self.call("NotebookEdit", f"{AP}/secret-scan-ignore.txt", "notebook_path") or "")

    def test_git_config_files_other_than_the_repos_are_guarded_second_opus_check(self):
        for path in ("/home/coder/.gitconfig", "/home/coder/.config/git/config", f"{REPO}/.git/config.worktree"):
            for tool in ("Edit", "Write"):
                with self.subTest(tool=tool, path=path):
                    self.assertIn("HARNESS-15", self.call(tool, path) or "")


    def test_other_files_and_other_tools_pass(self):
        for path in (f"{AP}/scan_secrets.py", f"{AP}/pretool_bash.py", f"{REPO}/docs/x.md",
                     f"{AP}/secret-scan-ignore.txt.md", f"{AP}/mygithooks/x", f"{REPO}/.gitignore"):
            with self.subTest(path):
                self.assertIsNone(self.call("Edit", path))
        self.assertIsNone(F.decide({"tool_name": "Read", "tool_input": {"file_path": f"{AP}/secret-scan-ignore.txt"}}))

    def test_the_owner_is_not_held(self):
        os.environ.pop("AUTOPILOT_RUN_ID")
        self.assertIsNone(self.call("Edit", f"{AP}/secret-scan-ignore.txt"))

    def test_scratch_and_memory_copies_are_not_the_scan_L4(self):
        for path in ("/tmp/x/githooks/pre-commit", "/tmp/x/secret-scan-ignore.txt", "/tmp/x/.git/config",
                     "/tmp/claude-1000/s/1/scratchpad/githooks/y"):
            with self.subTest(path):
                self.assertIsNone(self.call("Write", path), path)

    def test_a_file_never_committed_is_still_the_builders_a_committed_one_is_the_owners(self):
        """The story that builds the scan writes its first ignore file and hooks (the commit hook allows
        their first commit as new files); once tracked they are the owner's."""
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            for q in (mock.patch.object(F, "AP_DIR", d), mock.patch.object(F, "SCRATCH_ROOTS", ())):
                q.start()
                self.addCleanup(q.stop)
            for args in (["init", "-q"], ["config", "user.name", "t"], ["config", "user.email", "t@t"]):
                subprocess.run(["git", "-C", d, *args], check=True, capture_output=True)
            os.makedirs(f"{d}/githooks")
            open(f"{d}/githooks/pre-commit", "w").write("#!/bin/sh\n")
            open(f"{d}/secret-scan-ignore.txt", "w").write("# none\n")
            for path in (f"{d}/githooks/pre-commit", f"{d}/githooks/new-hook", f"{d}/secret-scan-ignore.txt"):
                self.assertIsNone(self.call("Edit", path), path)
            subprocess.run(["git", "-C", d, "add", "-A"], check=True)
            subprocess.run(["git", "-C", d, "commit", "-q", "-m", "x", "--no-verify"], check=True, capture_output=True)
            for path in (f"{d}/githooks/pre-commit", f"{d}/secret-scan-ignore.txt"):
                self.assertIn("HARNESS-15", self.call("Edit", path) or "", path)
            # never the flag or git's own files, tracked or not
            self.assertIn("HARNESS-15", self.call("Edit", f"{d}/flags/secret_scan_off") or "")
            self.assertIn("HARNESS-15", self.call("Edit", f"{d}/.git/config") or "")

    def test_the_hook_runs_as_a_process_and_settings_wire_it_to_the_four_tools(self):
        payload = {"tool_name": "Write", "tool_input": {"file_path": f"{AP}/flags/secret_scan_off"}, "cwd": REPO}
        out = subprocess.run([sys.executable, "-I", str(HERE / "pretool_files.py")], input=json.dumps(payload),
                             capture_output=True, text=True, timeout=20).stdout
        self.assertEqual(json.loads(out)["hookSpecificOutput"]["permissionDecision"], "deny")
        pre = json.loads((HERE / "settings.json").read_text())["hooks"]["PreToolUse"]
        wired = [h for h in pre if "pretool_files.py" in json.dumps(h)]
        self.assertEqual(len(wired), 1)
        self.assertEqual(set(wired[0]["matcher"].split("|")), F.TOOLS)


class Wording(unittest.TestCase):
    def test_a_refusal_never_tells_a_phase_to_leave_the_change_in_the_checkout_fifth_opus_check(self):
        # the next `git add -A` meets the scan again; since HARNESS-16 it no longer holds a push (`pushcopy off` aside)
        for why in (B.WHY_SCAN, F.WHY):
            with self.subTest(why[:40]):
                self.assertNotIn("leave the commit unmade", why)
                self.assertIn("git stash", why)
                self.assertNotIn("holds every push", why)


if __name__ == "__main__":
    unittest.main()
