"""HOMOGENEOUS (HP-independent) JLD vs RTAS candidate count.

Companion to jld_pruning_singlechain_jld.py (which counts the full HETEROGENEOUS
JLD space over the global chain hyperperiod). Here JLD is restricted to the
HOMOGENEOUS patterns -- those that repeat every super-period SP = lcm(Tp,Tc), the
same dominance class RTAS'20 keeps (eq 16). A homogeneous pattern is a STRICT
SUBSET of the heterogeneous ones (it is one of them, plus the constraint that the
per-super-period reads repeat), so by construction

    JLD + homogeneous  <=  JLD compositional        (for every chain, always).

Crucially we count it as that subset on the SAME basis (consumers over the global
HP, same per-consumer ages): homog_edge_histogram restricts edge_histogram's
patterns to one STEADY-STATE super-period block (with the cross-boundary
wrap-around read, so the data age is the true steady-state age, not an
under-counted within-block age). The value is HP-independent (the steady block
repeats), only the count shrinks.

Same pools / chains / L_E as jld_pruning_singlechain_jld.py (imported), so the
two figures are directly comparable. -> figures/singlechain_jld_homogeneous.png
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/ for jld_pruning_core

import random
from pathlib import Path

import matplotlib.pyplot as plt

from jld_pruning_core import (
    consumer_specs, convolve_count_below, homog_edge_histogram,
    homog_mda_min, rtas_arrangement_count,
)
from jld_pruning_singlechain_jld import (
    HARM, NONHARM, NS, REPS, SEED, _gmean, _lcm, sample_chains,
)

OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def counts_for(per):
    """(RTAS, JLD+homogeneous). JLD = the SP-periodic SUBSET of the heterogeneous
    patterns of jld_pruning_singlechain_jld.py (same consumers over the global HP),
    so it is guaranteed <= that script's JLD count. HP-independent in value. L_E = sum(per)."""
    hp = _lcm(sorted(set(per)))
    edges = list(zip(per, per[1:]))
    rtas = rtas_arrangement_count(per, psi0=False)
    specs = [consumer_specs(Tp, Tc, hp)[0] for Tp, Tc in edges]           # same basis as hetero
    mins = [homog_mda_min(s, Tp, Tc, hp) for s, (Tp, Tc) in zip(specs, edges)]
    L = sum(per)
    sum_min = sum(mins)
    hists = []
    for s, (Tp, Tc), mn in zip(specs, edges, mins):
        B_e = L - (sum_min - mn)
        hists.append(homog_edge_histogram(s, Tp, Tc, hp, B_e))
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

    fig.suptitle("JLD compositional + HOMOGENEOUS vs RTAS'20  (homogeneous = SP-periodic "
                 f"subset, HP-independent; L_E = Σ task periods; geo-mean over {REPS} chains/N)",
                 fontsize=12.5, fontweight="bold")
    fig.text(0.5, -0.02,
             "Homogeneous restriction (same dominance class as RTAS eq 16, and a strict subset of the "
             "heterogeneous JLD): sits BELOW RTAS in both regimes -- the earlier 'JLD huge' was the full "
             "heterogeneous space over the global HP.",
             ha="center", fontsize=9.5, color="#444")

    out = OUT / "singlechain_jld_homogeneous.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out}")


if __name__ == "__main__":
    main()
