"""Offline tests of the Galaxy collection requirements."""
from pathlib import Path
import re
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]


class RequirementsTests(unittest.TestCase):
    def test_every_collection_is_pinned_to_one_version(self):
        collections = yaml.safe_load((ROOT / 'requirements.yml').read_text())['collections']
        self.assertTrue(collections)
        for collection in collections:
            with self.subTest(collection=collection):
                self.assertIsInstance(collection, dict)
                self.assertRegex(str(collection.get('version', '')), r'^==\d+\.\d+\.\d+$')


if __name__ == '__main__':
    unittest.main()
