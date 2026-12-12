import socket
import struct
import threading
import unittest
from dns_fixture import answer, NAME, Resolver
from dns_evidence import classify, PHASES


def query(name=NAME, kind=1):
    return struct.pack('!6H', 123, 256, 1, 0, 0, 0) + b''.join(
        bytes([len(label)]) + label.encode() for label in name.split('.')) + b'\0' + struct.pack('!HH', kind, 1)


def sample():
    return [dict(scenario='isolation-dns', phase=p, destination='127.0.0.'+str(ip), queries=q)
            for p, ip, q in zip(PHASES, (2, 2, 3, 2, 3), (1, 0, 1, 0, 0))] + [dict(scenario='isolation-dns', completed=True)]


class DNSTests(unittest.TestCase):
    def test_a(self):
        reply, hit = answer(query(), '127.0.0.2')
        self.assertTrue(hit)
        self.assertEqual(reply[-4:], socket.inet_aton('127.0.0.2'))
        self.assertEqual(struct.unpack_from('!H', reply, 6)[0], 1)

    def test_aaaa(self):
        reply, hit = answer(query(kind=28), '127.0.0.2')
        self.assertFalse(hit)
        self.assertEqual(struct.unpack_from('!H', reply, 6)[0], 0)
        self.assertEqual(reply[3] & 15, 0)

    def test_unknown(self):
        reply, hit = answer(query('other.test'), '127.0.0.2')
        self.assertFalse(hit)
        self.assertEqual(reply[3] & 15, 3)

    def test_malformed(self):
        for packet in (b'', query()[:14], query()[:12]+b'\xc0\x0c'):
            self.assertEqual(answer(packet, '127.0.0.2'), (None, False))

    def test_udp(self):
        with Resolver(0) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                    sock.settimeout(2)
                    for ip in ('127.0.0.2', '127.0.0.3'):
                        server.set_address(ip)
                        sock.sendto(query(), server.server_address)
                        self.assertEqual(sock.recv(512)[-4:], socket.inet_aton(ip))
                    self.assertEqual(server.count(), 2)
            finally:
                server.shutdown()
                worker.join()

    def test_pass(self):
        self.assertEqual(classify(sample())['status'], 'PASS')

    def test_shared(self):
        rows = sample()
        rows[2].update(destination='127.0.0.2', queries=0)
        self.assertEqual(classify(rows)['status'], 'FAIL')

    def test_reverse(self):
        rows = sample()
        rows[3]['destination'] = '127.0.0.3'
        self.assertEqual(classify(rows)['status'], 'FAIL')

    def test_no_cache(self):
        rows = sample()
        rows[1]['queries'] = 1
        self.assertEqual(classify(rows)['status'], 'UNKNOWN')

    def test_incomplete(self):
        self.assertEqual(classify(sample()[:-1])['status'], 'UNKNOWN')
        rows = sample()
        rows[0]['queries'] = True
        self.assertEqual(classify(rows)['status'], 'UNKNOWN')


if __name__ == '__main__':
    unittest.main()
