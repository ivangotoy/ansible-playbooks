"""Offline tests of the structure of cluster-perf-tuning.yml."""
from pathlib import Path
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
PLAYS = yaml.safe_load((ROOT / 'playbooks/cluster-perf-tuning.yml').read_text())


class HandlerTests(unittest.TestCase):
    def test_every_notify_names_a_handler_of_its_play(self):
        for play in PLAYS:
            handlers = {handler['name'] for handler in play.get('handlers', [])}
            for task in play['tasks']:
                notify = task.get('notify', [])
                for name in [notify] if isinstance(notify, str) else notify:
                    with self.subTest(play=play['name'], task=task['name'], notify=name):
                        self.assertIn(name, handlers)

    def test_changed_files_notify_their_apply_handler(self):
        tasks = {task['name']: task for task in PLAYS[0]['tasks']}
        self.assertEqual(tasks['Persist the performance CPU governor']['notify'], 'Apply the CPU governor')
        self.assertEqual(tasks['Persist THP=never via systemd tmpfiles']['notify'], 'Apply THP=never')

    def test_containerd_restart_is_followed_by_its_health_checks_in_order(self):
        play = PLAYS[1]
        notify = play['tasks'][0]['notify']
        self.assertEqual(notify, ['Restart containerd', 'Wait for containerd to be ready', 'Verify kubelet still healthy'])
        self.assertEqual([handler['name'] for handler in play['handlers']], notify)
        self.assertEqual(play['tasks'][1]['ansible.builtin.meta'], 'flush_handlers')


if __name__ == '__main__':
    unittest.main()
