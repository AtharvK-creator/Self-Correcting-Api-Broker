"""Only pre-authorized calibration files. Do not enumerate the benchmark directory."""
from collections import Counter
import hashlib
import json

from ..bench.oracle import canonical, public_view, fingerprint
from ..bench.build import exercise, require


HASHES = {
    "calibration.jsonl":"49b1e7d4ab4a7cb1438c3e4b0e2e46b7f5fed416152b942eb709d3116768de5f",
    "calibration_inputs.jsonl":"3af7ea2172a06317bc50ec74e89b5e896c8cd9db1e493d743e728607fd080ed2",
    "calibration_history.jsonl":"0ec3efd7c6746b7274d034783fc87fff88896a18f2483e1861100d70b5b16825",
    "dataset_manifest.json":"f51f99303313b317d857336f4bb2661f25c966321bc94e0ec0d5f898aa522c4e",
}


def checked(root, name):
    digest = HASHES[name]
    path = root/name
    require(not path.is_symlink() and path.is_file(), "Expected regular input")
    blob = path.read_bytes()
    require(hashlib.sha256(blob).hexdigest() == digest, "Frozen input mismatch")
    return [json.loads(line) for line in blob.splitlines()]


def inspect(root):
    manifest, = checked(root, "dataset_manifest.json")
    for name in HASHES:
        if name.endswith(".jsonl"):
            require(manifest["sha256"][name]==HASHES[name], "Manifest mismatch")
    rows = checked(root,"calibration.jsonl")
    inputs = checked(root,"calibration_inputs.jsonl")
    histories = checked(root,"calibration_history.jsonl")
    counts = Counter()
    require(len(rows)==600==len({r["scenario_id"] for r in rows}), "Unexpected inventory")
    require(len(histories)==60 and {h["scenario_id"] for h in histories} ==
            {r["scenario_id"] for r in rows if r["category"]=="graph"}, "History targets")
    for item in histories:
        require(item["partition"]=="calibration" and all(not o["trusted"] for o in item["observations"]),
                "Invalid history provenance")
    for row, visible in zip(rows, inputs, strict=True):
        require(canonical(public_view(row))==canonical(visible), "Private field leakage")
        before = fingerprint(row)
        exercise(row,counts)
        require(fingerprint(row)==before, "Failure drift")
    require(dict(Counter(r["category"] for r in rows)) ==
            manifest["partitions"]["calibration"]["categories"], "Category mismatch")
    return rows, counts
