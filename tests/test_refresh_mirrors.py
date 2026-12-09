"""Offline tests of the change report of refresh-mirrors.yml."""
from pathlib import Path
import unittest

from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar

ROOT = Path(__file__).resolve().parents[1]


class ChangeReportTests(unittest.TestCase):
    def changed(self, stdout):
        loader = DataLoader()
        play = loader.load_from_file(str(ROOT / 'playbooks/refresh-mirrors.yml'), trusted_as_template=True)[0]
        task = next(task for task in play['tasks'] if task.get('register') == 'mirror_rank')
        templar = Templar(loader=loader, variables={'mirror_rank': {'stdout': stdout}})
        return templar.evaluate_conditional(task['changed_when'])

    def test_rank_reports_changed_only_when_a_mirrorlist_was_reordered(self):
        # rank_mirrors.py prints the measured speeds, then REORDERED or UNCHANGED.
        speeds = 'mirrorlist   12.50 MB/s https://mirror.example.invalid/$repo/os/$arch\n'
        self.assertIs(self.changed(speeds + 'REORDERED\n'), True)
        self.assertIs(self.changed(speeds + 'UNCHANGED\n'), False)


if __name__ == '__main__':
    unittest.main()
