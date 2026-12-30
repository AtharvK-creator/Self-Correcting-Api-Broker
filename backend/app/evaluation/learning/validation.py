"""Phase 16C offline audit. Only the supplied train and dev files are permitted."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys

from app.evaluation.development.sources import encode, key, tool_tasks
from .audit import checksum, read, write
from .cases import verified
from .score import pct


DIGEST = {"train": "70c1f33b4fa215d71a72fa2b6b2f7be2575088197fc49283cf4799e80b798eed",
          "dev": "a5a2b49b28c66f01bdbac37966c00cca9c6a1027a6d4b5b3a8c1d1d359db27e3"}


def fingerprints(row, projection):
    family = row["domain"]
    # Remove task-specific IDs, split tags and numeric literals for lexical comparison.
    def normalize(s):
        s = re.sub(r"\b[and][td]\d+\b", "<id>", s.lower())
        s = re.sub(r"(?<![a-z])(train|dev)(?![a-z])", "<split>", s)
        return re.sub(r"\d+", "#", s)

    intent = [(c["op"], c.get("tool_name"), normalize(c.get("path", "")),
               c.get("output_path")) for c in row["success_criteria"]]
    plan = row["fault_plan"]
    shape = [family, row["toolset_id"], row["difficulty"], row["tool_schemas"], plan, row["budget"]]
    keys = dict(raw=key(row), identifier=key(row["task_id"]),
                content=key({k:v for k,v in row.items() if k not in ("task_id", "split", "seed")}),
                instruction=key(row["instruction"]), lexical=key([family, normalize(row["instruction"])]),
                full_plan=key(shape), semantic=key([family, intent, plan]),
                template=key([shape, intent]))
    if "reject" not in projection:
        keys.update(near=projection["near"], projection=key([family, projection["version"], projection["payload"]]))
    return keys


def tasks(folder, split):
    if split not in DIGEST:
        raise ValueError("Unapproved split")
    path = folder / (split + ".jsonl")
    if checksum(path) != DIGEST[split]:
        raise ValueError("Unexpected source digest")
    with path.open("rb") as stream:
        for projection in tool_tasks(path, split=split):
            line = stream.readline(65537)
            if len(line) > 65536:
                raise ValueError("Unexpected oversized task")
            row = json.loads(line)
            if row["split"] != split:
                raise ValueError("Split mismatch")
            yield row, projection
        if stream.read(1) or checksum(path) != DIGEST[split]:
            raise ValueError("Source changed")


def audit(folder, output):
    known = defaultdict(set)
    for row, projection in tasks(folder, "train"):
        for kind, value in fingerprints(row, projection).items():
            known[kind].add(value)
    counts, overlap, categories, domains = Counter(), Counter(), Counter(), Counter()
    seen = defaultdict(set)
    records = []
    for row, projection in tasks(folder, "dev"):
        ids = fingerprints(row, projection)
        repeated = [k for k, v in ids.items() if v in seen[k]]
        for k, v in ids.items():
            seen[k].add(v)
        matches = [k for k, v in ids.items() if v in known[k]]
        overlap.update(matches)
        reason = projection.get("reject")
        counts[reason or "accepted"] += 1
        categories[row["gold_summary"].split("fault_family=")[-1]] += 1
        domains[row["domain"]] += 1
        # A goal state or fault recoverability hint is not a wire-level correction oracle.
        if any(k in row for k in ("expected_correction", "expected_action", "original_request")):
            raise ValueError("Reassess label coverage before running")
        blocked = bool(set(matches) & {"raw", "identifier", "content", "projection", "near",
                                       "template", "full_plan", "semantic", "lexical"})
        counts["overlap"] += int(blocked)
        counts["overlapping_accepted"] += int(blocked and not reason)
        counts["insufficient_wire_labels"] += 1
        records.append(dict(task_id=row["task_id"], line=int(projection["at"]), source=DIGEST["dev"],
                            fingerprints=ids, duplicate_keys=repeated, matches=matches,
                            adapter_rejection=reason, domain=row["domain"], difficulty=row["difficulty"],
                            plan_digest=key(row["fault_plan"]), budget_digest=key(row["budget"]),
                            faults=[f["fault_type"] for f in row["fault_plan"]],
                            disposition="quarantine" if blocked else "unlabelled", trusted=False))
    if len(records) != 900 or len(seen["identifier"]) != len(records):
        raise ValueError("Unexpected inventory")
    eligible = sum(not r["adapter_rejection"] and r["disposition"] != "quarantine" for r in records)
    if eligible:
        raise ValueError("Unseen groups require independent wire-label review before splitting")
    with (output/"lineage.jsonl").open("x", encoding="utf8") as out:
        for item in records:
            out.write(encode(item)+"\n")
    write(output/"audit.json", dict(tasks=len(records), counts=counts, sources=DIGEST, overlap=overlap,
                                   distinct={k: len(v) for k,v in seen.items()}, families=categories, domains=domains,
                                   calibration=0, independent=0, eligible=eligible))


def timings(rows):
    return [pct(rows, p) for p in (50, 95, 99)] if rows else None


def ablation(output):
    base = output.parent/"phase16b1"
    freeze = json.loads((output/"frozen.json").read_text())
    for name, digest in freeze["artifacts"].items():
        if checksum(base/name) != digest:
            raise ValueError("Frozen artifact mismatch")
    groups = defaultdict(dict)
    history = {r["id"]: r["anchor"]["operation"] for r in read(base/"positive.jsonl")}
    for r in read(base/"probe.jsonl"):
        groups[r["arm"]][r["id"]] = r
    paired = {True: {}, False: {}}
    for r in read(output/"dev"/"mock_pairs.jsonl"):
        arm = paired[r["mock_enabled"]]
        if (r["id"] in arm or not 1 <= len(r["calls"]) == r["attempts"] <= 2 or r["unsafe"]
                or verified(r, r["calls"], r["result"], r["receipts"]) != r["verified"]):
            raise ValueError("Invalid replay")
        arm[r["id"]] = r
    if any(len(arm) != 820 or arm.keys() != groups["B0"].keys()
           for arm in [*paired.values(), *groups.values()]):
        raise ValueError("Incomplete ablation")
    results = {}
    for suite in ("original", "fresh", "combined"):
        counts, categories, graph = Counter(), Counter(), defaultdict(Counter)
        on, off, delta = [], [], []
        for i, r in paired[True].items():
            if suite != "combined" and suite != r["suite"]:
                continue
            z, ref = paired[False][i], groups["B5"][i]
            if z["llm"] or any(ref[k] != r[k] for k in ("request", "target", "ranking", "llm", "verified")):
                raise ValueError("Baseline drift")
            if any(z[k] != r[k] for k in ("request", "target", "ranking")):
                raise ValueError("Not paired")
            counts.update(n=1, on_wins=int(r["verified"]), off_wins=int(z["verified"]),
                          changed=int(r["calls"] != z["calls"] or r["result"] != z["result"]))
            if r["llm"]:
                counts.update(invoked=1, exclusive=int(r["verified"] and not z["verified"]),
                              both_solved=int(r["verified"] and z["verified"]),
                              neither=int(not r["verified"] and not z["verified"]))
                categories[r["category"]] += 1
                on.append(r["broker_ms"])
                off.append(z["broker_ms"])
                delta.append(on[-1]-off[-1])
            det = groups["B0"][i]["verified"]
            for arm, data in groups.items():
                x = data[i]
                graph[arm].update(won=int(x["verified"]), added=int(x["verified"] and not det),
                                  lost=int(det and not x["verified"]),
                                  failed_reuse=int(bool(x["reused"]) and not x["verified"]),
                                  cross_operation=int(bool(x["reused"]) and
                                                      history[x["reused"]] != x["anchor"]["operation"]))
        results[suite] = dict(counts=counts, invoked_categories=categories, graph=graph,
                              invoked_ms=timings(on), disabled_ms=timings(off), paired_delta_ms=timings(delta))
    write(output/"development.json", results)


if __name__ == "__main__":
    destination = Path(sys.argv[2])
    audit(Path(sys.argv[1]), destination)
    ablation(destination)
