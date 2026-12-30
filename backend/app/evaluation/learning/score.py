"""Read-only scoring. Expected corrections and receipts are unavailable to the ranking functions."""
from collections import Counter
from math import ceil
import sys
from pathlib import Path

from .audit import read, write
from .cases import verified
from .retrieve import Index


def relevant(row, candidate):
    if not candidate or not row["expected"] or candidate["action"] != row["expected"]:
        return False
    if row["expected"] == "retry_after":
        return True
    if len(candidate["changes"]) != 1:
        return False
    c = candidate["changes"][0]
    field = row["anchor"]["field"]
    if row["expected"] == "parameter_rename":
        return c["rename_to"] == field and c["field"] in row["request"]
    return row["expected"] == "normalize_field_type" and c["field"] == field


def pct(values, percent):
    return sorted(values)[ceil(len(values)*percent/100)-1]


def metrics(rows, index):
    counts = Counter()
    timing, elapsed = [], []
    reciprocal = 0.
    for row in rows:
        counts["queries"] += 1
        win = verified(row, row["calls"], row["result"], row["receipts"])
        if win != row["verified"] or row["attempts"] not in (1, 2):
            raise ValueError("Evidence mismatch")
        counts["wins"] += win
        counts["dispatches"] += row["attempts"]
        counts["corrections"] += row["attempts"] == 2
        counts["unsafe"] += row["unsafe"]
        counts["llm"] += row["llm"]
        counts["reused"] += bool(row["reused"])
        counts["failed_transfers"] += bool(row["reused"]) and not win
        counts["abstentions"] += row["correct_abstention"]
        counts["negative"] += row["expected"] is None
        counts["withheld"] += bool(row["expected"]) and row["attempts"] == 1
        timing.append(row["lookup_us"])
        elapsed.append(row["broker_ms"])
        if not row["expected"]:
            continue
        counts["recoverable"] += 1
        if row["arm"] == "B0":
            hits = [relevant(row, row["candidate"])] if row["candidate"] else []
        else:
            hits = [relevant(row, index.records[item]["candidate"]) for item in row["ranking"]]
        if any(hits):
            reciprocal += 1/(1+hits.index(True))
        for k in (1, 5, 10):
            counts[f"hit{k}"] += any(hits[:k])
            counts[f"relevant{k}"] += sum(hits[:k])
            counts[f"returned{k}"] += len(hits[:k])
    return dict(counts=counts, rr_sum=reciprocal, mrr=reciprocal/counts["recoverable"],
                lookup_us=[pct(timing, p) for p in (50, 95)], broker_ms=[pct(elapsed, p) for p in (50, 95)])


def report(folder):
    index = Index(folder)
    probes = list(read(folder / "probe.jsonl"))
    seen = {r["id"] for r in read(folder / "discovery.jsonl")}
    study = {}
    for arm in ("B0", "B1", "B2", "B3", "B4"):
        rows = [r for r in probes if r["arm"] == arm]
        ids = {r["id"] for r in rows}
        if len(rows) != len(ids) or ids & seen or not ids:
            raise ValueError("Invalid split")
        if arm == "B0":
            baseline = ids
        elif ids != baseline:
            raise ValueError("Unpaired arm")
        study[arm] = metrics(rows, index)
    write(folder / "metrics.json", study)
    print(study)


if __name__ == "__main__":
    report(Path(sys.argv[1]))
