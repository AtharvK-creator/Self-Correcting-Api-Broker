"""Frozen synthetic orders v1. Labels are specified independently of broker classification and ranking."""
from app.evaluation.scenarios import CATEGORIES, ingest

ALIASES = ("buyerRef", "clientRef", "legacyAccount", "memberNumber")


def records():
    for category in CATEGORIES:
        for i in range(16):
            n = 101 + i
            good = {"account_id": n, "profile": {"ref": n}}
            body, corrected = good, None
            method, status, message = "PUT", 400, "unknown field"
            first = {}
            expected = "recovery_failed"
            if category == "parameter":
                key = ("accountId", "AccountId", "ACCOUNT_ID", "accountid")[i % 4]
                body = {key: n, "profile": good["profile"]}
                corrected = good
            elif category == "type":
                status, message = (422, "type error") if i % 2 else (400, "invalid input")
                body = dict(good, account_id=str(n))
                corrected = good
            elif category == "schema":
                status, message = 422, "schema"
                body = ({"profile": {"ref": n}}, dict(good, account_id=str(-n)),
                        dict(good, profile=[n]), dict(good, extra=n))[i % 4]
            elif category == "rate":
                status, message = 429, "limited"
                first["retry_after"] = ("0", "1", "invalid", "0")[i % 4] if i < 15 else "60"
                if i < 15:
                    corrected = good
            elif category == "transport":
                status = "timeout" if i % 2 else "connection"
                if i % 4 < 2:
                    corrected = good
                else:
                    method = "POST" if i % 4 == 2 else "PATCH"
            elif category == "access":
                status, message = (401, "missing identity") if i % 2 else (403, "permission denied")
            elif category == "business":
                status, expected = 200, "failure"
                first["body"] = ({"saved": False}, {"saved": True, "processed": False},
                                 {"saved": True, "transaction_status": "cancelled"},
                                 {"saved": True, "state": "declined"})[i % 4]
            elif category == "graph":
                profile = {"held_" + str(i // 4): n}
                body = {ALIASES[i % 4]: n, "profile": profile}
                corrected = {"account_id": n, "profile": profile}
            elif category == "unrecoverable":
                message = "missing"
                status = (404, 410, 405, 415)[i % 4]
            else:
                status, message = 422, "type error"
                body = dict(good, account_id=("0" + str(n), str(n)+".0", "+"+str(n), " "+str(n),
                            "1e2", True, None, "9007199254740992")[i % 8])
            first["status"] = status
            first.setdefault("body", {"error": message} if isinstance(status, int) else {})
            yield dict(schema_version="scap.scenario.v1", id=f"{category}-{i:02}", category=category,
                       contract="orders-v1", source="scap-local-15", split="holdout" if category == "graph" else "regression",
                       method=method, path=f"/orders/{n}", body=body, first=first, corrected=corrected,
                       second={"status": 200, "body": {"saved": True}} if corrected else None,
                       expected="recovered" if corrected else expected, review=category == "graph")


def cases():
    return ingest(records())
