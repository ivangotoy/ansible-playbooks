"""Offline tests of the structure of cluster-perf-tuning.yml."""
from pathlib import Path
import unittest

from ansible.parsing.dataloader import DataLoader
from ansible.template import Templar
import yaml

ROOT = Path(__file__).resolve().parents[1]
PLAYS = yaml.safe_load((ROOT / 'playbooks/cluster-perf-tuning.yml').read_text())
# The values the playbook applied before they moved to group_vars.
SYSCTL = [
    {'key': 'net.core.rmem_max', 'value': '134217728'},
    {'key': 'net.core.wmem_max', 'value': '134217728'},
    {'key': 'net.core.rmem_default', 'value': '67108864'},
    {'key': 'net.core.wmem_default', 'value': '67108864'},
    {'key': 'net.ipv4.tcp_rmem', 'value': '4096 87380 134217728'},
    {'key': 'net.ipv4.tcp_wmem', 'value': '4096 65536 134217728'},
    {'key': 'net.core.netdev_max_backlog', 'value': '16384'},
    {'key': 'net.ipv4.tcp_slow_start_after_idle', 'value': '0'},
]


class SysctlTests(unittest.TestCase):
    def loop(self, **overrides):
        loader = DataLoader()
        variables = loader.load_from_file(str(ROOT / 'group_vars/kubernetes.yml'), trusted_as_template=True)
        play = loader.load_from_file(str(ROOT / 'playbooks/cluster-perf-tuning.yml'), trusted_as_template=True)[0]
        task = next(task for task in play['tasks'] if 'ansible.posix.sysctl' in task)
        return Templar(loader=loader, variables=dict(variables, **overrides)).template(task['loop'])

    def test_group_vars_apply_the_same_values_in_the_same_order(self):
        self.assertEqual(self.loop(), SYSCTL)

    def test_values_are_tuned_in_group_vars(self):
        self.assertEqual(self.loop(cluster_perf_sysctl={'net.core.rmem_max': '268435456'}),
                         [{'key': 'net.core.rmem_max', 'value': '268435456'}])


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
