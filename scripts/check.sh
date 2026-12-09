#!/bin/sh
# Offline checks of this repository; no managed host is contacted.
# Tools come from PATH: python (with ansible-core and PyYAML), ansible-playbook,
# ansible-lint and yamllint. Every check runs; the exit status is 1 when any failed.
# The unit tests fail with one message when python cannot import ansible and yaml.
set -u
cd "$(dirname "$0")/.." || exit 2
scratch=$(mktemp -d "${TMPDIR:-/tmp}/ansible-playbooks-check.XXXXXX") || exit 2
trap 'rm -rf "$scratch"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir "$scratch/home" "$scratch/local" || exit 2
export TMPDIR="$scratch" PYTHONPYCACHEPREFIX="$scratch/pycache" ANSIBLE_CONFIG="$PWD/ansible.cfg" \
  ANSIBLE_HOME="$scratch/home" ANSIBLE_LOCAL_TEMP="$scratch/local"

failed=
check() {
  name=$1
  shift
  echo "== $name"
  if "$@"; then
    echo "ok: $name"
  else
    echo "FAILED: $name"
    failed="$failed $name"
  fi
}

unittest() {
  if ! python -c 'import ansible, yaml' > /dev/null 2>&1; then
    echo "python cannot import ansible and yaml: put the virtualenv that holds them first in PATH"
    return 1
  fi
  python -m unittest discover -s tests
}

syntax() {
  rc=0
  for playbook in playbooks/*.yml; do
    ansible-playbook -i "$PWD/inventory.ini" --syntax-check "$playbook" || rc=1
  done
  return $rc
}

check unittest unittest
check syntax syntax
check ansible-lint ansible-lint
# Long lines are reported but do not fail the check.
check yamllint yamllint -d '{extends: default, rules: {line-length: {level: warning}}}' .
check py_compile python -m py_compile playbooks/files/*.py tests/*.py

if [ -n "$failed" ]; then
  echo "failed:$failed"
  exit 1
fi
echo "all checks passed"
