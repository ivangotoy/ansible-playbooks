"""Offline tests of pmtu-guard.yml, its unit file and its ruleset."""
import configparser
from pathlib import Path
import re
import unittest

from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar
import yaml

ROOT = Path(__file__).resolve().parents[1]


PLAY = yaml.safe_load((ROOT / 'playbooks/pmtu-guard.yml').read_text())[0]
RULES = (ROOT / 'playbooks/files/pmtuguard.nft').read_text()


def unit_file():
    unit = configparser.ConfigParser(strict=False, interpolation=None)
    unit.read(ROOT / 'playbooks/files/pmtuguard.service')
    return unit


class UnitTests(unittest.TestCase):
    def test_guard_loads_after_a_ruleset_that_may_flush_it(self):
        unit = unit_file()
        self.assertIn('nftables.service', unit['Unit']['After'].split())
        self.assertIn('network-pre.target', unit['Unit']['Before'].split())


    def test_unit_loads_the_installed_ruleset_and_stop_deletes_its_table(self):
        unit = unit_file()
        dest = {task['ansible.builtin.copy']['src']: task['ansible.builtin.copy']['dest']
                for task in PLAY['tasks'] if 'ansible.builtin.copy' in task}
        self.assertEqual(unit['Service']['ExecStart'], '/usr/bin/nft -f ' + dest['files/pmtuguard.nft'])
        self.assertEqual(dest['files/pmtuguard.service'], '/etc/systemd/system/pmtuguard.service')
        table = re.search(r'^table (inet \w+) \{', RULES, re.M).group(1)
        self.assertEqual(unit['Service']['ExecStop'], '/usr/bin/nft delete table ' + table)


class RulesetTests(unittest.TestCase):
    def test_ruleset_replaces_only_its_own_table(self):
        self.assertNotIn('flush ruleset', RULES)
        self.assertEqual(re.findall(r'^(?:table|delete table) (.+?)(?: \{)?$', RULES, re.M),
                         ['inet pmtuguard'] * 3)

    def test_drops_frag_needed_below_the_minimum_pmtu(self):
        # net.ipv4.route.min_pmtu defaults to 552; the next-hop MTU is bytes 6-7 of the ICMP header.
        self.assertRegex(RULES, r'icmp type destination-unreachable icmp code frag-needed @th,48,16 < 552 counter drop')


class HandlerTests(unittest.TestCase):
    def test_changed_files_restart_the_guard_through_a_handler_of_the_play(self):
        handlers = {handler['name'] for handler in PLAY['handlers']}
        copies = [task for task in PLAY['tasks'] if 'ansible.builtin.copy' in task]
        self.assertEqual(len(copies), 2)
        for task in copies:
            with self.subTest(task=task['name']):
                self.assertIn(task['notify'], handlers)
        restart = next(handler for handler in PLAY['handlers'] if handler['name'] == copies[0]['notify'])
        self.assertEqual(restart['ansible.builtin.systemd_service'],
                         {'name': 'pmtuguard', 'state': 'restarted', 'daemon_reload': True})


class TableCheckTests(unittest.TestCase):
    """A rerun loads the guard again when its table is gone while the oneshot unit stays active."""

    def restarts(self, rc):
        loader = DataLoader()
        play = loader.load_from_file(str(ROOT / 'playbooks/pmtu-guard.yml'), trusted_as_template=True)[0]
        handlers = {handler['name']: handler for handler in play['handlers']}
        table = re.search(r'^table (inet \w+) \{', RULES, re.M).group(1)
        result = []
        for task in play['tasks']:
            command = task.get('ansible.builtin.command', {})
            if command.get('argv') != ['nft', 'list', 'table'] + table.split():
                continue
            self.assertIs(task.get('check_mode'), False)
            self.assertIs(task.get('failed_when'), False)
            templar = Templar(loader=loader, variables={task['register']: {'rc': rc}})
            if templar.evaluate_conditional(task['changed_when']):
                result.append(handlers[task['notify']]['ansible.builtin.systemd_service'])
        return result

    def test_missing_table_restarts_the_guard(self):
        # nft list table exits 1 for a table that does not exist.
        self.assertEqual(self.restarts(1), [{'name': 'pmtuguard', 'state': 'restarted', 'daemon_reload': True}])

    def test_loaded_table_leaves_the_guard_alone(self):
        self.assertEqual(self.restarts(0), [])

    def test_table_is_checked_after_the_guard_is_started(self):
        names = [task['name'] for task in PLAY['tasks']]
        self.assertLess(names.index('Enable and start the guard'), names.index('Check that the guard table is loaded'))


if __name__ == '__main__':
    unittest.main()
