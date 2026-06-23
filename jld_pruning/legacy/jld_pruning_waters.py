"""WATERS-inspired JLD pruning experiment (design A).

Per WATERS Section IV.E / Tables VI-VII, simplified for the JLD study:
  * each cause-effect chain = a path of K tasks at K DISTINCT periods
    (multi-rate, time-synchronous ONLY -- no angle-sync); K-1 inter-period
    JLD edges. Same-period runnable padding is dropped (no JLD choice there).
  * K ~ a few (sampled from {2,3,4}), mirroring "~1-3 activation patterns" but
    counting only the multi-rate (>=2 period) chains.
  * L_E = sum of the chain's DISTINCT periods (WATERS rule), x alpha (tightness).
  * periods from a non-harmonic-rich pool.
  * system = M independent chains -> total count = product over chains.

Counts (all exact):
  RTAS          = real per-edge arrangement enumeration (activation-window
                  overlap, paper eqs 11-12) -> product over edges.
  raw JLD       = feasibility-respecting order-preserving count per edge -> product.
  compositional = per chain, #combinations with sum_e MDA-hat(e) < L_E (convolution
                  of per-edge MDA-hat histograms) -> product over chains.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/ for jld_pruning_core

import random
from functools import reduce
from math import gcd

from jld_pruning_core import (
    INF, consumer_specs, convolve_count_below, edge_histogram,
    mda_min_edge, rtas_arrangement_count,
)

POOL = [10, 15, 20, 30, 60]          # mixed harmonic / non-harmonic, HP<=60
K_CHOICES = [2, 3, 4]                  # distinct periods per chain (multi-rate only)
ALPHAS = [1.0, 0.8, 0.6, 0.5, 0.4]
M_SWEEP = [5, 10, 20, 30, 40, 50, 60]
SEED = 7


def lcm(xs):
    return reduce(lambda a, b: a * b // gcd(a, b), xs)


def chain_counts(pers, alpha):
    """(rtas, raw_jld, compositional) for one chain at tightness alpha."""
    hp = lcm(pers)
    edges = list(zip(pers, pers[1:]))                 # consecutive (Tp, Tc)
    rtas = rtas_arrangement_count(pers, psi0=False)   # REAL enumeration
    specs = [consumer_specs(Tp, Tc, hp) for Tp, Tc in edges]
    raw = 1
    for (s, _), (Tp, Tc) in zip(specs, edges):
        raw *= sum(edge_histogram(s, Tp, INF).values())
    mins = [mda_min_edge(s, Tp) for (s, _), (Tp, Tc) in zip(specs, edges)]
    sum_min = sum(mins)
    L = alpha * sum(pers)
    hists = []
    for (s, _), (Tp, Tc), mn in zip(specs, edges, mins):
        B_e = L - (sum_min - mn)
        hists.append(edge_histogram(s, Tp, B_e))
    comp = convolve_count_below(hists, L)
    return rtas, raw, comp


def make_chains(m, rng):
    chains = []
    for _ in range(m):
        k = rng.choice(K_CHOICES)
        pers = sorted(rng.sample(POOL, k))            # distinct -> no cyclic transition
        chains.append(pers)
    return chains


def _geomean(xs):
    xs = [x for x in xs if x > 0]
    if not xs:
        return 0.0
    return pow(reduce(lambda a, b: a * b, xs, 1.0), 1.0 / len(xs))


def per_chain_summary():
    """Stable per-chain view over a large sample of chains (averages out the
    product noise): for each alpha, fraction of chains certifiable and the
    geometric-mean compositional/RTAS ratio over certifiable chains."""
    rng = random.Random(SEED + 1)
    sample = make_chains(400, rng)
    print("\n" + "=" * 100)
    print("  PER-CHAIN view (400 sampled chains) -- the stable signal")
    print("=" * 100)
    print(f"  {'alpha':>6} {'% certifiable':>14} {'geomean(comp/RTAS)':>20}   interpretation")
    print("  " + "-" * 92)
    for a in [1.0, 0.9, 0.8, 0.7, 0.6, 0.5]:
        ratios = []
        feas = 0
        for pers in sample:
            r, _, c = chain_counts(pers, a)
            if c > 0:
                feas += 1
                ratios.append(float(c) / r)
        gm = _geomean(ratios)
        tag = ("compositional BELOW RTAS per chain" if gm < 1
               else "compositional ABOVE RTAS per chain")
        print(f"  {a:>6} {100*feas/len(sample):>13.0f}% {gm:>20.3e}   {tag}")
    print("  (system of M chains => total ratio ~ geomean^M, so the per-chain"
          " gap compounds with #chains)")


def main():
    rng = random.Random(SEED)
    chains = make_chains(max(M_SWEEP), rng)           # fixed pool of chains; prefix = M

    # --- show a few example chains ---
    print("=" * 100)
    print(f"  WATERS-style multi-rate time-sync chains  (pool={POOL}, K in {K_CHOICES})")
    print("=" * 100)
    print("  example chains (periods | edges | L_E@a=1 | per-chain RTAS / rawJLD / comp@a=1):")
    for pers in chains[:8]:
        r, raw, c = chain_counts(pers, 1.0)
        print(f"    {str(pers):20} edges={len(pers)-1}  L_E={sum(pers):4}  "
              f"RTAS={r:>6}  raw={raw:>10}  comp={c:>8}")

    # --- precompute per-chain counts for every alpha ---
    per = {a: [chain_counts(p, a) for p in chains] for a in ALPHAS}
    rtas_list = [c[0] for c in per[ALPHAS[0]]]         # alpha-independent
    raw_list = [c[1] for c in per[ALPHAS[0]]]

    print("\n" + "=" * 100)
    print("  SYSTEM TOTALS: product over M independent chains")
    print("  (compositional ÷ RTAS  <1  =>  our method yields FEWER candidates than RTAS)")
    print("=" * 100)
    print(f"  {'M':>4} {'edges':>6} {'RTAS':>10} {'raw JLD':>11} | "
          + " ".join(f"a={a:<4}".rjust(11) for a in ALPHAS))
    print("  " + "-" * 96)
    for M in M_SWEEP:
        tot_rtas = reduce(lambda x, y: x * y, rtas_list[:M], 1)
        tot_edges = sum(len(p) - 1 for p in chains[:M])
        cells = []
        for a in ALPHAS:
            tot_comp = reduce(lambda x, y: x * y, [c[2] for c in per[a][:M]], 1)
            ratio = (float(tot_comp) / tot_rtas) if tot_rtas else float("nan")
            cells.append(f"{ratio:>11.2e}")
        tot_raw = reduce(lambda x, y: x * y, raw_list[:M], 1)
        print(f"  {M:>4} {tot_edges:>6} {float(tot_rtas):>10.2e} {float(tot_raw):>11.2e} | "
              + " ".join(cells))
    print("\n  (cells are compositional/RTAS ratio; raw JLD shown for scale; "
          "0.00e+00 = infeasible at that L_E)")
    print("=" * 100)
    per_chain_summary()


if __name__ == "__main__":
    main()
