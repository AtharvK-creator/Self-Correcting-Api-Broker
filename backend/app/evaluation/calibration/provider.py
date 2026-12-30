"""Offline provider fixtures. Only safe structural names enter the generator."""
import json
from app.failures.fingerprint import safe_field
from app.broker.transforms import BLOCK
from app.recovery.llm.base import LLMCandidate, LLMInvocationResult


def fixture(mode, names, schema):
    def result(candidates, error=None):
        return LLMInvocationResult(candidates,0,0,0,error is None,error=error,
                                   model_provider="mock",model_version="structural-v1")
    if mode=="outage":
        raise TimeoutError("simulated unavailable provider")
    if mode=="abstain":
        return result([])
    if mode=="malformed":
        payload = '{"suggestions": ['
    elif mode=="generate":
        suggestions = []
        for location in ("query","body"):
            props = (schema or {}).get(location,{})
            def normalize(k):
                return k.replace("-","").replace("_","").casefold()
            supplied = set(names.get(location,[]))
            for k in supplied - props.keys():
                if not safe_field(k) or BLOCK.search(k):
                    continue
                for dest, field in props.items():
                    if (dest not in supplied and field["required"] and safe_field(dest)
                            and not BLOCK.search(dest) and normalize(k)==normalize(dest)):
                        suggestions.append(dict(location=location,field=k,rename_to=dest))
        payload = json.dumps(dict(suggestions=suggestions))
    else:
        raise ValueError("Unknown fixture")
    try:
        items = json.loads(payload)["suggestions"]
    except (ValueError,KeyError,TypeError):
        return result([],"invalid response")
    if len(items)!=1:
        return result([])
    candidate = LLMCandidate("parameter_rename",items,"Unique structural alias",.72,model_provider="mock",
                             model_version="structural-v1")
    return result([candidate])
