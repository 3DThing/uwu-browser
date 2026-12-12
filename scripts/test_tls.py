import queue
import socket
import ssl
import tempfile
import threading
import unittest
from tls_fixture import certificates, Server
from tls_evidence import classify, PHASES


def sample():
    return [dict(scenario="isolation-tls", phase=phase, version="TLSv1.2", reused=reused)
            for phase, reused in zip(PHASES, (False, True, False, True, True))] + [
                dict(scenario="isolation-tls", completed=True, invalid_request=False,
                     certificate_result="bad-identity")]


class EvidenceTests(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(classify(sample())["status"], "PASS")

    def test_shared(self):
        rows = sample()
        rows[2]["reused"] = True
        self.assertEqual(classify(rows)["status"], "FAIL")

    def test_invalid_cert(self):
        rows = sample()
        rows[-1]["invalid_request"] = True
        self.assertEqual(classify(rows)["status"], "FAIL")
        rows = sample()
        rows[-1]["certificate_result"] = "loaded"
        self.assertEqual(classify(rows)["status"], "UNKNOWN")

    def test_no_resumption(self):
        rows = sample()
        rows[1]["reused"] = False
        self.assertEqual(classify(rows)["status"], "UNKNOWN")

    def test_other_error(self):
        rows = sample()
        rows[-1]["certificate_result"] = "other-error"
        self.assertEqual(classify(rows)["status"], "UNKNOWN")

    def test_incomplete(self):
        self.assertEqual(classify(sample()[:-1])["status"], "UNKNOWN")

    def test_malformed(self):
        rows = sample()
        rows[1]["reused"] = 1
        self.assertEqual(classify(rows)["status"], "UNKNOWN")


class FixtureTests(unittest.TestCase):
    def test_real_loopback_tls(self):
        with tempfile.TemporaryDirectory() as root:
            certificates(root)
            events = queue.Queue()
            with Server(root, 0, events) as good, Server(root, 0, events, True) as bad:
                threads = [threading.Thread(target=server.serve_forever, daemon=True) for server in (good, bad)]
                for thread in threads:
                    thread.start()
                try:
                    def context():
                        ctx = ssl.create_default_context(cafile=root + "/ca.pem")
                        ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_2
                        return ctx

                    def request(ctx, phase, session=None):
                        with socket.create_connection(good.server_address, timeout=3) as raw:
                            with ctx.wrap_socket(raw, server_hostname="127.0.0.1", session=session) as conn:
                                conn.sendall(f"GET /tls.html?phase={phase} HTTP/1.0\r\nHost: 127.0.0.1:{good.server_port}\r\n\r\n".encode())
                                response = b""
                                while chunk := conn.recv(4096):
                                    response += chunk
                                self.assertIn(b"200 OK", response)
                                saved = conn.session
                                conn.unwrap().close()
                                return saved

                    a, b = context(), context()
                    first = request(a, "a-first")
                    request(a, "a-repeat", first)
                    request(b, "b-first")
                    self.assertEqual([events.get(timeout=2)["reused"] for _ in range(3)], [False, True, False])
                    with self.assertRaises(ssl.SSLCertVerificationError):
                        with socket.create_connection(bad.server_address, timeout=3) as raw:
                            with a.wrap_socket(raw, server_hostname="127.0.0.1"):
                                pass
                    self.assertFalse(bad.invalid_request.is_set())
                finally:
                    for server in (good, bad):
                        server.shutdown()
                    for thread in threads:
                        thread.join()


if __name__ == "__main__":
    unittest.main()
