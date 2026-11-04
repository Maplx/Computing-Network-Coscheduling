"""Verification battery for paper45_core (paper Sections 3-5).

1. Worked-example anchors (paper Sec. 3.1): edge 20->20, H=40:
   pred (1,1) -> (60, 42, 3); pred (1,2) -> (40, 4, 4).
2. Cross-check against the independent ejld_core implementation: identical
   edge JLD sets and identical per-consumer (UB, LB) rows on a battery of
   edges (pools are multiples of 5 with W=1, where the paper's non-strict
   usability and ejld_core's strict feasibility cannot disagree).
3. Theorem 5/6 invariants per graph JLD (asserted inside sweep_chain):
   B <= Bhat <= Uhat <= U, Bhat <= Uhat, class monotonicity.
4. Step A soundness (Theorem 4): every deleted edge JLD appears only in
   graph JLDs with B >= L (brute force on small chains).
5. Report-only: Section-5 bounds vs the exact pair-level bounds
   (ejld_pair.pair_bounds) on 3-task chains -- how much slack the generic
   2W/2T junction constants still leave.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent))   # jld_pruning/

from functools import reduce
from math import gcd

import ejld_core
import paper45_core
from ejld_core import DataEdge, EJLD, build_ejld_set
from ejld_pair import pair_bounds, pair_feasible
from paper45_core import (EPS, Edge, edge_jld_set, junc_span, junc_table,
                          pair_table, sec4_bounds, sec5_bounds,
                          sec5_bounds_junc, step_a, summaries, sweep_chain)

# This battery verifies the PAPER's equations, so every module here must be put in
# the paper's own configuration — ejld_core ships with BOTH knobs set differently:
#   * no local-edge freshness floor (ejld_core defaults to "loose"), otherwise the
#     cross-check compares different candidate sets;
#   * DA runs to the NEXT sink (ejld_core defaults to "sink"), otherwise eqs 5-8 and
#     the 2W/2T junction constants are simply not what is being computed.
ejld_core.FRESHNESS_POLICY = paper45_core.FRESHNESS_POLICY = "off"
ejld_core.DA_SEMANTICS = paper45_core.DA_SEMANTICS = "next"


def lcm(xs):
    return reduce(lambda a, b: a * b // gcd(a, b), xs)


def test_anchors():
    e = Edge(20, 20, 40)
    t11 = summaries(pair_table(e, (0, 0)))
    t12 = summaries(pair_table(e, (0, 1)))
    assert t11 == (60.0, 42.0, 3.0), t11
    assert t12 == (40.0, 4.0, 4.0), t12
    print("  anchors: (1,1)->(60,42,3), (1,2)->(40,4,4)  OK")


def test_cross_check():
    battery = [(5, 10, 10), (10, 5, 10), (5, 10, 20), (10, 20, 20),
               (20, 10, 20), (5, 15, 15), (15, 5, 15), (10, 15, 30),
               (15, 10, 30), (20, 40, 40), (40, 10, 40), (5, 20, 40),
               (10, 10, 30), (20, 20, 40), (15, 20, 60), (20, 15, 60),
               (10, 20, 60), (20, 50, 100), (50, 20, 100), (10, 15, 60)]
    total = 0
    for Tp, Tc, H in battery:
        mine = edge_jld_set(Edge(Tp, Tc, H))
        ref = build_ejld_set(DataEdge(Tp, Tc, H))
        assert sorted(mine) == sorted(p.reads for p in ref), (Tp, Tc, H)
        for p in ref:
            rows = pair_table(Edge(Tp, Tc, H), p.reads)
            assert all(abs(row[1] - ub) < EPS and abs(row[2] - lb) < EPS
                       for row, (ub, lb) in zip(rows, p._chains)), \
                (Tp, Tc, H, p.reads)
            js = junc_span(junc_table(Edge(Tp, Tc, H), p.reads))
            assert all(abs(a - b) < EPS for a, b in zip(js, p.junc_span)), \
                (Tp, Tc, H, p.reads)
            total += 1
    print(f"  cross-check vs ejld_core: {len(battery)} edges, {total} edge "
          "JLDs, sets, (UB, LB) rows and junc_span identical  OK")


def test_invariants_and_sweep():
    chains = [(5, 10, 20), (10, 20, 40), (20, 10, 5), (5, 10, 15),
              (15, 10, 5), (10, 20, 40, 40), (5, 10, 20, 40),
              (20, 15, 10, 5), (40, 20, 10, 5), (10, 20, 20, 40)]
    done = 0
    for per in chains:
        H = lcm(sorted(set(per)))
        L = float(sum(per))
        r = sweep_chain(list(per), H, L)
        if r is not None:
            done += 1
    assert done >= 8, f"only {done} chains enumerable"
    print(f"  Theorem 5/6 invariants asserted over {done} chains' full "
          "graph-JLD spaces  OK")


def test_step_a_soundness():
    from itertools import product
    for per in [(5, 10, 20), (10, 20, 40), (5, 10, 15)]:
        H = lcm(sorted(set(per)))
        edges = []
        for q in range(len(per) - 1):
            e = Edge(per[q], per[q + 1], H)
            edges.append([(p, summaries(pair_table(e, p)))
                          for p in edge_jld_set(e)])
        for alpha in (1.0, 0.8, 0.6, 0.4):
            L = alpha * sum(per)
            kept = step_a(list(per), edges, L)
            deleted = [(q, pr) for q, s in enumerate(edges)
                       for pr, _t in s if pr not in {p for p, _ in kept[q]}]
            for q, pr in deleted:
                tq = dict(edges[q])[pr]
                for combo in product(*[s for i, s in enumerate(edges) if i != q]):
                    triples = [c[1] for c in combo[:q]] + [tq] + \
                              [c[1] for c in combo[q:]]
                    B, _U = sec4_bounds(list(per), triples)
                    assert B >= L - EPS, (per, alpha, q, pr)
    print("  Step A soundness (deleted => every completion has B >= L)  OK")


def report_vs_pair():
    print("\n  Sec.5 / Sec.5+junc vs exact pair bounds (3-task chains, report "
          "only):")
    for per in [(5, 10, 15), (5, 10, 20), (10, 20, 40), (15, 10, 5)]:
        H = lcm(sorted(set(per)))
        e1, e2 = DataEdge(per[0], per[1], H), DataEdge(per[1], per[2], H)
        S1, S2 = build_ejld_set(e1), build_ejld_set(e2)
        pe1, pe2 = Edge(per[0], per[1], H), Edge(per[1], per[2], H)
        n = lb5 = ub5 = lb5j = ub5j = 0
        for p1 in S1:
            t1 = pair_table(pe1, p1.reads)
            j1 = junc_table(pe1, p1.reads)
            for p2 in S2:
                if not pair_feasible(p1, p2):
                    continue
                t2 = pair_table(pe2, p2.reads)
                Bh, Uh = sec5_bounds(list(per), [t1, t2])
                Bj, Uj = sec5_bounds_junc([t1, t2], [j1, None])
                plb, pub = pair_bounds(p1, p2)
                assert Bj >= Bh - EPS and Uj <= Uh + EPS
                n += 1
                lb5 += plb - Bh
                ub5 += Uh - pub
                lb5j += plb - Bj
                ub5j += Uj - pub
        print(f"    {per} H={H}: live pairs {n}, mean slack vs pair — "
              f"Sec.5: LB {lb5 / n:+.1f} UB {ub5 / n:+.1f};  "
              f"Sec.5+junc: LB {lb5j / n:+.1f} UB {ub5j / n:+.1f}")


def main():
    print("verify_paper45:")
    test_anchors()
    test_cross_check()
    test_invariants_and_sweep()
    test_step_a_soundness()
    report_vs_pair()
    print("\nALL CHECKS PASSED")


if __name__ == "__main__":
    main()
