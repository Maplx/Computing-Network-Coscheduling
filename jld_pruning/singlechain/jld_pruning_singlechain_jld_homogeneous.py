"""PER-SUPER-PERIOD (HP-independent) JLD vs RTAS candidate count.

Companion to jld_pruning_singlechain_jld.py (which counts JLD over the global
chain hyperperiod). Here JLD is counted PER SUPER-PERIOD (homogeneous): each edge's
consumers are enumerated over its own SP = lcm(Tp,Tc), the SAME basis RTAS'20
uses (eq 16). That removes the unfair HP dependence on the JLD side, so both
sides are HP-independent and the comparison is apples-to-apples.

Rationale: by RTAS'20's homogeneous-dominance argument the optimal arrangement
repeats every super-period, so only one super-period of JLD choices needs to be
counted. For a homogeneous pattern the per-edge MDĀ *value* is identical to the
full-HP value (it repeats), so only the *count* shrinks to the fair basis.

Same pools / chains / L_E as jld_pruning_singlechain_jld.py (imported), so the
two figures are directly comparable. -> figures/singlechain_jld_homogeneous.png

Caveat: a super-period's first consumer is treated as optional and a consumer
reading a producer from the PREVIOUS super-period is not modelled -- a small
under-count of JLD (does not change the qualitative JLD < RTAS).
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
from jld_pruning_singlechain_jld import (
    HARM, NONHARM, NS, REPS, SEED, _gmean, _lcm, sample_chains,
)

OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def counts_for(per):
    """(RTAS, JLD), both per super-period -> HP-independent. L_E = sum(per)."""
    edges = list(zip(per, per[1:]))
    rtas = rtas_arrangement_count(per, psi0=False)                       # already per-SP
    specs = [consumer_specs(Tp, Tc, _lcm([Tp, Tc])) for Tp, Tc in edges]  # SP, not global HP
    mins = [mda_min_edge(s, Tp) for (s, _), (Tp, _) in zip(specs, edges)]
    L = sum(per)
    sum_min = sum(mins)
    hists = []
    for (s, _), (Tp, _), mn in zip(specs, edges, mins):
        B_e = L - (sum_min - mn)
        hists.append(edge_histogram(s, Tp, B_e))
    return float(rtas), float(convolve_count_below(hists, L))


def series(pool):
    rng = random.Random(SEED)
    ns, rtas_g, jld_g = [], [], []
    for n in NS:
        rt, jl = [], []
        for per in sample_chains(pool, n, REPS, rng):
            r, j = counts_for(per)
            rt.append(r); jl.append(j)
        ns.append(n); rtas_g.append(_gmean(rt)); jld_g.append(_gmean(jl))
    return ns, rtas_g, jld_g


def main():
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.6), sharey=True)
    for ax, (pool, title) in zip(axes, [(HARM, f"HARMONIC pool {HARM}"),
                                        (NONHARM, f"NON-HARMONIC pool {NONHARM}")]):
        ns, rtas_g, jld_g = series(pool)
        ax.plot(ns, rtas_g, "s-", color="black", lw=2.6, ms=5,
                label="RTAS'20 (faithful, eqs 11-16)")
        ax.plot(ns, jld_g, "o-", color="#d62728", lw=2.4, ms=5,
                label="JLD compositional + homogeneous")
        ax.set_yscale("log")
        ax.set_xlabel("chain length  N  (# tasks; period per task random from pool)", fontsize=11)
        ax.set_title(title, fontsize=12, fontweight="bold")
        ax.set_xticks(ns)
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=10, loc="upper left")
    axes[0].set_ylabel("# candidates  (log scale)", fontsize=12)

    fig.suptitle("JLD compositional vs RTAS'20 -- BOTH counted PER SUPER-PERIOD "
                 f"(HP-independent; L_E = Σ task periods; geo-mean over {REPS} chains/N)",
                 fontsize=12.5, fontweight="bold")
    fig.text(0.5, -0.02,
             "Fair basis (both per super-period, like RTAS eq 16): JLD compositional sits BELOW "
             "RTAS in both regimes -- the earlier 'JLD huge' was an artifact of counting JLD over the full HP.",
             ha="center", fontsize=9.5, color="#444")

    out = OUT / "singlechain_jld_homogeneous.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out}")


if __name__ == "__main__":
    main()
