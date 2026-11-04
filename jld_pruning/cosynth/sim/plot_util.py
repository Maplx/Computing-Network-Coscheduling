"""Utilisation sweeps (10-28): success rate of the four methods vs core utilisation (ucore) and vs link
utilisation (ulink), one figure with two panels.   python plot_util.py [out.png]
Also writes figures/sim_util_table.md (success %, median time of successful runs, realised loads, any-method)."""
import json
import os
import statistics
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from plot_sim import STYLE, MAIN, load, aggregate

here = os.path.dirname(os.path.abspath(__file__))
# python plot_util.py [ucore,ulink | ucore2,ulink2] [out.png]
EXPS = sys.argv[1].split(",") if len(sys.argv) > 1 else ["ucore", "ulink"]
tag = "" if EXPS[0] == "ucore" else "_" + EXPS[0].replace("ucore", "").replace("ulink", "")
out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(here, "figures", f"sim_util{tag}.png")
PANELS = [(e, "core utilisation (busiest core)" if e.startswith("ucore") else "link utilisation (busiest link)") for e in EXPS]

fig, axes = plt.subplots(1, 2, figsize=(11, 4.0))
lines = []
for ax, (exp, xlabel) in zip(axes, PANELS):
    path = os.path.join(here, "figures", f"sim_{exp}.jsonl")
    if not os.path.exists(path):
        ax.set_visible(False)
        continue
    recs = [r for r in load(path) if r["method"] in MAIN]
    values = sorted({r["value"] for r in recs})
    agg, union = aggregate(recs)
    # realised load per point (mean over instances), from the method records
    real = {}
    for v in values:
        key = "max_core_load" if exp.startswith("ucore") else "max_link_load"
        xs = [r["inst"][key] for r in recs if r["value"] == v and r["method"] == "ours" and "inst" in r]
        real[v] = sum(xs) / len(xs) if xs else float("nan")
    xs = [real[v] for v in values]
    for m in MAIN:
        label, color, marker = STYLE[m]
        ys = [agg[(v, m)]["ok"] / agg[(v, m)]["n"] * 100 if (v, m) in agg else float("nan") for v in values]
        ax.plot(xs, ys, color=color, marker=marker, linewidth=1.8, label=label)
    ax.set_xlabel(xlabel)
    ax.set_ylabel("success rate [%]")
    ax.set_ylim(-3, 103)
    ax.grid(alpha=0.3)
    lines.append((exp, values, agg, union, real, recs[0].get("params", {}), recs[0].get("budget")))
axes[0].legend(fontsize=8, frameon=True)
fig.tight_layout()
fig.savefig(out, dpi=600)
fig.savefig(out.replace(".png", ".pdf"))
print("written", out)

with open(os.path.join(here, "figures", f"sim_util{tag}_table.md"), "w") as f:
    for exp, values, agg, union, real, pr, budget in lines:
        bound = f"alpha = {pr['alpha']}" if pr.get("alpha") is not None else f"beta = {pr.get('beta')}"
        n = agg[(values[0], MAIN[0])]["n"]
        f.write(f"# experiment {exp}: n per point = {n}, budget {budget} s, {bound}, n_tasks = {pr.get('n_tasks')}, "
                f"n_chains = {pr.get('n_chains')}, same seeds at every point\n\n")
        f.write("| target | realised load | " + " | ".join(f"{STYLE[m][0]} ok% / median t ok [s]" for m in MAIN) + " | any method |\n")
        f.write("|---|---|" + "---|" * len(MAIN) + "---|\n")
        for v in values:
            cells = []
            for m in MAIN:
                a = agg.get((v, m))
                if not a:
                    cells.append("-"); continue
                t = statistics.median(a["t_ok"]) if a["t_ok"] else float("nan")
                cells.append(f"{a['ok'] / a['n'] * 100:.0f} / {t:.1f}")
            u = union.get(v, [0, 0])
            f.write(f"| {v} | {real[v] * 100:.1f} % | " + " | ".join(cells) + f" | {u[1]}/{u[0]} |\n")
        f.write("\n")
print("written", os.path.join(here, "figures", f"sim_util{tag}_table.md"))
