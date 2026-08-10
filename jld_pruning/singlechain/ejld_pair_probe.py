"""Probe: pair-level (zero-slack) tests vs junction-aware vs generic-constant tests.

Chain A(T=5)->B(T=10)->C(T=15), hp=30. For a 3-task chain the 2-edge segment is the
whole chain, so pair_bounds gives exact-consistency whole-gjld tests.

Reports, per WCET mode and alpha:
  impossible:  generic-const | junction-aware | PAIR      (pair should prune most)
  certified:   generic-const | junction-aware | PAIR      (pair should certify most)
plus the certified alpha* ladder, the alpha=1 compatibility matrix summary
(how many A-B ejlds / B-C ejlds become DELETABLE because no partner keeps them
under the bound), and any inversions where the junction-aware impossible test
claims a gjld impossible while the exact-consistency PAIR lower bound is below L
(evidence that the decoupled test over-claims)."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/

from itertools import product

from ejld_core import (Chain, DataEdge, EJLD, build_ejld_set,
                       gjld_certified, gjld_certified_junc,
                       gjld_impossible, gjld_impossible_junc)
from ejld_pair import pair_bounds, pair_feasible

PER = (5, 10, 15)
HP = 30
ALPHAS = [1.0, 1.05, 1.1, 1.2, 1.3, 1.5]


def run(wc, wname):
    Wa, Wb, Wc = wc
    eAB = DataEdge(5, 10, HP, Wa, Wb)
    eBC = DataEdge(10, 15, HP, Wb, Wc)
    S1, S2 = build_ejld_set(eAB), build_ejld_set(eBC)
    print(f"\n===== WCET={wname} {wc}: |EJLD| = {len(S1)} x {len(S2)} = {len(S1)*len(S2)} =====")

    pb = {(p1.reads, p2.reads): pair_bounds(p1, p2) for p1 in S1 for p2 in S2}
    alive = {(p1.reads, p2.reads): pair_feasible(p1, p2) for p1 in S1 for p2 in S2}
    ndead = sum(1 for v in alive.values() if not v)
    print(f"DEAD pairs (no feasible schedule at all, chained-wait deadline miss): "
          f"{ndead}/{len(S1)*len(S2)}")

    print(f"{'alpha':>6} {'L':>5} | {'imp_gen':>7} {'imp_junc':>8} {'imp_PAIR':>8} | "
          f"{'cert_gen':>8} {'cert_junc':>9} {'cert_PAIR':>9} | {'inversions':>10}")
    for alpha in ALPHAS:
        L = alpha * sum(PER)
        ch = Chain(PER, (0, 1), L, wc)
        ig = ij = ip = cg = cj = cp = inv = 0
        for p1, p2 in product(S1, S2):
            if not alive[(p1.reads, p2.reads)]:
                continue                      # dead pairs pruned outright, not counted
            g = {0: p1, 1: p2}
            lb, ub = pb[(p1.reads, p2.reads)]
            gi, gc = gjld_impossible(g, [ch]), gjld_certified(g, [ch])
            ji, jc = gjld_impossible_junc(g, [ch]), gjld_certified_junc(g, [ch])
            pi, pc = lb >= L - 1e-9, ub < L - 1e-9
            assert not (pi and pc), (p1.reads, p2.reads, lb, ub)   # feasible => LB<=UB
            ig += gi; ij += ji; ip += pi
            cg += gc; cj += jc; cp += pc
            if ji and not pi:
                inv += 1                     # junction test claims impossible, exact LB < L
        print(f"{alpha:>6} {L:>5g} | {ig:>7} {ij:>8} {ip:>8} | "
              f"{cg:>8} {cj:>9} {cp:>9} | {inv:>10}")

    # certified alpha* ladder (grid 0.01)
    def astar(test):
        a = 1.0
        while a <= 2.51:
            L = a * sum(PER)
            ch = Chain(PER, (0, 1), L, wc)
            for p1, p2 in product(S1, S2):
                g = {0: p1, 1: p2}
                if test(g, ch, pb):
                    return round(a, 2)
            a = round(a + 0.01, 2)
        return None
    a_gen = astar(lambda g, ch, pb: gjld_certified(g, [ch]))
    a_jun = astar(lambda g, ch, pb: gjld_certified_junc(g, [ch]))
    a_par = astar(lambda g, ch, pb: pb[(g[0].reads, g[1].reads)][1] < ch.L - 1e-9)
    print(f"certified alpha*: generic={a_gen}  junction={a_jun}  PAIR={a_par}")

    # alpha=1 compatibility + deletable ejlds (pair unusable = dead OR LB >= L)
    L = 1.0 * sum(PER)

    def unusable(p1, p2):
        k = (p1.reads, p2.reads)
        return (not alive[k]) or pb[k][0] >= L - 1e-9

    n_unusable = sum(1 for p1 in S1 for p2 in S2 if unusable(p1, p2))
    del1 = [p1.reads for p1 in S1 if all(unusable(p1, p2) for p2 in S2)]
    del2 = [p2.reads for p2 in S2 if all(unusable(p1, p2) for p1 in S1)]
    print(f"alpha=1: unusable pairs {n_unusable}/{len(S1)*len(S2)}; "
          f"DELETABLE A-B ejlds: {len(del1)}/{len(S1)} {del1}; "
          f"DELETABLE B-C ejlds: {len(del2)}/{len(S2)} {del2}")


def main():
    # hand-computed anchors (W=1): see chat derivation
    eAB = DataEdge(5, 10, HP); eBC = DataEdge(10, 15, HP)
    assert pair_bounds(EJLD(eAB, (1, 3, 5)), EJLD(eBC, (0, 1))) == (20, 30)
    assert pair_bounds(EJLD(eAB, (0, 0, 0)), EJLD(eBC, (0, 0))) == (33, 45)
    print("hand anchors OK: ((1,3,5),(0,1))->(20,30)  ((0,0,0),(0,0))->(33,45)")
    run((1, 1, 1), "W=1")
    run((1, 3, 5), "W=T//3")


if __name__ == "__main__":
    main()
