import tempfile
import unittest
from pathlib import Path
from ipc_evidence import classify, descendants, fd_kind, inventory


def sample():
    base = dict(seccomp=2, nnp=1, network_shared=False, ipc_shared=True,
                fd_counts={'socket': 2, 'memfd': 1}, complete=True)
    return [dict(scenario='isolation-ipc', phase='active', processes=[
                dict(base, identity='10@100', name='WebKitWebProces'),
                dict(base, identity='11@100', name='WebKitNetworkPr', network_shared=True, seccomp=0)]),
            dict(scenario='isolation-ipc', phase='closed', processes=[]),
            dict(scenario='isolation-ipc', completed=True)]


class EvidenceTests(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(classify(sample())['status'], 'PASS')

    def test_web_baseline(self):
        for key, value in [('seccomp', 0), ('nnp', 0), ('network_shared', True)]:
            rows = sample()
            rows[0]['processes'][0][key] = value
            self.assertEqual(classify(rows)['status'], 'FAIL')

    def test_incomplete(self):
        rows = sample()
        rows[0]['processes'][0]['complete'] = False
        self.assertEqual(classify(rows)['status'], 'UNKNOWN')
        self.assertEqual(classify(rows[:-1])['status'], 'UNKNOWN')

    def test_missing_and_lingering(self):
        rows = sample()
        rows[1]['processes'] = rows[0]['processes'][:1]
        self.assertEqual(classify(rows)['status'], 'UNKNOWN')
        rows = sample()
        rows[0]['processes'].pop()
        self.assertEqual(classify(rows)['status'], 'UNKNOWN')

    def test_bad_record(self):
        rows = sample()
        rows[0]['processes'][0]['fd_counts'] = {'path': -1}
        self.assertEqual(classify(rows)['status'], 'UNKNOWN')
        rows = sample()
        rows[0]['processes'].append(rows[0]['processes'][0])
        self.assertEqual(classify(rows)['status'], 'UNKNOWN')

    def test_fd_categories(self):
        for target, kind in [('socket:[2]', 'socket'), ('pipe:[1]', 'pipe'),
                             ('anon_inode:[eventfd]', 'anon_inode'), ('/memfd:shared (deleted)', 'memfd'),
                             ('/dev/dri/renderD128', 'device'), ('/tmp/secret', 'path')]:
            self.assertEqual(fd_kind(target), kind)

    def test_descendants(self):
        self.assertEqual(descendants({1: (0, 0, 'a'), 2: (1, 0, 'b'),
                                     3: (2, 0, 'c'), 4: (0, 0, 'd')}, 1), {1, 2, 3})

    def test_fake_proc(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for pid, parent, name in [(1, 0, 'browser'), (2, 1, 'WebKitWebProces')]:
                path = root / str(pid)
                path.mkdir()
                fields = ['S', str(parent)] + ['0'] * 17 + ['123']
                (path / 'stat').write_text(f'{pid} ({name}) ' + ' '.join(fields))
            path = root / '2'
            (path / 'status').write_text('Seccomp: 2\nNoNewPrivs: 1\n')
            (path / 'fd').mkdir()
            (path / 'fd' / '0').symlink_to('socket:[123]')
            (path / 'fd' / '1').symlink_to('/tmp/private-marker')
            for directory, net in [(path, 'net:[2]'), (root / 'self', 'net:[1]')]:
                (directory / 'ns').mkdir(parents=True)
                (directory / 'ns' / 'net').symlink_to(net)
                (directory / 'ns' / 'ipc').symlink_to('ipc:[1]')
            self.assertIsNone(inventory(99, root))
            rows = inventory(1, root)
            self.assertEqual(len(rows), 1)
            self.assertTrue(rows[0]['complete'])
            self.assertEqual(rows[0]['identity'], '2@123')
            self.assertEqual(rows[0]['fd_counts'], {'socket': 1, 'path': 1})
            self.assertNotIn('private-marker', str(rows))
            (path / 'fd' / '0').unlink()
            (path / 'status').unlink()
            self.assertFalse(inventory(1, root)[0]['complete'])


if __name__ == '__main__':
    unittest.main()
