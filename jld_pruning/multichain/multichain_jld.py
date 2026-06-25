"""Multi-chain JLD compositional pruning vs RTAS'20 candidate count.

Same question as the single-chain study, but on task DAGs whose cause-effect
chains SHARE tasks/edges (multichain_cases.py). The new wrinkle: one data edge
may sit on several chains at once, so the per-edge JLD choice is constrained by
EVERY chain through it simultaneously. We therefore can't convolve one chain in
isolation -- we run a joint branch-and-bound DP over all edges that tracks the
accumulated MDĀ upper bound of EACH chain and prunes a partial assignment the
moment any chain would exceed its own bound L_E (slide-10 B&B, generalised to a
shared-task DAG).

Counts reported, per case (N = 5..12), per period pool (harmonic / non-harmonic):
  * RTAS'20  = ∏ over ALL edges of the faithful per-edge arrangement count
               (eqs 11-16). RTAS enumerates every arrangement combination
               irrespective of the latency bounds, so chains don't reduce it.
  * JLD compositional (global HP)  -- per-edge MDĀ histograms over the global HP,
               joint DP keeps only combinations with Σ_{e∈E} MDĀ(e) < L_E for ALL
               chains E.  (HP-dependent.)
  * JLD compositional + homogeneous (per super-period) -- identical, but each
               edge's histogram is counted over its own SP = lcm(Tp,Tc) (the
               RTAS-matched, HP-independent basis).

L_E(chain) = α · Σ periods of the chain's tasks (α = 1 by default).
-> figures/multichain_jld.png
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/ for jld_pruning_core

from collections import defaultdict
from functools import reduce
from math import gcd
from pathlib import Path

import itertools
import math
import random

import matplotlib.pyplot as plt

from jld_pruning_core import (
    consumer_specs, edge_histogram, homog_edge_histogram, homog_mda_min,
    mda_min_edge, rtas_arrangement_count,
)
from multichain_cases import (
    CASES, HARM_POOL, NONHARM_POOL, case_nodes, periods_for_case,
)

REPS = 1000          # random period assignments per case (geo-mean), like the single-chain figs
SEED = 5
EPS = 1e-9
INF = float("inf")
OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def _lcm(xs):
    return reduce(lambda a, b: a * b // gcd(a, b), xs)


def _chain_edges(chain):
    return list(zip(chain, chain[1:]))


def system_counts(case, period, alpha=1.0, basis="hp"):
    """(RTAS, JLD) candidate counts for one DAG + period map.

    basis = "hp"  -> JLD counted over the global hyperperiod (HP-dependent)
    basis = "sp"  -> JLD counted per super-period lcm(Tp,Tc) (HP-independent).
    """
    edges = list(case["edges"])
    chains = case["chains"]
    HP = _lcm(sorted(set(period.values())))
    ep = {e: (period[e[0]], period[e[1]]) for e in edges}        # (Tp, Tc) per edge
    L = [alpha * sum(period[v] for v in ch) for ch in chains]     # L_E per chain
    cedges = [set(_chain_edges(ch)) for ch in chains]
    edge_chains = {e: [ci for ci, ce in enumerate(cedges) if e in ce] for e in edges}

    # Both bases use the SAME consumers over the global HP; the homogeneous basis
    # restricts to the SP-periodic subset, so its count is guaranteed <= the
    # heterogeneous one (per edge, hence jointly).
    specs, mdamin = {}, {}
    for e in edges:
        Tp, Tc = ep[e]
        s, _ = consumer_specs(Tp, Tc, HP)
        specs[e] = s
        mdamin[e] = (mda_min_edge(s, Tp) if basis == "hp"
                     else homog_mda_min(s, Tp, Tc, HP))

    # per-edge budget = min over chains through e of  L_E - Σ_{e'≠e in E} MDĀ_min(e')
    B = {}
    for e in edges:
        cs = edge_chains[e]
        if not cs:
            B[e] = INF
        else:
            B[e] = min(L[ci] - sum(mdamin[ee] for ee in cedges[ci] if ee != e)
                       for ci in cs)

    if basis == "hp":
        hist = {e: edge_histogram(specs[e], ep[e][0], B[e]) for e in edges}
    else:
        hist = {e: homog_edge_histogram(specs[e], ep[e][0], ep[e][1], HP, B[e])
                for e in edges}

    # RTAS: product of faithful per-edge arrangement counts (chain-independent)
    rtas = 1
    for e in edges:
        rtas *= rtas_arrangement_count([ep[e][0], ep[e][1]])

    # JLD joint B&B DP: state = per-chain accumulated MDĀ sum; prune on overflow
    dp = {tuple([0] * len(chains)): 1}
    for e in edges:
        cs = edge_chains[e]
        h = hist[e]
        nd = defaultdict(int)
        for st, c in dp.items():
            for val, cnt in h.items():
                ns = list(st)
                ok = True
                for ci in cs:
                    ns[ci] += val
                    if ns[ci] >= L[ci] - EPS:        # can never return below L_E
                        ok = False
                        break
                if ok:
                    nd[tuple(ns)] += c * cnt
        dp = nd
    jld = sum(dp.values())
    return rtas, jld


def _gmean(xs):
    xs = [x for x in xs if x > 0]
    if not xs:
        return None
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def sample_assignments(nodes, pool, reps, rng):
    """REPS random period assignments (one period per node); enumerate all P^|nodes|
    if that is <= reps (then the geo-mean is exact)."""
    if len(pool) ** len(nodes) <= reps:
        return [dict(zip(nodes, combo))
                for combo in itertools.product(pool, repeat=len(nodes))]
    return [{v: rng.choice(pool) for v in nodes} for _ in range(reps)]


def series(pool, alpha=1.0):
    rng = random.Random(SEED)
    ns, rtas_g, hp_g, sp_g = [], [], [], []
    for n, case in sorted(CASES.items()):
        nodes = case_nodes(case)
        rt, hp, sp = [], [], []
        for period in sample_assignments(nodes, pool, REPS, rng):
            r, jhp = system_counts(case, period, alpha, basis="hp")
            _, jsp = system_counts(case, period, alpha, basis="sp")
            rt.append(r); hp.append(jhp); sp.append(jsp)
        ns.append(n)
        rtas_g.append(_gmean(rt)); hp_g.append(_gmean(hp)); sp_g.append(_gmean(sp))
    return ns, rtas_g, hp_g, sp_g


def main(alpha=1.0):
    panels = [(HARM_POOL, f"HARMONIC pool {HARM_POOL}"),
              (NONHARM_POOL, f"NON-HARMONIC pool {NONHARM_POOL}")]
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.6), sharey=True)
    for ax, (pool, title) in zip(axes, panels):
        ns, rtas_g, hp_g, sp_g = series(pool, alpha)
        print(f"\n{title}   (alpha={alpha})")
        print(f"  {'N':>3} {'RTAS':>14} {'JLD(HP)':>14} {'JLD+homog(SP)':>16}")
        for i, n in enumerate(ns):
            print(f"  {n:>3} {rtas_g[i]:>14.3e} {hp_g[i]:>14.3e} {sp_g[i]:>16.3e}")
        ax.plot(ns, rtas_g, "s-", color="black", lw=2.6, ms=5, zorder=5,
                label="RTAS'20")
        ax.plot(ns, hp_g, "o-", color="#d62728", lw=2.2, ms=4,
                label="JLD")
        ax.plot(ns, sp_g, "o-", color="#1f77b4", lw=2.2, ms=4,
                label="JLD + RTAS'20")
        ax.set_yscale("log")
        ax.set_xlabel("N  (# tasks in the DAG)", fontsize=11)
        ax.set_title(title, fontsize=12, fontweight="bold")
        ax.set_xticks(ns)
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=9.5, loc="upper left")
    axes[0].set_ylabel("# candidate job-DAGs  (log scale)", fontsize=12)
    fig.suptitle("Multi-chain JLD vs RTAS'20 candidate count  ",
                 fontsize=12.5, fontweight="bold")
    out = OUT / "multichain_jld.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
