import unittest
from session_evidence import classify, PHASES


def sample():
    return [dict(scenario="isolation-session", phase=phase, cookie=value,
                 http_cookie=value, storage=value, cache_token=token, network_hits=hits)
            for phase, value, token, hits in zip(PHASES, ("empty", "a", "empty", "b", "a"),
                                                (1, 1, 2, 2, 1), (1, 1, 2, 2, 2))] + [
                    dict(scenario="isolation-session", completed=True)]


class SessionEvidenceTests(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(classify(sample())["status"], "PASS")

    def test_cookie_and_storage_leak(self):
        for field in ("cookie", "http_cookie", "storage"):
            rows = sample()
            rows[2][field] = "a"
            self.assertEqual(classify(rows)["status"], "FAIL")

    def test_reverse_leak(self):
        rows = sample()
        rows[4]["storage"] = "b"
        self.assertEqual(classify(rows)["status"], "FAIL")

    def test_cache_leak(self):
        for visit, token in ((2, 1), (3, 1), (4, 2)):
            rows = sample()
            rows[visit]["cache_token"] = token
            self.assertEqual(classify(rows)["status"], "FAIL")

    def test_missing_storage_positive_control(self):
        rows = sample()
        rows[1]["cookie"] = "empty"
        self.assertEqual(classify(rows)["status"], "UNKNOWN")

    def test_cache_disabled(self):
        rows = sample()
        for i, row in enumerate(rows[:-1], 1):
            row.update(cache_token=i, network_hits=i)
        self.assertEqual(classify(rows)["status"], "UNKNOWN")

    def test_incomplete(self):
        self.assertEqual(classify(sample()[:-1])["status"], "UNKNOWN")

    def test_malformed(self):
        rows = sample()
        rows[0]["cookie"] = []
        self.assertEqual(classify(rows)["status"], "UNKNOWN")
        rows = sample()
        rows[0]["cache_token"] = True
        self.assertEqual(classify(rows)["status"], "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
