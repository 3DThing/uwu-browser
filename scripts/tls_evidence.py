"""Classify one TLS 1.2 fixture run, not full TLS or P0 certification."""
PHASES = ("a-first", "a-repeat", "b-first", "b-repeat", "a-final")


def classify(rows):
    def result(status, reason):
        return dict(status=status, reason=reason)

    if (not isinstance(rows, list) or len(rows) != len(PHASES) + 1 or
            not all(isinstance(row, dict) for row in rows) or
            any(row.get("scenario") != "isolation-tls" for row in rows) or
            rows[-1].get("completed") is not True or
            [row.get("phase") for row in rows[:-1]] != list(PHASES)):
        return result("UNKNOWN", "incomplete TLS experiment")
    visits, final = rows[:-1], rows[-1]
    if (any(row.get("version") != "TLSv1.2" or type(row.get("reused")) is not bool for row in visits) or
            type(final.get("invalid_request")) is not bool or
            final.get("certificate_result") not in ("bad-identity", "other-error", "loaded")):
        return result("UNKNOWN", "invalid TLS observation")
    if final["invalid_request"]:
        return result("FAIL", "invalid hostname certificate accepted")
    flags = [row["reused"] for row in visits]
    if flags[0] or not flags[1]:
        return result("UNKNOWN", "same-session resumption positive control missing")
    if flags[2]:
        return result("FAIL", "first connection in B resumed an existing TLS session")
    if flags[3:] != [True, True] or final["certificate_result"] != "bad-identity":
        return result("UNKNOWN", "repeat resumption or certificate control missing")
    return result("PASS", "separate TLS resumption and hostname rejection observed")
