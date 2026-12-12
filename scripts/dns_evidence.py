"""Evaluate observed resolver behavior, not a proof of DNS privacy."""
PHASES = ("a-first", "a-repeat", "b-first", "a-final", "b-repeat")


def classify(rows):
    def result(status, reason):
        return dict(status=status, reason=reason)

    if (not isinstance(rows, list) or len(rows) != len(PHASES) + 1 or
            not all(isinstance(row, dict) for row in rows) or
            any(row.get("scenario") != "isolation-dns" for row in rows) or
            rows[-1].get("completed") is not True or
            [row.get("phase") for row in rows[:-1]] != list(PHASES)):
        return result("UNKNOWN", "incomplete DNS experiment")
    visits = rows[:-1]
    if any(row.get("destination") not in ("127.0.0.2", "127.0.0.3") or
           type(row.get("queries")) is not int or row["queries"] < 0 for row in visits):
        return result("UNKNOWN", "invalid DNS observation")
    addresses = [row["destination"] for row in visits]
    queries = [row["queries"] for row in visits]
    if addresses[0] != "127.0.0.2" or queries[0] < 1:
        return result("UNKNOWN", "initial DNS lookup not observed")
    if addresses[1] != addresses[0] or queries[1] != 0:
        return result("UNKNOWN", "same-session cache reuse not observed")
    if addresses[2] == addresses[0] and queries[2] == 0:
        return result("FAIL", "B reused the old address without a new A query")
    if addresses[2] != "127.0.0.3" or queries[2] < 1:
        return result("UNKNOWN", "independent B lookup not established")
    if addresses[3] == addresses[2] and queries[3] == 0:
        return result("FAIL", "A reused B's address without a new A query")
    if addresses[3:] == ["127.0.0.2", "127.0.0.3"] and queries[3:] == [0, 0]:
        return result("PASS", "independent cached addresses observed in this experiment")
    return result("UNKNOWN", "repeat lookup or unexpected address")
