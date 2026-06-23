"""Clean line chart: candidate count vs number of tasks.

RTAS'20 (no psi=0) is the baseline line; raw JLD (no pruning) is the ceiling.
Compositional curves at a few alphas show where pruning drops BELOW the RTAS
baseline (= our method yields fewer candidates) and how that gap grows with N.

Saves outputs/jld_pruning_lines.png
"""
from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/ for jld_pruning_core

from pathlib import Path

import matplotlib.pyplot as plt

from jld_pruning_core import NS, run

OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)
ALPHAS_PLOT = [1.0, 0.7, 0.5, 0.4]
ACOL = {1.0: "#d62728", 0.7: "#ff7f0e", 0.5: "#2ca02c", 0.4: "#1f77b4"}


def compute():
    rows = run()
    rtas = [r["rtas"] for r in rows]
    rawjld = [r["rawjld"] for r in rows]
    comp = {a: [(float(r["comp"][a]) if r["comp"][a] > 0 else None) for r in rows]
            for a in ALPHAS_PLOT}
    return rtas, rawjld, comp


def main():
    rtas, rawjld, comp = compute()

    fig, ax = plt.subplots(figsize=(11, 7))

    # ceiling: raw JLD (no pruning)
    ax.plot(NS, rawjld, color="#999999", lw=2, ls=":", marker="o", ms=4,
            label="raw JLD — no pruning")
    # baseline: RTAS
    ax.plot(NS, rtas, color="black", lw=3.2, marker="s", ms=6,
            label="RTAS'20 (no ψ=0)  — baseline", zorder=5)

    # compositional at each alpha (break the line at infeasible points)
    for a in ALPHAS_PLOT:
        ys = comp[a]
        xs_seg, ys_seg = [], []
        for x, y in zip(NS, ys):
            if y is None:
                if xs_seg:
                    ax.plot(xs_seg, ys_seg, color=ACOL[a], lw=2.2, marker="o", ms=5)
                    xs_seg, ys_seg = [], []
            else:
                xs_seg.append(x); ys_seg.append(y)
        if xs_seg:
            ax.plot(xs_seg, ys_seg, color=ACOL[a], lw=2.2, marker="o", ms=5)
        # legend proxy
        ax.plot([], [], color=ACOL[a], lw=2.2, marker="o", ms=5,
                label=f"compositional, latency α={a:g}")

    ax.set_yscale("log")
    ax.set_xlabel("number of tasks  N", fontsize=13)
    ax.set_ylabel("# candidate job-DAGs   (log scale)", fontsize=13)
    ax.set_title("How many candidate DAGs does each method produce?\n"
                 "below the black RTAS line  =  compositional pruning yields FEWER candidates",
                 fontsize=13, fontweight="bold")
    ax.set_xticks(NS)
    ax.grid(True, which="both", ls=":", alpha=0.4)

    # shade the win region (below RTAS) lightly green
    ax.fill_between(NS, rtas, 1, color="#2ca02c", alpha=0.05)
    ax.annotate("α=0.5 stays below RTAS,\nand the gap widens with N",
                xy=(15, comp[0.5][-1]), xytext=(11.2, 5e3),
                fontsize=11, color="#2ca02c", fontweight="bold",
                arrowprops=dict(arrowstyle="->", color="#2ca02c"))
    ax.annotate("loose latency (α=1): worse than RTAS",
                xy=(15, comp[1.0][-1]), xytext=(8.5, 3e18),
                fontsize=10, color="#d62728")

    ax.legend(fontsize=10.5, loc="lower right", framealpha=0.95)
    fig.text(0.5, -0.02,
             "tent-path tasks (periods 10/20/40/80, every edge q=2); chain = full path; "
             "L_E = α · Σ periods.  Infeasible points (nothing certifiable) leave gaps.",
             ha="center", fontsize=9, color="#555")

    out = OUT / "jld_pruning_lines.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out}")


if __name__ == "__main__":
    main()
