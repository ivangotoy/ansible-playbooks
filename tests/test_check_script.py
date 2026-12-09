"""Tests of scripts/check.sh with stub tools first in PATH; no real check runs."""
import os
import signal
import time
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ('python', 'ansible-playbook', 'ansible-lint', 'yamllint')
STUB = '''#!/bin/sh
echo "${0##*/} $*" >> "$CHECK_LOG"
[ -n "${CHECK_HOLD:-}" ] && : > "$CHECK_HOLD" && sleep 1
case "${0##*/} $*" in
  *"$CHECK_FAIL"*) [ -n "$CHECK_FAIL" ] && exit 1 ;;
esac
exit 0
'''


class CheckScriptTests(unittest.TestCase):
    def run_check(self, fail=''):
        with tempfile.TemporaryDirectory() as scratch:
            for tool in TOOLS:
                stub = Path(scratch, tool)
                stub.write_text(STUB)
                stub.chmod(0o755)
            log = Path(scratch, 'calls.log')
            env = dict(os.environ, PATH=scratch + os.pathsep + os.environ['PATH'],
                       CHECK_LOG=str(log), CHECK_FAIL=fail, TMPDIR=scratch)
            result = subprocess.run([str(ROOT / 'scripts/check.sh')], env=env, capture_output=True, text=True,
                                    check=False)
            return result, [call.strip() for call in log.read_text().splitlines()]

    def test_every_check_runs_and_a_clean_run_exits_zero(self):
        result, calls = self.run_check()
        self.assertEqual(result.returncode, 0, result.stdout)
        playbooks = sorted(path.name for path in (ROOT / 'playbooks').glob('*.yml'))
        syntax = sorted(call.split()[-1].split('/')[-1] for call in calls if '--syntax-check' in call)
        self.assertEqual(syntax, playbooks)
        self.assertIn('python -m unittest discover -s tests', calls)
        self.assertIn('ansible-lint', calls)
        self.assertTrue(any(call.startswith('yamllint ') for call in calls))
        self.assertTrue(any(call.startswith('python -m py_compile playbooks/files/') for call in calls))

    def test_any_failing_check_fails_the_run_and_the_later_checks_still_run(self):
        for fail in ('unittest', 'emergency-patch.yml', 'ansible-lint', 'yamllint', 'py_compile'):
            with self.subTest(fail=fail):
                result, calls = self.run_check(fail)
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn('FAILED', result.stdout)
                self.assertTrue(any('py_compile' in call for call in calls))

    def test_python_without_ansible_fails_the_unit_tests_with_one_message(self):
        result, calls = self.run_check('import ansible')
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn('python cannot import ansible and yaml', result.stdout)
        self.assertIn('FAILED: unittest', result.stdout)
        self.assertFalse(any('unittest discover' in call for call in calls))
        self.assertTrue(any('py_compile' in call for call in calls))

    def test_a_terminated_run_exits_143_and_removes_its_temporary_directory(self):
        with tempfile.TemporaryDirectory() as scratch:
            for tool in TOOLS:
                stub = Path(scratch, tool)
                stub.write_text(STUB)
                stub.chmod(0o755)
            hold = Path(scratch, 'started')
            env = dict(os.environ, PATH=scratch + os.pathsep + os.environ['PATH'],
                       CHECK_LOG=str(Path(scratch, 'calls.log')), CHECK_FAIL='', CHECK_HOLD=str(hold),
                       TMPDIR=scratch)
            proc = subprocess.Popen([str(ROOT / 'scripts/check.sh')], env=env, stdout=subprocess.DEVNULL,
                                    stderr=subprocess.DEVNULL)
            try:
                deadline = time.monotonic() + 10
                while not hold.exists() and time.monotonic() < deadline:
                    time.sleep(0.02)
                self.assertTrue(hold.exists(), 'check.sh never reached its first tool')
                proc.send_signal(signal.SIGTERM)
                self.assertEqual(proc.wait(timeout=10), 143)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
            self.assertEqual(list(Path(scratch).glob('ansible-playbooks-check.*')), [])


if __name__ == '__main__':
    unittest.main()
