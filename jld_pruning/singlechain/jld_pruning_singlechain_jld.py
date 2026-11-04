"""SINGLE-CHAIN JLD: harmonic vs non-harmonic candidate counts, JLD vs RTAS'20.

JLD counted over the GLOBAL chain hyperperiod (HP-dependent). The HP-independent
"+ homogeneous" companion is jld_pruning_singlechain_jld_homogeneous.py.

No "no-cyclic-transition" assumption: each task on the chain draws its period
INDEPENDENTLY at random from the pool (repeats allowed). Because periods repeat,
HP = lcm(pool) stays bounded as the chain grows, so N can scale freely.

L_E = sum of the chain's task periods (alpha=1).

For each chain length N we draw `REPS` random chains, compute the RTAS'20
arrangement count (faithful, eqs 11-16) and the JLD compositional count
(sum_e MDA-hat < L_E), and plot the geometric mean.
Figure -> figures/singlechain_jld.png
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/ for jld_pruning_core

import itertools
import math
import random
from functools import reduce
from math import gcd
from pathlib import Path

import matplotlib.pyplot as plt

from jld_pruning_core import (
    consumer_specs, convolve_count_below, edge_histogram,
    mda_min_edge, rtas_arrangement_count,
)

HARM = [5, 10, 20, 40]          # RETIRED 09-15: harmonic hp = max period <= sum(T)
                                # makes the latency test vacuous (see CLAUDE.md)
NONHARM = [10, 30, 50, 100]     # 09-15 user decision: the only pool from now on
                                # (was [5, 10, 15, 20, 50])
NS = list(range(2, 15))
REPS = 1000
SEED = 3

OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def _lcm(xs):
    return reduce(lambda a, b: a * b // gcd(a, b), xs)


def sample_chains(pool, n, reps, rng):
    """Chains to evaluate for one N. A length-N chain over a P-period pool has only
    P**N distinct realisations, so if P**N <= reps we **enumerate them all** (the
    geo-mean is then the exact population value, no sampling waste/noise); otherwise
    we draw `reps` random chains."""
    if len(pool) ** n <= reps:
        return [list(c) for c in itertools.product(pool, repeat=n)]
    return [[rng.choice(pool) for _ in range(n)] for _ in range(reps)]


def counts_for(per):
    """(RTAS, JLD compositional) for one chain (period per task), L_E = sum(per).

    JLD is counted over the GLOBAL chain hyperperiod (HP-dependent). The
    per-super-period (HP-independent) variant lives in jld_pruning_compare_persp.py."""
    hp = _lcm(sorted(set(per)))
    edges = list(zip(per, per[1:]))
    rtas = rtas_arrangement_count(per, psi0=False)
    specs = [consumer_specs(Tp, Tc, hp) for Tp, Tc in edges]
    mins = [mda_min_edge(s, Tp) for (s, _), (Tp, _) in zip(specs, edges)]
    L = sum(per)                                   # alpha = 1
    sum_min = sum(mins)
    hists = []
    for (s, _), (Tp, _), mn in zip(specs, edges, mins):
        B_e = L - (sum_min - mn)
        hists.append(edge_histogram(s, Tp, B_e))
    jld = convolve_count_below(hists, L)
    return float(rtas), float(jld)


def _gmean(xs):
    xs = [x for x in xs if x > 0]
    if not xs:
        return None
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def series(pool):
    rng = random.Random(SEED)
    ns, rtas_g, jld_g = [], [], []
    for n in NS:
        rt, jl = [], []
        for per in sample_chains(pool, n, REPS, rng):    # enumerate-if-small, else sample
            r, j = counts_for(per)
            rt.append(r); jl.append(j)
        ns.append(n)
        rtas_g.append(_gmean(rt)); jld_g.append(_gmean(jl))
    return ns, rtas_g, jld_g


def main():
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.6), sharey=True)
    panels = [(HARM, f"HARMONIC pool {HARM}"),
              (NONHARM, f"NON-HARMONIC pool {NONHARM}")]
    for ax, (pool, title) in zip(axes, panels):
        ns, rtas_g, jld_g = series(pool)
        ax.plot(ns, rtas_g, "s-", color="black", lw=2.6, ms=5,
                label="RTAS'20 ")
        ax.plot(ns, jld_g, "o-", color="#d62728", lw=2.4, ms=5,
                label="JLD compositional")
        ax.set_yscale("log")
        ax.set_xlabel("chain length  N  (# tasks)", fontsize=11)
        ax.set_title(title, fontsize=12, fontweight="bold")
        ax.set_xticks(ns)
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=10, loc="upper left")
    axes[0].set_ylabel("# candidates  (log scale)", fontsize=12)

    fig.suptitle("JLD compositional vs RTAS'20 candidate count  "
                 f"(L = Σ task periods; mean over {REPS} random chains per N)",
                 fontsize=13, fontweight="bold")


    out = OUT / "singlechain_jld.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"saved {out}")


if __name__ == "__main__":
    main()
