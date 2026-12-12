import copy
import importlib.machinery
import importlib.util
from pathlib import Path
import unittest

loader = importlib.machinery.SourceFileLoader("analyzer", str(Path(__file__).with_name("analyze-isolation")))
spec = importlib.util.spec_from_loader(loader.name, loader)
analyzer = importlib.util.module_from_spec(spec)
loader.exec_module(analyzer)


def mark(role, pid):
    return dict(role=role, ticks={pid: 35}, hz=100)


def probe(shared=False, same=False):
    rows = [mark("shared-worker" if shared else "worker", "20@100"),
            mark("frame", "20@100"), mark("parent", "20@100" if same else "10@100")]
    if shared:
        return rows + [dict(scenario="isolation-shared", confirmed=True)]
    return rows + [dict(phase="worker-confirmed", sample=i, engine="gtk4") for i in range(2)]


def history(restored=True, same=False):
    rows = []
    for i, site in enumerate("abab", 1):
        state = "restored" if restored and i > 2 else "fresh"
        raw = mark(f"history-{site}-{state}", "10@100" if same or site == "a" else "20@100")
        rows += [raw, dict(scenario="isolation-history", visit=i, site=site,
                           state=state, ticks=raw["ticks"], hz=100)]
    return rows + [dict(scenario="isolation-history", completed=True,
                        bfcache_back=restored, bfcache_forward=restored)]


def service(same=False):
    rows = []
    for i, site in enumerate("aba", 1):
        page = "10@100" if site == "a" else "20@100"
        worker = "11@100" if site == "a" or same else "21@100"
        raw = [mark(f"service-{site}-page", page), mark(f"service-{site}-worker", worker)]
        rows += raw + [dict(scenario="isolation-service", visit=i, site=site,
                            clean_before=True, controlled_fetch=True, hz=100,
                            ticks={r["role"]: r["ticks"] for r in raw})]
    return rows + [dict(scenario="isolation-service", completed=True)]


def psl():
    roles = ("sibling", "independent", "public-a", "public-b", "private-a", "private-b", "parent")
    pids = ("10@100", "20@100", "30@100", "40@100", "50@100", "60@100", "10@100")
    return [mark("psl-" + role, pid) for role, pid in zip(roles, pids)] + [
        dict(scenario="isolation-psl", completed=True, dom_isolated=True)]


def redirect(same=False):
    return [mark("redirect-a", "10@100"),
            mark("redirect-c", "10@100" if same else "20@100"),
            dict(scenario="isolation-redirect", completed=True, blocked=True, requests=[
                "127.0.0.1:8765/redirect-a.html",
                "127.0.0.1:8765/redirect-start",
                "127.0.0.2:8765/redirect-hop",
                "127.0.0.3:8765/redirect-c.html",
                "127.0.0.3:8765/redirect-block",
            ])]


class AnalyzeTests(unittest.TestCase):
    def status(self, rows, scenario):
        return analyzer.report(rows, scenario)["status"]

    def test_probe(self):
        self.assertEqual(self.status(probe(), "probe"), "PASS")
        self.assertEqual(self.status(probe(same=True), "probe"), "FAIL")
        self.assertEqual(self.status(probe()[:-1], "probe"), "UNKNOWN")

    def test_shared(self):
        self.assertEqual(self.status(probe(shared=True), "isolation-shared"), "PASS")
        self.assertEqual(self.status(probe(shared=True, same=True), "isolation-shared"), "FAIL")

    def test_ambiguous(self):
        rows = probe()
        rows[0]["ticks"]["30@100"] = 9
        self.assertEqual(self.status(rows, "probe"), "UNKNOWN")

    def test_history(self):
        self.assertEqual(self.status(history(), "isolation-history"), "PASS")
        self.assertEqual(self.status(history(restored=False), "isolation-history"), "UNKNOWN")
        self.assertEqual(self.status(history(restored=False, same=True), "isolation-history"), "FAIL")

    def test_service(self):
        self.assertEqual(self.status(service(), "isolation-service"), "PASS")
        self.assertEqual(self.status(service(same=True), "isolation-service"), "FAIL")
        self.assertEqual(self.status(service()[:-1], "isolation-service"), "UNKNOWN")

    def test_psl_same_site_sharing_is_optional(self):
        rows = psl()
        self.assertEqual(self.status(rows, "isolation-psl"), "PASS")
        rows[-2]["ticks"] = {"70@100": 35}
        self.assertEqual(self.status(rows, "isolation-psl"), "PASS")

    def test_psl_public_and_private_suffixes(self):
        for first, second in ((2, 3), (4, 5), (0, 1)):
            rows = psl()
            rows[second]["ticks"] = rows[first]["ticks"].copy()
            self.assertEqual(self.status(rows, "isolation-psl"), "FAIL")

    def test_psl_incomplete(self):
        self.assertEqual(self.status(psl()[:-1], "isolation-psl"), "UNKNOWN")
        rows = psl()
        rows[-1]["dom_isolated"] = False
        self.assertEqual(self.status(rows, "isolation-psl"), "UNKNOWN")

    def test_redirect(self):
        self.assertEqual(self.status(redirect(), "isolation-redirect"), "PASS")
        self.assertEqual(self.status(redirect(same=True), "isolation-redirect"), "FAIL")

    def test_redirect_forbidden_request(self):
        rows = redirect()
        rows[-1]["requests"].append("127.0.0.4:8765/redirect-forbidden")
        self.assertEqual(self.status(rows, "isolation-redirect"), "FAIL")

    def test_redirect_incomplete(self):
        rows = redirect()
        rows[-1]["requests"].pop(2)
        self.assertEqual(self.status(rows, "isolation-redirect"), "UNKNOWN")
        self.assertEqual(self.status(redirect()[:-1], "isolation-redirect"), "UNKNOWN")

    def test_pid_reuse(self):
        rows = probe()
        rows[2]["ticks"] = {"20@200": 35}
        self.assertEqual(self.status(rows, "probe"), "PASS")

    def test_legacy(self):
        rows = probe()
        for row in rows[:3]:
            row["ticks"] = {key.split("@")[0]: v for key, v in row["ticks"].items()}
        self.assertEqual(analyzer.report(rows, "probe")["identity"], "legacy-pid-only")

    def test_invalid_and_mismatched(self):
        rows = copy.deepcopy(history())
        rows[1]["ticks"] = {"99@100": 35}
        self.assertEqual(self.status(rows, "isolation-history"), "UNKNOWN")
        self.assertEqual(self.status([None], "probe"), "UNKNOWN")
        rows = probe()
        rows[0]["hz"] = 0
        self.assertEqual(self.status(rows, "probe"), "UNKNOWN")


if __name__ == "__main__":
    unittest.main()
