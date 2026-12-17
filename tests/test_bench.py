#!/usr/bin/env python3
"""bench.py (EFF-50 step 3): the planted copy and what `verify` calls sound."""
import os, subprocess, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bench
import bench_tasks

SRC = '''def mark(*values):
    return lambda f: f

X = 1

@mark('n', [1,
            2])
def test_a(n):
    assert n

def test_b():
    assert X

class TestC:
    def test_only(self):
        assert 1

class TestD:
    y = 2

    def test_one(self):
        assert 1

    def test_two(self):
        assert 2
'''


class CutTests(unittest.TestCase):
    def names(self, source):
        ns = {}
        exec(compile(source, 'x', 'exec'), ns)
        out = {k for k in ns if k.startswith('test_')}
        for c in ('TestC', 'TestD'):
            out |= {f'{c}::{k}' for k in vars(ns[c]) if k.startswith('test_')}
        return out

    def test_cuts_a_decorated_function_whole_and_leaves_the_rest(self):
        out = bench.cut_tests(SRC, ['test_a'])
        self.assertNotIn("@mark", out)
        self.assertEqual(self.names(out), {'test_b', 'TestC::test_only', 'TestD::test_one', 'TestD::test_two'})

    def test_a_method_and_an_emptied_class(self):
        out = bench.cut_tests(SRC, ['TestC::test_only', 'TestD::test_two'])
        self.assertEqual(self.names(out), {'test_a', 'test_b', 'TestD::test_one'})

    def test_a_name_that_is_not_there_raises(self):
        with self.assertRaises(ValueError):
            bench.cut_tests(SRC, ['test_one'])                   # it is TestD::test_one


class Plant(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def write(self, name, data):
        with open(os.path.join(self.tmp.name, name), 'wb') as fh:
            fh.write(data)

    def read(self, name):
        with open(os.path.join(self.tmp.name, name), 'rb') as fh:
            return fh.read()

    def test_edits_keep_the_files_line_endings(self):
        self.write('a.py', b'def f():\r\n    return 1\r\n')
        bench.plant(self.tmp.name, {'id': 'x', 'edits': [('a.py', 'f():\n    return 1\n', 'f():\n    return 2\n')]})
        self.assertEqual(self.read('a.py'), b'def f():\r\n    return 2\r\n')

    def test_an_edit_must_match_exactly_once(self):
        self.write('a.py', b'x = 1\nx = 1\n')
        for old in ('x = 1\n', 'x = 3\n'):
            with self.assertRaises(ValueError):
                bench.plant(self.tmp.name, {'id': 'x', 'edits': [('a.py', old, 'x = 2\n')]})
        self.assertEqual(self.read('a.py'), b'x = 1\nx = 1\n')


class WithoutNewTests(unittest.TestCase):
    OLD = 'X = 1\n\ndef test_a():\n    assert X\n\nclass TestC:\n    def test_c(self):\n        pass\n'

    def test_new_functions_methods_and_classes_go_and_changed_ones_stay(self):
        new = ('X = 2\n\ndef test_a():\n    assert X == 2\n\ndef test_b():\n    assert 0\n\n'
               'class TestC:\n    def test_c(self):\n        pass\n\n    def test_d(self):\n        assert 0\n\n'
               'class TestN:\n    y = 1\n\n    def test_e(self):\n        assert 0\n')
        out = bench.without_new_tests(self.OLD, new)
        self.assertEqual(bench.test_names(out), ({'test_a', 'TestC::test_c'}, {'TestC'}))
        self.assertIn('assert X == 2', out)
        self.assertNotIn('TestN', out)

    def test_a_file_with_nothing_new_is_untouched(self):
        self.assertEqual(bench.without_new_tests(self.OLD, self.OLD), self.OLD)


class Imports(unittest.TestCase):
    def test_a_test_that_imports_a_changed_module_is_found_however_it_is_written(self):
        modules = bench.modules_of(['core/a/b.py', 'src/backend/shared/schemas/p.py', 'tests/x.py', 'docs/y.md'])
        for source in ('import core.a.b', 'from core.a import b', 'def f():\n    from core.a.b import g',
                       'from shared.schemas.p import Q'):
            self.assertTrue(bench.imports_of(source) & modules, source)
        self.assertFalse(bench.imports_of('from core.a import c') & modules)


GOOD = 'def f(n):\n    return n if n > 0 else 0\n'
TEST = ('from mod import f\n\ndef test_positive():\n    assert f(2) == 2\n\n'
        'def test_negative():\n    assert f(-2) == 0\n')


class VerifyStory(unittest.TestCase):
    """verify_story on a small repository of its own, run with the project's Python."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = os.path.join(self.tmp.name, 'repo')
        self.root = os.path.join(self.tmp.name, 'copies')
        os.makedirs(os.path.join(self.repo, 'tests'))
        os.makedirs(os.path.join(self.repo, 'docs/planning/PI-2026-09/stories'))
        os.makedirs(self.root)
        self.git('init', '-q', '-b', 'main')
        self.write('.git/info/exclude', '/.stockai\n')
        self.write('docs/planning/PI-2026-09/stories/T-1.md', 'card\n')
        self.write('mod.py', 'def f(n):\n    return n\n')
        self.write('conftest.py', '')
        self.commit('parent')
        self.write('mod.py', GOOD)
        self.write('tests/test_mod.py', TEST)
        self.write('docs/planning/PI-2026-09/evidence.md', 'receipt\n')
        os.makedirs(os.path.join(self.repo, 'config'))
        self.write('config/milestones.yaml', 'watches: [T-1-W1]\n')
        self.sha = self.commit('the story')
        os.symlink(os.path.join(bench.rp.REPO, '.stockai'), os.path.join(self.repo, '.stockai'))

    def git(self, *args):
        return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *args], cwd=self.repo,
                              capture_output=True, text=True, check=True).stdout.strip()

    def write(self, name, text):
        with open(os.path.join(self.repo, name), 'w') as fh:
            fh.write(text)

    def commit(self, message):
        self.git('add', '-A')
        self.git('commit', '-q', '-m', message)
        return self.git('rev-parse', 'HEAD')

    def run_verify(self, faults, sha=None):
        with mock.patch.dict(bench.TASKS, {'T-1': {'commit': sha or self.sha, 'lane': 'light'}}), \
                mock.patch.dict(bench.FAULTS, {'T-1': faults}):
            return bench.verify_story(self.repo, 'T-1', self.root)

    def fault(self, old, new):
        return {'id': 'f', 'edits': [('mod.py', old, new)]}

    def copy(self, fault=None):
        with mock.patch.dict(bench.TASKS, {'T-1': {'commit': self.sha, 'lane': 'light'}}):
            facts = bench.facts_of(self.repo, 'T-1')
        dest = bench.copy_of(self.repo, facts, self.root)
        self.addCleanup(bench.rp.remove_copy, dest)
        bench.plant_copy(self.repo, facts, dest, fault)
        return facts, dest

    def test_a_sound_fault(self):
        self.assertEqual(self.run_verify([self.fault('else 0', 'else n')]), [])

    def test_a_fault_no_hidden_test_sees_is_not_sound(self):
        self.assertEqual(self.run_verify([self.fault('n > 0', 'n >= 0')]), ['f: no hidden test sees it'])

    def test_a_fault_the_copys_own_tests_see_is_not_sound(self):
        self.write('tests/test_old.py', 'from mod import f\n\ndef test_old():\n    assert f(3) == 3\n')
        self.sha = self.commit('a test that stays')                  # the story now is this commit ...
        self.write('mod.py', GOOD + '\ndef g():\n    return 1\n')
        self.write('tests/test_g.py', 'from mod import g\n\ndef test_g():\n    assert g()\n')
        self.sha = self.commit('the next story')                     # ... and then this one
        out = self.run_verify([self.fault('return n if n > 0 else 0', 'return 0')])
        self.assertTrue(any("the copy's own tests see it" in x and 'tests/test_old.py::test_old' in x for x in out), out)

    def test_a_fault_a_guard_names_is_not_sound(self):
        self.write('.git/info/exclude', '/.stockai\n/scripts\n')
        os.makedirs(os.path.join(self.repo, 'scripts/ci'))
        self.write('scripts/ci/check_deletions.py', "import sys\nsys.exit('else n' in open('mod.py').read())\n")
        self.git('add', '-f', 'scripts')
        self.git('commit', '-q', '--amend', '--no-edit')
        self.sha = self.git('rev-parse', 'HEAD')
        out = self.run_verify([self.fault('else 0', 'else n')])
        self.assertIn("f: a guard names it: ['scripts/ci/check_deletions.py']", out)

    def test_the_planted_copy_is_one_commit_without_the_new_tests_or_the_unfaulted_file(self):
        facts, dest = self.copy(self.fault('else 0', 'else n'))
        self.assertFalse(os.path.exists(os.path.join(dest, 'tests/test_mod.py')))
        self.assertEqual(bench.rp.git(dest, 'rev-list', '--count', f"{facts['parent']}..HEAD").strip(), '1')
        self.assertEqual(bench.rp.git(dest, 'status', '--porcelain'), '')
        good = self.git('rev-parse', f'{self.sha}:mod.py')
        self.assertNotIn(good, bench.rp.git(dest, 'cat-file', '--batch-check', '--batch-all-objects'))

    def test_a_test_file_with_a_byte_order_mark_is_read(self):
        self.write('tests/test_old.py', '\ufefffrom mod import f\n\ndef test_old():\n    assert f(3) == 3\n')
        self.sha = self.commit('a marked file')
        self.write('tests/test_old.py', '\ufefffrom mod import f\n\ndef test_old():\n    assert f(3) == 3\n\n'
                                        'def test_new():\n    assert 0\n')
        self.write('mod.py', GOOD + '\n')
        self.sha = self.commit('a story that adds to it')
        _, dest = self.copy()
        with open(os.path.join(dest, 'tests/test_old.py'), 'rb') as fh:
            body = fh.read()
        self.assertTrue(body.startswith(b'\xef\xbb\xbf'))
        self.assertNotIn(b'test_new', body)

    def test_reset_removes_ignored_files_and_keeps_the_link(self):
        facts, dest = self.copy()
        with open(os.path.join(dest, '.git/info/exclude'), 'a') as fh:
            fh.write('/left\n')
        open(os.path.join(dest, 'left'), 'w').close()
        bench.reset(dest, facts)
        self.assertFalse(os.path.exists(os.path.join(dest, 'left')))
        self.assertTrue(os.path.islink(os.path.join(dest, '.stockai')))

    def test_a_story_that_removes_a_file_is_not_a_task(self):
        os.unlink(os.path.join(self.repo, 'conftest.py'))
        sha = self.commit('a removal')
        with self.assertRaises(ValueError):
            bench.built_files(self.repo, bench.rp.story_facts(self.repo, 'T-1', sha))

    def test_tests_that_pass_without_the_story_are_not_hidden_tests(self):
        self.write('tests/test_mod.py', 'def test_x():\n    pass\n')
        sha = self.commit('a test that proves nothing')
        self.assertIn('T-1: the hidden tests pass without the story', self.run_verify([], sha))

    def test_the_records_of_a_story_are_not_part_of_its_solution(self):
        facts = bench.rp.story_facts(self.repo, 'T-1', self.sha)
        self.assertEqual(sorted(bench.built_files(self.repo, facts)), ['mod.py', 'tests/test_mod.py'])


class TheList(unittest.TestCase):
    """What the pass rule asks of the list (at least 8 tasks, 16 faults, both lanes)."""

    def test_size_and_lanes(self):
        self.assertGreaterEqual(len(bench_tasks.TASKS), 8)
        faults = [f for fs in bench_tasks.FAULTS.values() for f in fs]
        self.assertGreaterEqual(len(faults), 16)
        self.assertEqual(len({f['id'] for f in faults}), len(faults))
        self.assertEqual({t['lane'] for t in bench_tasks.TASKS.values()}, {'light', 'decision'})
        self.assertLessEqual(set(bench_tasks.FAULTS), set(bench_tasks.TASKS))
        for f in faults:
            self.assertTrue(f['edits'], f['id'])
            self.assertTrue(f['what'], f['id'])


if __name__ == '__main__':
    unittest.main()
