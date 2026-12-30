"""Recheck a frozen dataset without running broker strategies."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

from .build import exercise, require
from .leakage import read
from .oracle import public_view, fingerprint


def check(root):
    manifest = json.loads((root/"dataset_manifest.json").read_text())
    for name, value in manifest["sha256"].items():
        require(Path(name).name == name and sha256((root/name).read_bytes()).hexdigest()==value,
                "Changed artifact "+name)
    ids, families, templates, hashes, counts = set(),set(),set(),set(),Counter()
    provenance = {x["scenario_id"]:x for x in read(root/"scenario_provenance.jsonl")}
    for split in ("calibration","independent_validation"):
        rows = list(read(root/(split+".jsonl")))
        visible = read(root/(split+"_inputs.jsonl"))
        graph = list(read(root/(split+"_history.jsonl")))
        require(len(rows)==manifest["partitions"][split]["accepted"], "Size mismatch")
        require({r["scenario_id"] for r in rows if r["category"]=="graph"} ==
                {h["scenario_id"] for h in graph} and all(h["partition"]==split for h in graph), "History scope")
        for row, projection in zip(rows,visible,strict=True):
            sid = row["scenario_id"]
            require(sid not in ids and provenance[sid]["scenario_sha256"]==fingerprint(row)
                    and provenance[sid]["partition"]==split, "Lineage mismatch")
            require(public_view(row)==projection, "Unexpected broker input")
            require(row["api_family"] not in families and row["failure_template_id"] not in templates
                    and fingerprint(row["contract"]) not in hashes, "Partition overlap")
            ids.add(sid)
            response = row["observable_failure"]
            exercise(row, counts)
            require(row["observable_failure"]==response,"Failure mismatch")
        families.update(r["api_family"] for r in rows)
        templates.update(r["failure_template_id"] for r in rows)
        hashes.update(fingerprint(r["contract"]) for r in rows)
    review = list(read(root/"human_review_sample.jsonl"))
    require(len(review)==len({r["scenario_id"] for r in review})>=100 and
            all(fingerprint(r)==provenance[r["scenario_id"]]["scenario_sha256"] for r in review)
            and templates=={r["failure_template_id"] for r in review},"Invalid review sample")
    require(set(provenance)==ids and len(ids)==manifest["accepted"],"Orphan lineage")
    require(counts==json.loads((root/"oracle_verification.json").read_text())["checks"], "QA drift")
    return dict(scenarios=len(ids), families=len(families), templates=len(templates), contracts=len(hashes))


if __name__ == "__main__":
    print(check(Path(sys.argv[1])))
