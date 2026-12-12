import unittest
from storage_evidence import classify, PHASES, FIELDS, EXPECTED


def sample():
    return [dict(scenario="isolation-storage", phase=phase,
                 indexed_db=value, cache_storage=value)
            for phase, value in zip(PHASES, EXPECTED)] + [
                dict(scenario="isolation-storage", completed=True)]


class StorageEvidenceTests(unittest.TestCase):
    def test_pass(self):
        self.assertEqual(classify(sample())["status"], "PASS")

    def test_forward_leak(self):
        for field in FIELDS:
            rows = sample()
            rows[2][field] = "a"
            self.assertEqual(classify(rows)["status"], "FAIL")

    def test_reverse_leak(self):
        rows = sample()
        rows[4]["cache_storage"] = "b"
        self.assertEqual(classify(rows)["status"], "FAIL")

    def test_restart_residue(self):
        for field in FIELDS:
            for value in ("empty", "a", "b", "other"):
                rows = sample()
                rows[5][field] = value
                self.assertEqual(classify(rows)["status"], "FAIL")

    def test_missing_positive_control(self):
        rows = sample()
        rows[1]["indexed_db"] = "empty"
        self.assertEqual(classify(rows)["status"], "UNKNOWN")

    def test_unsupported(self):
        rows = sample()
        for row in rows[:-1]:
            row["indexed_db"] = "unsupported"
        report = classify(rows)
        self.assertEqual(report["status"], "UNKNOWN")
        self.assertEqual(report["checks"]["cache_storage"], "PASS")

    def test_dirty_baseline(self):
        rows = sample()
        rows[0]["indexed_db"] = "a"
        self.assertEqual(classify(rows)["status"], "UNKNOWN")

    def test_incomplete(self):
        self.assertEqual(classify(sample()[:-1])["status"], "UNKNOWN")
        rows = sample()
        rows[2]["phase"] = "a-read"
        self.assertEqual(classify(rows)["status"], "UNKNOWN")

    def test_malformed(self):
        rows = sample()
        rows[1]["cache_storage"] = []
        self.assertEqual(classify(rows)["status"], "UNKNOWN")

    def test_fail_not_hidden_by_unavailable_other_storage(self):
        rows = sample()
        rows[2]["cache_storage"] = "a"
        rows[1]["indexed_db"] = "error"
        self.assertEqual(classify(rows)["status"], "FAIL")


if __name__ == "__main__":
    unittest.main()
