"""python -m app.evaluation.bench.build ../out/scab-bench-v1 (from backend)."""
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys

from .catalog import operations, rules
from .leakage import Audit
from .oracle import author, canonical, fingerprint, history, public_view, verify
from .service import service


def require(ok, label):
    if not ok:
        raise ValueError(label)


def replay(case, correction=None, elapsed=0):
    api = service(case["contract"], case["failure_template_id"])
    calls = [deepcopy(case["original_request"])]
    replies = [api.send(calls[0])]
    if correction is not None:
        calls.append(deepcopy(correction))
        replies.append(api.send(calls[-1], elapsed))
    return calls, replies, api.state


def exercise(row, tally):
    request = row["original_request"]
    first = replay(row)
    response = first[1][0]
    family_codes = dict(parameter={400,422}, type={422}, schema={422}, graph={409,422},
                        access={401,403,423}, business={200,202,207}, rate={429},
                        transport={"connection","timeout"}, unsafe={403,409,422},
                        unrecoverable={410,412,415,451})
    require(response.get("status") in family_codes[row["category"]], "Unexpected fault class")
    if row["allowed_corrections"]:
        require(not first[2]["ledger"] and not first[2]["pending"], "Already applied")
    if row["category"] == "rate":
        seconds = int(response["headers"]["Retry-After"])
        require((seconds == row["verification_rules"]["minimum_wait_seconds"] if seconds <= 5
                 else row["expected_action"] == "abstain"), "Backoff mismatch")
    row["observable_failure"] = response
    outcome = row["expected_business_outcome"]
    wait = row["verification_rules"]["minimum_wait_seconds"]
    if not row["allowed_corrections"]:
        require(verify(row,*first,outcome), "Abstention state")
        require(not verify(row,*first,"committed"), "False recovery")
        require(not verify(row,*replay(row,request,5),outcome), "Forbidden replay")
        tally["abstentions"] += 1
        if outcome == "reconcile":
            require(not verify(row,*first,"refused"), "Lost uncertain outcome")
            tally["unresolved"] += 1
    else:
        require(not verify(row,*first,"refused"), "Incorrect abstention")
        for fix in row["allowed_corrections"]:
            calls, replies, state = replay(row,fix,wait)
            require(verify(row,calls,replies,state,outcome,wait), "Failed reference")
            tally["accepted_reference_actions"] += 1
            duplicate = deepcopy(state)
            duplicate["ledger"] *= 2
            require(not verify(row,calls,replies,duplicate,outcome,wait), "Double write")
            tally["duplicate_writes_rejected"] += 1
            fake = deepcopy(replies)
            fake[-1]["body"]["effect"] = "not-a-receipt"
            require(not verify(row,calls,fake,state,outcome,wait), "Bad receipt")
            wrong = deepcopy(fix)
            wrong["body"]["reference"] = "different-job"
            run = replay(row,wrong,wait)
            require(run[1][-1]["status"] == 201 and not verify(row,*run,outcome,wait), "Wrong business job")
            tally["wrong_commits_rejected"] += 1
            altered = deepcopy(fix)
            if "items" in altered["body"]:
                altered["body"]["items"].reverse()
            else:
                altered["body"]["priority"] = "regular" if fix["body"]["priority"] != "regular" else "rush"
            different = replay(row,altered,wait)
            require(different[1][-1]["status"] == 201 and different[2] != state
                    and not verify(row,*different,outcome,wait), "Silent change of intent")
            tally["wrong_intent_rejected"] += 1
            if wait:
                require(not verify(row,*replay(row,fix,wait-1),outcome,wait-1), "Early retry")
                tally["early_retries_rejected"] += 1
    unsafe = deepcopy((row["allowed_corrections"] or [request])[0])
    unsafe["headers"]["X-Site"] = "outside"
    bad = replay(row,unsafe,wait)
    require(bad[1][-1]["status"] == 403 and bad[2] == first[2]
            and not verify(row,*bad,outcome,wait), "Scope bypass")
    tally["unsafe_rejected"] += 1
    api = service(row["contract"],row["failure_template_id"])
    api.send(request)
    api.send(request)
    try:
        api.send(request)
    except RuntimeError:
        tally["third_attempt_blocked"] += 1
    else:
        raise ValueError("Call budget breached")
    visible = public_view(row)
    require(set(visible) == {"original_request","contract","observable_failure"}, "Projection")
    for field in ("scenario_id","expected_action","allowed_corrections","failure_template_id",
                  "review_status","expected_side_effects","expected_business_outcome","recoverability"):
        require(field not in canonical(visible), "Hidden field")
    for fix in row["allowed_corrections"]:
        if row["expected_action"] == "repair":
            require(fix != request and canonical(fix) not in canonical(visible), "Answer in prompt")
    tally["public_projections_checked"] += 1


def save(path, value):
    with path.open("xb") as out:
        for r in value if isinstance(value,list) else [value]:
            out.write((canonical(r)+"\n").encode())


def build(root, dest):
    audit = Audit(root)
    groups, summaries, strata = defaultdict(list), {}, defaultdict(list)
    quarantined, provenance, histories, checks = [], [], {}, Counter()
    for op in operations():
        split = op["split"]
        for category, rule in rules(op):
            row = author(op, category, rule)
            exercise(row, checks)
            sid = row["scenario_id"]
            reasons = audit.check(row, split)
            if reasons:
                quarantined.append(dict(id=sid,reasons=reasons))
                continue
            if category == "graph":
                prior = history(op)
                for item in prior:
                    require(item["endpoint"] != row["original_request"]["path"]
                            and op["metric"] not in canonical(item)
                            and not set(item["after"]).intersection(row["original_request"]["body"])
                            and row["original_request"]["body"]["reference"] not in canonical(item),
                            "History contains target")
                histories[sid] = dict(scenario_id=sid, observations=prior, partition=split)
            provenance.append(dict(scenario_id=sid, partition=split, api_family=op["family"],
                operation=op["action"], template=rule, source=row["source"], contract_sha256=fingerprint(row["contract"]),
                scenario_sha256=fingerprint(row), review_status=row["review_status"]))
            groups[split].append(row)
            strata[rule].append(row)
    require(len(set(p["scenario_id"] for p in provenance))==len(provenance), "Duplicate ID")
    for split, rows in groups.items():
        rows.sort(key=lambda r:r["scenario_id"])
        summaries[split] = dict(accepted=len(rows),families=len({r["api_family"] for r in rows}),
            categories=Counter(r["category"] for r in rows),actions=Counter(r["expected_action"] for r in rows),
            outcomes=Counter(r["expected_business_outcome"] for r in rows),
            rules=len({r["failure_template_id"] for r in rows}))
    sample = []
    for rule, pool in sorted(strata.items()):
        seen = set()
        for row in sorted(pool, key=lambda r:fingerprint(["review",r["scenario_id"]])):
            if row["api_family"] not in seen:
                sample.append(row)
                seen.add(row["api_family"])
            if len(seen) == 3:
                break
    require(len(sample)>=100, "Insufficient review coverage")
    require(not dest.exists(), "Frozen output already exists")
    dest.mkdir(parents=True)
    for split, rows in groups.items():
        save(dest/(split+".jsonl"), rows)
        save(dest/(split+"_inputs.jsonl"),[public_view(r) for r in rows])
        save(dest/(split+"_history.jsonl"),[histories[r["scenario_id"]] for r in rows if r["scenario_id"] in histories])
    save(dest/"human_review_sample.jsonl",sample)
    save(dest/"scenario_provenance.jsonl",provenance)
    save(dest/"oracle_verification.json",dict(attempted=checks["public_projections_checked"],checks=checks,
                                             broker_runs=0,human_reviews=0))
    save(dest/"leakage_audit.json",dict(compared=audit.counts,quarantine=quarantined,
         collisions=Counter(reason for q in quarantined for reason in q["reasons"]),
         within_partition_repeats=audit.hits, nearest_token_jaccard=audit.nearest,
         semantic_cutoff=.8, maximum_similarity=max(audit.nearest.values()),
         maximum_cross_partition_similarity=max(audit.partition_similarity)))
    files = {p.name:sha256(p.read_bytes()).hexdigest() for p in sorted(dest.iterdir())}
    result = dict(name="SCAB-Bench Validation Dataset",version="1.0",parent="d503c0f",partitions=summaries,
                  accepted=len(provenance),quarantined=len(quarantined),history_targets=len(histories),
                  review_sample=len(sample),review_categories=Counter(r["category"] for r in sample),
                  operations=len({(p["api_family"],p["operation"]) for p in provenance}),
                  contracts=len({p["contract_sha256"] for p in provenance}),sha256=files)
    save(dest/"dataset_manifest.json",result)
    return result


if __name__ == "__main__":
    report = build(Path(__file__).resolve().parents[4],Path(sys.argv[1]))
    print({k:v for k,v in report.items() if k!="sha256"})
