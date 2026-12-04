"""Offline tests of the pmtu-guard unit file."""
import configparser
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class UnitTests(unittest.TestCase):
    def test_guard_loads_after_a_ruleset_that_may_flush_it(self):
        unit = configparser.ConfigParser(strict=False, interpolation=None)
        unit.read(ROOT / 'playbooks/files/pmtuguard.service')
        self.assertIn('nftables.service', unit['Unit']['After'].split())
        self.assertIn('network-pre.target', unit['Unit']['Before'].split())


if __name__ == '__main__':
    unittest.main()
