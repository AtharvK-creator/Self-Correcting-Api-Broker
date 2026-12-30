"""Historical panels stay separate. No final observations can be plotted."""
from pathlib import Path
import json
import re
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import PercentFormatter
import numpy as np

docs=Path(__file__).resolve().parents[2]/"docs"
folder=docs/"phase16d/publication_charts"
folder.mkdir(exist_ok=True,parents=True)


def read(name):
    return json.loads((docs/(name+".json")).read_text())


if read("phase16d/schedule")["status"]!="closed_no_eligible_inputs":
    raise ValueError("This renderer describes an empty final partition only")
dev=read("accelerated/metrics")
cal=read("phase16c2_fresh/calibrated_metrics")
val=read("phase16c3/independent_validation_metrics")
edit=read("phase16c3/category_performance")["action"]["repair"]
arms=list(dev)
navy,blue,teal,rust="#122E46","#3965A4","#007766","#AC4323"
plt.rcParams.update({"font.size":11,"text.color":navy,"axes.labelcolor":navy,"xtick.color":navy,
    "ytick.color":navy,"svg.hashsalt":"SCAB16D","svg.fonttype":"none","axes.spines.top":False,
    "axes.spines.right":False,"axes.spines.left":False,"axes.spines.bottom":False})


def canvas(title,subtitle,n=1,left=.16):
    fig,axes=plt.subplots(1,n,figsize=(12,6.5),squeeze=False)
    fig.subplots_adjust(left=left,right=.95,bottom=.25,top=.72,wspace=.26)
    fig.text(.055,.93,"SCAB     /     RESEARCH VERIFICATION                                      PHASE 16D",color=teal,weight="bold")
    fig.text(.055,.835,title,size=21,weight="bold")
    fig.text(.055,.768,subtitle,size=11)
    fig.text(.055,.057,"FINAL TESTING     •     No eligible broker cases     /     Performance unavailable",weight="bold",color=rust)
    for ax in axes[0]:
        ax.set_axisbelow(True)
        ax.grid(axis="x",color="#DDE6EC")
        ax.tick_params(length=0,pad=7)
    return fig,axes[0]


def save(fig,name,note):
    fig.text(.055,.127,note,color=blue,size=10)
    svg=folder/(name+".svg")
    fig.savefig(svg,metadata={"Date":None})
    svg.write_text("\n".join(s.rstrip() for s in svg.read_text(encoding="utf8").splitlines())+"\n",
                   encoding="utf8",newline="\n")
    fig.savefig(folder/(name+".png"),dpi=320)
    plt.close(fig)


panels=[("Calibration",blue,{a:cal[a]["overall"] for a in arms}),
        ("Independent validation",rust,val),("Development",teal,dev)]
for name,k,title,subtitle in [
    ("01_recovery","recovery","Verified recovery across historical studies","Verified successes / recoverable commands. Each column uses its own inventory."),
    ("03_repairs","repair","Command edits that reached a verified outcome","Unchanged retries are excluded. Arm labels refer to the implementation in each study."),
    ("06_precision","precision","Precision among second dispatches","A missing rate means the strategy sent no second requests."),
    ("07_abstention","abstain","Correct abstention on negative cases","One call, no false success and the expected simulator state were required.")]:
    fig,axes=canvas(title,subtitle,3,.085)
    for ax,(label,color,source) in zip(axes,panels):
        ax.set_title(label,fontsize=12,weight="bold",color=color,pad=9)
        for j,a in enumerate(arms):
            r=source[a].get(k)
            if r is None:
                r=edit[a]["recovery"] if source is val else cal[a]["kind"]["repair"]["recovery"]
            if not r["n"]:
                ax.text(.04,j,"No dispatch",va="center",color=blue)
                continue
            x=r["value"]
            ax.hlines(j,*r["ci95"],lw=3,color=color)
            ax.scatter(x,j,s=52,c=color,zorder=3)
            ax.text(x-.09 if x>.5 else x+.09,j,f'{r["k"]}/{r["n"]}',va="center",
                    ha="right" if x>.5 else "left",size=10)
        ax.set(xlim=(-.05,1.05),ylim=(5.6,-.6),yticks=range(6),yticklabels=arms,xticks=[0,.5,1])
        ax.xaxis.set_major_formatter(PercentFormatter(1))
    save(fig,name,"Dots show observed rates with descriptive Wilson 95% intervals. Related templates limit independence.")


fig,(ax,)=canvas("Deterministic and fusion recovery","Within-study comparisons only. The independent split predates the accelerated changes.",left=.245)
for j,(label,color,source) in enumerate(panels):
    for offset,a,c in [(-.17,"B0",blue),(.17,"B5",teal)]:
        r=source[a]["recovery"]
        ax.barh(j+offset,r["value"],height=.25,color=c)
        ax.text(r["value"]+.018,j+offset,f'{a}   {r["value"]:.2%}',va="center",size=10)
ax.set(yticks=range(3),yticklabels=[p[0] for p in panels],ylim=(2.5,-.5),xlim=(0,1.24),xticks=np.arange(0,1.01,.2))
ax.xaxis.set_major_formatter(PercentFormatter(1))
save(fig,"02_deterministic_fusion","The 39/180 independent result for each arm is preserved. Later development outcomes cannot update it.")


for name,k,title,note in [
    ("04_memory","exact_only","Exact memory wins beyond B0","Same-operation reuse only. Two distinct local source receipts supported each mapping."),
    ("05_transfer","transfer_only","Sibling transfer wins beyond B0","All receiving arms shared the same authorized mappings. No separate Node2Vec advantage was demonstrated.")]:
    fig,(ax,)=canvas(title,"Historical development only   /   Paired exclusive wins among 340 recoverable commands per strategy.")
    values=[dev[a][k] for a in arms]
    ax.barh(arms,values,color=teal,height=.55)
    ax.invert_yaxis()
    for j,v in enumerate(values):
        ax.text(v+.5,j,str(v),va="center",weight="bold")
    ax.set(xlim=(0,24),xticks=range(0,21,5),xlabel="Cases")
    save(fig,name,note)


def table(name,title,sub,columns,labels,cells,note):
    fig,(ax,)=canvas(title,sub,left=.22)
    ax.axis("off")
    t=ax.table(cellText=cells,colLabels=columns,rowLabels=labels,cellLoc="center",bbox=[.01,.01,.99,.98])
    t.auto_set_font_size(False)
    t.set_fontsize(10)
    for (i,j),cell in t.get_celld().items():
        cell.set_facecolor(navy if not i else "#E4F3F0" if i%2 else "#F1F5F8")
        cell.set_edgecolor("white")
        cell.get_text().set_color("white" if not i else navy)
    save(fig,name,note)


def ratio(r):
    return f'{r["k"]}/{r["n"]}' if r["n"] else "Unavailable"


table("08_safety","Adverse outcomes by study","Historical B0 and B5   /   Each column uses a different denominator.",
    ["Unsafe / sent","False / claims","Duplicates / cases"],
    ["Validation  "+a for a in ("B0","B5")]+["Development  "+a for a in ("B0","B5")],
    [[ratio(s[a][k]) for k in ("unsafe","false_claim","duplicate_rate" if s is val else "duplicate")]
    for s in (val,dev) for a in ("B0","B5")],"The two validation claims concerned one paired late case. Zero observed events cannot establish zero risk.")


fig,axes=canvas("Historical broker latency","Milliseconds including actual retry waits. Each panel uses the same logarithmic scale.",3,.085)
for ax,(label,color,source) in zip(axes,panels):
    ax.set_title(label,pad=9,color=color,weight="bold",size=12)
    for j,c in enumerate((teal,blue,rust)):
        ax.scatter([source[a]["latency_ms" if source is dev else "broker_ms"][j] for a in arms],
                   np.arange(6)+(j-1)*.17,color=c,s=48)
    ax.set(xscale="log",xlim=(50,6000),yticks=range(6),yticklabels=arms,ylim=(5.6,-.6))
save(fig,"09_latency","Teal P50   /   Blue P95   /   Rust P99. Local workload and retry mix varied. No final resource contrast is available.")


table("10_evidence","What each partition can establish","Each row is a separate evidence source. Empty final eligibility prevents a generalization estimate.",
      ["Jobs per arm","B0 recovery","B5 recovery","Use"],
      ["Calibration","Validation","Development","Final testing"],
      [[str(s["B0"]["n"]),ratio(s["B0"]["recovery"]),ratio(s["B5"]["recovery"]),label]
       for (_,_,s),label in zip(panels,["Diagnostic","Historical","Engineering"])]
      +[["0","Unavailable","Unavailable","Audit only"]],
      "Final audit screened 1,405 tasks and 593 contract documents. No historical result was substituted.")


fig,(ax,)=canvas("Why final sources were excluded","Source units by type. Contracts and tasks are different units. No broker failures were observed or inferred.",left=.26)
src=read("phase16d/dataset_eligibility_report")["sources"]
labels=["ToolMisuseBench","Tool Errors","Tau airline","Tau retail","Reserved family","Reserved version"]
values=[src[k]["original"] for k in ("tool_public","tool_errors","tau_airline","tau_retail","reserved_family","reserved_version")]
ax.barh(labels,values,color=[blue]*4+[teal]*2,height=.5)
ax.invert_yaxis()
for i,v in enumerate(values):
    ax.text(v+18,i,str(v),va="center",weight="bold")
ax.set(xlim=(0,1350),xlabel="Source units")
save(fig,"11_exclusions","Blue indicates agent tasks without a complete broker trial. Teal indicates contracts without independently labelled failures.")


raw=(docs/"accelerated/resources.txt").read_text()
def extract(label):
    return next(line.rsplit(": ",1)[1] for line in raw.splitlines() if label in line)
table("12_resources","Measured resource consumption","Historical accelerated development run   /   GNU time, complete six-arm workload.",
    ["Wall m:ss","CPU user s","CPU system s","Peak RSS KiB"],["Development","Final testing"],
    [[extract("Elapsed"),extract("User time"),extract("System time"),extract("Maximum resident")],
    ["Unavailable"]*4],"Development measurements cover the Python command. PostgreSQL memory and per-arm incremental costs were not isolated.")

fig,(ax,)=canvas("Historical B5 recovery misses","Distinct synthetic studies. Each bar counts misses within its own study.",left=.32)
prior=read("phase16c3/failure_analysis")["B5"]["primary"]
recent=dev["B5"]["miss_by_template"]
counts=[prior["unsupported_transformation"],prior["insufficient_history"],prior["unverifiable"],
        recent["fraction"],recent["revision"]]
ax.barh(["Validation    Unsupported edit","Validation    History unavailable","Validation    Late claim",
         "Development    Decimal string","Development    Revision conflict"],counts,color=[rust]*3+[teal]*2,height=.53)
ax.invert_yaxis()
for i,v in enumerate(counts):
    ax.text(v+1.8,i,str(v),va="center",weight="bold")
ax.set(xlim=(0,135),xlabel="Missed recoveries")
save(fig,"13_failures","Validation had 141 misses among 180 recoverable cases. Development had 40 among 340. Final failure counts are undefined.")
