"""Systematic sweep of the per-ejld junction bounds (companion to ejld_junction_probe).

Part 1 — certification threshold alpha*: for a few named chains, grid-search the
smallest alpha (step 0.05) at which at least one gjld is certified, OLD (generic
junction constants) vs NEW (per-ejld junc_span).

Part 2 — pool aggregate: over ALL ordered period chains (length 3 from
{5,10,15,20}, length 4 from {10,15,20}), at alpha in {1.0, 1.2, 1.5}: how many
chains have at least one certified gjld, and the total certified fraction,
OLD vs NEW. Also the surviving (not-impossible) totals. Explicit enumeration with
size guards; per-gjld soundness invariants asserted throughout.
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


def lcm(xs):
    return reduce(lambda a, b: a * b // gcd(a, b), xs)


def build(per, wc, set_cap=3000, prod_cap=300_000):
    hp = lcm(sorted(set(per)))
    sets = []
    for k, (Tp, Tc) in enumerate(zip(per, per[1:])):
        e = DataEdge(Tp, Tc, hp, wc[k], wc[k + 1])
        if e.p_latest(0) < 0:
            return None
        if count_ejlds(e) > set_cap:
            return "big"
        sets.append(build_ejld_set(e))
    prod = 1
    for s in sets:
        prod *= len(s)
    if prod > prod_cap:
        return "big"
    return sets


def classify(sets, per, wc, alpha):
    """(raw, surv_old, cert_old, surv_new, cert_new) by brute force + invariants."""
    ch = Chain(tuple(per), tuple(range(len(sets))), alpha * sum(per), wc)
    raw = so = co = sn = cn = 0
    for combo in itertools.product(*sets):
        g = dict(enumerate(combo))
        raw += 1
        oi, ci = gjld_impossible(g, [ch]), gjld_certified(g, [ch])
        ni, nc = gjld_impossible_junc(g, [ch]), gjld_certified_junc(g, [ch])
        assert not (oi and not ni) and not (ci and not nc) and not (ni and nc)
        so += (not oi); co += ci
        sn += (not ni); cn += nc
    return raw, so, co, sn, cn


def main():
    # ---- Part 1: alpha* thresholds -------------------------------------------
    print("Part 1: smallest alpha with >=1 certified gjld (grid step 0.05)")
    print(f"{'chain':>14} {'WCET':>8} {'alpha*_old':>10} {'alpha*_NEW':>10}")
    grid = [round(1.0 + 0.05 * k, 2) for k in range(0, 25)]
    for per in [(5, 10, 15), (10, 20, 40), (5, 10, 20), (15, 10, 5), (10, 15, 20)]:
        for wname, wfn in [("W=1", lambda T: 1), ("W=T//3", lambda T: T // 3)]:
            wc = tuple(wfn(T) for T in per)
            sets = build(per, wc)
            if sets in (None, "big"):
                continue
            a_old = a_new = None
            for a in grid:
                _, _, co, _, cn = classify(sets, per, wc, a)
                if a_old is None and co > 0:
                    a_old = a
                if a_new is None and cn > 0:
                    a_new = a
                if a_old is not None and a_new is not None:
                    break
            print(f"{str(per):>14} {wname:>8} {str(a_old):>10} {str(a_new):>10}")

    # ---- Part 2: pool aggregate ----------------------------------------------
    print("\nPart 2: aggregate over ALL ordered chains "
          "(len-3 from {5,10,15,20}, len-4 from {10,15,20})")
    chains3 = list(itertools.product([5, 10, 15, 20], repeat=3))
    chains4 = list(itertools.product([10, 15, 20], repeat=4))
    for wname, wfn in [("W=1", lambda T: 1), ("W=T//3", lambda T: T // 3)]:
        for alpha in (1.0, 1.2, 1.5):
            nch = skip = 0
            ch_co = ch_cn = 0            # chains with >=1 certified gjld
            tot = tso = tco = tsn = tcn = 0
            for per in chains3 + chains4:
                wc = tuple(wfn(T) for T in per)
                sets = build(per, wc)
                if sets in (None, "big"):
                    skip += 1
                    continue
                raw, so, co, sn, cn = classify(sets, per, wc, alpha)
                nch += 1
                ch_co += (co > 0); ch_cn += (cn > 0)
                tot += raw; tso += so; tco += co; tsn += sn; tcn += cn
            print(f"{wname:>8} a={alpha}: chains={nch}(skip {skip})  "
                  f"chains-with-cert OLD {ch_co} -> NEW {ch_cn}   "
                  f"certified gjlds OLD {tco} -> NEW {tcn}   "
                  f"pruned gjlds OLD {tot - tso} -> NEW {tot - tsn}  (of {tot})")
    print("\nall per-gjld soundness invariants held")


if __name__ == "__main__":
    main()
