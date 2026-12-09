"""Tests that git refuses to track secret files and tool caches by default."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipUnless(shutil.which('git'), 'git not installed')
class GitignoreTests(unittest.TestCase):
    # A repository of its own holding only this .gitignore: the answer is the
    # same in a clone, in an archive download without .git and inside another
    # repository.
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.repo = directory.name
        subprocess.run(['git', 'init', '-q', cls.repo], check=True)
        shutil.copyfile(ROOT / '.gitignore', Path(cls.repo, '.gitignore'))

    def ignored(self, path):
        result = subprocess.run(['git', 'check-ignore', '--no-index', '-q', path], cwd=self.repo, check=False)
        self.assertIn(result.returncode, (0, 1), 'git check-ignore failed for ' + path)
        return result.returncode == 0

    def assert_ignored(self, path):
        self.assertTrue(self.ignored(path), path + ' is not ignored')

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
                self.assertFalse(self.ignored(path), path + ' is ignored')


if __name__ == '__main__':
    unittest.main()
