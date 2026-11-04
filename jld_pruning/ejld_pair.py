"""Pair-level (2-edge segment) analysis: joint DA bounds for an (ejld, ejld) pair.

For adjacent edges A->B (p1) and B->C (p2) the E-chains are fully determined:
    chain of C_k:  A_i -> B_j -> C_k   with j = p2.reads[k], i = p1.reads[j]
    DA(chain k) = f(C_{k+1}) - s(A_i)          (next sink finish - source start)

Schedule-independent bounds WITHOUT any junction slack (the middle task B is pinned
by the concrete reads, so no [2W, 2T] sandwich is needed):

  UB:  f(C_{k+1}) <= d(C_{k+1}) (+hp at the wrap),  s(A_i) >= r(A_i).

  LB:  DA >= EF(C_{k+1}; s) - s  evaluated at s = LS(A_i), where
       LS(A_i)   = min(d(A_i), LS(B_first reader of A_i)) - Wa       (reader cascade;
                   LS(B_j) = min(d(B_j), d(C_first reader of B_j) - Wc) - Wb)
       EF(C_{k+1}; s) = earliest finish of the next sink, propagated forward through
                   ITS OWN stack (its B read, that B's A read) AND through its
                   predecessor C_k (same task, sequential), with the coupling that
                   any occurrence of the SOURCE job A_i in the stack finishes at
                   s + Wa (pushing the source late pushes those paths late too).
       The wrap chain (last consumer) uses periodic repetition: next-HP jobs are
       this-HP jobs shifted by exactly hp, so next-HP A_i couples as s + Wa + hp.
       DA(s) = EF(s) - s is non-increasing in s, so evaluating at LS is the minimum.

Pair aggregates:
    PAIR_LB = max_k LB_k    lower bound on the largest E-chain DA under any schedule
    PAIR_UB = max_k UB_k    upper bound on it
Tests: PAIR_LB >= L  -> the pair (and every gjld containing it) is impossible;
       PAIR_UB <  L  -> every chain of this 2-edge segment is certified.
For a 3-task chain the segment IS the whole chain, so these are exact-consistency
whole-gjld tests with zero compositional slack."""

from __future__ import annotations

import ejld_core
from ejld_core import EJLD, EPS


def pair_chain_bounds(p1: EJLD, p2: EJLD):
    """[(LB_k, UB_k) for every E-chain k] — per-chain version of pair_bounds.
    Chain k depends on p2.reads only through reads[k], reads[k+1] (and reads[0] at
    the wrap), which is what makes junction-job-conditioned set pruning possible."""
    lb, ub = _pair_rows(p1, p2)
    return list(zip(lb, ub))


def _pair_rows(p1: EJLD, p2: EJLD):
    """(lbs, ubs) per E-chain for adjacent edges p1: A->B and p2: B->C (same hp).

    Requires p1.edge.Tc == p2.edge.Tp and p1.edge.Wc == p2.edge.Wp."""
    eA, eB = p1.edge, p2.edge
    assert eA.Tc == eB.Tp and eA.hp == eB.hp and eA.Wc == eB.Wp
    Ta, Tb, Tc, hp = eA.Tp, eA.Tc, eB.Tc, eA.hp
    Wa, Wb, Wc = eA.Wp, eA.Wc, eB.Wc
    r1, r2 = p1.reads, p2.reads
    mC = eB.m_c

    first_c = {}                                  # earliest C reader of each B job
    for k, j in enumerate(r2):
        first_c.setdefault(j, k)
    first_b = {}                                  # earliest B reader of each A job
    for j, i in enumerate(r1):
        first_b.setdefault(i, j)

    def ls_B(j):
        ls = (j + 1) * Tb
        if j in first_c:
            ls = min(ls, (first_c[j] + 1) * Tc - Wc)
        return ls - Wb

    def ls_A(i):
        return min((i + 1) * Ta, ls_B(first_b[i])) - Wa

    def f_B(j, s, i_src):
        """Earliest finish of B_j when the source job A_{i_src} starts at s."""
        i = r1[j]
        fa = (s + Wa) if i == i_src else (i * Ta + Wa)
        return max(j * Tb, fa) + Wb

    def f_C(k, s, i_src):
        """Earliest finish of in-HP C_k under the same coupling."""
        return max(k * Tc, f_B(r2[k], s, i_src)) + Wc

    lbs, ubs = [], []
    if ejld_core.DA_SEMANTICS == "sink":
        # DA = f(C_k) - s(A_i): the sink job itself, no next sink and no wrap.
        # EF(C_k) waits for its own B stack AND for its same-task predecessor C_{k-1}
        # (one step, keeping the 2-adjacent-reads locality the conditioned DP needs).
        for k in range(mC):
            j = r2[k]
            i = r1[j]
            s = ls_A(i)
            ef = max(k * Tc, f_B(j, s, i))
            if k:                                 # C_{k-1} must finish first
                ef = max(ef, f_C(k - 1, s, i))
            lbs.append(ef + Wc - s)
            ubs.append((k + 1) * Tc - i * Ta)     # d(C_k) - r(A_i)
        return lbs, ubs
    for k in range(mC):
        j = r2[k]
        i = r1[j]
        s = ls_A(i)
        if k + 1 < mC:                            # next sink inside the HP
            ef = max((k + 1) * Tc,
                     f_B(r2[k + 1], s, i),        # next sink waits for its own stack
                     f_C(k, s, i)) + Wc           # and for its predecessor C_k
            ub = (k + 2) * Tc - i * Ta
        else:                                     # wrap: next sink = C_0 + hp (repeats)
            i0 = r1[r2[0]]
            fa0 = (s + Wa + hp) if i0 == i else (i0 * Ta + Wa + hp)
            fb0 = max(r2[0] * Tb + hp, fa0) + Wb
            ef = max(hp, fb0, f_C(k, s, i)) + Wc
            ub = (mC + 1) * Tc - i * Ta
        lbs.append(ef - s)
        ubs.append(ub)
    return lbs, ubs


def pair_bounds(p1: EJLD, p2: EJLD):
    """(PAIR_LB, PAIR_UB) = max over E-chains of the per-chain bounds."""
    lbs, ubs = _pair_rows(p1, p2)
    return max(lbs), max(ubs)


def pair_feasible(p1: EJLD, p2: EJLD) -> bool:
    """Does ANY schedule realize this pair (reads + per-task job order + deadlines;
    CPU contention not modelled, as everywhere in this analysis)?

    ASAP forward pass: chained waits (C_k waits for B_j waits for A_i, plus same-task
    sequencing) can violate a deadline even when every single read is pairwise
    feasible — such pairs are DEAD: no schedule exists, prune outright. In-HP ASAP
    feasibility implies periodic feasibility (cross-boundary sequencing is slack)."""
    eA, eB = p1.edge, p2.edge
    Ta, Tb, Tc = eA.Tp, eA.Tc, eB.Tc
    Wa, Wb, Wc = eA.Wp, eA.Wc, eB.Wc
    fB, prev = [], 0.0
    for j, i in enumerate(p1.reads):
        f = max(j * Tb, i * Ta + Wa, prev) + Wb        # i may be < 0 (previous-HP producer)
        if f > (j + 1) * Tb + EPS:
            return False
        fB.append(f)
        prev = f
    prev = 0.0
    for k, j in enumerate(p2.reads):
        f = max(k * Tc, fB[j], prev) + Wc
        if f > (k + 1) * Tc + EPS:
            return False
        prev = f
    return True


def pair_impossible(p1, p2, L):
    return pair_bounds(p1, p2)[0] >= L - EPS


def pair_certified(p1, p2, L):
    return pair_bounds(p1, p2)[1] < L - EPS
