"""Success-rate-only figure for slides/paper:  python plot_success.py [exp] [out.png]
(no parenthetical in the title: the definition of success lives in the text)."""
import json, os, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from plot_sim import STYLE, MAIN, XLABEL, load, aggregate

exp = sys.argv[1] if len(sys.argv) > 1 else "alpha"
here = os.path.dirname(os.path.abspath(__file__))
out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(here, "figures", f"sim_{exp}_success.png")
recs = [r for r in load(os.path.join(here, "figures", f"sim_{exp}.jsonl")) if r["method"] in MAIN]
x = recs[0]["x"]
values = sorted({r["value"] for r in recs}, reverse=(x == "alpha"))
agg, _ = aggregate(recs)
fig, ax = plt.subplots(figsize=(7.6, 4.0))
xs = list(range(len(values)))
for m in MAIN:
    label, color, marker = STYLE[m]
    ys = [agg[(v, m)]["ok"] / agg[(v, m)]["n"] * 100 if (v, m) in agg else float("nan") for v in values]
    ax.plot(xs, ys, color=color, marker=marker, linewidth=1.8, label=label)
ax.set_xticks(xs)
ax.set_xticklabels([str(v) for v in values])
ax.set_xlabel(XLABEL.get(x, x))
ax.set_ylabel("success rate [%]")
ax.set_ylim(-3, 103)
ax.grid(alpha=0.3)
ax.legend(fontsize=8, loc="upper right" if x == "alpha" else "best", frameon=True)
fig.tight_layout()
fig.savefig(out, dpi=200)
print("written", out)
