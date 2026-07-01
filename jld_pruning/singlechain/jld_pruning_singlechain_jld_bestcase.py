"""Single-chain: how many candidates does the CONSERVATIVE (worst-case) compositional
filter prune that might actually be latency-feasible?

Our compositional pruning uses the per-edge WORST-CASE MDA and the bound
    MDA(chain) <= Σ_{e∈E} MDĀ(e)                                    (compositional UB)
so it keeps a candidate only if  Σ_e MDĀ(e) < L_E  -- a SUFFICIENT condition. Because
the sum over-estimates the true chain MDA, this OVER-prunes: a candidate it rejects may
still be latency-feasible.

A NECESSARY condition uses, for each (consumer, producer) pair, the per-pair BEST-CASE
(minimum) data age -- the smallest age achievable while both jobs obey their own
[release, deadline] windows and precedence: producer produces as late as its deadline,
consumer reads as early as its release, so
    DA_best(C, P) = max(0, r_C − d_P).
The SAME compositional SUM is then applied (Σ_e best-case MDĀ(e) < L_E), so a candidate is
kept iff even its most optimistic total age is under the bound -- i.e. it COULD be
latency-feasible. Since DA_best ≤ DA_worst pattern-wise, sufficient ⊆ necessary, and

    sufficient_count  <=  (true feasible)  <=  necessary_count.

The gap  necessary − sufficient  = candidates that might be latency-feasible but our
worst-case method prunes. This script plots RTAS'20, the sufficient (worst-case) count,
and the necessary (best-case) count, per pool. -> figures/singlechain_jld_bestcase.png

Both JLD counts are over the global HP (heterogeneous), same basis & combination
(convolution of per-edge histograms, Σ < L_E) as jld_pruning_singlechain_jld.py; only the
per-pair data age differs (best vs worst case).
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/ for jld_pruning_core

import random
from pathlib import Path

import matplotlib.pyplot as plt

from functools import lru_cache

from jld_pruning_core import consumer_specs, best_edge_histogram, convolve_count_below
from jld_pruning_singlechain_jld import (
    HARM, NONHARM, NS, SEED, _gmean, _lcm, sample_chains, counts_for,
)

REPS = 300            # best-case convolve is heavier than the main figures; keep modest
OUT = Path(__file__).resolve().parent / "figures"
OUT.mkdir(exist_ok=True)


@lru_cache(maxsize=None)
def _best_hist(Tp, Tc, hp):
    """Cached best-case edge histogram keyed by (Tp,Tc,hp) -- recurs across random chains."""
    return best_edge_histogram(consumer_specs(Tp, Tc, hp)[0], Tp, Tc)


def necessary_for(per):
    """# combinations with Σ_e (best-case MDĀ(e)) < L_E  (necessary / best-case filter).

    Same compositional SUM as the sufficient (worst-case) method, but each edge's MDĀ uses
    the per-edge CONSISTENT best-case data age (best_edge_histogram: consumers sharing a
    producer share its finish time; DA = max(r_C − f_P, 0) + 2W). Since DA_best ≤ DA_worst,
    this keeps every candidate that COULD be latency-feasible."""
    hp = _lcm(sorted(set(per)))
    L = sum(per)
    hists = [_best_hist(Tp, Tc, hp) for Tp, Tc in zip(per, per[1:])]
    return float(convolve_count_below(hists, L))


def series(pool):
    rng = random.Random(SEED)
    ns, rtas_g, suff_g, nec_g = [], [], [], []
    for n in NS:
        rt, su, ne = [], [], []
        for per in sample_chains(pool, n, REPS, rng):
            r, j = counts_for(per)            # RTAS, sufficient (Σ MDĀ < L_E)
            rt.append(r); su.append(j); ne.append(necessary_for(per))
        ns.append(n)
        rtas_g.append(_gmean(rt)); suff_g.append(_gmean(su)); nec_g.append(_gmean(ne))
    return ns, rtas_g, suff_g, nec_g


def main():
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 5.6), sharey=True)
    for ax, (pool, title) in zip(axes, [(HARM, f"HARMONIC pool {HARM}"),
                                        (NONHARM, f"NON-HARMONIC pool {NONHARM}")]):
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
                label="JLD necessary (best-case: Σ DA_best < L_E)")
        ax.plot(ns, suff_g, "o-", color="#d62728", lw=2.2, ms=4,
                label="JLD sufficient (worst-case: Σ DA_worst < L_E)")
        ax.set_yscale("log")
        ax.set_xlabel("chain length  N  (# tasks)", fontsize=11)
        ax.set_title(title, fontsize=12, fontweight="bold")
        ax.set_xticks(ns)
        ax.grid(True, which="both", ls=":", alpha=0.4)
        ax.legend(fontsize=9, loc="upper left")
    axes[0].set_ylabel("# candidates  (log scale)", fontsize=12)
    fig.suptitle("Single-chain: worst-case (sufficient) vs best-case (necessary) latency "
                 f"pruning vs RTAS  (L_E = Σ periods; geo-mean over {REPS} chains/N)",
                 fontsize=12, fontweight="bold")
    fig.text(0.5, -0.02, "Gap between the two JLD lines = candidates that MIGHT be "
             "latency-feasible but the conservative worst-case filter prunes.",
             ha="center", fontsize=9.5, color="#444")
    out = OUT / "singlechain_jld_bestcase.png"
    fig.savefig(out, dpi=200, bbox_inches="tight", facecolor="white")
    print(f"\nsaved {out}")


if __name__ == "__main__":
    main()
