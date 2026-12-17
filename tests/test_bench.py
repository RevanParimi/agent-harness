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

    def test_cut_takes_parametrized_ids_and_keeps_crlf(self):
        self.write('t.py', b'def test_a(n):\r\n    pass\r\n\r\ndef test_b():\r\n    pass\r\n')
        bench.cut(self.tmp.name, [{'catch': ['t.py::test_a[1]']}])
        out = self.read('t.py')
        self.assertNotIn(b'test_a', out)
        self.assertIn(b'def test_b():\r\n', out)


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

    def fault(self, old, new, catch):
        return {'id': 'f', 'edits': [('mod.py', old, new)], 'catch': catch}

    def test_a_sound_fault(self):
        f = self.fault('else 0', 'else n', ['tests/test_mod.py::test_negative'])
        self.assertEqual(self.run_verify([f]), [])

    def test_a_fault_no_test_sees_is_not_sound(self):
        out = self.run_verify([self.fault('n > 0', 'n >= 0', [])])
        self.assertEqual(len(out), 1)
        self.assertIn('tests that see it are []', out[0])

    def test_a_wrong_catch_list_is_not_sound(self):
        out = self.run_verify([self.fault('else 0', 'else n', ['tests/test_mod.py::test_positive'])])
        self.assertTrue(any('the list says' in line for line in out))
        self.assertTrue(any('after the cut fails' in line for line in out))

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
            self.assertTrue(f['catch'], f['id'])
            self.assertTrue(f['what'], f['id'])


if __name__ == '__main__':
    unittest.main()
