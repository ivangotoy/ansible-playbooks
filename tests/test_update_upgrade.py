"""Offline tests of the OS grouping and the async limits in update-upgrade.yml."""
from pathlib import Path
import unittest

from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar
import yaml

ROOT = Path(__file__).resolve().parents[1]
PLAYS = yaml.safe_load((ROOT / 'playbooks/update-upgrade.yml').read_text())


class GroupingTests(unittest.TestCase):
    def groups(self, os_family):
        loader = DataLoader()
        play = loader.load_from_file(str(ROOT / 'playbooks/update-upgrade.yml'), trusted_as_template=True)[0]
        templar = Templar(loader=loader, variables={'ansible_facts': {'os_family': os_family}})
        return [task['ansible.builtin.group_by']['key'] for task in play['tasks']
                if templar.evaluate_conditional(task['when'])]

    def test_each_os_family_lands_in_the_group_of_its_upgrade_play(self):
        self.assertEqual(self.groups('Debian'), [PLAYS[1]['hosts']])
        self.assertEqual(self.groups('Archlinux'), [PLAYS[2]['hosts']])

    def test_other_os_families_are_not_upgraded(self):
        for os_family in ('RedHat', 'Suse', 'Alpine'):
            with self.subTest(os_family=os_family):
                self.assertEqual(self.groups(os_family), [])


class AsyncTests(unittest.TestCase):
    def test_debian_refreshes_the_cache_before_the_upgrade(self):
        tasks = PLAYS[1]['tasks']
        self.assertEqual(len(tasks), 2)
        self.assertTrue(tasks[0]['ansible.builtin.apt']['update_cache'])
        self.assertEqual(tasks[1]['ansible.builtin.apt']['upgrade'], 'dist')

    def test_upgrades_block_on_the_job_and_get_an_hour(self):
        for play in PLAYS[1:]:
            for task in play['tasks']:
                with self.subTest(task=task['name']):
                    self.assertGreater(task['poll'], 0)
                    self.assertNotIn('ignore_errors', task)
                    self.assertNotIn('failed_when', task)
        for task in (PLAYS[1]['tasks'][1], PLAYS[2]['tasks'][0]):
            self.assertGreaterEqual(task['async'], 3600)


if __name__ == '__main__':
    unittest.main()
