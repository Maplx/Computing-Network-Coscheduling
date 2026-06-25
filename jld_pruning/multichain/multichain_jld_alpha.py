"""Multi-chain JLD vs RTAS, sweeping the latency-bound tightness alpha.

Companion to multichain_jld.py and the single-chain jld_pruning_singlechain_jld_alpha.py.
Same shared-task DAG cases (multichain_cases.py), but the JLD compositional count
(over the global HP, joint B&B across the shared chains) is computed at several
per-chain latency bounds  L_E(chain) = alpha * Σ(chain periods),  alpha = 1.0, 0.9,
0.8, 0.7. Shows how the candidate count drops as the bound tightens. RTAS is
alpha-independent (one black line).

Aggregation note: like the single-chain alpha figure, the per-N value is the
geo-mean over the SAME batch of random period assignments with infeasible
(count=0) assignments floored to 1 -- so it never drops assignments and stays
monotone in alpha (a tighter alpha can never show MORE candidates). Plain
drop-the-zeros geo-mean would average a different, count-biased subset per alpha
and could make a smaller alpha sit above a larger one (a selection artifact).
-> figures/multichain_jld_alpha.png
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/ for jld_pruning_core

import math
import random
from collections import defaultdict
from pathlib import Path

import matplotlib.pyplot as plt

from jld_pruning_core import (
    consumer_specs, edge_histogram, mda_min_edge, rtas_arrangement_count,
)
from multichain_cases import CASES, HARM_POOL, NONHARM_POOL, case_nodes
from multichain_jld import _chain_edges, _lcm, sample_assignments

ALPHAS = [1.0, 0.9, 0.8, 0.7]
REPS = 1000
SEED = 5
ACOL = {1.0: "#f4a582", 0.9: "#d6604d", 0.8: "#b2182b", 0.7: "#67001f"}
EPS = 1e-9
INF = float("inf")

OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


def counts_for_alphas(case, period, alphas):
    """(RTAS, {alpha: JLD}) for one DAG + period map; JLD over the global HP (joint
    B&B across the shared chains). RTAS and the per-edge specs/min are alpha-independent
    so they are computed ONCE and reused across alphas."""
    edges = list(case["edges"])
    chains = case["chains"]
    HP = _lcm(sorted(set(period.values())))
    ep = {e: (period[e[0]], period[e[1]]) for e in edges}
    cedges = [set(_chain_edges(ch)) for ch in chains]
    edge_chains = {e: [ci for ci, ce in enumerate(cedges) if e in ce] for e in edges}

    specs, mdamin = {}, {}
    for e in edges:
        Tp, Tc = ep[e]
        s, _ = consumer_specs(Tp, Tc, HP)
        specs[e] = s
        mdamin[e] = mda_min_edge(s, Tp)

    rtas = 1
    for e in edges:
        rtas *= rtas_arrangement_count([ep[e][0], ep[e][1]])

    jld = {}
    for alpha in alphas:
        L = [alpha * sum(period[v] for v in ch) for ch in chains]
        B = {}
        for e in edges:
            cs = edge_chains[e]
            B[e] = (INF if not cs else
                    min(L[ci] - sum(mdamin[ee] for ee in cedges[ci] if ee != e)
                        for ci in cs))
        hist = {e: edge_histogram(specs[e], ep[e][0], B[e]) for e in edges}
        # joint B&B DP: state = per-chain accumulated MDĀ sum; prune on overflow
        dp = {tuple([0] * len(chains)): 1}
        for e in edges:
            cs = edge_chains[e]
            h = hist[e]
            nd = defaultdict(int)
            for st, c in dp.items():
                for val, cnt in h.items():
                    nst = list(st)
                    ok = True
                    for ci in cs:
                        nst[ci] += val
                        if nst[ci] >= L[ci] - EPS:
                            ok = False
                            break
                    if ok:
                        nd[tuple(nst)] += c * cnt
            dp = nd
        jld[alpha] = sum(dp.values())
    return float(rtas), jld


def _gmean(xs):
    xs = [x for x in xs if x > 0]
    return math.exp(sum(math.log(x) for x in xs) / len(xs)) if xs else None


def _gmean_floor(xs):
    """Geo-mean over the FULL (same) batch, count=0 floored to 1 -> monotone in alpha."""
    xs = [x if x > 0 else 1.0 for x in xs]
    return math.exp(sum(math.log(x) for x in xs) / len(xs))


def series(pool):
    rng = random.Random(SEED)
    ns, rtas_g = [], []
    jld_g = {a: [] for a in ALPHAS}
    for n, case in sorted(CASES.items()):
        nodes = case_nodes(case)
        rt = []
        jl = {a: [] for a in ALPHAS}
        for period in sample_assignments(nodes, pool, REPS, rng):
            r, j = counts_for_alphas(case, period, ALPHAS)
            rt.append(r)
            for a in ALPHAS:
                jl[a].append(j[a])
        ns.append(n); rtas_g.append(_gmean(rt))
        for a in ALPHAS:
            jld_g[a].append(_gmean_floor(jl[a]))   # same batch, count=0 -> 1: monotone
    return ns, rtas_g, jld_g


def main():
    panels = [(HARM_POOL, f"HARMONIC pool {HARM_POOL}"),
              (NONHARM_POOL, f"NON-HARMONIC pool {NONHARM_POOL}")]
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.6), sharey=True)
    for ax, (pool, title) in zip(axes, panels):
        ns, rtas_g, jld_g = series(pool)
        print(f"\n{title}")
        print("  N    RTAS     " + "  ".join(f"a={a:g}".rjust(11) for a in ALPHAS))
        for i, n in enumerate(ns):
            cells = "  ".join(f"{jld_g[a][i]:11.2e}" for a in ALPHAS)
            print(f"  {n:>2} {rtas_g[i]:9.2e}  {cells}")
        ax.plot(ns, rtas_g, "s-", color="black", lw=2.8, ms=5, zorder=5,
                label="RTAS'20")
        for a in ALPHAS:
            ax.plot(ns, jld_g[a], "o-", color=ACOL[a], lw=2.0, ms=4,
                    label=f"JLD  α={a:g}")
        ax.set_yscale("log")
        ax.set_xlabel("N  (# tasks in the DAG)", fontsize=11)
        ax.set_title(title, fontsize=12, fontweight="bold")
        ax.set_xticks(ns)
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=9.5, loc="upper left")
    axes[0].set_ylabel("# candidate job-DAGs  (log scale)", fontsize=12)
    fig.suptitle("Multi-chain JLD vs RTAS as the latency bound tightens  "
                 f"(L = α·Σ task periods; mean over {REPS} assignments/case, " ,
                 fontsize=12, fontweight="bold")
    out = OUT / "multichain_jld_alpha.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
