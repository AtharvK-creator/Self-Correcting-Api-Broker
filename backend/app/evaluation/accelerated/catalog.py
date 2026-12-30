"""Operator-owned public development catalog. No injected faults or evaluation labels."""
from dataclasses import dataclass
from ..development.sources import key

DOMAINS = """weaving picks strokes
ceramics tiles plates
etching passes runs
binder leaves sheets
orchard crates bins
gardens sprouts shoots
brewery casks barrels
bakery loaves batches
pottery bowls vessels
quarry slabs blocks
loom spools reels
concert seats places
rail coaches cars
marina berths slips
kiln trays racks
printing copies impressions
studio frames stills
workshop pegs pins
theatre rows tiers
freight pallets skids""".splitlines()


def obj(**fields):
    return dict(type="object",properties=fields,required=sorted(fields),additionalProperties=False)


def number(i):
    return dict(type="integer",minimum=1,maximum=800+i)


def info(i):
    return dict(title=DOMAINS[i].split()[0]+".lab.invalid",version=f"{i+1}.6")


def route(i,name):
    return "/"+DOMAINS[i].split()[0]+"/"+name


def operation(i,name):
    return key([info(i),"PUT",route(i,name)])


@dataclass(frozen=True)
class Grant:
    application: str
    environment: str
    principal: str
    api: str
    version: str
    vocabulary: str
    role: str
    operation: str
    target: str
    schema: str
    origins: tuple
    enabled: bool = True

    def domain(self):
        return (self.application,self.environment,self.principal,self.api,self.version,
                self.vocabulary,self.role,self.target,self.schema)


def grant(i,name):
    family,field,_ = DOMAINS[i].split()
    return Grant("lab-"+family,"isolated","editor",family,info(i)["version"],family+"-terms",
                 "count."+field,operation(i,name),field,key(number(i)),(operation(i,"record"),))
