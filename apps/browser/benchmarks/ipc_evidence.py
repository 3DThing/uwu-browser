"""Summarize process observations, not the security of WebKit's IPC protocol."""
from pathlib import Path
import os
import re
from collections import Counter


def fd_kind(target):
    if target.startswith("socket:["):
        return "socket"
    if target.startswith("pipe:["):
        return "pipe"
    if target.startswith("anon_inode:"):
        return "anon_inode"
    if target.startswith(("/memfd:", "memfd:")):
        return "memfd"
    if target.startswith("/dev/"):
        return "device"
    if target.startswith("/"):
        return "path"
    return "other"


def process_tree(root=Path('/proc')):
    tree = {}
    for path in root.glob('[0-9]*'):
        try:
            name, _, tail = (path / 'stat').read_text().rpartition(')')
            fields = tail.split()
            tree[int(path.name)] = (int(fields[1]), int(fields[19]), name.split('(', 1)[1])
        except (OSError, ValueError, IndexError):
            continue
    return tree


def descendants(tree, pid):
    pids = {pid}
    while True:
        new = {child for child, (parent, _, _) in tree.items() if parent in pids} - pids
        if not new:
            return pids & tree.keys()
        pids.update(new)


def inventory(pid, root=Path('/proc')):
    tree = process_tree(root)
    if pid not in tree:
        return None
    processes = []
    for child in sorted(descendants(tree, pid)):
        _, start, name = tree[child]
        if name not in ('WebKitWebProces', 'WebKitNetworkPr'):
            continue
        path = root / str(child)
        row = dict(identity=f'{child}@{start}', name=name, seccomp=None, nnp=None,
                   network_shared=None, ipc_shared=None, fd_counts=None, complete=False)
        try:
            status = dict(line.split(':', 1) for line in (path / 'status').read_text().splitlines() if ':' in line)
            row['seccomp'] = int(status['Seccomp'])
            row['nnp'] = int(status['NoNewPrivs'])
            for ns, key in (('net', 'network_shared'), ('ipc', 'ipc_shared')):
                row[key] = os.readlink(path / 'ns' / ns) == os.readlink(root / 'self' / 'ns' / ns)
            row['fd_counts'] = dict(Counter(fd_kind(os.readlink(fd)) for fd in (path / 'fd').iterdir()))
            # Detect exit/reuse during inspection, without exposing descriptor paths.
            row['complete'] = process_tree(root).get(child) == tree[child]
        except (OSError, ValueError, KeyError):
            pass
        processes.append(row)
    return processes


def classify(rows):
    def result(status, reason):
        return dict(status=status, reason=reason)

    if (not isinstance(rows, list) or len(rows) != 3 or
            not all(isinstance(row, dict) and row.get('scenario') == 'isolation-ipc' for row in rows) or
            [row.get('phase') for row in rows[:2]] != ['active', 'closed'] or
            rows[-1].get('completed') is not True):
        return result('UNKNOWN', 'incomplete process inventory')
    for row in rows[:2]:
        processes = row.get('processes')
        if not isinstance(processes, list):
            return result('UNKNOWN', 'invalid process inventory')
        identities = set()
        for p in processes:
            if (not isinstance(p, dict) or not isinstance(p.get('identity'), str) or
                    not re.fullmatch(r'[1-9][0-9]*@[0-9]+', p['identity']) or
                    p['identity'] in identities or p.get('name') not in ('WebKitWebProces', 'WebKitNetworkPr') or
                    type(p.get('complete')) is not bool):
                return result('UNKNOWN', 'invalid process observation')
            identities.add(p['identity'])
            if not p['complete']:
                continue
            if (type(p.get('seccomp')) is not int or p['seccomp'] not in (0, 1, 2) or
                    type(p.get('nnp')) is not int or p['nnp'] not in (0, 1) or
                    any(type(p.get(key)) is not bool for key in ('network_shared', 'ipc_shared')) or
                    not isinstance(p.get('fd_counts'), dict) or
                    any(key not in ('socket', 'pipe', 'anon_inode', 'memfd', 'device', 'path', 'other') or
                        type(value) is not int or value < 0 for key, value in p['fd_counts'].items())):
                return result('UNKNOWN', 'invalid complete observation')
    active, closed = (row['processes'] for row in rows[:2])
    web = [p for p in active if p['name'] == 'WebKitWebProces']
    if any(p['complete'] and (p['seccomp'] != 2 or p['nnp'] != 1 or p['network_shared']) for p in web):
        return result('FAIL', 'web process missing expected sandbox baseline')
    if not web or not any(p['name'] == 'WebKitNetworkPr' for p in active) or any(not p['complete'] for p in active + closed):
        return result('UNKNOWN', 'missing or unreadable process observation')
    if closed:
        return result('UNKNOWN', 'WebKit processes still observed after close')
    return result('PASS', 'observed sandbox baseline and no WebKit descendants after close; IPC protocol untested')
