# Changelog

Notable changes to the playbooks, their variables and the checks. This repository has no releases or tags; changes before this file are in the git log.

## Unreleased

### Added
- `scripts/check.sh` runs every offline check (unit tests, syntax check of every playbook, `ansible-lint`, `yamllint`, `py_compile`) with the tools from `PATH` and exits 1 when any check failed.
- `kubernetes-nodes-update-v2.yml`: plan mode, `-e node_update_plan=true` (default `false`). Step 1 still syncs the package databases and downloads the pending packages, then each node's plan is printed: drain, reboot and why, resume, pending repository and AUR packages. No node is drained, upgraded or rebooted and no AUR package is built.
- `kubernetes-nodes-update-v2.yml` plan mode: with `kubeadm` or `kubelet` pending, the plan line shows the Kubernetes version step and whether it is supported (`kubernetes 1.50.1 -> 1.51.0 supported yes`); a worker is judged against the control plane's target. The two version reads run only in plan mode.
- `kubernetes-nodes-update-v2.yml`: `-e node_update_confirm=true` asks for Enter before each node is drained and upgraded, `-e node_update_pause_seconds=N` pauses N seconds there instead; both off by default.
- Tests of the reboot check of `emergency-patch.yml`, the OS grouping of `update-upgrade.yml`, the change report of `refresh-mirrors.yml` and the handler names of `cluster-perf-tuning.yml`.
- Tests of `tune_containerd.py` run as a script (changed/ok output, one-line error and exit 1) and of the `pmtu-guard.yml` ruleset, unit and handler.
- README table of the settings in `group_vars/kubernetes.yml` with their defaults.
- README sections for `refresh-mirrors.yml` (what it measures and prints) and `pmtu-guard.yml` (what it installs, how to check and remove it).

### Changed
- `cluster-perf-tuning.yml`: the sysctl keys and values moved unchanged to `cluster_perf_sysctl` in `group_vars/kubernetes.yml`, so they can be tuned without editing the playbook.
- `.gitignore` ignores the caches of ansible-lint (`.ansible/`) and pytest (`.pytest_cache/`).
- `emergency-patch.yml`: the per-host result of the `emergency_patch` play lists the names of the upgraded packages after their count.
- `kubernetes-nodes-update-v2.yml`: the summary line of each node lists the names of the upgraded repository and AUR packages after their count.

### Fixed
- `refresh-mirrors.yml`: a mirrorlist that `rate-mirrors` wrote untested (`FAILED TO TEST SPEEDS`; on 2026-12-17 the upstream CachyOS list came back with one mirror, which timed out, and the node update then failed its sync) is replaced by its rated `-backup`, or the task fails when there is none. Before, the run reported ok on it.
- `refresh-mirrors.yml`: a mirrorlist whose `Server` lines do not match its repository no longer stops `rank_mirrors.py` before the mirrorlists after it are ranked; it is left as it is and named on stderr, the others are ranked, then the script exits 1.
- `pmtu-guard.yml`: a rerun restarts the guard when its nft table is gone. A ruleset loaded later with `flush ruleset` removes the table while `pmtuguard.service` stays active, and the run reported ok and left the guard off.
- `scripts/check.sh`: when `python` cannot import `ansible` and `yaml`, the unit-test check fails with one line that says so instead of an import error per test module.
- `tests/test_gitignore.py` asks a git repository of its own that holds only `.gitignore`, so the tests and `scripts/check.sh` also pass in an archive download without `.git` and no longer answer from an enclosing repository.
