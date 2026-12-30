"""Read only the named development projections and old local fixtures. No raw archives."""
import ast
from collections import Counter, defaultdict
import json
import re

from .oracle import fingerprint


def read(path):
    with path.open(encoding="utf8") as f:
        for line in f:
            yield json.loads(line)


def shape(value, names=True):
    if isinstance(value, dict):
        return ("object",tuple(sorted((re.sub("[^a-z]", "", k.lower()) if names else "", shape(v,names))
                                      for k,v in value.items())))
    if isinstance(value, list):
        return ("array",tuple(shape(v,names) for v in value))
    return (type(value).__name__,)


def terms(*parts):
    return frozenset(re.findall("[a-z]{2,}", " ".join(map(str, parts)).lower()))


def changed_paths(left, right, path=()):
    """Signature of actual edits ignoring literal payloads and unrelated fields."""
    if type(left) == type(right) == dict:
        for k in sorted(left.keys() | right.keys()):
            if k not in left or k not in right:
                yield path+(k,), "insert" if k not in left else "drop"
            else:
                yield from changed_paths(left[k], right[k], path+(k,))
    elif type(left) == type(right) == list and len(left)==len(right):
        for i,(a,b) in enumerate(zip(left,right)):
            yield from changed_paths(a,b,path+(i,))
    elif type(left) != type(right) or left != right:
        yield path, type(left).__name__+"->"+type(right).__name__


def signatures(method, path, q, b, code, message, corrected):
    payload = [q,b]
    return dict(exact=fingerprint([method,path,payload,code,message]),
                structural=fingerprint([method,shape(payload),code]),
                template=fingerprint([method,shape(payload,False),code,sorted(terms(message))]),
                edit=fingerprint([method,shape(payload),shape(corrected)]) if corrected else None,
                pattern=fingerprint(list(changed_paths(payload,corrected))) if corrected and payload!=corrected else None)


def constant(path, label):
    tree = ast.parse(path.read_text(encoding="utf8"))
    for node in tree.body:
        if isinstance(node,(ast.Assign,ast.AnnAssign)):
            target = node.targets[0] if isinstance(node,ast.Assign) else node.target
            if getattr(target,"id","") == label:
                return node.value
    raise ValueError(label)


class Audit:
    def __init__(self, root):
        self.seen = defaultdict(set)
        self.counts = Counter()
        self.hits = Counter()
        self.cases = defaultdict(set)
        self.words = set()
        self.partition_words = defaultdict(set)
        self.partition_similarity = []
        self.nearest = {}
        self.routes, self.instances, self.families = set(), set(), set()
        self.old_headers = set()
        base = root/"out"/"phase16a-verified"
        for r in read(base/"development.jsonl"):
            if r["partition"] != "development":
                raise ValueError("Development inventory violation")
            p = r["payload"]
            self.families.add(r["family"])
            self.counts[r["category"]] += 1
            if r["category"] == "dependency":
                self.routes.add((p["method"],p["route"]))
                self.words.add(terms(*p["fields"], p["dependency"]))
            elif r["category"] == "failure":
                self.words.add(terms(r["family"], *p["fields"], *[x["kind"] for x in p["faults"]]))
            elif r["category"] == "schema":
                self.instances.add(p["instance"])
        for r in read(base/"operations.jsonl"):
            self.counts["operations"] += 1
            self.routes.add((r["method"],r["route"]))
            self.old_headers.add((r["method"],tuple(sorted(x[0] for x in r["parameters"] if x[1]=="query")),
                                  r["request_body"],tuple(r["responses"])))
        for r in read(base/"derived.jsonl"):
            self.observe("derived",r["method"],r["path"],r["body"],r["first"]["status"],"",r["corrected"])
        for folder in ("phase16b","phase16b1"):
            for label in ("discovery","probe"):
                for r in read(root/"out"/folder/(label+".jsonl")):
                    if r["arm"] != "B0":
                        continue
                    self.families.add(r["anchor"]["family"])
                    self.observe(folder+"_"+label,r["method"],r["path"],r["request"],
                                 r["status"],r["error"],r["target"])
        # Read prior fixture declarations without running broker or recovery code.
        backend = root/"backend"
        for r in ast.literal_eval(constant(backend/"app/evaluation/runner.py","TEST_SCENARIOS")):
            self.observe("component",r["method"],r["endpoint"],r["payload"],r["http_status"],r["failure_class"])
        tests = backend/"tests_integration"
        for entry in constant(tests/"pilot_cases.py","CASES").elts:
            args = [ast.literal_eval(v) for v in entry.args]
            field = args[5] if len(args)>5 else "account_id"
            self.observe("pilot","PUT","/orders",{field:"7" if args[0]=="type" else 7,
                         "profile":{"reference":"order-7"}},args[1],args[2],{"account_id":7,"profile":{"reference":"order-7"}} if len(args)>3 and args[3] else None)
        for _,method,units,bin_id,error,_,second in ast.literal_eval(constant(tests/"test_inventory_benchmark.py","ROWS")):
            body = None if method=="GET" else dict(units=units,bin=bin_id,memo="009")
            self.observe("inventory",method,"/stock",body,error,error,
                         dict(units=second[0],bin=second[1],memo="009") if second else None, {"zone":"east"})
        from tests_integration.resilience_cases import records
        for r in records():
            self.observe("resilience",r["method"],r["path"],r["body"],r["first"]["status"],
                         r["first"]["body"].get("error",""),r["corrected"])

    def observe(self, source, method, path, body, code, message, fixed=None, query=None):
        self.counts[source] += 1
        self.routes.add((method,fingerprint(path)))
        self.words.add(terms(path,*(body or {}), message))
        for k,v in signatures(method,path,query or {},body,code,message,[query or {},fixed] if fixed else None).items():
            if v:
                self.seen[k].add(v)

    def check(self, row, split):
        r, response = row["original_request"], row["observable_failure"]
        method, path, q, b = r["method"], r["path"], r["query"], r["body"]
        code, message = response["status"], response["body"]["code"]
        fixes = row["allowed_corrections"] or [None]
        keys = [signatures(method,path,q,b,code,message,[f["query"],f["body"]] if f else None) for f in fixes]
        reasons = {k for x in keys for k,v in x.items() if v and v in self.seen[k]}
        route = re.sub(r"/v\d+([.]\d+)?(?=/|$)", "/v#", path)
        if (method,fingerprint(route)) in self.routes or (method,fingerprint(path)) in self.routes:
            reasons.add("contract_route")
        if row["api_family"] in self.families:
            reasons.add("family")
        if fingerprint(b) in self.instances:
            reasons.add("schema_instance")
        if (method,tuple(sorted(q)),True,("201","default")) in self.old_headers:
            self.hits["generic_interface"] += 1
        words = terms(path,*b,*q,message)
        best = max(len(words & old)/len(words | old) for old in self.words)
        self.nearest[row["scenario_id"]] = round(best,5)
        if best >= .80:
            reasons.add("semantic_review")
        other_words = self.partition_words["calibration"] if split=="independent_validation" else set()
        if other_words:
            cross = max(len(words & w)/len(words | w) for w in other_words)
            self.partition_similarity.append(cross)
            if cross >= .80:
                reasons.add("cross_semantic_review")
        self.partition_words[split].add(words)
        # Ignore literal identifiers and values when checking repeats within an operation.
        identity = fingerprint([method,path,shape(q),shape(b),response])
        if identity in self.cases["identity"]:
            reasons.add("duplicate")
        for group,value in (("identity",identity),("family",row["api_family"]),
                            ("template",row["failure_template_id"]),("contract",fingerprint(row["contract"])),
                            ("shape",keys[0]["structural"]),("edit",keys[0]["edit"]),("pattern",keys[0]["pattern"])):
            if not value:
                continue
            if (group,value) in self.cases["other_"+split]:
                reasons.add("cross_"+group)
            if value in self.cases[group]:
                self.hits["shared_"+group] += 1
            self.cases[group].add(value)
            other = "calibration" if split=="independent_validation" else "independent_validation"
            self.cases["other_"+other].add((group,value))
        return sorted(reasons)
