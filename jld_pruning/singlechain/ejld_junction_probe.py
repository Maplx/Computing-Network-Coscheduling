"""Small-chain probe: per-ejld junction-overlap bounds vs the generic constants.

User's 08-04 insight: the junction overlap f(C_{q+1}) − s(C_q) between consecutive
jobs of the junction task is NOT free to span [2·WCET, 2·T] — under a given ejld the
junction job cannot start before its own producer finishes. So the overlap bounds
become per-ejld quantities (EJLD.junc_span), tightening BOTH sides:
  impossible:  ... − Σ junc_ub(p_e)  ≥ L      (junc_ub ≤ 2T: threshold drops)
  certified:   Σ UB − Σ junc_lb(p_e) < L      (junc_lb ≥ 2W: threshold rises)

This probe brute-forces small chains (explicit gjld enumeration) and compares
OLD (generic constants) vs NEW (per-ejld junc bounds) across WCET settings and α.
Soundness invariants asserted per gjld: old_impossible ⊆ new_impossible,
old_certified ⊆ new_certified, new_certified ∩ new_impossible = ∅.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/

import itertools
from functools import reduce
from math import gcd

from ejld_core import (Chain, DataEdge, build_ejld_set, count_ejlds,
                       gjld_certified, gjld_certified_junc,
                       gjld_impossible, gjld_impossible_junc)

CHAINS = [(5, 10, 15), (10, 20, 40), (5, 10, 20), (15, 10, 5), (10, 15, 20)]
WMODES = [("W=1", lambda T: 1), ("W=T//3", lambda T: T // 3), ("W=T//2", lambda T: T // 2)]
ALPHAS = [0.8, 1.0, 1.2, 1.5, 2.0]
CAP = 300_000


def lcm(xs):
    return reduce(lambda a, b: a * b // gcd(a, b), xs)


def probe(per, wfn):
    hp = lcm(sorted(set(per)))
    wc = tuple(wfn(T) for T in per)
    edges = []
    for k, (Tp, Tc) in enumerate(zip(per, per[1:])):
        e = DataEdge(Tp, Tc, hp, wc[k], wc[k + 1])
        if e.p_latest(0) < 0 or count_ejlds(e) == 0:
            return wc, None                      # some edge entirely infeasible
        if count_ejlds(e) > 2000:
            return wc, "too big"
        edges.append(build_ejld_set(e))
    prod = 1
    for s in edges:
        prod *= len(s)
    if prod > CAP:
        return wc, "too big"
    rows = []
    for alpha in ALPHAS:
        ch = Chain(tuple(per), tuple(range(len(edges))), alpha * sum(per), wc)
        raw = so = co = sn = cn = 0
        for combo in itertools.product(*edges):
            g = dict(enumerate(combo))
            raw += 1
            oi, ci = gjld_impossible(g, [ch]), gjld_certified(g, [ch])
            ni, nc = gjld_impossible_junc(g, [ch]), gjld_certified_junc(g, [ch])
            assert not (oi and not ni), "old impossible must stay impossible"
            assert not (ci and not nc), "old certified must stay certified"
            assert not (ni and nc), "certified and impossible must be disjoint"
            so += (not oi); co += ci
            sn += (not ni); cn += nc
        rows.append((alpha, raw, so, co, sn, cn))
    return wc, rows


def main():
    for per in CHAINS:
        hp = lcm(sorted(set(per)))
        print(f"\n===== chain {per}  (hp={hp}, L=alpha*{sum(per)}) =====")
        print(f"{'WCET':>8} {'alpha':>6} {'raw':>6} | {'surv_old':>8} {'cert_old':>8} | "
              f"{'surv_NEW':>8} {'cert_NEW':>8}")
        for wname, wfn in WMODES:
            wc, rows = probe(per, wfn)
            if rows is None:
                print(f"{wname:>8}   (edge infeasible under WCET={wc} -> 0 candidates)")
                continue
            if rows == "too big":
                print(f"{wname:>8}   (skipped: enumeration too large)")
                continue
            for alpha, raw, so, co, sn, cn in rows:
                print(f"{wname:>8} {alpha:>6} {raw:>6} | {so:>8} {co:>8} | {sn:>8} {cn:>8}")
    print("\nall per-gjld soundness invariants held "
          "(old subset of new on both sides; certified disjoint from impossible)")


if __name__ == "__main__":
    main()
