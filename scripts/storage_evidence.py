"""Classify synthetic IndexedDB and CacheStorage session observations."""

PHASES = ("a-seed", "a-read", "b-seed", "b-read", "a-final", "fresh")
FIELDS = ("indexed_db", "cache_storage")
VALUES = {"absent", "empty", "a", "b", "other", "unsupported", "error"}
EXPECTED = ("absent", "a", "absent", "b", "a", "absent")


def classify(rows):
    def result(status, reason, **details):
        return dict(status=status, reason=reason, **details)

    if (not isinstance(rows, list) or len(rows) != len(PHASES) + 1 or
            not all(isinstance(row, dict) for row in rows) or
            any(row.get("scenario") != "isolation-storage" for row in rows) or
            rows[-1].get("completed") is not True or
            [row.get("phase") for row in rows[:-1]] != list(PHASES)):
        return result("UNKNOWN", "incomplete storage experiment")
    visits = rows[:-1]
    if any(not isinstance(row.get(field), str) or row[field] not in VALUES
           for row in visits for field in FIELDS):
        return result("UNKNOWN", "invalid storage observation")
    checks = {}
    for field in FIELDS:
        values = tuple(row[field] for row in visits)
        if values[0] != "absent":
            checks[field] = "UNKNOWN"
        elif (values[2] in {"empty", "a", "b", "other"} or values[3] == "a" or
              values[4] == "b" or values[5] in {"empty", "a", "b", "other"}):
            checks[field] = "FAIL"
        elif values == EXPECTED:
            checks[field] = "PASS"
        else:
            checks[field] = "UNKNOWN"
    if "FAIL" in checks.values():
        return result("FAIL", "unexpected data or namespace in isolated session", checks=checks)
    if all(status == "PASS" for status in checks.values()):
        return result("PASS", "both storage positive controls and clean restart observed", checks=checks)
    return result("UNKNOWN", "unsupported storage or missing positive control", checks=checks)
