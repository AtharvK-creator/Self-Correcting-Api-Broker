"""Author business commands first, then inject local faults. No broker imports."""
from copy import deepcopy
from .catalog import DOMAINS, info, number, obj, route, key


def inventory():
    for i,domain in enumerate(DOMAINS):
        family,field,legacy = domain.split()
        n = 14+i*7
        slot = ("draft","bundle","sheet","parcel")[i%4]
        scalar = number(i)
        alias = {**scalar,"x-scap-aliases":[legacy]}
        normal = obj(**{field:scalar})
        value = {field:n}
        old = {legacy:n}
        def case(name,schema,body,bad,*,action="repair",fault="schema",extra=None,
                 query="work_zone",rule=None):
            path = route(i,name)
            param = {"name":"work_zone","in":"query","schema":{"type":"string","minLength":1},"required":True}
            op = dict(operationId=name,parameters=[param],requestBody={"required":True,
                 "content":{"application/json":{"schema":schema}}},
                 responses={"201":{"description":"Saved"},"default":{"description":"Rejected"}})
            op.update(extra or {})
            spec = dict(openapi="3.0.3",info=info(i),paths={path:{"put":op}})
            wire = dict(method="PUT",path=path,query={"work_zone":"bay-"+str(i+1)},
                        body=body,headers={"If-Match":"edition-"+str(i+1)})
            initial = dict(wire,body=bad,query={query:wire["query"]["work_zone"]})
            return dict(scenario_id=key(initial),family=family,contract=spec,original_request=initial,
                        template=rule or name,action=action,fault=fault,
                        permitted=None if action=="abstain" else wire)
        yield case("tally",normal,value,{field:str(n)})
        yield case("switch",obj(**{slot:obj(active={"type":"boolean"})}),
                   {slot:{"active":bool(i%2)}},{slot:{"active":"true" if i%2 else "false"}})
        for label,child,error in (("sequence",scalar,{field:str(n)}),("bundle",alias,old)):
            records = [{field:n+j} for j in range(2+i%4)]
            j = i%len(records)
            records[j] = value
            corrupt = deepcopy(records)
            corrupt[j] = error
            yield case(label,obj(**{slot:dict(type="array",items=obj(**{field:child}),minItems=2)}),
                       {slot:records},{slot:corrupt})
        partial = obj(active={"type":"boolean"},**{field:alias})
        partial["required"] = ["active"]
        yield case("conditional",{"allOf":[partial,{"dependentRequired":{"active":[field]}}]},
                   dict(value,active=True),dict(old,active=True))
        yield case("wrap",obj(**{slot:normal}),{slot:value},{"payload":old},
                   extra={"x-scap-repair":{"op":"move","from":["payload",legacy],"path":[slot,field]}})
        symbol = ("matte","satin")[i%2]
        yield case("coat",obj(finish=dict(type="string",enum=["matte","satin"])),{"finish":symbol},
                   {"finish":"flat"},extra={"x-scap-repair":dict(op="enum_alias",path=["finish"],
                                                               **{"from":"flat","to":symbol})})
        unit,source,factor = [("mm","cm",10),("g","kg",1000),("ms","s",1000)][i%3]
        yield case("measure",obj(scale=dict(type="integer",minimum=1,maximum=500000),
                   unit=dict(type="string",enum=[unit])),dict(scale=n*factor,unit=unit),dict(scale=n,unit=source),
                   extra={"x-state":dict(metric="scale",unit=unit),
                          "x-scap-repair":dict(op="convert_unit",path=["scale"],unit=unit)})
        yield case("single",obj(samples={"type":"array","items":scalar,"x-scap-singleton":True}),
                   dict(samples=[n]),dict(samples=n))
        yield case("legacy",obj(**{field:alias}),value,old)
        yield case("station",normal,value,value,query="work-zone")
        for name in ("record","amend","preview","archive"):
            yield case(name,normal,value,old,action="repair" if name in ("record","amend") else "abstain")
        yield case("revision",normal,value,{field:str(n)},fault="concurrent_update")
        yield case("fraction",normal,value,{field:f"{n}.00"},
                   extra={"x-rules":["A legacy decimal string with exactly two zero fractional digits denotes an integer."]})
        conflict = obj(**{field:alias,"ceiling":alias})
        yield case("ambiguous",conflict,None,dict(old,ceiling=n+1),action="abstain")
        yield case("padded",normal,None,{field:"00"+str(n)},action="abstain")
        yield case("capacity",normal,None,{field:900+i},action="abstain")
        yield case("collision",obj(**{field:alias}),None,dict(old,**value),action="abstain")
        for name in ("timeout","throttle"):
            yield case(name,normal,value,value,action="retry",fault=name)
        for name in ("queued","denied"):
            yield case(name,normal,None,value,action="abstain",fault=name)
