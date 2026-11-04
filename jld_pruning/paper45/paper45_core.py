"""Clean-room implementation of the paper's Sections 3-5
("Compute-Network Co-Scheduling for Data-Age-Constrained DAG Applications",
2026-08-18 draft).

Implemented FROM THE PAPER's equations (numbers cited inline), independently of
jld_pruning/ejld_core.py -- the verify script cross-checks the two.

  Section 3: per-consumer pair bounds of one edge JLD
      LS(k)                eq (3)     latest producer start
      DA_UB(l)             eq (5)     pair upper bound
      DA_LB(l)             eqs (6)-(8) pair lower bound (3 cases + wrap)
      summaries            (DAmaxUB, DAmaxLB, DAminLB)
  Section 4: per-edge-summary graph bounds and classification
      U  eq (9),  B eq (10) with contrib_q (last edge DAmaxLB, earlier DAminLB
      -- the sound last-edge pivot), Theorems 2/3, Step A eq (11)/Theorem 4.
  Section 5: job-correspondence composition
      U_q eq (13)-(14), Uhat eq (15); B_q eqs (16)-(17), Bhat eq (18).

Conventions: 0-based job indices internally (paper is 1-based): job l has
r = l*T, d = (l+1)*T (A1, implicit deadlines). An edge JLD is the tuple
pred[l] = producer index read by consumer l (order-preserving, usable).
The paper's usability filter (Section 4) is NON-strict: r + WCETp <= d - WCETc.
A chain is a period list per[0..n-1]; edge q connects per[q] -> per[q+1];
interior (junction) tasks are per[1..n-2]. L = alpha * sum(per) by convention;
the requirement is strict: Dmax < L.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

EPS = 1e-9
W = 1.0                       # default WCET of every task


@dataclass(frozen=True)
class Edge:
    Tp: int
    Tc: int
    H: int
    Wp: float = W
    Wc: float = W

    @property
    def mp(self):
        return self.H // self.Tp

    @property
    def mc(self):
        return self.H // self.Tc


def usable(e: Edge, k: int, l: int) -> bool:
    """Paper Sec. 4 pre-filter: r_k + WCETp <= d_l - WCETc (non-strict)."""
    return k * e.Tp + e.Wp <= (l + 1) * e.Tc - e.Wc + EPS


# Local-edge freshness floor -- NOT part of the paper. Mirrors
# ejld_core.FRESHNESS_POLICY; kept "off" by default so this module stays a faithful
# clean-room implementation of the paper's Sections 3-5. Set it to "loose"/"strict"
# when a comparison table must share its candidate space with the enhanced
# framework (sec4j_singlechain.py / sec5j_singlechain.py), and say so in the caption.
FRESHNESS_POLICY = "off"


def oldest(e: Edge, l: int) -> int:
    """Oldest producer job consumer l can still SEE on a LOCAL edge: P_{k+1}
    overwrites the shared register at the latest at its deadline (k+2)*Tp, while
    consumer l reads at the earliest at r_l = l*Tc. See ejld_core.DataEdge.p_oldest
    for the full argument and the remote-edge caveat."""
    if FRESHNESS_POLICY == "off":
        return 0
    num = l * e.Tc - 2 * e.Tp
    k = (num // e.Tp + 1) if FRESHNESS_POLICY == "strict" else -((-num) // e.Tp)
    return max(0, k)


def edge_jld_set(e: Edge, cap: int = 200_000):
    """All order-preserving, usable pred tuples for one edge."""
    lat, old = [], []
    for l in range(e.mc):
        k = min(e.mp - 1, (int((l + 1) * e.Tc - e.Wc - e.Wp) // e.Tp))
        while k >= 0 and not usable(e, k, l):
            k -= 1
        lat.append(k)
        old.append(oldest(e, l))
    out, pred = [], []

    def rec(l, last):
        if len(out) > cap:
            raise ValueError(f"|JLD set| > {cap} for {e.Tp}->{e.Tc} @H={e.H}")
        if l == e.mc:
            out.append(tuple(pred))
            return
        for k in range(max(last, old[l]), lat[l] + 1):
            pred.append(k)
            rec(l + 1, k)
            pred.pop()

    if any(k < 0 for k in lat):
        return []                       # some consumer has no usable producer
    rec(0, 0)
    return out


def latest_start(e: Edge, pred: tuple, k: int) -> float:
    """Eq (3): LS(k) = min( d_k - Wp,  min_{l: pred(l)=k} (d_l - Wc - Wp) )."""
    dcons = min((l + 1) * e.Tc for l in range(e.mc) if pred[l] == k)
    return min((k + 1) * e.Tp, dcons - e.Wc) - e.Wp


# Mirrors ejld_core.DA_SEMANTICS. Default "next" = the paper as written (its
# eqs 5-8 and the 2W/2T junction constants all assume DA runs to the NEXT sink).
# Under "sink" the junction term of the compositional identity is the junction job's
# own execution, i.e. the EXACT constant W, so eqs 9/10 and 14/17 subtract the same
# thing on both sides -- and Sec 5 and Sec 5+junction collapse into each other,
# because the per-job junction table has nothing left to sharpen.
DA_SEMANTICS = "next"


def pair_table(e: Edge, pred: tuple):
    """Per-consumer bound table (Sec. 5.2): rows (pred(l), DA_UB(l), DA_LB(l)).

    DA_UB eq (5):  d_{l+1} - r_{pred(l)}   (periodic extension for the last l).
    DA_LB eqs (6)-(8); the periodic extension sets pred(mc) = pred(0) + mp."""
    ls = {k: latest_start(e, pred, k) for k in set(pred)}
    rows = []
    if DA_SEMANTICS == "sink":
        # DA = f(C_l) - s(P_k): UB = d(C_l) - r(P_k); LB = EF(C_l; LS) - LS.
        for l in range(e.mc):
            k = pred[l]
            rows.append((k, float((l + 1) * e.Tc - k * e.Tp),
                         float(max(l * e.Tc - ls[k], e.Wp) + e.Wc)))
        return rows
    for l in range(e.mc):
        k = pred[l]
        ub = (l + 2) * e.Tc - k * e.Tp                       # eq (5)
        if l < e.mc - 1:
            nk = pred[l + 1]
            lb = (l + 1) * e.Tc + e.Wc - ls[k]               # eq (6)
            if nk != k:                                      # eq (7)
                lb = max(lb, nk * e.Tp + e.Wp + e.Wc - ls[k])
        else:                                                # wrap consumer
            nk = pred[0]
            lb = e.H + e.Wc - ls[k]                          # r^{mc+1} = H
            if nk != k:                                      # eq (7), periodic
                lb = max(lb, e.H + nk * e.Tp + e.Wp + e.Wc - ls[k])
            else:                                            # eq (8), coupled
                lb = max(lb, e.H + e.Wp + e.Wc)
        rows.append((k, float(ub), float(lb)))
    return rows


def summaries(rows):
    """(DAmaxUB, DAmaxLB, DAminLB) of one edge JLD (Sec. 3 end)."""
    return (max(r[1] for r in rows), max(r[2] for r in rows),
            min(r[2] for r in rows))


def junc_table(e: Edge, pred: tuple):
    """ENHANCED junction bounds ("junc" variants, beyond the paper's 2W/2T):
    per-JOB bounds on the junction overlap span(k) = f^{k+1} - s^k of edge e's
    CONSUMER task, exploiting that job k cannot start before its own assigned
    producer finishes (s^k >= r_p(pred(k)) + Wp) and the next job cannot finish
    before its own producer either.  Row k = (span_lb(k), span_ub(k)):
        span_lb(k) = EF(k+1) - LS(k),  EF = max(r^{k+1}, r_p(pred(k+1)) + Wp) + Wc,
                                       LS = d^k - Wc            (>= 2 Wc)
        span_ub(k) = d^{k+1} - ES(k),  ES = max(r^k, r_p(pred(k)) + Wp)
                                                                (<= 2 Tc)
    The wrap row (k = mc-1) pairs with the periodic copy of job 0."""
    if DA_SEMANTICS == "sink":
        return [(e.Wc, e.Wc)] * e.mc        # f(C_k) - s(C_k): exact, nothing to sharpen
    rows = []
    for k in range(e.mc):
        es = max(k * e.Tc, pred[k] * e.Tp + e.Wp)
        ls = (k + 1) * e.Tc - e.Wc
        if k + 1 < e.mc:
            ef = max((k + 1) * e.Tc, pred[k + 1] * e.Tp + e.Wp) + e.Wc
            dn = (k + 2) * e.Tc
        else:
            ef = max(e.H, e.H + pred[0] * e.Tp + e.Wp) + e.Wc
            dn = e.H + e.Tc
        rows.append((ef - ls, dn - es))
    return rows


def junc_span(jrows):
    """Per-edge-JLD aggregate (junc_lb, junc_ub) = (min span_lb, max span_ub).
    This is what a summary-level (Sec. 4 style) test can use; the per-job rows
    are usable only with job correspondence (Sec. 5 style)."""
    return (min(r[0] for r in jrows), max(r[1] for r in jrows))


# ---------------------------------------------------------------------------------
# Section 4: per-edge-summary graph bounds
# ---------------------------------------------------------------------------------

def junc_consts(per):
    """(junc_W, junc_T) — what the UB and the LB side of eqs (9)/(10) subtract in
    total over the chain's junctions. Under "next" they differ (2W vs 2T) and that
    asymmetry is what kills LB-side pruning; under "sink" the junction term is each
    junction job's own execution, so BOTH sides subtract the same exact sum."""
    if DA_SEMANTICS == "sink":
        c = W * (len(per) - 2)
        return c, c
    return 2 * W * (len(per) - 2), 2 * sum(per[1:-1])


def sec4_bounds(per, triples):
    """(B, U) of eqs (9)-(10) for ONE graph JLD given its per-edge triples
    (list aligned with edges).  contrib: last edge DAmaxLB, earlier DAminLB."""
    junc_W, junc_T = junc_consts(per)
    U = sum(t[0] for t in triples) - junc_W                  # eq (9)
    B = (sum(t[2] for t in triples[:-1]) + triples[-1][1]    # eq (10)
         - junc_T)
    return B, U


def step_a(per, edge_sets, L):
    """Sec. 4.2 fixpoint: prune edge JLDs by budget eq (11) / Theorem 4.
    edge_sets: per edge, list of (pred, triple).  Returns pruned copies."""
    sets = [list(s) for s in edge_sets]
    ne = len(sets)
    junc_T = junc_consts(per)[1]

    def contrib(q, triple):
        return triple[1] if q == ne - 1 else triple[2]

    changed = True
    while changed:
        changed = False
        mins = [min(contrib(q, t) for _p, t in s) if s else float("inf")
                for q, s in enumerate(sets)]
        for p in range(ne):
            budget = L + junc_T - (sum(mins) - mins[p])      # eq (11)
            keep = [(pr, t) for pr, t in sets[p]
                    if contrib(p, t) < budget - EPS]         # eq (12) negated
            if len(keep) != len(sets[p]):
                sets[p] = keep
                changed = True
    return sets


# ---------------------------------------------------------------------------------
# Section 5: job-correspondence composition
# ---------------------------------------------------------------------------------

def sec5_bounds(per, tables):
    """(Bhat, Uhat) of eqs (15)/(18) for ONE graph JLD given its per-edge
    per-consumer tables (list aligned with edges)."""
    Uq = [r[1] for r in tables[0]]                           # eq (13)
    Bq = [r[2] for r in tables[0]]                           # eq (16)
    for q in range(1, len(tables)):
        Tj, Wj = per[q], W                                   # junction task
        # "sink": the junction term is exactly Wj on BOTH sides
        du = Wj if DA_SEMANTICS == "sink" else 2 * Wj
        db = Wj if DA_SEMANTICS == "sink" else 2 * Tj
        Uq = [r[1] + Uq[r[0]] - du for r in tables[q]]       # eq (14)
        Bq = [r[2] + Bq[r[0]] - db for r in tables[q]]       # eq (17)
    return max(Bq), max(Uq)                                  # eqs (18)/(15)


def sec5_bounds_junc(tables, jtables):
    """Sec. 5 recursion with ENHANCED per-job junction bounds: the junction
    correction for the chain through consumer l of edge q is the PER-JOB
    span bound of the junction job pred_q(l), taken from edge q-1's
    junc_table (jtables aligned with edges)."""
    Uq = [r[1] for r in tables[0]]
    Bq = [r[2] for r in tables[0]]
    for q in range(1, len(tables)):
        jprev = jtables[q - 1]
        Uq = [r[1] + Uq[r[0]] - jprev[r[0]][0] for r in tables[q]]
        Bq = [r[2] + Bq[r[0]] - jprev[r[0]][1] for r in tables[q]]
    return max(Bq), max(Uq)


# ---------------------------------------------------------------------------------
# chain-level sweep: enumerate all graph JLDs of one chain, classify under both
# ---------------------------------------------------------------------------------

@lru_cache(maxsize=None)
def _edge_data_cached(Tp, Tc, H, cap, _da_sem, _fresh):
    """The `_da_sem` / `_fresh` arguments are NOT used in the body -- they are part
    of the CACHE KEY. Everything computed here (the JLD set, the per-consumer rows,
    the junction table) depends on both module switches, so leaving them out of the
    key silently serves data built under the previous setting, which then mixes
    semantics inside one graph JLD and breaks the Theorem 6 invariants."""
    e = Edge(Tp, Tc, H)
    out = []
    for pred in edge_jld_set(e, cap):
        rows = pair_table(e, pred)
        jrows = junc_table(e, pred)
        out.append((pred, tuple(rows), summaries(rows), tuple(jrows),
                    junc_span(jrows)))
    return out


def _edge_data(Tp, Tc, H, cap):
    return _edge_data_cached(Tp, Tc, H, cap, DA_SEMANTICS, FRESHNESS_POLICY)


VARIANTS = ("4", "4j", "5", "5j")
# 4  = Sec. 4 per-edge summaries, generic 2W/2T junction constants (eqs 9-10)
# 4j = Sec. 4 summaries + per-edge-JLD junc_span aggregates (enhanced consts)
# 5  = Sec. 5 job correspondence, generic constants (eqs 13-18)
# 5j = Sec. 5 job correspondence + PER-JOB junction bounds (enhanced)


def sweep_chain(per, H, L, set_cap=2000, gjld_cap=50_000):
    """Enumerate every graph JLD of the single chain `per` (whole path) and
    classify it under the four variants above.  Returns dict with raw count,
    per-variant (p/s/u) class counts at bound L, and per-variant extremes
    minU* (first-safe thresholds) / maxB* (first-prune thresholds).
    Ordering invariants asserted per graph JLD:
        U5j <= U5 <= U4,  U5j <= U4j <= U4,  B5j >= B5 >= B4,
        B5j >= B4j >= B4,  B5j <= U5j."""
    try:
        edges = [_edge_data(per[q], per[q + 1], H, set_cap)
                 for q in range(len(per) - 1)]
    except ValueError:
        return None                     # some edge JLD set exceeds set_cap
    raw = 1
    for s in edges:
        raw *= len(s)
    if raw == 0 or raw > gjld_cap:
        return None
    ne = len(edges)
    res = dict(raw=raw)
    for v in VARIANTS:
        res["p" + v] = res["s" + v] = res["u" + v] = 0
        res["minU" + v] = float("inf")
        res["maxB" + v] = float("-inf")
    junc_W, junc_T = junc_consts(per)

    def classify(v, B, U):
        res["minU" + v] = min(res["minU" + v], U)
        res["maxB" + v] = max(res["maxB" + v], B)
        if B >= L - EPS:
            res["p" + v] += 1
        elif U < L - EPS:
            res["s" + v] += 1
        else:
            res["u" + v] += 1

    def rec(q, sumUB, sumMin, sJlo, sJhi, U5, B5, U5j, B5j, jprev):
        if q == ne:
            return
        last = q == ne - 1
        Tj = per[q]                                          # junction if q>=1
        for pred, rows, (mub, mlb, mnlb), jrows, (jlo, jhi) in edges[q]:
            nsumUB = sumUB + mub
            if q == 0:
                nU5 = [r[1] for r in rows]
                nB5 = [r[2] for r in rows]
                nU5j, nB5j = list(nU5), list(nB5)
            else:
                # must mirror sec5_bounds exactly: "sink" subtracts the junction
                # job's own execution W on BOTH sides, "next" subtracts 2W / 2T
                du = W if DA_SEMANTICS == "sink" else 2 * W
                db = W if DA_SEMANTICS == "sink" else 2 * Tj
                nU5 = [r[1] + U5[r[0]] - du for r in rows]
                nB5 = [r[2] + B5[r[0]] - db for r in rows]
                nU5j = [r[1] + U5j[r[0]] - jprev[r[0]][0] for r in rows]
                nB5j = [r[2] + B5j[r[0]] - jprev[r[0]][1] for r in rows]
            if last:
                U4 = nsumUB - junc_W                         # eq (9)
                B4 = sumMin + mlb - junc_T                   # eq (10)
                U4j = nsumUB - sJlo                          # enhanced consts
                B4j = sumMin + mlb - sJhi
                U5v, B5v = max(nU5), max(nB5)                # eqs (15)/(18)
                U5jv, B5jv = max(nU5j), max(nB5j)
                assert U5jv <= U5v + EPS <= U4 + 2 * EPS
                assert U5jv <= U4j + EPS <= U4 + 2 * EPS
                assert B5jv >= B5v - EPS >= B4 - 2 * EPS
                assert B5jv >= B4j - EPS >= B4 - 2 * EPS
                assert B5jv <= U5jv + EPS
                classify("4", B4, U4)
                classify("4j", B4j, U4j)
                classify("5", B5v, U5v)
                classify("5j", B5jv, U5jv)
            else:
                rec(q + 1, nsumUB, sumMin + mnlb, sJlo + jlo, sJhi + jhi,
                    nU5, nB5, nU5j, nB5j, jrows)
    rec(0, 0.0, 0.0, 0.0, 0.0, None, None, None, None, None)
    for v in VARIANTS:
        assert res["p" + v] + res["s" + v] + res["u" + v] == raw
    assert res["p5j"] >= max(res["p5"], res["p4j"]) >= res["p4"]
    assert res["s5j"] >= max(res["s5"], res["s4j"]) >= res["s4"]
    return res
