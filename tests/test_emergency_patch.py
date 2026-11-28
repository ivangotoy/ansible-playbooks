"""Offline tests of the structure of emergency-patch.yml."""
from pathlib import Path
import configparser
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
PLAYS = yaml.safe_load((ROOT / 'playbooks/emergency-patch.yml').read_text())


def modules(play):
    tasks = play['tasks'] + yaml.safe_load((ROOT / 'playbooks/tasks/emergency-patch-check.yml').read_text())
    return [key for task in tasks + [t for task in tasks for t in task.get('block', [])] for key in task if '.' in key]


class EmergencyPatchTests(unittest.TestCase):
    def test_service_hosts_get_a_full_sync_upgrade_without_restart_or_reboot(self):
        play = PLAYS[0]
        self.assertEqual(play['hosts'], 'emergency_patch')
        upgrade = play['tasks'][0]['community.general.pacman']
        self.assertEqual(upgrade, {'update_cache': True, 'upgrade': True})
        for module in modules(play):
            with self.subTest(module=module):
                self.assertNotIn(module, ('ansible.builtin.reboot', 'ansible.builtin.systemd_service',
                                          'ansible.builtin.service', 'ansible.builtin.systemd'))

    def test_kubernetes_nodes_use_the_rolling_node_update(self):
        self.assertEqual(PLAYS[1]['ansible.builtin.import_playbook'], 'kubernetes-nodes-update-v2.yml')

    def test_package_check_runs_in_the_service_play_and_after_the_node_update(self):
        for play in (PLAYS[0], PLAYS[2]):
            with self.subTest(play=play['name']):
                self.assertEqual(play['tasks'][-1]['ansible.builtin.import_tasks'], 'tasks/emergency-patch-check.yml')
        self.assertEqual(PLAYS[2]['hosts'], 'kubernetes')

    def test_inventory_group_holds_alder_and_the_local_control_host(self):
        inventory = configparser.ConfigParser(allow_no_value=True, delimiters=(' ',))
        inventory.read(ROOT / 'inventory.ini')
        self.assertEqual(set(inventory['emergency_patch']), {'alder', 'aimax'})
        self.assertIn('ansible_connection=local', inventory['emergency_patch']['aimax'])
        self.assertEqual(set(inventory['webservers']), {'chia', 'alder'})


if __name__ == '__main__':
    unittest.main()
