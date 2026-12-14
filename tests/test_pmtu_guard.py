"""Offline tests of the pmtu-guard unit file."""
import configparser
from pathlib import Path
import re
import unittest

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


if __name__ == '__main__':
    unittest.main()
