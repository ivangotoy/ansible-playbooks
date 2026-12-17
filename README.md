> 🏠 **Home:** [git.digtvbg.com/ivangotoy/ansible-playbooks](https://git.digtvbg.com/ivangotoy/ansible-playbooks)\
> 🔄 **Mirror:** [github.com/ivangotoy/ansible-playbooks](https://github.com/ivangotoy/ansible-playbooks) (read-only)

# ansible-playbooks

Production-grade Ansible playbooks for Linux infrastructure management — Kubernetes nodes (CachyOS/Arch), mixed Debian/Arch environments, and homelab services.

## Structure

| Playbook | Target | Description |
|---|---|---|
| `emergency-patch.yml` | alder, aimax, Kubernetes nodes | Security patching on demand: full `pacman -Syu`, rolling node update for the cluster |
| `cluster-perf-tuning.yml` | Kubernetes nodes | CPU governor, THP, network buffers, containerd tuning |
| `pmtu-guard.yml` | Kubernetes nodes | nft table dropping forged ICMP frag-needed below min_pmtu (oss-sec 2026/q4/989) |
| `kubernetes-nodes-update-v2.yml` | Kubernetes nodes | Rolling OS and Kubernetes upgrade: drain, upgrade, reboot when needed |
| `refresh-mirrors.yml` | Kubernetes nodes | CachyOS mirror refresh via cachyos-rate-mirrors, then the first 5 servers of every mirrorlist ordered by measured download speed |
| `update-upgrade.yml` | Mixed (Debian/Arch) | OS-aware package upgrades with async execution |
| `update-jenkins-plugins.yml` | Jenkins host | Automated Jenkins plugin updates via API |

## Requirements
```bash
pip install ansible ansible-lint
ansible-galaxy collection install -r requirements.yml
```

## Configuration

Copy and adapt `ansible.cfg` to your environment. Key settings:

- `become_method = doas` — uses doas instead of sudo
- `forks = 50` — parallel execution
- `fact_caching = jsonfile` — caches facts for 1 hour
- `pipelining = true` — runs modules over the open SSH session without copying files first (connection reuse comes from `ControlPersist` in `ssh_args`)

Create a dedicated `ansible` user on all managed nodes with your SSH public key in `~/.ssh/authorized_keys`.

## Inventory
```ini
[webservers]
host1 ansible_host=host1
host2 ansible_host=host2

[kubernetes]
node-01 ansible_host=node-01
node-02 ansible_host=node-02
node-03 ansible_host=node-03
kube    ansible_host=kube

[emergency_patch]
alder
aimax ansible_connection=local ansible_become_method=sudo
```

`emergency_patch` is used only by `emergency-patch.yml`. aimax is the Ansible control host itself and uses sudo with a password, so runs that include it need `-K`.

## Playbook Details

### cluster-perf-tuning.yml

Two-phase playbook targeting Kubernetes node performance:

**Phase 1 - Zero downtime (all nodes in parallel):**
- Sets `GOVERNOR='performance'` in `/etc/default/cpupower-service.conf` (the file the packaged `cpupower.service` reads), enables the service and restarts it when the file changed
- Disables Transparent Huge Pages (THP) via systemd tmpfiles and applies the file when it changed
- Applies network buffer sysctl tuning (`net.core.rmem_max`, `tcp_rmem`, `tcp_wmem`, etc.) in `/etc/sysctl.d/99-zz-k8s-perf.conf`, named to sort after other `99-*.conf` files so it wins at boot. The keys and values are `cluster_perf_sysctl` in `group_vars/kubernetes.yml`, written in that order

**Phase 2 - Containerd tuning (serial restart):**
- Requires Python 3.11+ (`python3` with `tomllib`) and the native `containerd` executable on each node.
- Tunes explicit containerd config v2/v3 CRI tables, all `io.containerd.runc.v2` runtime option tables, and the v3 transfer-service download limit. Supports single/double quoted TOML table names.
- Supports verified empty optional imports using simple `*`/`?` filename globs in literal directories, resolved relative to the config directory. Rechecks imports after native validation. Rejects matching imports, literal imports (even missing files), other glob syntax, malformed imports, duplicate keys, malformed TOML, missing required tables and unsupported runtimes/layouts. Review these configurations manually.
- Parses both versions of the file and runs `containerd --config PATH config dump` on the original and candidate before replacement. Changed files receive a unique adjacent backup and atomic replacement; unchanged files are neither rewritten nor restarted.
- Restarts containerd only after a change, then checks CRI and kubelet health. Restart failure stops progression; backups permit manual recovery. This is not a guarantee of workload continuity, and changing a live cgroup driver needs an operator-reviewed maintenance plan. No reboot sentinel is created by this playbook.

### kubernetes-nodes-update-v2.yml

Rolling OS and Kubernetes upgrade of the `kubernetes` group:

```bash
ansible-playbook playbooks/refresh-mirrors.yml
ansible-playbook playbooks/kubernetes-nodes-update-v2.yml
```

1. **Download (all nodes in parallel):** syncs the pacman databases, downloads every pending repository package into the normal pacman cache and lists pending AUR upgrades (an AUR query error stops the run before any node is touched). A node is also selected when a reboot is outstanding (`/run/reboot-required` exists or the image of the running kernel is gone) or when it still carries the `ansible-node-update/cordoned` annotation of an interrupted run; such a resumed node is drained, rebooted and uncordoned even with nothing pending. Other nodes are left alone; if no node is selected, nothing is drained and only the summary follows.
2. **Upgrade (one node at a time, control plane first, stops on the first failure):**
   - waits until the API answers `/readyz`, every node is Ready and every Deployment is Available
   - only when `kubeadm`/`kubelet` are pending: checks the version step (control plane at most one minor up, a worker never past the API server) before the node is touched
   - annotates the node with `ansible-node-update/cordoned` (unless it was cordoned before the run), then `kubectl drain --ignore-daemonsets --delete-emptydir-data` with a timeout; PodDisruptionBudgets are respected
   - only when `kubeadm`/`kubelet` are pending: installs `kubeadm` first, then runs `kubeadm upgrade apply` on the control plane (after an etcd snapshot and an `/etc/kubernetes` archive under `/var/lib/ansible-maintenance/control-plane-backup-*`) or `kubeadm upgrade node` on a worker
   - CoreDNS is not managed by kubeadm while `node_update_kubeadm_skip_phases` holds `addon/coredns` (the default): `kubeadm upgrade apply` skips that phase and ignores the preflight errors in `node_update_kubeadm_ignore_preflight`, so the CoreDNS version pinned in the kubeadm-config `dns.imageTag` stays as it is. Empty both lists only once kubeadm supports that CoreDNS version again; while the pin is ahead of kubeadm the preflight checks fail and the addon phase aborts the apply after the control plane was upgraded
   - installs the downloaded upgrade with `pacman -Su`
   - reboots with `ansible.builtin.reboot` when the image of the running kernel is gone, `/run/reboot-required` exists or a boot-critical package was upgraded (`node_update_reboot_packages`) or the node is resumed from an interrupted run; otherwise restarts only containerd and the kubelet when their packages changed
   - waits until the node reports the new boot ID, the installed kubelet version and Ready, then uncordons it and removes the annotation. A node that was cordoned before the run (without the annotation) stays cordoned.
   - builds and installs pending AUR upgrades with `paru -Sua` after the node is back in service
3. **Summary:** one line per node: the number and names of the upgraded packages (repository, then AUR), rebooted yes/no, kubelet version and elapsed seconds, for example `node-01: 2 packages upgraded: bash glibc, rebooted yes, kubelet v1.50.1, 97 s`.

Plan mode shows what a run would do before any node is drained:
```bash
ansible-playbook playbooks/kubernetes-nodes-update-v2.yml -e node_update_plan=true
```
Step 1 runs as usual (it syncs the package databases and downloads the pending packages into the cache, so it is not read-only), then prints one line per node instead of the summary, for example `node-01: drain yes, reboot yes (glibc), resume no; repository: bash glibc; AUR: none`. The reboot reasons are the ones known before the install (reboot marker, running kernel image gone, cordon of an interrupted run, boot-critical packages); a node without one is rebooted only if the install replaces the running kernel or a pacman hook writes the reboot marker. When `kubeadm` or `kubelet` is pending, plan mode also reads the version the repository offers (`pacman -Sp kubeadm`) and the API server version (`kubectl version`) and adds the version step check of step 2 to the line: the API server version, the target and whether the step is supported, for example `; kubernetes 1.50.1 -> 1.51.0 supported yes`, or for a worker while the control plane has a Kubernetes upgrade pending `; kubernetes 1.50.1 -> 1.51.0 (API server at 1.51.0 after the control plane) supported yes`. The control plane may stay at the API server version or go one minor up; a worker is judged against the control plane's target when the control plane has a Kubernetes upgrade pending (the control plane is upgraded first), else against the current API server version, and may not pass it. A step shown as `supported no` stops a real run at that node before it is drained. No node is selected, so nothing is drained, installed, rebooted or uncordoned and no AUR package is built.

To look at the cluster before each node (for example at the workers after the control plane), stop the run before every drain:
```bash
ansible-playbook playbooks/kubernetes-nodes-update-v2.yml -e node_update_confirm=true
ansible-playbook playbooks/kubernetes-nodes-update-v2.yml -e node_update_pause_seconds=120
```
`node_update_confirm=true` asks for Enter before each node is drained and upgraded (Ctrl+C and then A stops the run before that node is touched). Without an interactive terminal Ansible warns and does not wait, so use `node_update_pause_seconds` there: a pause of that many seconds before each node (ignored while `node_update_confirm` is on). Both are off by default; nodes with only AUR upgrades are not drained and do not stop.

Settings live in `group_vars/kubernetes.yml`; override one for a run with `-e` (numbers as JSON, for example `-e '{"node_update_drain_timeout": 600}'`). Every other variable in that file is derived from these and from the task results. kubectl runs on the control plane host with `/etc/kubernetes/admin.conf`. The playbook does not use kured and never writes its sentinel.

| Setting | Default | Meaning |
|---|---|---|
| `node_update_plan` | `false` | plan mode: print the plan per node, upgrade nothing |
| `node_update_confirm` | `false` | ask for Enter before each node is drained and upgraded |
| `node_update_pause_seconds` | `0` | pause this many seconds before each node (when not confirming) |
| `node_update_control_plane` | `kube` | inventory host of the control plane: runs every kubectl call and `kubeadm upgrade apply`. Step 2 upgrades `kube` first because its host pattern names it (`kube:kubernetes:&node_update_pending`); another control plane host needs that pattern changed too |
| `node_update_node_name` | `kube-controller` for the control plane, else the inventory name | Kubernetes node name of a host |
| `node_update_kubectl` | `[kubectl, --kubeconfig=/etc/kubernetes/admin.conf]` | kubectl command |
| `node_update_request_timeout` | `10` | seconds a single kubectl call may wait for the API server (drain and wait have their own timeouts) |
| `node_update_crictl` | `[crictl, --runtime-endpoint, unix:///run/containerd/containerd.sock]` | crictl command (finds the etcd container for the snapshot) |
| `node_update_drain_timeout` | `300` | seconds for `kubectl drain` |
| `node_update_wait_timeout` | `300` | seconds for each wait: API server ready, nodes Ready, Deployments Available, the node back |
| `node_update_reboot_timeout` | `600` | seconds for the reboot |
| `node_update_aur_timeout` | `3600` | seconds for building and installing the AUR upgrades |
| `node_update_aur_query_timeout` | `300` | seconds for `paru -Qua` |
| `node_update_reboot_marker` | `/run/reboot-required` | file the pacman hooks write when a reboot is needed |
| `node_update_reboot_packages` | `^(linux-firmware.*\|(amd\|intel)-ucode\|systemd(-libs)?\|glibc)$` | packages whose upgrade needs a reboot (regular expression) |
| `node_update_etcd_data` | `/var/lib/etcd` | etcd data directory; the snapshot is written there first |
| `node_update_backup_dir` | `/var/lib/ansible-maintenance/control-plane-backup-<start time>` | control-plane backup directory |
| `node_update_cordon_annotation` | `ansible-node-update/cordoned` | node annotation that marks a cordon of this playbook |
| `node_update_kubeadm_ignore_preflight` | `[CoreDNSUnsupportedPlugins, CoreDNSMigration]` | preflight errors `kubeadm upgrade apply` ignores (empty: no flag) |
| `node_update_kubeadm_skip_phases` | `[addon/coredns]` | phases `kubeadm upgrade apply` skips (empty: no flag) |
| `cluster_perf_sysctl` | network buffer values (see the file) | sysctl keys and values of `cluster-perf-tuning.yml`, written to `/etc/sysctl.d/99-zz-k8s-perf.conf` in that order |

After a failure no further node is touched: fix the cause and run the playbook again. A failure between the drain and the uncordon leaves the node cordoned with the annotation, and the next run resumes, reboots and uncordons it. The next run still waits for every Deployment to be Available before it drains a node, so a Deployment whose pods can only run on the cordoned node (a node-local volume, a nodeSelector, no room elsewhere) stops it at that wait each time: uncordon that node with `kubectl uncordon` and keep the annotation, and the next run drains, reboots and uncordons it as usual. A failure before the drain (waits, version step) leaves the node in service, and a failed AUR build happens after the uncordon; the next run picks such a node up again through its pending upgrades.

Offline checks of these decisions: `scripts/check.sh` (see [Checks](#checks)).

### emergency-patch.yml

Patching after a security alert, separate from the routine updates:
```bash
ansible-playbook playbooks/emergency-patch.yml --limit alder
ansible-playbook playbooks/emergency-patch.yml --limit aimax -K
ansible-playbook playbooks/emergency-patch.yml --limit kubernetes
ansible-playbook playbooks/emergency-patch.yml --limit node-02
ansible-playbook playbooks/emergency-patch.yml -K
ansible-playbook playbooks/emergency-patch.yml --limit alder -e patch_packages=openssl,curl
```
- Arch does not support partial upgrades, so every host gets a full `pacman -Syu`
- alder and aimax: nothing is restarted and nothing is rebooted; each host reports the number and names of the upgraded packages and `reboot needed: yes/no`, for example `alder: 2 packages upgraded: curl openssl, reboot needed: no` (`/run/reboot-required`, or the running kernel's image gone from `/usr/lib/modules`)
- Kubernetes nodes: runs `kubernetes-nodes-update-v2.yml` unchanged (drain, kubeadm, upgrade, reboot when needed, uncordon, one node at a time)
- `patch_packages`: prints the installed version of each named package per host and fails the host if one still has an update pending (`pacman -Qu`)
- `-e node_update_plan=true` applies to the imported node update only: the Kubernetes nodes are planned and not patched, while the `emergency_patch` hosts still get the full `pacman -Syu`. With `patch_packages` set, the check then fails every node where a named package is still pending.

### refresh-mirrors.yml

Mirror refresh of the `kubernetes` group, for example before the node update:
```bash
ansible-playbook playbooks/refresh-mirrors.yml
```
- runs `cachyos-rate-mirrors` and shows its output; this task always reports changed
- then runs `files/rank_mirrors.py` on each node: for every mirrorlist included in `/etc/pacman.conf` it downloads the `<repo>.files` database of the first repository that uses it from each of the first 5 servers for at most 3 seconds, prints one line per server, fastest first (`<mirrorlist>   12.50 MB/s <server URL>`; an unreachable server measures 0.00), and moves those 5 `Server` lines into measured order. The rest of the file is kept as it is. pacman takes every package from the first server, so a slow first entry stalls an upgrade, and `cachyos-rate-mirrors` keeps fixed entries above its rated ones.
- a mirrorlist that `rate-mirrors` wrote untested (`FAILED TO TEST SPEEDS`, for example when the upstream list came back with one dead mirror) is first replaced by the rated list `cachyos-rate-mirrors` kept as `<mirrorlist>-backup` (`RESTORED <mirrorlist> ...`); with no rated backup it is named on stderr, left as it is, and the script exits 1 so the task fails
- a reordered file is replaced atomically with mode 0644; the script prints `REORDERED` (the task reports changed) or `UNCHANGED`
- a mirrorlist whose `Server` lines do not match the servers `pacman-conf -r <repo>` reports for its repository (for example a repository that also has `Server` lines of its own) is left as it is and named on stderr (`Server lines of <mirrorlist> do not match repository <repo>`); the other mirrorlists are still ranked, then the script exits 1 and the task fails

### pmtu-guard.yml

Installs a guard against forged ICMP "fragmentation needed" messages on the `kubernetes` group (oss-sec 2026/q4/989): Linux 4.16 and later locks a next-hop MTU below `net.ipv4.route.min_pmtu` (552), and an IPv4 forwarding host then honours it.
```bash
ansible-playbook playbooks/pmtu-guard.yml
```
- installs `/etc/nftables.d/pmtuguard.nft`: its own table `inet pmtuguard` with one input chain that drops ICMP destination-unreachable/frag-needed with a next-hop MTU below 552 (and counts them); the stock `nftables.service` and its ruleset are not touched
- installs and enables `pmtuguard.service` (oneshot, loads the file after `nftables.service` and before `network-pre.target`, deletes the table when stopped); a changed file or unit restarts it
- each run also checks the table with `nft list table inet pmtuguard` and restarts the guard when it is gone: the oneshot unit stays active when a ruleset loaded later with `flush ruleset` removes the table (the packaged `/etc/nftables.conf` replaces only its own `inet filter` table). Until the next run the guard stays off; `systemctl restart pmtuguard` loads it again by hand
- check it on a node: `nft list table inet pmtuguard` (the counter shows the dropped messages) and `systemctl status pmtuguard`
- remove it: `systemctl disable --now pmtuguard` (deletes the table), then delete the two files and run `systemctl daemon-reload`

### update-upgrade.yml

OS-aware package upgrade for mixed environments:
- Auto-detects Debian vs Arch via `ansible_facts['os_family']`
- Groups hosts dynamically at runtime
- Debian cache refresh uses blocking async polling; only successful completion permits the dist-upgrade launch. Failures and timeouts stop that host.
- Every package job runs async with polling so slow upgrades survive SSH timeouts; the upgrade jobs get 1 hour, because an expired async job kills the package manager mid-transaction

### update-jenkins-plugins.yml

Automated Jenkins plugin updates via REST API:
- Fetches plugin list and filters only plugins with available updates
- Updates outdated plugins via `community.general.jenkins_plugin`, then restarts Jenkins once so they load
- Runs on the Jenkins host and talks to it on `127.0.0.1:8090`
- Requires `vault_jenkins_api_token` via Ansible Vault - never hardcode credentials
```yaml
# vars/vault.yml (ansible-vault encrypted)
vault_jenkins_api_token: "your-token-here"
```

## Secrets Management

Sensitive values (API tokens, passwords) are never stored in plaintext. Use Ansible Vault:
```bash
ansible-vault create vars/vault.yml
ansible-playbook playbooks/update-jenkins-plugins.yml -e @vars/vault.yml --ask-vault-pass
```
`.gitignore` keeps `vars/` and vault password files (`.vault_pass*`, `*.vault_pass`, `vault_pass*`) out of git.

## Security notes

- Whoever can push to this repository runs code as root on every managed host at the next playbook run: the playbooks become root (`doas`/`sudo`) and the node update uses `/etc/kubernetes/admin.conf` (cluster-admin).
- `requirements.yml` pins exact collection versions; raise them on purpose after reviewing the release.
- Accepted risk: the node update builds AUR upgrades with `paru -Sua --noconfirm --skipreview`. A changed PKGBUILD is not reviewed before it is built and installed as root on each node, so every installed AUR package is trusted with its future updates.
- The control-plane backup directory holds an etcd snapshot and `/etc/kubernetes` with every cluster secret; it is created with mode 0700.

## Checks

One command runs every offline check; no managed host is contacted:
```bash
scripts/check.sh
```
It runs the unit tests (`python -m unittest discover -s tests`), `ansible-playbook --syntax-check` on every playbook, `ansible-lint`, `yamllint` (long lines are reported as warnings) and `python -m py_compile` on the Python helpers and tests. The tools come from `PATH` (activate the virtualenv that holds `ansible`, `ansible-lint` and `yamllint` first); when `python` cannot import `ansible` and `yaml`, the unit-test check fails with one line that says so. Temporary files, `ANSIBLE_HOME` and the Python bytecode go to a directory under `$TMPDIR` (or `/tmp`) that is removed afterwards. Every check runs even after a failure; the script prints `FAILED: <check>` for each failed one and exits 1.

## Environment

- **Kubernetes nodes:** CachyOS (Arch-based), managed with `paru`
- **Web servers:** Mixed Debian/Arch
- **Privilege escalation:** `doas`
- **SSH:** Ed25519 keys, ControlMaster persistent connections
