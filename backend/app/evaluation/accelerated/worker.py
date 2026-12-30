"""Trusted, experiment-only read-only recipe graph for the isolated ASGI worker."""
import asyncio
from collections import ChainMap, defaultdict
from dataclasses import replace
from pathlib import Path
import socket
import sys
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np

from app.broker.declared import path_ok
from ..calibration.worker import run
from ..calibration.transfer import edit
from ..development.sources import key
from ..learning.experiment import features
from ..learning.expansion import fusion
from .catalog import DOMAINS, grant, number


class Recipes:
    """Scope and typed-role joins precede ranking. Store operators and evidence hashes only."""
    def __init__(self):
        self.edges = defaultdict(dict)

    def observe(self,src,schema,before,after,failure,receipt,ledger):
        if (not src.enabled or not all(src.domain()) or failure.get("status")!=422
                or not isinstance(failure.get("error"),str) or not failure["error"] or len(before)!=1
                or not src.operation or not path_ok([next(iter(before)),src.target])
                or src.target in before or key(schema)!=src.schema):
            return False
        old,value = next(iter(before.items()))
        if (schema.get("type")!="integer" or type(value) is not int
                or not schema["minimum"]<=value<=schema["maximum"]
                or key(after)!=key({src.target:value})):
            return False
        effect = key([src.operation,after])
        if ledger!=[effect] or receipt!={"status":201,"effect":effect}:
            return False
        signature = tuple(features(dict(request=before,status=failure["status"],error=failure["error"])))
        self.edges[src.domain(),old].setdefault(src.operation,{}).setdefault(signature,set()).add(effect)
        return True

    def eligible(self,dst,old):
        if not dst.enabled or not all(dst.domain()) or not dst.operation:
            return []
        return sorted(origin for origin,patterns in self.edges.get((dst.domain(),old),{}).items()
                      if origin in dst.origins and any(len(wins)>=2 for wins in patterns.values()))


def discover():
    """Run distinct prior requests against a local, closed source operation."""
    graph = Recipes()
    catalog = {}
    for i,(_,field,legacy) in enumerate(s.split() for s in DOMAINS):
        src = grant(i,"record")
        schema = number(i)
        for value in (701,709):
            ledger = []
            def service(body):
                if (set(body)!={field} or type(body[field]) is not int
                        or not schema["minimum"]<=body[field]<=schema["maximum"]):
                    return {"status":422,"error":"validation error"}
                ledger.append(key([src.operation,body]))
                return {"status":201,"effect":ledger[-1]}
            before,after = {legacy:value},{field:value}
            if not graph.observe(src,schema,before,after,service(before),service(after),ledger):
                raise ValueError("Unverified source")
        for g in (src,grant(i,"amend"),replace(grant(i,"preview"),origins=()),
                  replace(grant(i,"archive"),role="historical")):
            catalog[g.operation] = g
    return graph,catalog


class Search:
    def __init__(self,index):
        self.base = index
        self.operations = index.operations
        self.graph,self.catalog = discover()
        self.extra = {}
        self.records = ChainMap(self.extra,index.records)

    def vector(self,signature):
        vectors = [self.base.vectors[k] for k in signature if k in self.base.vectors]
        if vectors:
            v = np.mean(vectors,axis=0)
            if np.linalg.norm(v)>0:
                return v/np.linalg.norm(v)

    def lookup(self,r):
        op,arm = r["anchor"]["operation"],r["arm"]
        dst = self.catalog.get(op)
        if not dst:
            return fusion(self.base,r) if arm=="B5" else (self.base.rank(arm,r),{})
        if r["status"]!=422 or len(r["request"])!=1:
            return [],{}
        old,value = next(iter(r["request"].items()))
        if type(value) is not int or not path_ok([old,dst.target]):
            return [],{}
        scores = {}
        observed = tuple(features(r))
        for origin in self.graph.eligible(dst,old):
            exact = op==origin
            patterns = self.graph.edges[dst.domain(),old][origin]
            supported = [sig for sig,receipts in patterns.items() if len(receipts)>=2]
            if len(supported)!=1:
                continue
            prior, = supported
            if arm=="B1" and not (exact and prior==observed):
                continue
            structural = sum(a==b for a,b in zip(prior,observed,strict=True))/len(observed)
            q,v = self.vector(observed),self.vector(prior)
            cosine = float(q@v) if q is not None and v is not None else None
            if arm=="B3" and (cosine is None or cosine<.80):
                continue
            score = {"B1":1.,"B2":structural,"B3":cosine,
                     "B4":.6*structural+.4*max(0.,cosine or 0),
                     "B5":.25*exact+.55*structural+.2*max(0.,cosine or 0)}[arm]
            if score<.5:
                continue
            rid = key([dst.domain(),origin,old])
            wins = len(patterns[prior])
            # A bounded support heuristic for ranking, never a calibrated probability.
            self.extra[rid] = dict(candidate=dict(action="parameter_rename",changes=edit(old,dst.target)),
                                   origin=origin,confidence=min(.9,(wins+1)/(wins+2)))
            scores[rid] = min(1.,score)
        return sorted(scores,key=lambda k:(-scores[k],k)),scores

    def install(self,stack,current):
        from app.recovery.orchestrator import RecoveryOrchestrator, DeterministicCandidate
        def suggest(broker,failure):
            r = current.get()
            if len(r["ranking"])!=1 or r["ranking"][0] not in self.extra:
                return ()
            rid = r["ranking"][0]
            dst = self.catalog[r["anchor"]["operation"]]
            props,required = broker._contract.fields("body")
            if (not broker._contract.version or broker._contract.ambiguous or
                    set(props)!=required or required!={dst.target} or key(props[dst.target])!=dst.schema
                    or broker._contract.body_schema().get("additionalProperties") is not False):
                return ()
            recipe = self.extra[rid]
            changes = recipe["candidate"]["changes"]
            if not broker._contract.allows("parameter_rename",changes,broker._wire):
                return ()
            r["cross"] = recipe["origin"]!=dst.operation
            return (DeterministicCandidate(action_type="parameter_rename",changes=changes,
                    confidence=recipe["confidence"],reason="Granted verified recipe",evidence_ids=[rid]),)
        stack.enter_context(patch.object(RecoveryOrchestrator,"_additional_candidates",suggest))


if __name__=="__main__":
    with socket.socket(fileno=int(sys.argv[1])) as sock:
        stream = SimpleNamespace(write=sock.sendall,readline=sock.makefile("rb").readline)
        asyncio.run(run(stream,Path(sys.argv[2]),Search))
