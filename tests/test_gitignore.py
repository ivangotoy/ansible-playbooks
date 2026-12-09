"""Tests that git refuses to track secret files and tool caches by default."""
from pathlib import Path
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('git'), 'git not installed')
class GitignoreTests(unittest.TestCase):
    def assert_ignored(self, path):
        result = subprocess.run(['git', 'check-ignore', '--no-index', '-q', path], cwd=ROOT, check=False)
        self.assertEqual(result.returncode, 0, path + ' is not ignored')

    def test_the_vault_file_of_the_readme_is_ignored(self):
        self.assert_ignored('vars/vault.yml')

    def test_vault_password_files_are_ignored(self):
        for path in ('.vault_pass', '.vault_pass.txt', 'vault_pass.txt', 'site.vault_pass'):
            with self.subTest(path=path):
                self.assert_ignored(path)

    def test_tool_caches_are_ignored(self):
        for path in ('.ansible/roles/example/tasks/main.yml', '.pytest_cache/README.md'):
            with self.subTest(path=path):
                self.assert_ignored(path)

    def test_playbooks_and_tests_stay_tracked(self):
        for path in ('playbooks/emergency-patch.yml', 'group_vars/kubernetes.yml', 'tests/test_gitignore.py'):
            with self.subTest(path=path):
                result = subprocess.run(['git', 'check-ignore', '--no-index', '-q', path], cwd=ROOT, check=False)
                self.assertEqual(result.returncode, 1, path + ' is ignored')


if __name__ == '__main__':
    unittest.main()
