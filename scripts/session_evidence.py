"""Evaluate one synthetic two-session data-isolation experiment."""

PHASES = ("a-seed", "a-read", "b-seed", "b-read", "a-final")
FIELDS = ("cookie", "http_cookie", "storage")
VALUES = {"empty", "a", "b", "other"}


def classify(rows):
    def result(status, reason, **details):
        return dict(status=status, reason=reason, **details)

    if (not isinstance(rows, list) or len(rows) != 6 or
            not all(isinstance(row, dict) for row in rows) or
            any(row.get("scenario") != "isolation-session" for row in rows) or
            rows[-1].get("completed") is not True or
            [row.get("phase") for row in rows[:-1]] != list(PHASES)):
        return result("UNKNOWN", "incomplete or unexpected session experiment")
    visits = rows[:-1]
    for row in visits:
        if (any(not isinstance(row.get(field), str) or row[field] not in VALUES for field in FIELDS) or
                type(row.get("cache_token")) is not int or row["cache_token"] < 1 or
                type(row.get("network_hits")) is not int or
                row["network_hits"] < row["cache_token"]):
            return result("UNKNOWN", "invalid session observation")
    hits = [row["network_hits"] for row in visits]
    tokens = [row["cache_token"] for row in visits]
    if hits != sorted(hits):
        return result("UNKNOWN", "nonmonotonic HTTP request counter")
    expected = ("empty", "a", "empty", "b", "a")
    leaks = [f"{row['phase']}:{field}" for i, row in enumerate(visits)
             for field in FIELDS if (i == 2 and row[field] != "empty") or
             (i == 3 and row[field] == "a") or (i == 4 and row[field] == "b")]
    if tokens[2] in tokens[:2] or tokens[3] in tokens[:2] or tokens[4] in tokens[2:4]:
        leaks.append("http-cache")
    if leaks:
        return result("FAIL", "cross-session data observed", leaks=leaks)
    if any(row[field] != value for row, value in zip(visits, expected) for field in FIELDS):
        return result("UNKNOWN", "storage/cookie positive control missing")
    if (hits != [1, 1, 2, 2, 2] or tokens != [1, 1, 2, 2, 1]):
        return result("UNKNOWN", "HTTP cache positive control missing")
    return result("PASS", "independent data and positive controls observed",
                  cookies=True, local_storage=True, http_cache=True)
