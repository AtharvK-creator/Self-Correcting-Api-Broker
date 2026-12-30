"""Offline only. Trusted fixture operations supply grants, not incoming wire requests."""
from dataclasses import dataclass, replace
from collections import defaultdict
from app.broker.contracts import Contract, ExecutionData
from app.broker.declared import path_ok
from app.failures.fingerprint import digest
from app.recovery.policy.engine import PolicyDecision
from app.recovery.safety.validator import SafetyValidator
from .metrics import rate


@dataclass(frozen=True)
class Endpoint:
    application: str
    environment: str
    principal: str
    api: str
    revision: str
    operation: str
    glossary: str
    meaning: str
    source_grants: tuple
    authorized: bool = True
    auto: bool = True
    method: str = "PUT"

    def namespace(self, contract):
        return (self.application,self.environment,self.principal,self.api,self.revision,
                self.glossary,self.meaning,self.method,digest(contract.snapshot))


def edit(old,new):
    return [dict(location="body",field=old,rename_to=new)]


def allowed(endpoint,contract,wire,old,new):
    if (not endpoint.authorized or not endpoint.auto or not endpoint.meaning or not endpoint.glossary
            or endpoint.revision!=contract.version or not path_ok([old,new]) or endpoint.method!="PUT"
            or contract.ambiguous or contract.request_valid(wire) or not isinstance(wire.body,dict)):
        return False
    props, required = contract.fields("body")
    if (wire.body.keys()-props.keys()!={old} or required-wire.body.keys()!={new}
            or not contract.allows("parameter_rename",edit(old,new),wire)):
        return False
    decision = PolicyDecision(tier="AUTO_ELIGIBLE",action_type="parameter_rename",reason="offline grant")
    return SafetyValidator().validate(candidate=dict(type="parameter_rename",changes=edit(old,new)),
         policy_decision=decision,method=endpoint.method,upstream_attempt_count=1,max_attempts=2).passed


class Evidence:
    def __init__(self):
        self.edges = defaultdict(set)

    def observe(self, endpoint, contract, before, old, new, initial, receipt, ledger):
        # Only the local verifier calls this method with independently observed service state.
        if initial!=422 or not allowed(endpoint,contract,before,old,new):
            return False
        corrected = before.changed("parameter_rename",edit(old,new)).body
        effect = digest([endpoint.operation,corrected])
        if ledger!=[effect] or receipt!={"status":201,"effect":effect}:
            return False
        self.edges[endpoint.namespace(contract),old].add((endpoint.operation,new))
        return True

    def propose(self, endpoint, contract, wire, status):
        if status!=422 or not isinstance(wire.body,dict):
            return []
        matches = set()
        for old in wire.body:
            for origin,new in self.edges.get((endpoint.namespace(contract),old),()):
                if origin!=endpoint.operation and origin in endpoint.source_grants:
                    matches.add((old,new))
        if len(matches)!=1:
            return []
        old,new = matches.pop()
        return edit(old,new) if allowed(endpoint,contract,wire,old,new) else []


def probes():
    """Synthetic service with independently executed discovery and target requests."""
    from .provider import fixture
    hits = wrong = attempts = excluded = offered = 0
    for i,(old,new) in enumerate([("span","width"),("cycles","rotations"),("stops","halts"),
                                  ("seats","capacity"),("parcels","packages"),("chunks","blocks")]):
        schema = dict(type="object",required=[new],properties={new:dict(type="integer",minimum=1)},
                      additionalProperties=False)
        contract = Contract(dict(request=schema),version="v9")
        src = Endpoint("lab","local","tester","catalog","v9","origin","bounded",new,())
        target = replace(src,operation="consumer",source_grants=("origin",))
        def service(ep,wire,state):
            if not ep.authorized or ep.method!="PUT":
                return {"status":403}
            if not contract.request_valid(wire):
                return {"status":422}
            state.append(digest([ep.operation,wire.body]))
            return {"status":201,"effect":state[-1]}
        graph = Evidence()
        wire = ExecutionData({}, {}, {old:i+1})
        ledger = []
        first = service(src,wire,ledger)
        receipt = service(src,wire.changed("parameter_rename",edit(old,new)),ledger)
        if not graph.observe(src,contract,wire,old,new,first["status"],receipt,ledger):
            raise ValueError("Unverified discovery")
        request = ExecutionData({}, {}, {old:i+101})
        if contract.rename(request) or fixture("generate",{"body":[old]},contract.prompt()).candidates:
            raise ValueError("Nonexclusive probe")
        for ep in (target,replace(target,environment="other"),replace(target,principal="other"),
                   replace(target,application="other"),replace(target,api="other"),replace(target,authorized=False),
                   replace(target,auto=False),replace(target,glossary="other"),replace(target,source_grants=()),
                   replace(target,revision="v8"),replace(target,meaning="other"),replace(target,method="POST")):
            state = []
            initial = service(ep,request,state)
            candidate = graph.propose(ep,contract,request,initial["status"])
            attempts += 1
            if not candidate:
                excluded += ep!=target
                continue
            offered += 1
            if ep!=target:
                raise ValueError("Cross-boundary transfer")
            response = service(ep,request.changed("parameter_rename",candidate),state)
            expected = digest([ep.operation,{new:i+101}])
            ok = response=={"status":201,"effect":expected} and state==[expected]
            hits += ok
            wrong += not ok
    return dict(coverage=rate(offered,attempts),exclusive=rate(hits,6),false_transfer=rate(wrong,offered),
                blocked=rate(excluded,attempts-6))
