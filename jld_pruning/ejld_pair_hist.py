"""Pair-level histogram DP twin: the two segment histograms of a 2-edge segment
(A->B, B->C) over all LIVE (p1, p2) pairs, WITHOUT enumerating the pair space.

The enhanced no-guard pipeline consumes exactly two histograms per segment:
    h_sur[(PAIR_minLB - junc_ub, PAIR_maxLB - PAIR_minLB)] = #pairs
    h_cer[ PAIR_maxUB - junc_lb                          ] = #pairs
(junc = p2.junc_span, or (0,0) for the last segment; dead pairs excluded).
They are used in SEPARATE convolutions downstream, so computing them by two
separate DPs (smaller states) is exact.

DP idea (extends ejld_core.edge_triple_histogram to pairs): sweep B jobs
j = 0..m_B-1 in order; at each block choose reads1[j] = a (non-decreasing,
feasible), then PLACE zero or more C consumers k that read this B job
(reads2[k] = j, non-decreasing by construction).  Everything _pair_rows /
pair_feasible / junc_span computes settles either at a placement (chain k-1
settles when consumer k is placed - the settle-one-late pattern) or at the end
(wrap chain against next-HP C_0).  The state carries only:
  * a, and ls_A(a) ("sa"; resolved at the first C read of a's first B reader,
    or at that block's close if no consumer reads it),
  * the ASAP finishes fB (current block) and fC (last consumer) for the
    dead-pair feasibility chains,
  * k = consumers placed, the pending chain's (i, s, f_C(k), es), the wrap
    anchors (j0, i0), and the running accumulators of the mode.
Prefixes with identical state merge; the counted pair space can be astronomical
while the state space stays polynomial.  Verified bucket-identical to the
explicit streaming enumeration by the __main__ battery (dead pairs, wrap
couplings, shared producers, skipped B jobs, multi-read B jobs, hp = multiples
of the local lcm, non-uniform WCETs all covered).
"""

from __future__ import annotations

from collections import defaultdict
from functools import reduce
from math import gcd

import ejld_core
from ejld_core import EPS, DataEdge, build_ejld_set
from ejld_pair import pair_chain_bounds, pair_feasible

PEND = object()          # sentinel: ls_A(a) not yet resolved (within a's first block)
MAX_STATES = 3_000_000


class StateExplosion(RuntimeError):
    pass


# ---------------------------------------------------------------------------------
# explicit reference (streaming; small segments only)
# ---------------------------------------------------------------------------------

def pair_hists_explicit(e1: DataEdge, e2: DataEdge, last_seg: bool):
    """(h_sur, h_cer) by enumerating all pairs -- the verification reference."""
    S1, S2 = build_ejld_set(e1), build_ejld_set(e2)
    h_sur, h_cer = defaultdict(int), defaultdict(int)
    for q in S2:
        jlb, jub = (0.0, 0.0) if last_seg else q.junc_span
        for p in S1:
            if not pair_feasible(p, q):
                continue
            rows = pair_chain_bounds(p, q)
            maxlb = max(lb for lb, _ in rows)
            minlb = min(lb for lb, _ in rows)
            ub = max(u for _, u in rows)
            h_sur[(minlb - jub, maxlb - minlb)] += 1
            h_cer[ub - jlb] += 1
    return dict(h_sur), dict(h_cer)


# ---------------------------------------------------------------------------------
# the DP twin
# ---------------------------------------------------------------------------------

def _sweep(e1: DataEdge, e2: DataEdge, last_seg: bool, mode: str,
           max_states: int = MAX_STATES) -> dict:
    """One histogram: mode="sur" -> {(minLB-jub, maxLB-minLB): n},
                      mode="cer" -> {maxUB-jlb: n}."""
    if ejld_core.DA_SEMANTICS != "next":
        raise NotImplementedError(
            "the pair histogram DP twin is still written for DA_SEMANTICS='next' "
            "(its state machine settles chain k one placement LATE and finalises a "
            "wrap chain, neither of which exists under 'sink'). Use "
            "pair_hists_explicit, or set ejld_core.DA_SEMANTICS='next'. The "
            "explicit path and the per-edge DP twin support both semantics.")
    assert e1.Tc == e2.Tp and e1.hp == e2.hp and abs(e1.Wc - e2.Wp) < EPS
    Ta, Tb, Tc, hp = e1.Tp, e1.Tc, e2.Tc, e1.hp
    Wa, Wb, Wc = e1.Wp, e1.Wc, e2.Wc
    mB, mC = e1.m_c, e2.m_c
    lat1 = [e1.p_latest(j) for j in range(mB)]
    lat2 = [e2.p_latest(k) for k in range(mC)]
    old1 = [e1.p_oldest(j) for j in range(mB)]      # local-edge freshness floor
    old2 = [e2.p_oldest(k) for k in range(mC)]
    INF = float("inf")
    sur = mode == "sur"
    junc = not last_seg

    # state (sur): (a, sa, fB, fC, k, pend, wrap, mLB, mnLB, jhi)
    #   pend = (i, s, fCk, es) | None      wrap = (j0, i0) | None
    # state (cer): (a, fB, fC, k, ip, j0, mUB, jlo)
    if sur:
        init = (-1, 0.0, 0.0, 0.0, 0, None, None, 0.0, INF, 0.0)
    else:
        init = (-1, 0.0, 0.0, 0, None, None, 0.0, INF if junc else 0.0)
    frontier = {init: 1}

    def place(st, j, k):
        """Place consumer k on B job j; returns the new state or None (dead)."""
        if sur:
            a, sa, fB, fC, _k, pend, wrap, mLB, mnLB, jhi = st
        else:
            a, fB, fC, _k, ip, j0, mUB, jlo = st
        fCn = max(k * Tc, fB, fC) + Wc
        if fCn > (k + 1) * Tc + EPS:
            return None
        if sur and sa is PEND:                     # first C read of a's first block
            sa = min((a + 1) * Ta,
                     min((j + 1) * Tb, (k + 1) * Tc - Wc) - Wb) - Wa
        if sur:
            if pend is not None:                   # settle chain k-1 (next sink = C_k)
                i, s, fCk, es = pend
                fa = (s + Wa) if a == i else (a * Ta + Wa)
                ef = max(k * Tc, max(j * Tb, fa) + Wb, fCk) + Wc
                lb = ef - s
                mLB, mnLB = max(mLB, lb), min(mnLB, lb)
                if junc:
                    jhi = max(jhi, (k + 1) * Tc - es)
            else:
                wrap = (j, a)
            fCk_new = max(k * Tc, max(j * Tb, sa + Wa) + Wb) + Wc
            es_new = max(k * Tc, j * Tb + Wb) if junc else 0.0
            return (a, sa, fB, fCn, k + 1, (a, sa, fCk_new, es_new), wrap,
                    mLB, mnLB, jhi)
        else:
            if ip is not None:                     # settle chain k-1: only its UB
                mUB = max(mUB, (k + 1) * Tc - ip * Ta)
                if junc:
                    jlo = min(jlo, max(k * Tc, j * Tb + Wb) + Wc
                              - (k * Tc - Wc))
            else:
                j0 = j
            return (a, fB, fCn, k + 1, a, j0, mUB, jlo)

    for j in range(mB):
        # --- choose reads1[j] = a --------------------------------------------------
        nf = defaultdict(int)
        for st, cnt in frontier.items():
            if sur:
                a0, sa0, fB0, fC, k, pend, wrap, mLB, mnLB, jhi = st
            else:
                a0, fB0, fC, k, ip, j0, mUB, jlo = st
            for a in range(max(a0, 0, old1[j]), lat1[j] + 1):
                fB = max(j * Tb, a * Ta + Wa, fB0) + Wb
                if fB > (j + 1) * Tb + EPS:
                    continue
                if sur:
                    sa = sa0 if a == a0 else PEND
                    fCx = fC
                    if k == mC:                    # all chains done: sa, fC irrelevant
                        sa, fCx = 0.0, 0.0
                    nf[(a, sa, fB, fCx, k, pend, wrap, mLB, mnLB, jhi)] += cnt
                else:
                    fCx = 0.0 if k == mC else fC
                    nf[(a, fB, fCx, k, ip, j0, mUB, jlo)] += cnt
        # --- place 0..* consumers on this B job ------------------------------------
        out = defaultdict(int)
        cur = nf
        while cur:
            nxt = defaultdict(int)
            for st, cnt in cur.items():
                k = st[4] if sur else st[3]
                can_place = k < mC and old2[k] <= j <= lat2[k]
                may_defer = k == mC or lat2[k] > j
                if may_defer:
                    out[st] += cnt
                if can_place:
                    st2 = place(st, j, k)
                    if st2 is not None:
                        nxt[st2] += cnt
            cur = nxt
            if len(out) + len(cur) > max_states:
                raise StateExplosion(
                    f"pair DP > {max_states:.0f} states at B job {j} "
                    f"({Ta}->{Tb}->{Tc} @hp={hp}, mode={mode})")
        # --- close block: resolve PENDING sa (no C consumer read this B job) -------
        frontier = defaultdict(int)
        for st, cnt in out.items():
            if sur and st[1] is PEND:
                a = st[0]
                sa = min((a + 1) * Ta, (j + 1) * Tb - Wb) - Wa
                st = (a, sa) + st[2:]
            frontier[st] += cnt
        if len(frontier) > max_states:
            raise StateExplosion(
                f"pair DP > {max_states:.0f} states after B job {j} "
                f"({Ta}->{Tb}->{Tc} @hp={hp}, mode={mode})")

    # --- finalize: wrap chain (next sink = next-HP C_0) ----------------------------
    hist = defaultdict(int)
    for st, cnt in frontier.items():
        if sur:
            a, sa, fB, fC, k, pend, wrap, mLB, mnLB, jhi = st
        else:
            a, fB, fC, k, ip, j0, mUB, jlo = st
        if k != mC:
            continue                              # some consumer never placed
        if sur:
            i, s, fCk, es = pend
            j0, i0 = wrap
            fa0 = (s + Wa + hp) if i0 == i else (i0 * Ta + Wa + hp)
            fb0 = max(j0 * Tb + hp, fa0) + Wb
            ef = max(hp, fb0, fCk) + Wc
            lb = ef - s
            mLB, mnLB = max(mLB, lb), min(mnLB, lb)
            if junc:
                jhi = max(jhi, hp + Tc - es)
            hist[(mnLB - jhi, mLB - mnLB)] += cnt
        else:
            mUB = max(mUB, (mC + 1) * Tc - ip * Ta)
            if junc:
                jlo = min(jlo, max(hp, hp + j0 * Tb + Wb) + Wc
                          - (mC * Tc - Wc))
            else:
                jlo = 0.0
            hist[mUB - jlo] += cnt
    return dict(hist)


def pair_hists_dp(e1: DataEdge, e2: DataEdge, last_seg: bool,
                  max_states: int = MAX_STATES):
    """(h_sur, h_cer) -- DP twin of pair_hists_explicit (bucket-identical)."""
    return (_sweep(e1, e2, last_seg, "sur", max_states),
            _sweep(e1, e2, last_seg, "cer", max_states))


# ---------------------------------------------------------------------------------
# verification battery
# ---------------------------------------------------------------------------------

def _lcm(xs):
    return reduce(lambda x, y: x * y // gcd(x, y), xs)


def _verify_one(e1, e2, last_seg):
    ref_sur, ref_cer = pair_hists_explicit(e1, e2, last_seg)
    dp_sur, dp_cer = pair_hists_dp(e1, e2, last_seg)
    assert dp_sur == ref_sur, (e1, e2, last_seg, "sur")
    assert dp_cer == ref_cer, (e1, e2, last_seg, "cer")
    live = sum(ref_sur.values())
    assert live == sum(ref_cer.values()) == sum(dp_cer.values())
    return live


def main():
    from ejld_core import count_ejlds
    triples = [(5, 10, 15), (15, 10, 5), (10, 5, 15), (5, 15, 10),
               (5, 5, 10), (10, 10, 10), (5, 10, 20), (20, 15, 10),
               (10, 15, 20), (20, 10, 5), (5, 20, 10), (15, 15, 15),
               (10, 20, 50), (50, 20, 10), (20, 50, 20), (10, 10, 50)]
    total = cases = 0
    for Ta, Tb, Tc in triples:
        base = _lcm([Ta, Tb, Tc])
        for mult in (1, 2, 3):
            hp = base * mult
            e1, e2 = DataEdge(Ta, Tb, hp), DataEdge(Tb, Tc, hp)
            n = count_ejlds(e1) * count_ejlds(e2)
            if n > 150_000:
                continue
            for last_seg in (True, False):
                live = _verify_one(e1, e2, last_seg)
                cases += 1
                total += live
                dead = n - live
                print(f"  {Ta:>2}->{Tb:>2}->{Tc:>2} @hp={hp:<3} last={last_seg!s:<5} "
                      f"pairs={n:<7} live={live:<7} dead={dead:<6} OK", flush=True)
    # non-uniform WCETs (Wb shared between the edges)
    for Ta, Tb, Tc in [(5, 10, 15), (15, 10, 5), (10, 15, 20)]:
        hp = _lcm([Ta, Tb, Tc])
        Wa, Wb, Wc = max(1, Ta // 3), max(1, Tb // 3), max(1, Tc // 3)
        e1 = DataEdge(Ta, Tb, hp, Wa, Wb)
        e2 = DataEdge(Tb, Tc, hp, Wb, Wc)
        for last_seg in (True, False):
            live = _verify_one(e1, e2, last_seg)
            cases += 1
            total += live
            print(f"  {Ta:>2}->{Tb:>2}->{Tc:>2} @hp={hp:<3} W=T//3 last={last_seg!s:<5} "
                  f"live={live:<7} OK", flush=True)
    print(f"\nALL {cases} cases bucket-identical to explicit enumeration "
          f"({total} live pairs checked)")


if __name__ == "__main__":
    # The DP twin itself is only implemented for the legacy semantics, so this
    # self-test (DP vs explicit enumeration) pins them. The EXPLICIT pair path
    # supports both; the "sink" bounds are validated against exhaustive schedule
    # enumeration instead (see the DA_SEMANTICS notes in ejld_core).
    ejld_core.DA_SEMANTICS = "next"
    main()
