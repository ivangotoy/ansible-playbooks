#!/usr/bin/env python3
"""Put the mirror that really downloads fastest first in every pacman mirrorlist.

pacman takes every package from the first Server of a repository and only
moves on when that server fails, so one slow first entry stalls a whole
upgrade. cachyos-rate-mirrors forces fixed entries above its rated results.
This downloads a repository database from the first HEAD servers of each
mirrorlist named in /etc/pacman.conf and orders them by measured throughput.

When rate-mirrors could not test any mirror it still writes its untested
fetch result (one mirror when the upstream list came back short), and
cachyos-rate-mirrors installs it, keeping the list it replaced as
<mirrorlist>-backup. Such a list is replaced by that backup when the backup
was rated; otherwise the script fails, so the refresh never reports ok on it.
"""
import http.client
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request

HEAD = 5
SECONDS = 3.0
UNTESTED = 'FAILED TO TEST SPEEDS'


def measure(url, seconds=SECONDS):
    """Bytes per second of one download, cut off after `seconds`; 0 on any error."""
    start = time.monotonic()
    received = 0
    try:
        request = urllib.request.Request(url, headers={'User-Agent': 'pacman-mirror-check'})
        with urllib.request.urlopen(request, timeout=seconds) as response:
            while time.monotonic() - start < seconds:
                chunk = response.read(65536)
                if not chunk:
                    break
                received += len(chunk)
    except (OSError, ValueError, http.client.HTTPException):
        return 0.0
    return received / max(time.monotonic() - start, 0.001)


def rank(lines, speeds):
    """Reorder the first len(speeds) Server lines of a mirrorlist, fastest first."""
    slots = [i for i, line in enumerate(lines) if line.startswith('Server')][:len(speeds)]
    order = sorted(range(len(slots)), key=lambda i: -speeds[i])
    result = list(lines)
    for slot, source in zip(slots, order):
        result[slot] = lines[slots[source]]
    return result


def pacman_conf(*args):
    return subprocess.run(['pacman-conf', *args], check=True, capture_output=True,
                          encoding='utf-8', errors='replace').stdout.splitlines()


def groups(config='/etc/pacman.conf'):
    """Map each included mirrorlist to the first repository that uses it."""
    result, repo = {}, None
    with open(config, encoding='utf-8', errors='replace') as stream:
        lines = stream.read().splitlines()
    for line in lines:
        section = re.fullmatch(r'\[(.+)\]', line.strip())
        include = re.fullmatch(r'Include\s*=\s*(\S+)', line.strip())
        if section:
            repo = section.group(1)
        elif include and repo != 'options':
            result.setdefault(include.group(1), repo)
    return result


def read(path):
    with open(path, encoding='utf-8', errors='replace') as stream:
        return stream.read()


def restore(path):
    """Put the rated backup in place of an untested list; False when there is none."""
    backup = path + '-backup'
    if not os.path.exists(backup) or UNTESTED in read(backup):
        return False
    replace(path, read(backup))
    return True


def replace(path, text):
    """Replace a file atomically and durably; never leave the temporary file behind."""
    fd, temporary = tempfile.mkstemp(prefix='.' + os.path.basename(path) + '.', dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as output:
            output.write(text)
            output.flush()
            os.fsync(output.fileno())
        os.chmod(temporary, 0o644)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    changed = failed = False
    for path, repo in groups().items():
        if UNTESTED in read(path):
            if not restore(path):
                print(path + ' is an untested rate-mirrors result and has no rated backup', file=sys.stderr)
                failed = True
                continue
            print('RESTORED ' + path + ' from ' + path + '-backup (rate-mirrors could not test any mirror)')
            changed = True
        lines = read(path).splitlines()
        servers = [line.split('=', 1)[1].strip() for line in pacman_conf('-r', repo)
                   if line.startswith('Server')]
        if len(servers) != sum(line.startswith('Server') for line in lines):
            # Left as it is; the other mirrorlists are still ranked.
            print('Server lines of ' + path + ' do not match repository ' + repo, file=sys.stderr)
            failed = True
            continue
        head = servers[:HEAD]
        speeds = [measure(url + '/' + repo + '.files') for url in head]
        for url, speed in sorted(zip(head, speeds), key=lambda x: -x[1]):
            print('%s %7.2f MB/s %s' % (os.path.basename(path), speed / 1048576, url))
        ranked = rank(lines, speeds)
        if ranked != lines:
            replace(path, '\n'.join(ranked) + '\n')
            changed = True
    print('REORDERED' if changed else 'UNCHANGED')
    if failed:
        sys.exit(1)


if __name__ == '__main__':
    main()
