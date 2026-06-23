"""Single-chain JLD vs RTAS — both JLD bases on ONE figure.

Plots, per pool, three lines on identical random chains:
  * RTAS'20 (faithful, eqs 11-16)                          — black
  * JLD compositional, counted over the global HP          — red   (HP-dependent)
  * JLD compositional + homogeneous (per super-period)     — blue  (HP-independent, fair)

So you see in one shot that the global-HP JLD sits ABOVE RTAS while the
per-super-period (RTAS-matched) JLD sits BELOW it. Same pools/chains/L_E as
jld_pruning_singlechain_jld.py (imported). -> figures/singlechain_jld_combined.png
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/ for jld_pruning_core

import random
from pathlib import Path

import matplotlib.pyplot as plt

from jld_pruning_singlechain_jld import (
    HARM, NONHARM, NS, REPS, SEED, _gmean, sample_chains, counts_for as counts_hp,
)
from jld_pruning_singlechain_jld_homogeneous import counts_for as counts_sp

OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def series(pool):
    rng = random.Random(SEED)
    ns, rtas_g, hp_g, sp_g = [], [], [], []
    for n in NS:
        rt, hp, sp = [], [], []
        for per in sample_chains(pool, n, REPS, rng):
            r, jhp = counts_hp(per)
            _, jsp = counts_sp(per)
            rt.append(r); hp.append(jhp); sp.append(jsp)
        ns.append(n)
        rtas_g.append(_gmean(rt)); hp_g.append(_gmean(hp)); sp_g.append(_gmean(sp))
    return ns, rtas_g, hp_g, sp_g


def main():
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.6), sharey=True)
    for ax, (pool, title) in zip(axes, [(HARM, f"HARMONIC pool {HARM}"),
                                        (NONHARM, f"NON-HARMONIC pool {NONHARM}")]):
        ns, rtas_g, hp_g, sp_g = series(pool)
        ax.plot(ns, rtas_g, "s-", color="black", lw=2.8, ms=5, zorder=5,
                label="RTAS'20")
        ax.plot(ns, hp_g, "o-", color="#d62728", lw=2.2, ms=4,
                label="JLD compositional")
        ax.plot(ns, sp_g, "o-", color="#1f77b4", lw=2.2, ms=4,
                label="JLD compositional + homogeneous")
        ax.set_yscale("log")
        ax.set_xlabel("chain length  N  (# tasks; period per task random from pool)", fontsize=11)
        ax.set_title(title, fontsize=12, fontweight="bold")
        ax.set_xticks(ns)
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=9.5, loc="upper left")
    axes[0].set_ylabel("# candidates  (log scale)", fontsize=12)

    fig.suptitle("Single-chain JLD vs RTAS'20  (L_E = Σ task periods; "
                 f"geo-mean over {REPS} random chains/N)",
                 fontsize=13, fontweight="bold")


    out = OUT / "singlechain_jld_combined.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out}")


if __name__ == "__main__":
    main()
