"""Multi-chain: worst-case (sufficient) vs best-case (necessary) latency pruning vs RTAS.

Same idea as singlechain/jld_pruning_singlechain_jld_bestcase.py, on the shared-task
DAG cases. The conservative compositional filter keeps a candidate only if
    Σ_{e∈E} MDĀ(e) < L_E   for every chain E              (SUFFICIENT, worst-case)
which over-prunes (the sum over-estimates the chain MDA). A NECESSARY (best-case)
filter prunes only candidates that cannot possibly be feasible:
    max_{e∈E} MDĀ(e) < L_E   for every chain E            (NECESSARY, best-case)
because MDA(chain) >= max single-edge MDĀ. Since Σ >= max,
    sufficient_count  <=  (true feasible)  <=  necessary_count,
and the gap = candidates that MIGHT be latency-feasible but the worst-case method prunes.

The necessary condition is per-edge independent (each edge needs MDĀ(e) < the smallest
L_E among the chains through it), so the necessary count is a per-edge PRODUCT -- no
joint DP. Both JLD counts use the global-HP heterogeneous basis, like multichain_jld.py.
-> figures/multichain_jld_bestcase.png
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/ for jld_pruning_core

import math
import random
from pathlib import Path

import matplotlib.pyplot as plt

from functools import lru_cache

from jld_pruning_core import consumer_specs, best_edge_histogram
from multichain_cases import CASES, HARM_POOL, NONHARM_POOL, case_nodes
from multichain_jld import _chain_edges, _lcm, sample_assignments, system_counts

REPS = 10
SEED = 5
EPS = 1e-9
OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


@lru_cache(maxsize=None)
def _best_hist(Tp, Tc, hp):
    """Cached best-case edge histogram keyed by (Tp,Tc,hp) -- a few distinct keys recur
    across the thousands of random assignments, so this is computed only a handful of times."""
    return best_edge_histogram(consumer_specs(Tp, Tc, hp)[0], Tp, Tc)


def necessary_count(case, period):
    """# combinations passing the best-case (necessary) filter, PER-EDGE product form:
    keep a candidate iff every chain has max_{e∈E} (best-case MDĀ(e)) < L_E, i.e. each edge
    e needs best-MDĀ(e) < min L_E over chains through e. This factorises per edge (no joint
    DP) -> tractable.

    NOTE: this is the `max`-combination necessary, which is LOOSER (counts ≥) than the
    `Σ`-combination `Σ_{e∈E} best-MDĀ(e) < L_E` the single-chain script uses. We use it here
    because the Σ-combination needs a joint DP over the shared chains that, with the small
    best-case ages, barely prunes and blows up (N≥9 intractable). It is still a valid
    necessary upper bracket (sufficient ≤ Σ-necessary ≤ this)."""
    edges = list(case["edges"])
    chains = case["chains"]
    HP = _lcm(sorted(set(period.values())))
    ep = {e: (period[e[0]], period[e[1]]) for e in edges}
    L = [sum(period[v] for v in ch) for ch in chains]
    cedges = [set(_chain_edges(ch)) for ch in chains]
    prod = 1
    for e in edges:
        cs = [ci for ci, ce in enumerate(cedges) if e in ce]
        Bp = min(L[ci] for ci in cs)                       # min L_E over chains through e
        h = _best_hist(ep[e][0], ep[e][1], HP)
        prod *= sum(c for v, c in h.items() if v < Bp - EPS)
    return float(prod)


def _gmean(xs):
    xs = [x for x in xs if x > 0]
    return math.exp(sum(math.log(x) for x in xs) / len(xs)) if xs else None


def series(pool):
    rng = random.Random(SEED)
    ns, rtas_g, suff_g, nec_g = [], [], [], []
    for n, case in sorted(CASES.items()):
        nodes = case_nodes(case)
        rt, su, ne = [], [], []
        for period in sample_assignments(nodes, pool, REPS, rng):
            r, j = system_counts(case, period, 1.0, basis="hp")   # RTAS, sufficient
            rt.append(r); su.append(j); ne.append(necessary_count(case, period))
        ns.append(n)
        rtas_g.append(_gmean(rt)); suff_g.append(_gmean(su)); nec_g.append(_gmean(ne))
    return ns, rtas_g, suff_g, nec_g


def main():
    panels = [(HARM_POOL, f"HARMONIC pool {HARM_POOL}"),
              (NONHARM_POOL, f"NON-HARMONIC pool {NONHARM_POOL}")]
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.6), sharey=True)
    for ax, (pool, title) in zip(axes, panels):
        ns, rtas_g, suff_g, nec_g = series(pool)
        print(f"\n{title}")
        print(f"  {'N':>3} {'RTAS':>12} {'JLD necessary':>14} {'JLD sufficient':>15} "
              f"{'gap(nec/suff)':>14}")
        for i, n in enumerate(ns):
            gap = nec_g[i] / suff_g[i] if suff_g[i] else float('nan')
            print(f"  {n:>3} {rtas_g[i]:>12.2e} {nec_g[i]:>14.2e} {suff_g[i]:>15.2e} "
                  f"{gap:>14.1f}")
        ax.plot(ns, rtas_g, "s-", color="black", lw=2.6, ms=5, zorder=5,
                label="RTAS'20")
        ax.plot(ns, nec_g, "^-", color="#2ca02c", lw=2.2, ms=5,
                label="JLD necessary (best-case, per-edge: max DA_best < L_E)")
        ax.plot(ns, suff_g, "o-", color="#d62728", lw=2.2, ms=4,
                label="JLD sufficient (worst-case: Σ DA_worst < L_E)")
        ax.set_yscale("log")
        ax.set_xlabel("N  (# tasks in the DAG)", fontsize=11)
        ax.set_title(title, fontsize=12, fontweight="bold")
        ax.set_xticks(ns)
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=9, loc="upper left")
    axes[0].set_ylabel("# candidate job-DAGs  (log scale)", fontsize=12)
    fig.suptitle("Multi-chain: worst-case (sufficient) vs best-case (necessary) latency "
                 f"pruning vs RTAS  (L_E = Σ chain periods; geo-mean over {REPS} assign./case)",
                 fontsize=11.5, fontweight="bold")
    fig.text(0.5, -0.02, "Gap between the two JLD lines = candidates that MIGHT be "
             "latency-feasible but the conservative worst-case filter prunes.",
             ha="center", fontsize=9.5, color="#444")
    out = OUT / "multichain_jld_bestcase.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
