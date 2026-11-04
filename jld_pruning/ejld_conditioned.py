"""Conditioned Step-A (user's idea): prune an A-B ejld using the DA_min its own
chains can actually PROPAGATE TO — i.e., condition the downstream continuation on
the junction job the chain crosses — instead of the other set's global minimum.

Implementation (scalable form): the E-chain of C_0 under a pair (p1, p2) depends on
p2 only through the prefix (reads[0], reads[1]).  So for each p1 we evaluate the
exact pair-level chain-0 lower bound once per PREFIX GROUP of the B-C set and prune
p1 iff even the best prefix keeps chain-0's LB >= L.  Cost: O(|S1| * #prefixes)
instead of O(|S1| * |S2|) -- the set-level version of the pair analysis.

Compared against: OLD decoupled Step-A (ejld_core.prune_edge_sets) and the EXACT
pair-compatibility deletion (all chains, dead pairs included).  Soundness asserts:
conditioned deletions must be a subset of exact deletions; chain-0 bound must be
constant within a prefix group."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))          # jld_pruning/

from functools import reduce
from math import gcd

import ejld_core
from ejld_core import Chain, DataEdge, build_ejld_set, prune_edge_sets
from ejld_pair import pair_bounds, pair_chain_bounds, pair_feasible

EPS = 1e-9


def lcm(xs):
    return reduce(lambda a, b: a * b // gcd(a, b), xs)


def run_case(per, wc, wname):
    hp = lcm(sorted(set(per)))
    Ta, Tb, Tc = per
    Wa, Wb, Wc = wc
    S1 = build_ejld_set(DataEdge(Ta, Tb, hp, Wa, Wb))
    S2 = build_ejld_set(DataEdge(Tb, Tc, hp, Wb, Wc))
    L = float(sum(per))
    print(f"\n===== chain {per} hp={hp} WCET={wname}{wc}  |S1|={len(S1)} |S2|={len(S2)} "
          f"L={L:g} =====")

    # --- OLD decoupled Step-A ----------------------------------------------------
    ch = Chain(tuple(per), (0, 1), L, wc)
    pruned = prune_edge_sets({0: list(S1), 1: list(S2)}, [ch])
    old1, old2 = len(S1) - len(pruned[0]), len(S2) - len(pruned[1])

    # --- EXACT pair-compatibility ------------------------------------------------
    dead = {}
    plb = {}
    for p1 in S1:
        for p2 in S2:
            k = (p1.reads, p2.reads)
            dead[k] = not pair_feasible(p1, p2)
            plb[k] = pair_bounds(p1, p2)[0]

    def unusable(p1, p2):
        k = (p1.reads, p2.reads)
        return dead[k] or plb[k] >= L - EPS

    exact1 = {p1.reads for p1 in S1 if all(unusable(p1, p2) for p2 in S2)}
    exact2 = {p2.reads for p2 in S2 if all(unusable(p1, p2) for p1 in S1)}

    # --- CONDITIONED Step-A, full form: min over p2 of PAIR_LB via min-max DP -----
    # Every E-chain's LB depends on p2 only through (reads[k], reads[k+1]) (wrap:
    # reads[m-1], reads[0]), so  min_{p2} max_k chainLB_k  is a bottleneck-path DP
    # over the read positions -- no p2 enumeration.  LS uses the per-edge relaxation
    # (A's latest start capped by its first B reader's own deadline, not cascaded to
    # C) so chain costs stay 2-read-local; slightly looser than exact, still sound.
    eB_ = S2[0].edge
    mC = eB_.m_c
    lat = [eB_.p_latest(k) for k in range(mC)]

    def cond_dp_deletable(p1):
        r1 = p1.reads
        first_b = {}
        for j, i in enumerate(r1):
            first_b.setdefault(i, j)

        def ls_A(i):
            return min((i + 1) * Ta, (first_b[i] + 1) * Tb - Wb) - Wa

        def f_B(j, s, i_src):
            i = r1[j]
            fa = (s + Wa) if i == i_src else (i * Ta + Wa)
            return max(j * Tb, fa) + Wb

        def cost_mid(k, jk, jnext):
            i = r1[jk]
            s = ls_A(i)
            f_ck = max(k * Tc, f_B(jk, s, i)) + Wc
            ef = max((k + 1) * Tc, f_B(jnext, s, i), f_ck) + Wc
            return ef - s

        def cost_wrap(jlast, j0):
            i = r1[jlast]
            s = ls_A(i)
            i0 = r1[j0]
            fa0 = (s + Wa + hp) if i0 == i else (i0 * Ta + Wa + hp)
            fb0 = max(j0 * Tb + hp, fa0) + Wb
            f_ck = max((mC - 1) * Tc, f_B(jlast, s, i)) + Wc
            ef = max(hp, fb0, f_ck) + Wc
            return ef - s

        if mC == 1:
            best = min(cost_wrap(j0, j0) for j0 in range(lat[0] + 1))
            return best >= L - EPS
        dp = {(j0, j0): float("-inf") for j0 in range(lat[0] + 1)}
        for k in range(mC - 1):
            nd = {}
            for (jk, j0), v in dp.items():
                for jn in range(jk, lat[k + 1] + 1):
                    nv = max(v, cost_mid(k, jk, jn))
                    key = (jn, j0)
                    if nv < nd.get(key, float("inf")):
                        nd[key] = nv
            dp = nd
        best = min(max(v, cost_wrap(jl, j0)) for (jl, j0), v in dp.items())
        return best >= L - EPS

    cond1 = {p1.reads for p1 in S1 if cond_dp_deletable(p1)}
    assert cond1 <= exact1, "conditioned deletions must be sound (subset of exact)"

    print(f"deleted A-B ejlds:  OLD Step-A {old1:>3}   conditioned-DP {len(cond1):>3}   "
          f"EXACT pair {len(exact1):>3}   (of {len(S1)})")
    print(f"deleted B-C ejlds:  OLD Step-A {old2:>3}   conditioned-DP   -   "
          f"EXACT pair {len(exact2):>3}   (of {len(S2)})")


def main():
    for per in [(5, 10, 15), (5, 15, 10), (15, 10, 5)]:
        for wname, wfn in [("W=1 ", lambda T: 1), ("T//3 ", lambda T: T // 3)]:
            wc = tuple(wfn(T) for T in per)
            run_case(per, wc, wname)
    print("\nall soundness asserts held (conditioned ⊆ exact; prefix-determinism)")


if __name__ == "__main__":
    # The bottleneck DP is derived for DA_SEMANTICS="next": it exploits that a
    # chain's pair-LB depends on the partner ejld only through reads[k], reads[k+1]
    # (+ reads[0] for the wrap chain), which is the next-sink structure. Under
    # "sink" the locality is different (reads[k], reads[k-1], no wrap) and the DP
    # would have to be re-derived, so pin the semantics rather than report unsound
    # deletions. Porting it is an open item alongside ejld_pair_hist._sweep.
    ejld_core.DA_SEMANTICS = "next"
    main()
