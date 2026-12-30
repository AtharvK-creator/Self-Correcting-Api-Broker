"""Plot paired B0–B5 aggregate counts without requiring raw data or a broker."""
import argparse
import json
import math
from pathlib import Path

TITLES = {
    "recovery": ("Verified recovery", "Verified repairs and retries / recoverable failures"),
    "repair": ("Command repair", "Verified command edits / repair cases"),
    "retry": ("Retry success", "Verified replays / retry cases"),
    "precision": ("Correction precision", "Verified recoveries / second dispatches"),
    "abstain": ("Correct abstention", "Verified abstentions / abstention cases"),
}
ARMS = ("B0", "B1", "B2", "B3", "B4", "B5")
LABELS = ("Deterministic", "Exact memory", "Structural graph", "Node2Vec", "Hybrid", "Fusion")
STUDIES = {"development": "Development only", "fixture": "Disposable fixtures",
           "final": "Final evaluation"}


def intervals(metrics):
    """Compute Wilson intervals from the counts. Missing denominators stay missing."""
    result = {}
    z = 1.95996398454
    for name in TITLES:
        values = []
        for arm in ARMS:
            row = metrics[arm][name]
            k, n = row["k"], row["n"]
            if type(k) is not int or type(n) is not int or not 0 <= k <= n:
                raise ValueError("Invalid counts")
            if not n:
                values.append(None)
                continue
            p = k/n
            mid = (k+z*z/2)/(n+z*z)
            radius = z*math.sqrt(k*(1-p)+z*z/4)/(n+z*z)
            values.append((k, n, p, max(0, mid-radius), min(1, mid+radius)))
        if name != "precision" and len({v[1] if v else 0 for v in values}) != 1:
            raise ValueError("Unpaired denominator")
        result[name] = values
    return result


def draw(metrics, folder, study):
    from matplotlib import rc_context
    from matplotlib.figure import Figure

    rows = intervals(metrics)
    label = STUDIES[study]
    folder.mkdir(exist_ok=True, parents=True)
    ink, blue, green = "#10293E", "#385CA2", "#006D61"
    with rc_context({"svg.hashsalt": "scab-eval", "svg.fonttype": "none",
                     "font.family": "DejaVu Sans", "font.size": 11}):
        for name, values in rows.items():
            title, subtitle = TITLES[name]
            fig = Figure(figsize=(10.5, 5.8))
            ax = fig.add_axes([.25, .20, .51, .55])
            fig.text(.055, .89, title, fontsize=21, weight="bold", color=ink)
            fig.text(.055, .82, subtitle, color=ink, fontsize=12)
            fig.text(.055, .065, f"{label}   /   Controlled local simulation   •   "
                     "Wilson 95% intervals are descriptive and ignore clustering.", color=ink, fontsize=10)
            ax.set(xlim=(-.025, 1.025), ylim=(5.5, -.5), yticks=range(6),
                   yticklabels=[f"{a}    {t}" for a, t in zip(ARMS, LABELS, strict=True)],
                   xticks=[i/5 for i in range(6)], xticklabels=[f"{i*20}%" for i in range(6)])
            ax.spines[:].set_visible(False)
            ax.set_axisbelow(True)
            ax.grid(axis="x", color="#CCD7E2", lw=.8)
            ax.tick_params(colors=ink, length=0, pad=8)
            for i, value in enumerate(values):
                text = "Unavailable  (0/0)"
                if value is not None:
                    k, n, p, lower, upper = value
                    color = green if i == 0 else blue
                    ax.hlines(i, lower, upper, lw=3, color=color)
                    ax.scatter(p, i, s=75, facecolor=color, edgecolor="white", zorder=3)
                    text = f"{p:.1%}    {k}/{n}"
                ax.text(1.04, i, text, va="center", color=ink, transform=ax.get_yaxis_transform())
            svg = folder/f"{name}.svg"
            fig.savefig(svg, metadata={"Date": None})
            lines = svg.read_text(encoding="utf8").splitlines()
            svg.write_text("\n".join(x.rstrip() for x in lines)+"\n", encoding="utf8", newline="\n")
            fig.savefig(folder/f"{name}.png", dpi=320)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("aggregate", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--study", choices=STUDIES, required=True)
    args = parser.parse_args()
    draw(json.loads(args.aggregate.read_text(encoding="utf8")), args.folder, args.study)
