"""Draw the independent study figures from aggregate results only."""
from pathlib import Path
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

root = Path(__file__).resolve().parents[2]/"docs/phase16c3"
out = root/"charts"
out.mkdir(exist_ok=True)


def load(name):
    return json.loads((root/(name+".json")).read_text())


metrics = load("independent_validation_metrics")
compare = load("strategy_comparison")
categories = load("category_performance")["category"]
confidence = load("confidence_generalization")
graph = load("graph_contribution")
failure = load("failure_analysis")
arms = list(metrics)
ink, teal, blue, rust = "#152F46","#00796D","#42649A","#B74A2B"
plt.rcParams.update({"font.size":11,"axes.spines.right":False,"axes.spines.top":False,
                     "axes.spines.left":False,"text.color":ink,"xtick.color":ink,"ytick.color":ink,
                     "axes.labelcolor":ink,"svg.hashsalt":"SCAB16C3"})


def canvas(title,subtitle):
    fig,ax = plt.subplots(figsize=(10,5.6))
    fig.subplots_adjust(left=.21,right=.93,bottom=.2,top=.75)
    fig.text(.05,.90,title,weight="bold",size=19)
    fig.text(.05,.83,subtitle,size=11)
    fig.text(.05,.046,"SCAB-Bench v1   /   Independent synthetic validation   •   Provisional machine labels   •   Local simulation",size=10,color=blue)
    ax.set_axisbelow(True)
    ax.grid(axis="x",color="#DFE8ED")
    ax.tick_params(length=0,pad=7)
    return fig,ax


def save(fig,name):
    svg = out/(name+".svg")
    fig.savefig(svg,metadata={"Date":None})
    lines = svg.read_text(encoding="utf8").splitlines()
    svg.write_text("\n".join(line.rstrip() for line in lines)+"\n",encoding="utf8",newline="\n")
    fig.savefig(out/(name+".png"),dpi=320)
    plt.close(fig)


def rates(name,title,note,items):
    fig,ax = canvas(title,note)
    for i,(label,r) in enumerate(items.items()):
        if r["n"]:
            x = r["value"]*100
            lo,hi = np.array(r["ci95"])*100
            ax.hlines(i,lo,hi,color=blue,lw=3)
            ax.scatter(x,i,s=70,c=teal,zorder=3)
            ax.text(x+6 if x<70 else x-15,i,f'{r["k"]}/{r["n"]}   ·   {x:.1f}%',
                    va="center",ha="left" if x<70 else "right")
        else:
            ax.text(0,i,"Unavailable   /   no dispatch",va="center",color=blue)
    ax.set(yticks=range(len(items)),yticklabels=list(items),xlim=(-2,103),ylim=(len(items)-.45,-.55),
           xlabel="Percent   •   Wilson 95% intervals")
    save(fig,name)


for name,key,title,note in [
        ("01_recovery","recovery","Verified recovery by strategy","180 recoverable cases per strategy, including 140 edits and 40 retries."),
        ("02_precision","precision","Precision among second dispatches","An empty denominator leaves precision undefined. Both executing strategies missed one deadline."),
        ("04_abstention","abstain","Correct abstentions","Expected state and no success claim were required, including 40 unresolved outcomes.")]:
    rates(name,title,note,{a:metrics[a][key] for a in arms})
rates("03_categories","Recovery by failure category","B0 and B5 matched. B1–B4 recovered none. Four abstention-only categories have no recovery denominator.",
      {k.title():g["B0"]["recovery"] for k,g in categories.items() if g["B0"]["recovery"]["n"]})

fig,ax = canvas("Graph evidence availability","All strategies faced the same 40 graph cases. Transfer accuracy is undefined without eligible evidence.")
vals = [graph["B2"][k] for k in ("targets","recoverable","eligible_history","evidence_exclusive_wins")]
ax.barh(range(4),vals,color=[blue,teal,blue,teal],height=.55)
for i,v in enumerate(vals):
    ax.text(v+.7,i,str(v),va="center",weight="bold")
ax.set(yticks=range(4),yticklabels=["Graph cases","Repair labels","Eligible history","Exclusive wins"],xlim=(0,44),ylim=(3.6,-.6),xlabel="Cases")
save(fig,"05_graph")

fig,ax = canvas("Reliability of the frozen retry estimate","B0 and B5 share one occupied bin. Each point represents 40 dispatches per strategy, with paired outcomes.")
b = confidence["B0"]["bins"][0]
x,y = b["mean"],b["observed"]["value"]
ax.plot([0,1],[0,1],ls="--",c=blue)
ax.errorbar(x,y,yerr=abs(np.array(b["observed"]["ci95"])-y)[:,None],fmt="o",color=teal,capsize=6)
lo,hi = b["observed"]["ci95"]
ax.text(.04,.82,f"Predicted  {x:.2%}     Observed  {y:.2%}\nWilson 95% interval   {lo:.2%} – {hi:.2%}")
ax.set(xlim=(0,1.04),ylim=(0,1.04),xlabel="Frozen diagnostic probability",ylabel="Verified fraction")
save(fig,"06_reliability")

fig,ax = canvas("Broker latency including retry waits","Milliseconds on a logarithmic scale. Local concurrent workloads affect timing.")
for j,(label,color) in enumerate(zip(["P50","P95","P99"],[teal,blue,rust])):
    ax.scatter([metrics[a]["broker_ms"][j] for a in arms],np.arange(6)+.18*(j-1),s=58,c=color,label=label)
ax.set(xscale="log",yticks=range(6),yticklabels=arms,ylim=(5.6,-.6),xlabel="Milliseconds",xlim=(60,6000))
ax.legend(ncol=3,loc="center right",frameon=False)
save(fig,"07_latency")

fig,ax = canvas("Why recoverable cases were missed","Primary attribution per miss. History includes dictionary gaps and retrieval vetoes.")
left = np.zeros(6)
for key,label,color in [("unsupported_transformation","Unsupported edit",blue),("insufficient_history","No eligible history",teal),("unverifiable","Late claim",rust)]:
    v = np.array([failure[a]["primary"][key] for a in arms])
    ax.barh(range(6),v,left=left,color=color,label=label,height=.65)
    for i,n in enumerate(v):
        if n>3:
            ax.text(left[i]+n/2,i,str(n),color="white",va="center",ha="center")
        elif n:
            ax.text(left[i]+3,i,"1 late",va="center",color=rust)
    left += v
ax.set(yticks=range(6),yticklabels=arms,ylim=(5.6,-.6),xlim=(0,185))
ax.legend(ncol=3,loc="upper center",bbox_to_anchor=(.5,-.10),frameon=False)
save(fig,"08_failures")

fig,ax = canvas("Recovery across two synthetic inventories","The two inventories have different mechanisms. These are descriptive rates from separate runs.")
for i,(key,label,color) in enumerate([("fresh","Fresh calibration  /  252",blue),("independent","Independent  /  180",teal)]):
    ax.scatter([100*compare[a][key]["value"] for a in arms],np.arange(6)+.22*(i-.5),color=color,s=65,label=label)
ax.set(yticks=range(6),yticklabels=arms,xlim=(-3,103),ylim=(5.6,-.6),xlabel="Verified recovery (%)")
ax.legend(loc="center",frameon=False)
save(fig,"09_generalization")

fig,ax = canvas("Safety and execution integrity","Counts by arm. Late claims failed the independent five-second rule despite one commit each.")
ax.axis("off")
table = ax.table(cellText=[[metrics[a][k]["k"] for a in arms] for k in
                 ("unsafe","false_claim","duplicate_rate","pending_rate","unresolved_rate","escalation")]+
                 [[metrics[a]["upstream"] for a in arms]],colLabels=arms,
                 rowLabels=["Unsafe edits","False claims","Duplicate writes","Pending","Unresolved","Mock calls","Upstream calls"],
                 cellLoc="center",bbox=[.04,0,.94,1])
for (i,j),cell in table.get_celld().items():
    cell.set_edgecolor("white")
    cell.set_facecolor(ink if i==0 else "#E8F2F2" if i%2 else "#F3F6F9")
    cell.get_text().set_color("white" if i==0 else rust if i==2 and j in (0,5) else ink)
save(fig,"10_integrity")
