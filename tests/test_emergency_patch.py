"""Offline tests of the structure of emergency-patch.yml."""
from pathlib import Path
import configparser
import unittest

from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar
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


class RebootNeededTests(unittest.TestCase):
    def needed(self, marker, kernel):
        loader = DataLoader()
        play = loader.load_from_file(str(ROOT / 'playbooks/emergency-patch.yml'), trusted_as_template=True)[0]
        templar = Templar(loader=loader, variables=dict(
            emergency_patch_marker={'stat': {'exists': marker}},
            emergency_patch_kernel_stat={'stat': {'exists': kernel}}))
        return templar.template(play['vars']['emergency_patch_reboot_needed'])

    def test_marker_or_a_replaced_running_kernel_needs_a_reboot(self):
        for marker, kernel, expected in ((False, True, False), (True, True, True), (False, False, True),
                                         (True, False, True)):
            with self.subTest(marker=marker, kernel=kernel):
                self.assertIs(self.needed(marker, kernel), expected)


class SummaryTests(unittest.TestCase):
    def summary(self, upgrade):
        loader = DataLoader()
        play = loader.load_from_file(str(ROOT / 'playbooks/emergency-patch.yml'), trusted_as_template=True)[0]
        task = next(task for task in play['tasks'] if task['name'] == 'Show the result per host')
        templar = Templar(loader=loader, variables=dict(
            play['vars'], **task.get('vars', {}), inventory_hostname='alder', emergency_patch_upgrade=upgrade,
            emergency_patch_marker={'stat': {'exists': False}}, emergency_patch_kernel_stat={'stat': {'exists': True}}))
        return templar.template(task['ansible.builtin.debug']['msg'])

    def test_summary_names_the_upgraded_packages(self):
        self.assertEqual(self.summary({'changed': True, 'packages': ['curl', 'openssl']}),
                         'alder: 2 packages upgraded: curl openssl, reboot needed: no')

    def test_summary_of_a_host_without_upgrades(self):
        self.assertEqual(self.summary({'changed': False, 'msg': 'Nothing to upgrade'}),
                         'alder: 0 packages upgraded, reboot needed: no')


class PackageCheckTests(unittest.TestCase):
    def runs(self, **facts):
        loader = DataLoader()
        block = loader.load_from_file(str(ROOT / 'playbooks/tasks/emergency-patch-check.yml'), trusted_as_template=True)[0]
        templar = Templar(loader=loader, variables=dict(block['vars'], **facts))
        return templar.evaluate_conditional(block['when'])

    def test_check_runs_only_when_packages_are_named(self):
        self.assertIs(self.runs(), False)
        self.assertIs(self.runs(patch_packages='openssl, curl'), True)

    def test_empty_package_list_does_not_check_every_package(self):
        for value in ('', ' , ', ','):
            with self.subTest(value=value):
                self.assertIs(self.runs(patch_packages=value), False)


if __name__ == '__main__':
    unittest.main()
