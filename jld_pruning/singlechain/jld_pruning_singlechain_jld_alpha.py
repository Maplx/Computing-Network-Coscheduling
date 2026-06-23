"""SINGLE-CHAIN JLD vs RTAS, sweeping the latency bound tightness alpha.

Same setup as jld_pruning_singlechain_jld.py (full-HP JLD count, random period per
task, same pools/chains imported), but the JLD compositional count is computed at
several latency bounds  L_E = alpha * sum(per),  alpha = 1.0, 0.8, 0.6, 0.4.
Shows how the JLD candidate count drops (and crosses below RTAS) as the bound is
tightened. RTAS is alpha-independent (one black line).
-> figures/singlechain_jld_alpha.png
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/ for jld_pruning_core

import random
from pathlib import Path

import matplotlib.pyplot as plt

from jld_pruning_core import (
    consumer_specs, convolve_count_below, edge_histogram,
    mda_min_edge, rtas_arrangement_count,
)
from jld_pruning_singlechain_jld import HARM, NONHARM, NS, SEED, _gmean, _lcm, sample_chains

ALPHAS = [1.0, 0.8, 0.6, 0.4]
REPS = 10000                                  # 4 alphas x full-HP -> keep modest
ACOL = {1.0: "#f4a582", 0.8: "#d6604d", 0.6: "#b2182b", 0.4: "#67001f"}

OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def counts_for(per):
    """(RTAS, {alpha: JLD}) for one chain, JLD over the global HP, L_E = alpha*sum(per)."""
    hp = _lcm(sorted(set(per)))
    edges = list(zip(per, per[1:]))
    rtas = rtas_arrangement_count(per, psi0=False)
    specs = [consumer_specs(Tp, Tc, hp) for Tp, Tc in edges]
    mins = [mda_min_edge(s, Tp) for (s, _), (Tp, _) in zip(specs, edges)]
    sum_min, sp = sum(mins), sum(per)
    jld = {}
    for a in ALPHAS:
        L = a * sp
        hists = [edge_histogram(s, Tp, L - (sum_min - mn))
                 for (s, _), (Tp, _), mn in zip(specs, edges, mins)]
        jld[a] = float(convolve_count_below(hists, L))
    return float(rtas), jld


def series(pool):
    rng = random.Random(SEED)
    ns, rtas_g = [], []
    jld_g = {a: [] for a in ALPHAS}
    for n in NS:
        rt = []
        jl = {a: [] for a in ALPHAS}
        for per in sample_chains(pool, n, REPS, rng):
            r, j = counts_for(per)
            rt.append(r)
            for a in ALPHAS:
                jl[a].append(j[a])
        ns.append(n); rtas_g.append(_gmean(rt))
        for a in ALPHAS:
            jld_g[a].append(_gmean(jl[a]))
    return ns, rtas_g, jld_g


def main():
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.6), sharey=True)
    for ax, (pool, title) in zip(axes, [(HARM, f"HARMONIC pool {HARM}"),
                                        (NONHARM, f"NON-HARMONIC pool {NONHARM}")]):
        ns, rtas_g, jld_g = series(pool)
        ax.plot(ns, rtas_g, "s-", color="black", lw=2.8, ms=5, zorder=5,
                label="RTAS'20")
        for a in ALPHAS:
            ys = jld_g[a]
            ax.plot(ns, ys, "o-", color=ACOL[a], lw=2.0, ms=4,
                    label=f"JLD  α={a:g}")
        ax.set_yscale("log")
        ax.set_xlabel("chain length  N  (# tasks; period per task random from pool)", fontsize=11)
        ax.set_title(title, fontsize=12, fontweight="bold")
        ax.set_xticks(ns)
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=9.5, loc="upper left")
    axes[0].set_ylabel("# candidates  (log scale)", fontsize=12)

    fig.suptitle("Single-chain JLD vs RTAS as the latency bound tightens  "
                 f"(L_E = α·Σ task periods; geo-mean over {REPS} random chains/N)",
                 fontsize=12.5, fontweight="bold")


    out = OUT / "singlechain_jld_alpha.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out}")


if __name__ == "__main__":
    main()
